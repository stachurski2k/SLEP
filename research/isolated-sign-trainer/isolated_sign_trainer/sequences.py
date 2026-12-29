"""Eksport ``sequences`` z data-collection: całe nagrania razem z klipami.

Archiwum ma układ ``sequences/<wideo>/``:
- ``landmarks.npy``: punkty całego nagrania [klatki x 225] (poza 0–98, lewa dłoń 99–161, prawa 162–224),
  NaN, gdy części nie wykryto;
- ``timestamps.npy``: chwila wyświetlenia każdej klatki w sekundach (brak, gdy DC jej nie zna);
- ``clips.json``: ``video_id``, ``video_name``, ``frame_count``, ``fps`` i ``clips`` z polami ``clip_id``,
  ``gloss``, ``start_frame``, ``end_frame`` (włącznie), ``start_s``, ``end_s``.

Trening czyta klipy wycięte z nagrań (``write_clip_features``), tak jak dawny eksport ``training`` z DC:
te same 144 kolumny, nazwy ``<glosa>/<wideo>_<klip>.npy`` i granice, więc podziały i wyniki się nie zmieniają.
Całe nagrania (``load_sequences``) służą do oceny rozpoznawania ciągłego.
"""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SEQUENCES_DIR = "sequences"
LANDMARK_ROW_SIZE = 225
# Cechy treningu (jak research/test_version): punkty pozy 11–16 (barki, łokcie, nadgarstki), lewa i prawa dłoń.
TRAINING_POSE_POINTS = slice(11 * 3, 17 * 3)
LEFT_HAND = slice(99, 162)
RIGHT_HAND = slice(162, 225)


@dataclass
class Sequence:
    video_id: int
    video_name: str
    landmarks: np.ndarray  # [klatki x 225]
    timestamps: np.ndarray | None  # [klatki], sekundy
    clips: list[dict]


def to_training_features(landmarks: np.ndarray) -> np.ndarray:
    """Punkty tak, jak czyta je trening: [klatki x 144] float32, NaN, gdy brak.

    Pliki z dawnej ekstrakcji holistic zapisywały brak jako zera; one też stają się NaN.
    Przeniesione bez zmian z data-collection (dawny eksport ``training``).
    """
    if landmarks.shape[1] != LANDMARK_ROW_SIZE:
        raise ValueError(f"Nagranie ma {landmarks.shape[1]} kolumn zamiast {LANDMARK_ROW_SIZE}")
    features = np.concatenate(
        [landmarks[:, TRAINING_POSE_POINTS], landmarks[:, LEFT_HAND], landmarks[:, RIGHT_HAND]], axis=1
    ).astype(np.float32)
    points = features.reshape(len(features), -1, 3)
    points[(points == 0).all(axis=2)] = np.nan
    return features


def load_sequences(root: Path) -> list[Sequence]:
    """Nagrania z katalogu ``sequences/`` (albo katalogu, który go zawiera), posortowane po id wideo."""
    root = Path(root)
    if (root / SEQUENCES_DIR).is_dir():
        root = root / SEQUENCES_DIR
    sequences = []
    for info_path in sorted(root.glob("*/clips.json"), key=lambda p: int(p.parent.name)):
        info = json.loads(info_path.read_text(encoding="utf-8"))
        times_path = info_path.parent / "timestamps.npy"
        sequences.append(Sequence(
            video_id=info["video_id"],
            video_name=info.get("video_name", ""),
            landmarks=np.load(info_path.parent / "landmarks.npy"),
            timestamps=np.load(times_path) if times_path.exists() else None,
            clips=info["clips"],
        ))
    return sequences


def write_clip_features(root: Path, features_dir: Path) -> int:
    """Zapisuje klipy wszystkich nagrań jako ``<glosa>/<wideo>_<klip>.npy`` (144 kolumny); zwraca ich liczbę."""
    count = 0
    for sequence in load_sequences(root):
        for clip in sequence.clips:
            frames = sequence.landmarks[clip["start_frame"] : clip["end_frame"] + 1]
            label_dir = Path(features_dir) / clip["gloss"]
            label_dir.mkdir(parents=True, exist_ok=True)
            np.save(label_dir / f"{sequence.video_id}_{clip['clip_id']}.npy", to_training_features(frames))
            count += 1
    return count
