"""Kontrola jakości punktów (dawne Diagnostic/check_all_features.py i diagnose_video.py)."""
from pathlib import Path

import numpy as np

from isolated_sign_trainer.data import list_samples, resolve_features

POSE = slice(0, 18)
LEFT_HAND = slice(18, 81)
RIGHT_HAND = slice(81, 144)


def check_dataset(source: str):
    """Dla każdej glosy: ile nagrań ma klatki bez żadnej dłoni w <25%, 25–50% i >50% klatek.

    W dawnym check_all_features.py liczyła się gorsza z dwóch dłoni, więc każdy znak jednoręczny wychodził
    jako „bad”. Tu brak oznacza klatkę, w której nie wykryto żadnej dłoni; osobno podany jest udział
    nagrań jednoręcznych (druga dłoń w mniej niż 15% klatek, jak próg hands_activity w przetwarzaniu).
    """
    features_dir = resolve_features(source)
    per_label: dict[str, dict] = {}
    frames = []
    for path, label in list_samples(features_dir):
        seq = np.load(path)
        frames.append(len(seq))
        left = np.isnan(seq[:, LEFT_HAND]).any(axis=1)
        right = np.isnan(seq[:, RIGHT_HAND]).any(axis=1)
        no_hand = (left & right).mean()
        counts = per_label.setdefault(label, {"good": 0, "ok": 0, "bad": 0, "one_hand": 0})
        counts["good" if no_hand < 0.25 else "ok" if no_hand < 0.5 else "bad"] += 1
        counts["one_hand"] += int(min((~left).mean(), (~right).mean()) < 0.15)
    print(f"{features_dir}: {len(frames)} nagrań, "
          f"{len(per_label)} glos, klatek: min {min(frames)}, mediana {int(np.median(frames))}, max {max(frames)}")
    for label, c in per_label.items():
        total = c["good"] + c["ok"] + c["bad"]
        print(f"{label:15s}  bez dłoni: <25%: {c['good']:3d}  25-50%: {c['ok']:3d}  >50%: {c['bad']:3d}  "
              f"/ {total}   jednoręczne: {c['one_hand']:3d}")
    return per_label


def check_file(path: str, dump: str | None = None):
    """Braki w jednym pliku i numery klatek bez dłoni (jak diagnose_video); opcjonalnie zrzut współrzędnych."""
    seq = np.load(path)
    pose_nan = np.isnan(seq[:, POSE]).any(axis=1)
    left_nan = np.isnan(seq[:, LEFT_HAND]).any(axis=1)
    right_nan = np.isnan(seq[:, RIGHT_HAND]).any(axis=1)
    both_nan = left_nan & right_nan
    lines = [
        f"{'Plik:':<24} {path}",
        f"{'Klatek:':<24} {len(seq)}",
        f"{'Brak pozy:':<20} {pose_nan.sum():>6} {pose_nan.mean():>10.0%}",
        f"{'Brak lewej dłoni:':<20} {left_nan.sum():>6} {left_nan.mean():>10.0%}",
        f"{'Brak prawej dłoni:':<20} {right_nan.sum():>6} {right_nan.mean():>10.0%}",
        f"{'Brak obu dłoni:':<20} {both_nan.sum():>6} {both_nan.mean():>10.0%}",
        f"Klatki bez dłoni: {np.where(both_nan)[0].tolist()}",
    ]
    print("\n".join(lines))
    if dump:
        names = [f"pose_{i}" for i in range(6)] + [f"left_hand_{i}" for i in range(21)] + \
                [f"right_hand_{i}" for i in range(21)]
        with open(dump, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
            for t, frame in enumerate(seq):
                f.write(f"\n── klatka {t} ──\n")
                for i, name in enumerate(names):
                    x, y, z = frame[i * 3:i * 3 + 3]
                    f.write(f"  {name:25s}  x={x:.4f}  y={y:.4f}  z={z:.4f}\n")
        print(f"Zapisano: {Path(dump)}")
