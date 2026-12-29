"""Okno przesuwne dla strumienia klatek z przeglądarki, z parametrami w sekundach.

Logika decyzji jest taka sama jak ``SlidingWindowRecognizer`` w research/isolated-sign-trainer
(``recognition.py``), którym ``continuous-eval`` mierzył rozpoznawanie ciągłe: start przy dłoni w kadrze,
reset po ``activity_end_s`` bez dłoni, ocena okna co ``step_s``, decyzja po ``required_votes`` zgodnych
wskazaniach z ``stability_window`` ostatnich, blokada etykiety i czas wygaszenia ``cooldown_s``.

Okno jest oceniane tylko w fazie migania (``SigningPhase``, jak w ``PhaseGatedWindowRecognizer`` trenera):
faza otwiera się, gdy uniesiony nadgarstek rusza się szybciej niż ``phase_open_speed``, a zamyka po
``phase_close_s`` bez takiego ruchu, co czyści okno, głosy i blokadę etykiety. Dłonie opuszczone
(poniżej linii spoczynku) albo nieruchome nie dają więc decyzji.

Tempo strumienia zależy od przeglądarki i sieci, więc sekundy są przeliczane na klatki według tempa
mierzonego z czasów przyjścia klatek (mediana ostatnich odstępów); zanim jest pomiar, zakładane jest
``assumed_fps``. Przy stałym tempie decyzje są identyczne z tymi z ``continuous-eval``.
"""
from collections import deque
from dataclasses import dataclass

import numpy as np

from app.inference import InferenceService, ModelBundle, RecognitionResult


@dataclass(frozen=True)
class WindowSettings:
    window_s: float = 1.2
    step_s: float = 0.16
    stability_window: int = 4
    required_votes: int = 3
    min_score: float = 0.85
    min_margin: float = 0.03
    activity_end_s: float = 0.24
    cooldown_s: float = 0.24
    min_hand_ratio: float = 0.6
    assumed_fps: float = 12.5
    phase_open_speed: float = 0.5
    phase_open_s: float = 0.16
    phase_still_speed: float = 0.2
    phase_close_s: float = 0.8
    phase_rest_level: float = 0.8


def frames(seconds: float, fps: float, minimum: int = 1) -> int:
    return max(minimum, int(round(seconds * fps)))


class SigningPhase:
    """Faza migania, jak ``SigningPhase`` w isolated-sign-trainer. Prędkość nadgarstka (x, y) w szerokościach
    barków na sekundę, średnia z 3 klatek, szybsza dłoń; nadgarstek niżej niż ``rest_level`` szerokości barków
    pod linią barków (y rośnie w dół) nie liczy się jako miganie."""

    WRISTS = (slice(18, 20), slice(81, 83))  # x, y punktu 0 lewej i prawej dłoni w wektorze 144 cech
    SMOOTHING_FRAMES = 3

    def __init__(self, settings: WindowSettings):
        self.settings = settings
        self.fps = settings.assumed_fps
        self.open_frames = self.close_frames = 1
        self.open = False
        self.speeds: deque[float] = deque(maxlen=self.SMOOTHING_FRAMES)
        self.previous: np.ndarray | None = None
        self.shoulder_width: float | None = None
        self.moving_streak = 0
        self.still_streak = 0

    def _measure(self, features: np.ndarray) -> tuple[float, bool]:
        width = float(np.linalg.norm(features[0:2] - features[3:5]))
        if np.isfinite(width) and width > 0:
            self.shoulder_width = width
        shoulder_y = (features[1] + features[4]) / 2
        raised = False
        for w in self.WRISTS:
            y = features[w][1]
            if np.isfinite(y):
                raised |= (not np.isfinite(shoulder_y) or not self.shoulder_width
                           or (y - shoulder_y) / self.shoulder_width < self.settings.phase_rest_level)
        previous, self.previous = self.previous, features
        speed = np.nan
        if previous is not None and self.shoulder_width:
            moves = [np.linalg.norm(features[w] - previous[w]) for w in self.WRISTS]
            moves = [m for m in moves if np.isfinite(m)]
            if moves:
                speed = max(moves) * self.fps / self.shoulder_width
        if np.isnan(speed):
            self.speeds.clear()
            return np.nan, raised
        self.speeds.append(speed)
        return float(np.mean(self.speeds)), raised

    def update(self, features: np.ndarray, hand_detected: bool) -> bool | None:
        """Zwraca False w klatce, w której faza się zamknęła, inaczej None."""
        speed, raised = self._measure(features)
        known = hand_detected and not np.isnan(speed)
        moving = known and raised and speed > self.settings.phase_open_speed
        active = known and raised and speed >= self.settings.phase_still_speed
        self.moving_streak = self.moving_streak + 1 if moving else 0
        if not self.open:
            if self.moving_streak >= self.open_frames:
                self.open = True
                self.still_streak = 0
            return None
        if active or (hand_detected and np.isnan(speed)):
            self.still_streak = 0
            return None
        self.still_streak += 1
        if self.still_streak >= self.close_frames:
            self.open = False
            self.moving_streak = 0
            return False
        return None


class SlidingWindowSession:
    ACTIVITY_START_FRAMES = 1
    FPS_SAMPLES = 15

    def __init__(self, inference: InferenceService, model: ModelBundle, settings: WindowSettings = WindowSettings()):
        self.inference = inference
        # Model wzięty przy połączeniu: podmiana w rejestrze nie zmienia go w trakcie streamu.
        self.model = model
        self.settings = settings
        self.intervals: deque[float] = deque(maxlen=self.FPS_SAMPLES)
        self.last_time: float | None = None
        self.fps = settings.assumed_fps
        self.phase = SigningPhase(settings)
        self._set_frames()
        self.frame_buffer: deque[np.ndarray] = deque(maxlen=self.window_frames)
        self.hand_buffer: deque[bool] = deque(maxlen=self.window_frames)
        self.candidates: deque[RecognitionResult] = deque(maxlen=settings.stability_window)
        self.switch_candidates: deque[RecognitionResult] = deque(maxlen=settings.stability_window)
        self.recording = False
        self.active_streak = 0
        self.inactive_streak = 0
        self.frame_count = 0
        self.cooldown_left = 0
        self.locked_label: str | None = None

    # ── tempo strumienia ──────────────────────────────────────────────────────────────────────

    def _set_frames(self) -> None:
        s = self.settings
        self.window_frames = frames(s.window_s, self.fps, minimum=2)
        self.step_frames = frames(s.step_s, self.fps)
        self.activity_end_frames = frames(s.activity_end_s, self.fps)
        self.cooldown_frames = frames(s.cooldown_s, self.fps)
        self.phase.fps = self.fps
        self.phase.open_frames = frames(s.phase_open_s, self.fps)
        self.phase.close_frames = frames(s.phase_close_s, self.fps)

    def _track_fps(self, time_s: float | None) -> None:
        if time_s is None:
            return
        if self.last_time is not None and time_s > self.last_time:
            self.intervals.append(time_s - self.last_time)
        self.last_time = time_s
        if len(self.intervals) < 5:
            return
        fps = 1.0 / float(np.median(self.intervals))
        if abs(fps - self.fps) / self.fps < 0.15:
            return
        self.fps = fps
        window = self.window_frames
        self._set_frames()
        if self.window_frames != window:
            self.frame_buffer = deque(self.frame_buffer, maxlen=self.window_frames)
            self.hand_buffer = deque(self.hand_buffer, maxlen=self.window_frames)

    # ── decyzje (jak SlidingWindowRecognizer w isolated-sign-trainer) ────────────────────────────

    def update(self, features: np.ndarray, hand_detected: bool, time_s: float | None = None) -> RecognitionResult | None:
        self._track_fps(time_s)
        if self.phase.update(features, hand_detected) is False:
            self._reset()
        if hand_detected:
            self.active_streak += 1
            self.inactive_streak = 0
        else:
            self.inactive_streak += 1
            self.active_streak = 0

        if not self.recording:
            if self.active_streak >= self.ACTIVITY_START_FRAMES:
                self.recording = True
                self._clear()
                self._append(features, hand_detected)
            return None

        self.frame_count += 1
        self._append(features, hand_detected)
        if self.cooldown_left > 0:
            self.cooldown_left -= 1
        if self.inactive_streak >= self.activity_end_frames:
            self._reset()
            return None
        if not hand_detected or len(self.frame_buffer) < self.window_frames:
            return None
        if self.frame_count % self.step_frames != 0:
            return None
        if np.mean(self.hand_buffer) < self.settings.min_hand_ratio:
            self._reset()
            return None

        result = self._recognize(np.asarray(self.frame_buffer, dtype=np.float32))
        if result is None or result.score < self.settings.min_score or result.margin < self.settings.min_margin:
            self.candidates.clear()
            return None

        if self.locked_label is not None:
            if result.label == self.locked_label:
                self.switch_candidates.clear()
                return None
            self.switch_candidates.append(result)
            stable = self._stable(self.switch_candidates, self.settings.stability_window)
            if stable is None:
                return None
            self.switch_candidates.clear()
        else:
            self.candidates.append(result)
            stable = self._stable(self.candidates, self.settings.required_votes)
            if stable is None:
                return None
            self.candidates.clear()
        self.locked_label = stable.label
        self.cooldown_left = self.cooldown_frames
        return stable

    def _recognize(self, sequence: np.ndarray) -> RecognitionResult | None:
        if not self.phase.open:
            return None
        try:
            return self.inference.predict_sequence(sequence, self.model)
        except Exception:  # jak try_recognize w trenerze: nieudane okno nie przerywa strumienia
            return None

    def _stable(self, results: deque, required_votes: int) -> RecognitionResult | None:
        if len(results) < results.maxlen:
            return None
        labels = [r.label for r in results]
        best = max(set(labels), key=labels.count)
        if labels.count(best) < required_votes or self.cooldown_left > 0:
            return None
        latest = results[-1]
        return latest if latest.label == best else None

    def _append(self, features: np.ndarray, hand_detected: bool) -> None:
        self.frame_buffer.append(features)
        self.hand_buffer.append(hand_detected)

    def _clear(self) -> None:
        self.frame_buffer.clear()
        self.hand_buffer.clear()
        self.candidates.clear()
        self.switch_candidates.clear()
        self.frame_count = 0
        self.cooldown_left = 0
        self.locked_label = None

    def _reset(self) -> None:
        self.recording = False
        self.active_streak = 0
        self.inactive_streak = 0
        self._clear()
