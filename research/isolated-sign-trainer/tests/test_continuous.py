"""Ocena ciągła: przeliczanie sekund, przerzedzanie strumienia, wyrównanie, miary i segmentacja po ruchu."""
import numpy as np

from isolated_sign_trainer.continuous import (
    Decision,
    Stream,
    align,
    folds_of,
    frames,
    recognizer_kwargs,
    resample_indices,
    score_stream,
    summarize,
)
from isolated_sign_trainer.recognition import SLIDING_PARAMS, MotionSegmenter, RecognitionResult


def test_seconds_become_frames_of_the_stream():
    assert frames(0.4, 12.5) == 5 and frames(0.4, 30) == 12
    assert frames(0.01, 12.5) == 1
    kwargs = recognizer_kwargs("okno", dict(window_s=0.8, step_s=0.16, votes="3/4", min_score=0.6,
                                            activity_end_s=0.24, cooldown_s=0.24), 12.5)
    assert (kwargs["window_frames"], kwargs["step_frames"], kwargs["required_votes"], kwargs["stability_window"],
            kwargs["switch_required_votes"]) == (10, 2, 3, 4, 4)
    assert kwargs["min_hand_ratio"] == SLIDING_PARAMS["min_hand_ratio"]
    assert recognizer_kwargs("okno", {"frames": SLIDING_PARAMS}, 30) == SLIDING_PARAMS


def test_resampling_takes_the_last_frame_shown():
    times = np.arange(0, 2.0001, 1 / 30)
    idx = resample_indices(times, 12.5)
    assert len(idx) == 26 and idx[0] == 0
    assert np.all(times[idx] <= np.arange(26) / 12.5 + 1e-9)
    assert np.array_equal(resample_indices(times, 30), np.arange(len(times)))


def test_alignment_counts_substitutions_deletions_and_insertions():
    pairs = align(["a", "b", "c", "d"], ["a", "x", "c", "y", "d"])
    assert pairs == [(0, 0), (1, 1), (2, 2), (None, 3), (3, 4)]
    assert align(["a", "b"], []) == [(0, None), (1, None)]


def _stream(clips):
    return Stream(1, "P1", tuple(c["gloss"] for c in clips), np.zeros((1, 144)), np.ones(1, bool), np.zeros(1), clips)


def test_scoring_matches_decisions_to_clips():
    clips = [dict(gloss="a", start_s=1.0, end_s=2.0), dict(gloss="b", start_s=3.5, end_s=4.0),
             dict(gloss="c", start_s=5.0, end_s=6.0)]
    decisions = [Decision(1.8, "a", 0.9, 0.5), Decision(2.75, "x", 0.8, 0.1), Decision(3.9, "b", 0.95, 0.6)]
    rows = score_stream(_stream(clips), decisions)

    assert [r["op"] for r in rows] == ["zgodność", "wstawienie", "zgodność", "usunięcie"]
    assert rows[0]["delay_s"] == 1.8 - 1.0 and rows[0]["in_time"]
    assert rows[1]["in_clip"] is False  # decyzja w przejściu między znakami
    s = summarize(rows)
    assert (s["glosses"], s["correct"], s["insertions"], s["deletions"]) == (3, 2, 1, 1)
    assert s["wer"] == 2 / 3 and s["correct_in_time"] == 2


def test_folds_keep_one_sequence_together():
    a, b = _stream([dict(gloss="a")]), _stream([dict(gloss="b")])
    a.video_id, b.video_id = 1, 2
    c = _stream([dict(gloss="a")])
    c.video_id, c.protocol = 3, "P2"
    fold = folds_of([a, b, c])
    assert fold[("a",)] == 0 and fold[("b",)] == 1


def _frame(wrist_x, hand=True):
    f = np.full(144, np.nan, dtype=np.float32)
    f[0:3] = (0.4, 0.5, 0)  # barki: szerokość 0,2
    f[3:6] = (0.6, 0.5, 0)
    if hand:
        f[18:81] = 0.5
        f[18:20] = (wrist_x, 0.5)
    return f


def test_motion_segmenter_splits_signs_at_a_stop_with_hands_in_view():
    recognizer = MotionSegmenter(encoder_bundle=None, faiss_index=None, train_labels=None, id_to_label=None,
                                 device="cpu", fps=10, still_speed=0.35, still_frames=3, activity_start_frames=2,
                                 activity_end_frames=3, min_gesture_frames=3, smoothing_frames=1)
    seen = []
    recognizer._recognize = lambda seq: seen.append(len(seq)) or RecognitionResult("x", 1.0, 1.0)

    x, stream = 0.5, []
    for move in [0.02] * 8 + [0.0] * 4 + [0.02] * 8 + [0.0] * 4:  # 0,02 x 10/s / 0,2 = 1 szer. barków/s
        x += move
        stream.append(_frame(x))
    results = [recognizer.update(f, True) for f in stream]

    assert sum(r is not None for r in results) == 2
    assert all(n >= 8 for n in seen)


def test_motion_segmenter_ends_when_hands_leave():
    recognizer = MotionSegmenter(encoder_bundle=None, faiss_index=None, train_labels=None, id_to_label=None,
                                 device="cpu", fps=10, activity_start_frames=2, activity_end_frames=2,
                                 min_gesture_frames=3, smoothing_frames=1)
    recognizer._recognize = lambda seq: RecognitionResult("x", 1.0, 1.0)
    stream = [_frame(0.5 + 0.02 * i) for i in range(6)] + [_frame(0, hand=False)] * 2
    results = [recognizer.update(f, not np.isnan(f[18])) for f in stream]
    assert results[-1] is not None


def test_phase_opens_on_raised_movement_and_closes_at_rest():
    from isolated_sign_trainer.recognition import SigningPhase

    phase = SigningPhase(fps=10, open_speed=0.3, open_frames=2, still_speed=0.15, close_frames=3, rest_level=0.8,
                         smoothing_frames=1)

    def frame(x, y):
        f = _frame(x)
        f[19] = y
        return f

    # Dłoń opuszczona (1 szer. barków pod barkami) i poruszana: faza się nie otwiera.
    assert not any(phase.update(frame(0.5 + 0.02 * i, 0.7), True) is not None or phase.open for i in range(6))
    # Dłoń uniesiona i w ruchu: otwiera się po 2 klatkach ruchu.
    for i in range(3):
        phase.update(frame(0.6 + 0.02 * i, 0.5), True)
    assert phase.open
    # Bezruch przez 3 klatki zamyka fazę (pierwsza klatka w miejscu jeszcze ma ruch względem poprzedniej).
    closed = [phase.update(frame(0.66, 0.5), True) for _ in range(4)]
    assert closed[-1] is False and not phase.open


def test_gated_window_gives_no_decision_with_hands_at_rest():
    from isolated_sign_trainer.recognition import PhaseGatedWindowRecognizer, SigningPhase

    recognizer = PhaseGatedWindowRecognizer(encoder_bundle=None, faiss_index=None, train_labels=None,
                                            id_to_label=None, device="cpu", window_frames=5, step_frames=1,
                                            stability_window=2, required_votes=2, switch_required_votes=2,
                                            activity_start_frames=1, cooldown_frames=0,
                                            phase=SigningPhase(fps=10, smoothing_frames=1))
    recognizer._encode = lambda seq: RecognitionResult("widzieć", 1.0, 1.0)
    rest = _frame(0.5)
    rest[19] = 0.75  # nadgarstek ok. 1,25 szer. barków pod barkami
    assert all(recognizer.update(rest, True) is None for _ in range(30))
    signing = [_frame(0.5 + 0.03 * (i % 6)) for i in range(20)]
    assert any(recognizer.update(f, True) is not None for f in signing)
