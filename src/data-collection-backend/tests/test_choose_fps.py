from app.workers.tasks import choose_fps


def test_container_frame_rate_is_used_when_plausible():
    assert choose_fps(98, container_fps=29.72, container_duration=3.33, client_duration=None) == 29.72


def test_browser_recording_spreads_frames_over_container_duration():
    # webm from MediaRecorder: the container reports its 1 ms timebase, not a frame rate.
    assert choose_fps(62, container_fps=1000, container_duration=2.0, client_duration=2.5) == 31
    assert choose_fps(62, container_fps=0, container_duration=2.0, client_duration=None) == 31


def test_client_duration_when_container_has_none():
    assert choose_fps(60, container_fps=0, container_duration=0, client_duration=2.0) == 30


def test_unknown_when_nothing_is_known():
    assert choose_fps(60, container_fps=0, container_duration=0, client_duration=None) == 0
