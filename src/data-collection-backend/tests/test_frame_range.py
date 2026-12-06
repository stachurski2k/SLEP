from app.workers.tasks import seconds_to_frame_range


def test_whole_video_when_no_trim():
    assert seconds_to_frame_range(None, None, fps=30, frame_count=90) == (0, 89)


def test_trim_maps_seconds_to_inclusive_frames():
    # 0.5 s .. 2.5 s at 30 fps -> frames 15..74
    assert seconds_to_frame_range(0.5, 2.5, fps=30, frame_count=90) == (15, 74)


def test_trim_is_clamped_to_video():
    assert seconds_to_frame_range(-1, 10, fps=30, frame_count=90) == (0, 89)
    assert seconds_to_frame_range(5, 6, fps=30, frame_count=90) == (89, 89)
