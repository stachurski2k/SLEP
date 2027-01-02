"""Metody bazowe bez uczenia: 1-NN na przetworzonych sekwencjach, bez enkodera.

Ten sam podział 80/20 co ``train`` (``build_splits`` z podanym ziarnem) i to samo przetwarzanie wstępne
(60 klatek × 144 cechy). Dwie reprezentacje: cała sekwencja spłaszczona do wektora i średnia po czasie.
Wynik pokazuje, ile do dokładności wnosi wyuczony enkoder.
"""
import time
from pathlib import Path

import numpy as np

from isolated_sign_trainer.data import GestureDataset, build_splits, drop_short, fingerprint, list_samples, resolve_features
from isolated_sign_trainer.embeddings import knn_predict
from isolated_sign_trainer.train import write_json

REPRESENTATIONS = {
    "sequence": lambda x: x.reshape(len(x), -1),  # 60 × 144 -> 8640
    "time_mean": lambda x: x.mean(axis=1),        # średnia po czasie -> 144
}


def knn_baselines(train_x: np.ndarray, train_y: np.ndarray, val_x: np.ndarray, val_y: np.ndarray) -> dict:
    results = {}
    for name, represent in REPRESENTATIONS.items():
        pred = knn_predict(np.nan_to_num(represent(train_x)), train_y, np.nan_to_num(represent(val_x)))
        results[name] = float((pred == val_y).mean())
    return results


def baseline(data: str, out: str, split_seed: int = 42, val_ratio: float = 0.2) -> dict:
    started = time.time()
    features_dir = resolve_features(data)
    train_paths, val_paths, label_map = build_splits(str(features_dir), val_ratio=val_ratio, seed=split_seed)
    train_ds = GestureDataset(drop_short(train_paths), label_map)
    val_ds = GestureDataset(drop_short(val_paths), label_map)
    results = knn_baselines(np.stack(train_ds.data), np.array(train_ds.labels),
                            np.stack(val_ds.data), np.array(val_ds.labels))
    metrics = {
        "kind": "baseline",
        "method": "1-NN bez enkodera (odległość euklidesowa)",
        "split_seed": split_seed,
        "data": str(data),
        "data_fingerprint": fingerprint(list_samples(features_dir)),
        "train_size": len(train_ds),
        "val_size": len(val_ds),
        "classes": len(label_map),
        **{f"val_accuracy_{name}": acc for name, acc in results.items()},
        "seconds": round(time.time() - started, 1),
    }
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "metrics.json", metrics)
    for name, acc in results.items():
        print(f"1-NN, {name}: {acc:.2%}")
    print(f"Wyniki: {out}")
    return metrics
