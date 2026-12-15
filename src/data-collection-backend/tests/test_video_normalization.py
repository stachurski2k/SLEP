"""Imported videos become H.264 MP4 that keeps every source frame at its own time."""
import subprocess

import av
import imageio_ffmpeg
import numpy as np
import pytest

from app.services.video_normalization import VideoNormalizationError, normalize_video

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def frame_times(path) -> list[float]:
    with av.open(str(path)) as container:
        return [round(float(frame.time), 3) for frame in container.decode(video=0)]


def video_info(path):
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        context = stream.codec_context
        return context.name, context.width, context.height, len(container.streams.audio)


@pytest.fixture
def browser_recording(tmp_path):
    """A webm like MediaRecorder writes (1 ms timebase, streamed, with audio) at a variable rate:
    30 fps with frames 10-19 dropped."""
    path = tmp_path / "recording.webm"
    with open(path, "wb") as out:
        subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "testsrc=duration=2:rate=30:size=1280x960",
             "-f", "lavfi", "-i", "sine=duration=2",
             "-vf", r"select='not(between(n\,10\,19))'", "-fps_mode", "passthrough",
             "-c:v", "libvpx", "-c:a", "libopus", "-f", "webm", "pipe:1"],
            stdout=out, check=True,
        )
    return path


def test_variable_rate_recording_keeps_every_frame_at_its_time(browser_recording, tmp_path):
    target = tmp_path / "normalized.mp4"

    normalize_video(str(browser_recording), str(target))

    expected = [round(t, 3) for t in np.concatenate([np.arange(10), np.arange(20, 60)]) / 30]
    assert frame_times(target) == expected
    # Short side down to 720 px, aspect kept, no audio.
    assert video_info(target) == ("h264", 960, 720, 0)


def test_index_is_at_the_start(browser_recording, tmp_path):
    target = tmp_path / "normalized.mp4"

    normalize_video(str(browser_recording), str(target))

    head = target.read_bytes()[:4096]
    assert head.find(b"moov") < head.find(b"mdat") or b"mdat" not in head


def test_small_portrait_video_is_not_enlarged(tmp_path):
    source = tmp_path / "phone.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "testsrc=duration=1:rate=15:size=360x640", "-c:v", "libx264", str(source)],
        check=True,
    )
    target = tmp_path / "normalized.mp4"

    normalize_video(str(source), str(target))

    assert video_info(target) == ("h264", 360, 640, 0)
    assert len(frame_times(target)) == 15


def test_broken_file_is_a_normalization_error(tmp_path):
    source = tmp_path / "broken.webm"
    source.write_bytes(b"not a video")

    with pytest.raises(VideoNormalizationError):
        normalize_video(str(source), str(tmp_path / "out.mp4"))
