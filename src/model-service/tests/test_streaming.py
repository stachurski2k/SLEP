"""Okno przesuwne strumienia: parametry w sekundach, tempo z czasów klatek, głosowanie i wygaszenie."""
import numpy as np

from app.inference import RecognitionResult
from app.streaming import SlidingWindowSession, WindowSettings


class FakeInference:
    """Zwraca kolejne etykiety ze scenariusza; zapisuje długości ocenianych okien."""

    def __init__(self, labels, score=0.95, margin=0.5):
        self.labels = list(labels)
        self.score, self.margin = score, margin
        self.windows = []

    def predict_sequence(self, sequence, model):
        self.windows.append(len(sequence))
        label = self.labels.pop(0) if len(self.labels) > 1 else self.labels[0]
        return RecognitionResult(label=label, score=self.score, margin=self.margin)


def signing(i, wrist_y=0.5):
    """Wektor cech: barki 0,2 od siebie na wysokości 0,5, lewy nadgarstek krąży (ok. 1,5 szer. barków/s)."""
    f = np.full(144, np.nan, dtype=np.float32)
    f[0:3] = (0.4, 0.5, 0)
    f[3:6] = (0.6, 0.5, 0)
    f[18:81] = 0.5
    f[18:20] = (0.5 + 0.03 * np.cos(i / 2), wrist_y + 0.03 * np.sin(i / 2))
    return f


def run(session, n, fps=12.5, hand=True, start=0.0, frame=signing):
    return [session.update(frame(i), hand, start + i / fps) for i in range(n)]


def test_window_and_step_follow_the_stream_rate():
    inference = FakeInference(["a"])
    session = SlidingWindowSession(inference, model=None)
    assert (session.window_frames, session.step_frames) == (15, 2)  # 1,2 s i 0,16 s przy 12,5 kl/s

    run(session, 20, fps=30)
    assert session.fps == 30.0
    assert (session.window_frames, session.step_frames, session.activity_end_frames) == (36, 5, 7)


def test_decision_needs_three_of_four_votes_and_is_not_repeated():
    inference = FakeInference(["a"])
    session = SlidingWindowSession(inference, model=None)
    results = run(session, 40)
    decided = [(i, r.label) for i, r in enumerate(results) if r is not None]
    # Pierwsza ocena po zapełnieniu okna (15 klatek), potem co 2 klatki; decyzja po 4 ocenach.
    assert decided == [(20, "a")]  # faza otwarta od 2. klatki; oceny w klatkach 14, 16, 18, 20
    assert set(inference.windows) == {15}


def test_low_confidence_is_ignored():
    session = SlidingWindowSession(FakeInference(["a"], score=0.8), model=None)
    assert all(r is None for r in run(session, 40))


def test_label_switch_needs_a_full_window_of_votes():
    inference = FakeInference(["a"] * 4 + ["b"] * 10)
    session = SlidingWindowSession(inference, model=None)
    labels = [r.label for r in run(session, 60) if r is not None]
    assert labels == ["a", "b"]


def test_session_resets_when_hands_leave():
    session = SlidingWindowSession(FakeInference(["a"]), model=None)
    run(session, 10)
    run(session, 3, hand=False, start=10 / 12.5)
    assert not session.recording and len(session.frame_buffer) == 0


def test_settings_come_from_seconds():
    session = SlidingWindowSession(FakeInference(["a"]), model=None,
                                   settings=WindowSettings(window_s=0.4, step_s=0.08, assumed_fps=25))
    assert (session.window_frames, session.step_frames) == (10, 2)


def test_hands_at_rest_give_no_decision():
    inference = FakeInference(["widzieć"])
    # Nieruchome dłonie, uniesione albo opuszczone na skraj kadru: faza się nie otwiera.
    for wrist_y in (0.5, 0.75):
        session = SlidingWindowSession(inference, model=None)
        assert all(r is None for r in run(session, 60, frame=lambda i: signing(0, wrist_y=wrist_y)))
    assert inference.windows == []


def test_low_signing_opens_the_phase():
    # Znak migany nisko (nadgarstek 1,25 szer. barków pod barkami) też jest rozpoznawany.
    session = SlidingWindowSession(FakeInference(["przepraszam"]), model=None)
    labels = [r.label for r in run(session, 30, frame=lambda i: signing(i, wrist_y=0.75)) if r]
    assert labels == ["przepraszam"]


def test_stillness_closes_the_phase_and_clears_the_lock():
    inference = FakeInference(["a"])
    session = SlidingWindowSession(inference, model=None)
    assert [r.label for r in run(session, 30) if r] == ["a"]
    # 0,8 s bezruchu (po wygaszeniu średniej prędkości z 3 klatek) zamyka fazę.
    run(session, 16, start=30 / 12.5, frame=lambda i: signing(29))
    assert not session.phase.open and session.locked_label is None
    # Ten sam znak po przerwie jest zgłaszany ponownie.
    assert [r.label for r in run(session, 30, start=46 / 12.5) if r] == ["a"]
