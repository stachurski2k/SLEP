"""Browser recordings (webm written as a stream) get a duration and a seek index."""
import subprocess

import imageio_ffmpeg
import pytest

from app.services.landmark_extraction import LandmarkExtractionService
from app.workers.tasks import make_seekable

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
CUES_ID = b"\x1c\x53\xbb\x6b"


@pytest.fixture
def streamed_webm(tmp_path):
    """A webm muxed to a pipe, like MediaRecorder output: no duration, no Cues."""
    path = tmp_path / "recording.webm"
    with open(path, "wb") as out:
        subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
             "-i", "testsrc=duration=1:rate=10:size=64x48", "-c:v", "libvpx", "-f", "webm", "pipe:1"],
            stdout=out, check=True,
        )
    return path


def test_streamed_webm_gets_a_duration_and_cues(streamed_webm):
    timing = LandmarkExtractionService().read_timing
    assert timing(str(streamed_webm))[1] == 0
    assert CUES_ID not in streamed_webm.read_bytes()

    assert make_seekable(str(streamed_webm))

    fps, duration = timing(str(streamed_webm))
    assert (fps, duration) == (10, pytest.approx(1.0, abs=0.15))
    assert CUES_ID in streamed_webm.read_bytes()
    assert list(streamed_webm.parent.iterdir()) == [streamed_webm]


def test_other_containers_and_broken_files_are_left_alone(tmp_path):
    mp4 = tmp_path / "a.mp4"
    mp4.write_bytes(b"x")
    broken = tmp_path / "b.webm"
    broken.write_bytes(b"not a video")

    assert not make_seekable(str(mp4))
    assert not make_seekable(str(broken))
    assert broken.read_bytes() == b"not a video"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.mp4", "b.webm"]
