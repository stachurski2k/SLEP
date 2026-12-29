"""Rozpoznawanie ze strumienia: segmentacja po pauzie, segmentacja po zatrzymaniu ruchu i okno przesuwne.

Klasy ``GestureSegmenter``, ``SlidingWindowRecognizer`` oraz ``recognize_gesture`` i ``embed_sequence``
są przeniesione bez zmian z research/test_version/Recognition/recognition_utils.py, a parametry
``SEGMENTER_PARAMS`` i ``SLIDING_PARAMS`` ze stałych w test_version/Recognition/live_recognition.py
(te same wartości opisuje rozdział 6 pracy). Jedyna zmiana w przeniesionym kodzie: ``recognize_gesture``
przeszukuje cały słownik, więc margines jest zawsze skończony (tak samo w src/model-service/app/inference.py).
``MotionSegmenter`` jest nowy i służy ocenie rozpoznawania ciągłego (``continuous.py``).
"""
from collections import deque
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path

import faiss
import numpy as np
import torch
import torch.nn as nn

from isolated_sign_trainer.embeddings import load_encoder
from isolated_sign_trainer.preprocessing import preprocess

TARGET_LEN = 60

SEGMENTER_PARAMS = dict(
    activity_start_frames=3,
    activity_end_frames=10,
    max_buffer_frames=150,
    min_gesture_frames=8,
    target_len=TARGET_LEN,
)
SLIDING_PARAMS = dict(
    activity_start_frames=1,
    activity_end_frames=3,
    target_len=TARGET_LEN,
    window_frames=5,
    step_frames=2,
    min_score=0.75,
    min_margin=0.03,
    custom_min_score=0.1,
    custom_min_margin=0.03,
    stability_window=3,
    required_votes=2,
    cooldown_frames=3,
    min_hand_ratio=0.6,
    switch_required_votes=3,
)


def faiss_search(index, query_embedding, k=10):
    query = np.ascontiguousarray(query_embedding.reshape(1, -1), dtype=np.float32)
    faiss.normalize_L2(query)
    distances, indices = index.search(query, k)
    return distances[0], indices[0]


def build_faiss_index(embeddings):
    emb = np.ascontiguousarray(embeddings, dtype=np.float32)
    faiss.normalize_L2(emb)
    index = faiss.IndexFlatIP(emb.shape[1])
    index.add(emb)
    return index


def load_package(path: Path, device: str):
    """Katalog przebiegu (best_encoder.pt + train_embeddings.npz) albo pakiet z ``publish``.

    Zwraca też rodzaj słownika: ``base`` (osadzenia treningowe, jak dawny *_db_base) albo ``custom``
    (słownik z innego zbioru, ``publish --index-data``, jak dawny *_db_custom). Od niego zależą progi okna
    przesuwnego (``min_score`` albo ``custom_min_score``).
    """
    import json

    path = Path(path)
    index_kind = "base"
    if (path / "encoder" / "best_encoder.pt").exists():
        checkpoint_path = path / "encoder" / "best_encoder.pt"
        embeddings_path = path / "embeddings" / "train_embeddings.npz"
        manifest = path / "manifest.json"
        if manifest.exists() and json.loads(manifest.read_text())["index"].get("kind") == "custom":
            index_kind = "custom"
    else:
        checkpoint_path = path / "best_encoder.pt"
        embeddings_path = path / "train_embeddings.npz"
    model, checkpoint = load_encoder(checkpoint_path, device)
    bundle = EncoderBundle(model=model, label_map=checkpoint["label_map"],
                           normalize_embeddings=checkpoint["config"].get("normalize_embeddings", False))
    with np.load(embeddings_path, allow_pickle=True) as data:
        embeddings, labels, id_to_label = data["embeddings"], data["labels"], data["id_to_label"]
    return bundle, build_faiss_index(embeddings), labels, id_to_label, index_kind


class RecognizerState(Enum):
    WAITING = auto()
    RECORDING = auto()


@dataclass
class EncoderBundle:
    model: nn.Module
    label_map: dict
    normalize_embeddings: bool


@dataclass
class RecognitionResult:
    label: str
    score: float
    margin: float


@torch.no_grad()
def embed_sequence(bundle: EncoderBundle, preprocessed_sequence: np.ndarray, device: str) -> np.ndarray:
    x = torch.tensor(preprocessed_sequence, dtype=torch.float32, device=device).unsqueeze(0)  # [1, target_len, feat_dim]
    embedding, _ = bundle.model(x)

    if bundle.normalize_embeddings:
        embedding = torch.nn.functional.normalize(embedding, p=2, dim=1)

    return embedding.cpu().numpy()


def recognize_gesture(embedding: np.ndarray, faiss_index, train_labels, id_to_label, k: int) -> RecognitionResult:
    # Cały słownik, żeby zawsze znaleźć najbliższe nagranie innej glosy (margines skończony). Przy kilkuset
    # wzorcach przeszukanie IndexFlatIP trwa ułamek milisekundy. test_version brał max(20, k, 3·glosy) sąsiadów
    # i gdy wszyscy byli z jednej glosy, margines wychodził nieskończony.
    search_k = faiss_index.ntotal
    scores, candidate_indices = faiss_search(faiss_index, embedding.reshape(-1), search_k)

    best_index = candidate_indices[0]
    if best_index == -1:
        raise ValueError("FAISS returned no valid neighbors")

    predicted_label_id = train_labels[best_index]
    label = str(id_to_label[predicted_label_id])
    score = float(scores[0])

    margin = float("inf")
    for candidate_score, candidate_index in zip(scores[1:], candidate_indices[1:]):
        if candidate_index == -1:
            continue

        candidate_label_id = train_labels[candidate_index]
        candidate_label = str(id_to_label[candidate_label_id])
        if candidate_label != label:
            margin = score - float(candidate_score)
            break

    return RecognitionResult(label=label, score=score, margin=margin)


def try_recognize(raw_sequence, encoder_bundle, faiss_index, train_labels, id_to_label, device, target_len, k=1):
    try:
        processed = preprocess(raw_sequence, target_len=target_len)
        embedding = embed_sequence(encoder_bundle, processed, device=device)
        return recognize_gesture(embedding, faiss_index, train_labels, id_to_label, k=k)
    except Exception as exc:
        print(f"Error processing: {exc}")
        return None


@dataclass
class BaseGestureRecognizer:
    encoder_bundle: EncoderBundle
    faiss_index: object
    train_labels: np.ndarray
    id_to_label: np.ndarray
    device: str
    activity_start_frames: int = 3
    activity_end_frames: int = 10
    target_len: int = 60
    top_k: int = 1

    state: RecognizerState = field(default=RecognizerState.WAITING, init=False)
    active_streak: int = field(default=0, init=False)
    inactive_streak: int = field(default=0, init=False)

    @property
    def status(self) -> str:
        return self.state.name

    def _update_streaks(self, hand_detected: bool) -> None:
        if hand_detected:
            self.active_streak += 1
            self.inactive_streak = 0
        else:
            self.inactive_streak += 1
            self.active_streak = 0

    def _recognize(self, sequence: np.ndarray) -> RecognitionResult | None:
        return try_recognize(
            sequence,
            self.encoder_bundle,
            self.faiss_index,
            self.train_labels,
            self.id_to_label,
            self.device,
            self.target_len,
            self.top_k,
        )


@dataclass
class GestureSegmenter(BaseGestureRecognizer):
    max_buffer_frames: int = 150
    min_gesture_frames: int = 8

    buffer: deque = field(init=False)

    def __post_init__(self):
        self.buffer = deque(maxlen=self.max_buffer_frames)

    def update(self, feature_vector: np.ndarray, hand_detected: bool) -> RecognitionResult | None:
        self._update_streaks(hand_detected)

        if self.state == RecognizerState.WAITING:
            if self.active_streak >= self.activity_start_frames:
                self.state = RecognizerState.RECORDING
                self.buffer.clear()
                self.buffer.append(feature_vector)
            return None

        self.buffer.append(feature_vector)

        if self.inactive_streak >= self.activity_end_frames or len(self.buffer) >= self.max_buffer_frames:
            self.state = RecognizerState.WAITING
            sequence = np.array(self.buffer, dtype=np.float32)
            self.buffer.clear()
            self.active_streak = 0
            self.inactive_streak = 0
            if sequence.shape[0] < self.min_gesture_frames:
                return None

            return self._recognize(sequence)

        return None


@dataclass
class MotionSegmenter(BaseGestureRecognizer):
    """Segmentacja po zatrzymaniu ruchu: znak kończy się, gdy dłonie znikną (jak w ``GestureSegmenter``)
    albo gdy nadgarstki zwolnią poniżej ``still_speed`` na ``still_frames`` klatek.

    Nowa metoda (nie ma jej w test_version). Pozwala dzielić płynne miganie, w którym dłonie nie opuszczają
    kadru między znakami. Prędkość to przesunięcie nadgarstka w obrazie (x, y) na sekundę, w szerokościach
    barków, wygładzone średnią z ``smoothing_frames`` klatek; przy dwóch dłoniach liczy się szybsza.
    Nowy znak zaczyna się po ``activity_start_frames`` klatkach z dłonią i prędkością powyżej
    ``start_speed_ratio`` × ``still_speed`` (histereza, żeby drżenie po zatrzymaniu nie otwierało znaku).
    """
    fps: float = 12.5
    still_speed: float = 0.35
    still_frames: int = 3
    start_speed_ratio: float = 1.5
    smoothing_frames: int = 3
    max_buffer_frames: int = 75
    min_gesture_frames: int = 4

    buffer: deque = field(init=False)
    speeds: deque = field(init=False)
    previous: np.ndarray | None = field(default=None, init=False)
    shoulder_width: float | None = field(default=None, init=False)
    moving_streak: int = field(default=0, init=False)
    still_streak: int = field(default=0, init=False)

    WRISTS = (slice(18, 20), slice(81, 83))  # x, y punktu 0 lewej i prawej dłoni w wektorze 144 cech

    def __post_init__(self):
        self.buffer = deque(maxlen=self.max_buffer_frames)
        self.speeds = deque(maxlen=self.smoothing_frames)

    def _speed(self, feature_vector: np.ndarray) -> float:
        """Wygładzona prędkość nadgarstków; NaN, gdy nie ma dłoni widocznej w dwóch kolejnych klatkach."""
        width = float(np.linalg.norm(feature_vector[0:2] - feature_vector[3:5]))
        if np.isfinite(width) and width > 0:
            self.shoulder_width = width
        previous, self.previous = self.previous, feature_vector
        speed = np.nan
        if previous is not None and self.shoulder_width:
            moves = [np.linalg.norm(feature_vector[w] - previous[w]) for w in self.WRISTS]
            moves = [m for m in moves if np.isfinite(m)]
            if moves:
                speed = max(moves) * self.fps / self.shoulder_width
        if np.isnan(speed):
            self.speeds.clear()
            return np.nan
        self.speeds.append(speed)
        return float(np.mean(self.speeds))

    def update(self, feature_vector: np.ndarray, hand_detected: bool) -> RecognitionResult | None:
        self._update_streaks(hand_detected)
        speed = self._speed(feature_vector)
        # Brak pomiaru (dłoń dopiero się pojawiła) nie jest ani ruchem, ani zatrzymaniem.
        moving = hand_detected and not np.isnan(speed) and speed > self.still_speed * self.start_speed_ratio
        still = hand_detected and not np.isnan(speed) and speed < self.still_speed
        self.moving_streak = self.moving_streak + 1 if moving else 0
        self.still_streak = self.still_streak + 1 if still else 0

        if self.state == RecognizerState.WAITING:
            if self.moving_streak >= self.activity_start_frames:
                self.state = RecognizerState.RECORDING
                self.buffer.clear()
                self.buffer.append(feature_vector)
                self.still_streak = 0
            return None

        self.buffer.append(feature_vector)
        ended = (self.inactive_streak >= self.activity_end_frames or self.still_streak >= self.still_frames
                 or len(self.buffer) >= self.max_buffer_frames)
        if not ended:
            return None

        self.state = RecognizerState.WAITING
        sequence = np.array(self.buffer, dtype=np.float32)
        self.buffer.clear()
        self.moving_streak = 0
        if sequence.shape[0] < self.min_gesture_frames:
            return None
        return self._recognize(sequence)


@dataclass
class SlidingWindowRecognizer(BaseGestureRecognizer):
    activity_end_frames: int = 3
    window_frames: int = 90
    step_frames: int = 5
    min_score: float = 0.75
    min_margin: float = 0.03
    custom_min_score: float = 0.5
    custom_min_margin: float = 0.03
    stability_window: int = 4
    required_votes: int = 3
    cooldown_frames: int = 20
    min_hand_ratio: float = 0.5
    switch_required_votes: int = 3
    is_custom_database: bool = False

    frame_buffer: deque = field(init=False)
    hand_buffer: deque = field(init=False)
    candidates: deque[RecognitionResult] = field(init=False)
    switch_candidates: deque[RecognitionResult] = field(init=False)
    frame_count: int = field(default=0, init=False)
    cooldown_left: int = field(default=0, init=False)
    locked_label: str | None = field(default=None, init=False)
    last_candidate: RecognitionResult | None = field(default=None, init=False)

    def __post_init__(self):
        self.frame_buffer = deque(maxlen=self.window_frames)
        self.hand_buffer = deque(maxlen=self.window_frames)
        self.candidates = deque(maxlen=self.stability_window)
        self.switch_candidates = deque(maxlen=self.stability_window)

    def update(self, feature_vector: np.ndarray, hand_detected: bool) -> RecognitionResult | None:
        self._update_streaks(hand_detected)

        if self.state == RecognizerState.WAITING:
            if self.active_streak >= self.activity_start_frames:
                self.state = RecognizerState.RECORDING
                self._clear_recording_buffers()
                self._append_frame(feature_vector, hand_detected)
            return None

        self.frame_count += 1
        self._append_frame(feature_vector, hand_detected)

        if self.cooldown_left > 0:
            self.cooldown_left -= 1

        if self.inactive_streak >= self.activity_end_frames:
            self._reset()
            return None

        if not hand_detected:
            return None

        if len(self.frame_buffer) < self.window_frames:
            return None

        if self.frame_count % self.step_frames != 0:
            return None

        if np.mean(self.hand_buffer) < self.min_hand_ratio:
            self._reset()
            return None

        result = self._recognize(np.array(self.frame_buffer, dtype=np.float32))

        if result is None or not self._is_confident(result):
            self.candidates.clear()
            self.last_candidate = result
            return None

        self.last_candidate = result

        if self.locked_label is not None:
            return self._handle_locked_state(result)

        self.candidates.append(result)
        stable_result = self._stable_result(self.candidates, self.required_votes)
        if stable_result is None:
            return None

        self.locked_label = stable_result.label
        self.cooldown_left = self.cooldown_frames
        self.candidates.clear()
        return stable_result

    def _is_confident(self, result: RecognitionResult) -> bool:
        if self.is_custom_database:
            return result.score >= self.custom_min_score and result.margin >= self.custom_min_margin
        return result.score >= self.min_score and result.margin >= self.min_margin

    def _stable_result(self, results: deque[RecognitionResult], required_votes: int) -> RecognitionResult | None:
        if len(results) < results.maxlen:
            return None

        labels = [result.label for result in results]
        best_label = max(set(labels), key=labels.count)
        if labels.count(best_label) < required_votes or self.cooldown_left > 0:
            return None

        latest = results[-1]
        if latest.label != best_label:
            return None

        return latest

    def _handle_locked_state(self, result: RecognitionResult) -> RecognitionResult | None:
        if result.label == self.locked_label:
            self.switch_candidates.clear()
            return None

        self.switch_candidates.append(result)
        stable_result = self._stable_result(self.switch_candidates, self.switch_required_votes)
        if stable_result is None:
            return None

        self.locked_label = stable_result.label
        self.cooldown_left = self.cooldown_frames
        self.switch_candidates.clear()
        return stable_result

    def _reset(self) -> None:
        self.state = RecognizerState.WAITING
        self.active_streak = 0
        self.inactive_streak = 0
        self._clear_recording_buffers()

    def _append_frame(self, feature_vector: np.ndarray, hand_detected: bool) -> None:
        self.frame_buffer.append(feature_vector)
        self.hand_buffer.append(hand_detected)

    def _clear_recording_buffers(self) -> None:
        self.frame_buffer.clear()
        self.hand_buffer.clear()
        self.candidates.clear()
        self.switch_candidates.clear()
        self.frame_count = 0
        self.cooldown_left = 0
        self.locked_label = None
        self.last_candidate = None


@dataclass
class SigningPhase:
    """Faza migania: otwiera się, gdy nadgarstek nad linią spoczynku rusza się szybciej niż ``open_speed``
    przez ``open_frames`` klatek; zamyka się po ``close_frames`` klatkach bez takiego ruchu (bezruch, dłonie
    opuszczone poniżej linii albo poza kadrem).

    Prędkość jak w ``MotionSegmenter``: przesunięcie nadgarstka (x, y) na sekundę w szerokościach barków,
    średnia z ``smoothing_frames`` klatek, szybsza z dwóch dłoni. Linia spoczynku: nadgarstek niżej niż
    ``rest_level`` szerokości barków pod linią barków (y rośnie w dół) nie liczy się jako miganie.
    """
    fps: float = 12.5
    open_speed: float = 0.3
    open_frames: int = 2
    still_speed: float = 0.15
    close_frames: int = 8
    rest_level: float = 0.8
    smoothing_frames: int = 3

    WRISTS = (slice(18, 20), slice(81, 83))

    def __post_init__(self):
        self.open = False
        self.speeds = deque(maxlen=self.smoothing_frames)
        self.previous = None
        self.shoulder_width = None
        self.moving_streak = 0
        self.still_streak = 0

    def _measure(self, feature_vector: np.ndarray) -> tuple[float, bool]:
        """(wygładzona prędkość albo NaN, czy któryś nadgarstek jest nad linią spoczynku)."""
        width = float(np.linalg.norm(feature_vector[0:2] - feature_vector[3:5]))
        if np.isfinite(width) and width > 0:
            self.shoulder_width = width
        shoulder_y = (feature_vector[1] + feature_vector[4]) / 2
        raised = False
        for w in self.WRISTS:
            y = feature_vector[w][1]
            if np.isfinite(y):
                raised |= (not np.isfinite(shoulder_y) or not self.shoulder_width
                           or (y - shoulder_y) / self.shoulder_width < self.rest_level)
        previous, self.previous = self.previous, feature_vector
        speed = np.nan
        if previous is not None and self.shoulder_width:
            moves = [np.linalg.norm(feature_vector[w] - previous[w]) for w in self.WRISTS]
            moves = [m for m in moves if np.isfinite(m)]
            if moves:
                speed = max(moves) * self.fps / self.shoulder_width
        if np.isnan(speed):
            self.speeds.clear()
            return np.nan, raised
        self.speeds.append(speed)
        return float(np.mean(self.speeds)), raised

    def update(self, feature_vector: np.ndarray, hand_detected: bool) -> bool | None:
        """Aktualizuje fazę; zwraca False w klatce, w której faza się zamknęła, inaczej None."""
        speed, raised = self._measure(feature_vector)
        known = hand_detected and not np.isnan(speed)
        moving = known and raised and speed > self.open_speed
        active = known and raised and speed >= self.still_speed
        self.moving_streak = self.moving_streak + 1 if moving else 0
        if not self.open:
            if self.moving_streak >= self.open_frames:
                self.open = True
                self.still_streak = 0
            return None
        # Brak pomiaru przy widocznej dłoni (pojawiła się przed chwilą) nie przedłuża ani nie zamyka fazy.
        if active or (hand_detected and np.isnan(speed)):
            self.still_streak = 0
            return None
        self.still_streak += 1
        if self.still_streak >= self.close_frames:
            self.open = False
            self.moving_streak = 0
            return False
        return None


@dataclass
class PhaseGatedWindowRecognizer(SlidingWindowRecognizer):
    """Okno przesuwne oceniane tylko w fazie migania (``SigningPhase``); zamknięcie fazy czyści okno, głosy
    i zablokowaną etykietę. Bufor okna zbiera klatki jak zwykle, więc po otwarciu fazy okno jest od razu
    pełne. Dłonie w spoczynku (opuszczone, nieruchome) nie otwierają fazy, więc nie dają decyzji."""
    phase: SigningPhase = field(default_factory=SigningPhase)

    ENCODE_METHOD = "_encode"

    def update(self, feature_vector: np.ndarray, hand_detected: bool) -> RecognitionResult | None:
        if self.phase.update(feature_vector, hand_detected) is False:
            self._reset()
        return super().update(feature_vector, hand_detected)

    def _recognize(self, sequence: np.ndarray) -> RecognitionResult | None:
        if not self.phase.open:
            return None
        return self._encode(sequence)

    def _encode(self, sequence: np.ndarray) -> RecognitionResult | None:
        return super()._recognize(sequence)
