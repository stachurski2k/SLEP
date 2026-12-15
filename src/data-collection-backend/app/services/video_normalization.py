"""Every imported video is stored in one format: H.264 MP4 that keeps the frames of the source.

The editor seeks quickly in it (index at the start, a key frame every half second) and the
landmarks rely on its frame times, so the frames are neither duplicated nor dropped: each one
keeps its original time (variable frame rate), shifted so the first frame starts at 0.
"""
import subprocess

import imageio_ffmpeg

MAX_SHORT_SIDE = 720
KEY_FRAME_SECONDS = 0.5
NORMALIZE_TIMEOUT_SECONDS = 1800

# Short side at most 720 px (never enlarged), even sizes as yuv420p requires; the first frame at 0.
_SCALE = (
    f"scale='if(gte(iw,ih),-2,trunc(min({MAX_SHORT_SIDE},iw)/2)*2)'"
    f":'if(gte(iw,ih),trunc(min({MAX_SHORT_SIDE},ih)/2)*2,-2)'"
)


class VideoNormalizationError(Exception):
    """ffmpeg could not read or convert the video."""


def normalize_video(source_path: str, target_path: str) -> None:
    """Write the source video as normalized MP4 to target_path (video only, no audio)."""
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
        "-i", source_path,
        "-map", "0:v:0", "-an", "-sn", "-dn", "-map_metadata", "-1",
        "-vf", f"setpts=PTS-STARTPTS,{_SCALE}",
        "-fps_mode", "passthrough",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-force_key_frames", f"expr:gte(t,n_forced*{KEY_FRAME_SECONDS})",
        # Without B-frames and the MP4 edit list the stored times are the presented ones: with an
        # edit list the player hides the last frame of a variable-rate video (it has no duration).
        "-bf", "0", "-use_editlist", "0",
        "-movflags", "+faststart",
        "-f", "mp4", target_path,
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=NORMALIZE_TIMEOUT_SECONDS)
    except subprocess.CalledProcessError as exc:
        message = exc.stderr.decode(errors="replace").strip().splitlines()
        raise VideoNormalizationError(message[-1] if message else "ffmpeg failed") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoNormalizationError("Video conversion timed out") from exc
