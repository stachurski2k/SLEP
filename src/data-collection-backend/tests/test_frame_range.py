import numpy as np

from app.workers.tasks import remap_frame_range, seconds_to_frame_range

AT_30_FPS = np.arange(90) / 30
# 30 fps with frames 10-19 dropped (the camera slowed down): frame 10 is shown at 0.667 s.
WITH_GAP = np.concatenate([np.arange(10) / 30, np.arange(20, 90) / 30])


def test_whole_video_when_no_trim():
    assert seconds_to_frame_range(None, None, AT_30_FPS) == (0, 89)


def test_trim_maps_seconds_to_inclusive_frames():
    # 0.5 s .. 2.5 s at 30 fps -> frames 15..74
    assert seconds_to_frame_range(0.5, 2.5, AT_30_FPS) == (15, 74)


def test_trim_follows_the_frame_times():
    # 0.5 s falls into the gap: the frame still shown then is frame 9 (0.3 s).
    assert seconds_to_frame_range(0.5, 1.0, WITH_GAP) == (9, 19)


def test_trim_is_clamped_to_video():
    assert seconds_to_frame_range(-1, 10, AT_30_FPS) == (0, 89)
    assert seconds_to_frame_range(5, 6, AT_30_FPS) == (89, 89)


def test_same_frame_times_keep_every_clip():
    assert remap_frame_range(15, 74, lambda i: AT_30_FPS[i], AT_30_FPS) == (15, 74)
    assert remap_frame_range(15, 74, lambda i: WITH_GAP[i], WITH_GAP) == (15, 74)


def test_frames_placed_by_fps_move_to_the_frames_shown_then():
    # Landmarks from before frame times: the editor showed frame i at i / 30 s.
    assert remap_frame_range(15, 29, lambda i: i / 30, WITH_GAP) == (9, 19)


def test_duplicated_frames_map_to_the_same_moments():
    # A browser recording read at 1000 fps (duplicated frames) and now at its real 31 fps.
    assert remap_frame_range(500, 999, lambda i: i / 1000, np.arange(62) / 31) == (15, 30)


def test_without_old_times_only_clamps():
    assert remap_frame_range(10, 500, None, AT_30_FPS) == (10, 89)
