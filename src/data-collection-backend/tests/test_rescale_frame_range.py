from app.workers.tasks import rescale_frame_range


def test_same_rate_keeps_every_clip():
    for fps in (20.27, 29.97, 30, 30.097):
        assert rescale_frame_range(15, 74, fps, fps, frame_count=1000) == (15, 74)


def test_duplicated_frames_map_to_the_same_moments():
    # A browser recording read at 1000 fps (duplicated frames) and again at its real 31 fps:
    # 0.5 s .. 1.0 s stays 0.5 s .. 1.0 s.
    assert rescale_frame_range(500, 999, 1000, 31, frame_count=62) == (15, 30)


def test_clip_is_clamped_to_the_new_frames():
    assert rescale_frame_range(2000, 2095, 1000, 31, frame_count=62) == (61, 61)


def test_unknown_old_rate_only_clamps():
    assert rescale_frame_range(10, 500, 0, 30, frame_count=100) == (10, 99)
