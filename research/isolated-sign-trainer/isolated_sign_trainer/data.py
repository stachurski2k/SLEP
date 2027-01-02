"""Źródła danych, podziały i Dataset PyTorch.

Wspólny format to katalog ``<glosa>/<nagranie>.npy`` z surowymi punktami [klatki x 144] (NaN, gdy brak
detekcji). Taki katalog daje:
- ``extract`` z katalogu filmów ``<glosa>/*.mp4`` (jak test_version/DataProcessing/collector.py),
- eksport data-collection ``sequences`` (zip z całymi nagraniami; klipy wycina ``sequences.write_clip_features``),
- dawny eksport data-collection ``training`` (``Features/<glosa>/<wideo>_<klip>.npy`` w archiwum zip),
- dawny katalog ``research/test_version/Features``.

``build_splits`` i ``GestureDataset`` są przeniesione bez zmian z test_version/DataProcessing/data_split.py.
"""
import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path

import numpy as np
import torch
from sklearn.model_selection import StratifiedKFold, train_test_split
from torch.utils.data import Dataset

from isolated_sign_trainer.preprocessing import (
    Savitzky_Golay_filter,
    hands_activity,
    interpolate_position,
    normalization,
    preprocess,
    remove_static_frames,
    resample_sequence,
)
from isolated_sign_trainer.sequences import SEQUENCES_DIR, write_clip_features

FEATURE_SIZE = 144
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = PACKAGE_ROOT / "data" / "cache"


# ── źródła ──────────────────────────────────────────────────────────────────────────────────


def _is_label_dir_tree(path: Path) -> bool:
    subdirs = [d for d in path.iterdir() if d.is_dir()]
    return bool(subdirs) and any(any(d.glob("*.npy")) for d in subdirs)


def resolve_features(source: str | os.PathLike, cache_dir: Path = DEFAULT_CACHE) -> Path:
    """Zwraca katalog ``<glosa>/*.npy`` dla katalogu, katalogu z podkatalogiem Features/ albo zipa z DC."""
    source = Path(source)
    if not source.exists():
        raise FileNotFoundError(f"Brak źródła danych: {source}")

    if source.is_file() and source.suffix == ".zip":
        digest = hashlib.sha256(source.read_bytes()).hexdigest()[:10]
        target = Path(cache_dir) / f"{source.stem}-{digest}"
        if not target.exists():
            tmp = target.with_name(target.name + ".tmp")
            if tmp.exists():
                shutil.rmtree(tmp)  # pozostałość po przerwanym rozpakowaniu
            with zipfile.ZipFile(source) as archive:
                archive.extractall(tmp)
            if (tmp / SEQUENCES_DIR).is_dir():
                write_clip_features(tmp / SEQUENCES_DIR, tmp / "Features")
            tmp.rename(target)
        source = target

    if (source / "Features").is_dir():
        source = source / "Features"
    if not source.is_dir() or not _is_label_dir_tree(source):
        if source.is_dir() and any(source.glob("*/*.mp4")):
            raise ValueError(f"{source} zawiera filmy; najpierw uruchom `extract`.")
        raise ValueError(f"{source} nie ma układu <glosa>/*.npy")

    sample = next(source.glob("*/*.npy"))
    width = np.load(sample, mmap_mode="r").shape[1]
    if width != FEATURE_SIZE:
        raise ValueError(
            f"Pliki w {source} mają {width} kolumn zamiast {FEATURE_SIZE}; "
            "z data-collection pobierz eksport przez `fetch` (format `sequences`), nie dawny `raw`."
        )
    return source


def list_samples(features_dir: Path) -> list[tuple[str, str]]:
    """Pary (ścieżka, glosa) w tej samej kolejności co build_splits (glosy i pliki posortowane)."""
    samples = []
    for label in sorted(os.listdir(features_dir)):
        label_dir = os.path.join(features_dir, label)
        if not os.path.isdir(label_dir):
            continue
        for name in sorted(os.listdir(label_dir)):
            if name.endswith(".npy"):
                samples.append((os.path.join(label_dir, name), label))
    return samples


def drop_short(samples: list[tuple[str, str]], min_frames: int = 1) -> list[tuple[str, str]]:
    """Pomija pliki krótsze niż min_frames klatek (puste psują dopasowanie ścieżek do osadzeń)."""
    kept = []
    for path, label in samples:
        frames = np.load(path, mmap_mode="r").shape[0]
        if frames >= min_frames:
            kept.append((path, label))
        else:
            print(f"Pominięto ({frames} klatek): {path}")
    return kept


def fingerprint(samples: list[tuple[str, str]]) -> str:
    """Skrót zawartości zbioru (glosa, nazwa pliku, rozmiar) do zapisu w config.json przebiegu."""
    digest = hashlib.sha256()
    for path, label in samples:
        digest.update(f"{label}/{os.path.basename(path)}:{os.path.getsize(path)}\n".encode())
    return digest.hexdigest()[:16]


# ── podziały ────────────────────────────────────────────────────────────────────────────────


def build_splits(landmarks_dir: str, val_ratio=0.2, seed=42):
    """Bez zmian z test_version: losowe val_ratio w obrębie każdej glosy."""
    label_map   = {}
    train_paths = []
    val_paths   = []

    labels = sorted(os.listdir(landmarks_dir))
    labels = [label for label in labels if os.path.isdir(os.path.join(landmarks_dir, label))]

    for idx, label_str in enumerate(labels):
        label_map[label_str] = idx
        label_dir = os.path.join(landmarks_dir, label_str)

        paths = []
        for f in sorted(os.listdir(label_dir)):
            if f.endswith(".npy"):
                full_path = os.path.join(label_dir, f)
                paths.append((full_path, label_str))

        if len(paths) < 2:
            print(f"{label_str}: only {len(paths)} videos - all goes to train")
            train_paths.extend(paths)
            continue

        t, v = train_test_split(paths, test_size=val_ratio, random_state=seed)
        train_paths.extend(t)
        val_paths.extend(v)

    print(f"Train: {len(train_paths)} videos | "
          f"Val: {len(val_paths)} videos | "
          f"Classes: {len(label_map)}")
    return train_paths, val_paths, label_map


def kfold_splits(samples: list[tuple[str, str]], folds: int, seed: int = 42):
    """Stratyfikowana k-krotna walidacja krzyżowa: lista (train, val) i wspólna mapa glos."""
    labels = sorted({label for _, label in samples})
    label_map = {label: idx for idx, label in enumerate(labels)}
    y = np.array([label_map[label] for _, label in samples])
    splitter = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
    splits = []
    for train_idx, val_idx in splitter.split(np.zeros(len(y)), y):
        splits.append(([samples[i] for i in train_idx], [samples[i] for i in val_idx]))
    return splits, label_map


def video_id(path: str) -> int:
    """Id nagrania w data-collection z nazwy klipu ``<wideo>_<klip>.npy``."""
    return int(Path(path).stem.split("_")[0])


def group_splits(samples: list[tuple[str, str]], groups_file: str | os.PathLike):
    """Walidacja leave-one-group-out, np. jedna osoba migająca na zewnątrz w każdym fałdzie.

    ``groups_file`` to JSON ``{"grupa": [[od, do], ...]}`` z zakresami id nagrań (włącznie). Fałdy idą
    w kolejności nazw grup. Zwraca (splits, label_map, nazwy grup).
    """
    ranges = json.loads(Path(groups_file).read_text(encoding="utf-8"))
    def group_of(path):
        vid = video_id(path)
        found = [g for g, spans in ranges.items() if any(lo <= vid <= hi for lo, hi in spans)]
        if len(found) != 1:
            raise ValueError(f"Nagranie {vid} ({path}) ma {len(found)} grup w {groups_file}; potrzebna dokładnie jedna.")
        return found[0]
    labels = sorted({label for _, label in samples})
    label_map = {label: idx for idx, label in enumerate(labels)}
    groups = [group_of(p) for p, _ in samples]
    names = sorted(set(groups))
    splits = [([s for s, g in zip(samples, groups) if g != name], [s for s, g in zip(samples, groups) if g == name])
              for name in names]
    return splits, label_map, names


# ── przetwarzanie wstępne w ablacji ──────────────────────────────────────────────────────────

# Kroki, które można pominąć w ablacji. Uzupełnianie braków i przeskalowanie do 60 klatek zostają zawsze.
PREPROCESS_STEPS = ("normalization", "temporal_filter")


def preprocess_ablation(sequence: np.ndarray, skip=(), target_len=60) -> np.ndarray:
    """``preprocess`` z test_version bez wybranych kroków: ``normalization`` (przesunięcie do środka barków
    i skala szerokością barków), ``temporal_filter`` (usuwanie statycznych klatek i filtr Savitzky-Golay).
    Bez pominięć to dokładnie ``preprocess``."""
    unknown = set(skip) - set(PREPROCESS_STEPS)
    if unknown:
        raise ValueError(f"Nieznane kroki przetwarzania: {sorted(unknown)}")
    if not skip:
        return preprocess(sequence, target_len=target_len)
    seq = interpolate_position(hands_activity(sequence))
    if "temporal_filter" not in skip:
        seq = Savitzky_Golay_filter(remove_static_frames(seq))
    if "normalization" not in skip:
        seq = normalization(seq)
    return resample_sequence(seq, target_len)


# ── Dataset ─────────────────────────────────────────────────────────────────────────────────


class GestureDataset(Dataset):
    """Jak w test_version: przetwarzanie wstępne przy wczytaniu, augmentacja przy pobraniu.
    ``preprocess_skip`` (tylko ablacja) pomija kroki przetwarzania; domyślnie pełne ``preprocess``."""

    def __init__(self, paths: list, label_map: dict, augmentor=None, preprocess_skip=()):
        self.label_map = label_map
        self.augmentor = augmentor
        self.labels = []
        self.data = []

        for path, label_str in paths:
            seq = np.load(path)
            if seq.shape[0] == 0:
                print(f"EMPTY FILE: {path}")
                continue
            seq = preprocess_ablation(seq, preprocess_skip, target_len=60)
            self.data.append(seq.astype(np.float32))
            self.labels.append(label_map[label_str])

    def __len__(self):
        return len(self.data)

    def __getitem__(self, idx):
        seq = self.data[idx]
        if self.augmentor is not None:
            seq = self.augmentor(seq)
        return torch.tensor(seq, dtype=torch.float32), self.labels[idx]
