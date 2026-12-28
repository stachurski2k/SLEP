"""Per-connection MediaPipe and sliding-window recognition for JPEG camera frames."""
from collections import deque

import numpy as np

from app.inference import InferenceService, ModelBundle, RecognitionResult


class SlidingWindowSession:
    """Prototype-style activity gating, window recognition, and stable voting."""

    def __init__(self, inference: InferenceService, model: ModelBundle, window_frames: int = 5,
                 step_frames: int = 2):
        self.inference = inference
        # Model wzięty przy połączeniu: podmiana w rejestrze nie zmienia go w trakcie streamu.
        self.model = model
        self.window_frames = window_frames
        self.step_frames = step_frames
        self.frames: deque[np.ndarray] = deque(maxlen=window_frames)
        self.hand_flags: deque[bool] = deque(maxlen=window_frames)
        self.votes: deque[RecognitionResult] = deque(maxlen=2)
        self.active_streak = 0
        self.inactive_streak = 0
        self.frame_count = 0
        self.locked_label: str | None = None
        self.switch_votes: deque[RecognitionResult] = deque(maxlen=3)

    def update(self, features: np.ndarray, hand_detected: bool) -> RecognitionResult | None:
        self.active_streak = self.active_streak + 1 if hand_detected else 0
        self.inactive_streak = self.inactive_streak + 1 if not hand_detected else 0

        if self.active_streak >= 1:
            self.frames.append(features)
            self.hand_flags.append(hand_detected)
            self.frame_count += 1

        if self.inactive_streak >= 3:
            self._reset()
            return None
        if (not hand_detected or len(self.frames) < self.window_frames
                or self.frame_count % self.step_frames
                or np.mean(self.hand_flags) < 0.6):
            return None

        result = self.inference.predict_sequence(np.asarray(self.frames, dtype=np.float32), self.model)
        if result.score < 0.75 or result.margin < 0.03:
            self.votes.clear()
            self.switch_votes.clear()
            return None

        if self.locked_label == result.label:
            self.switch_votes.clear()
            return None
        votes = self.switch_votes if self.locked_label else self.votes
        votes.append(result)
        if len(votes) < votes.maxlen or sum(v.label == result.label for v in votes) < 2:
            return None
        self.locked_label = result.label
        votes.clear()
        return result

    def _reset(self) -> None:
        self.frames.clear()
        self.hand_flags.clear()
        self.votes.clear()
        self.switch_votes.clear()
        self.active_streak = 0
        self.inactive_streak = 0
        self.frame_count = 0
        self.locked_label = None
