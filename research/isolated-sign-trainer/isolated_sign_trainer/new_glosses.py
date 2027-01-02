"""Dopisywanie do słownika glos spoza treningu, bez ponownego treningu enkodera (rozdział 5).

Słownik zaczyna od części treningowej zbioru, na którym uczono enkodery (podział 80/20 jak w ``train``),
a potem dostaje kolejne glosy z innego zbioru, po jednej, w losowej kolejności. Glosy nowego zbioru obecne
już w treningu są pomijane. Nagrania nowych glos dzielone są na fałdy: część to wzorce dopisywane do
indeksu, reszta to zapytania. Dla każdej liczby dopisanych glos liczona jest accuracy 1-NN osobno dla glos
z treningu (ich część walidacyjna), dla glos dopisanych i dla całego słownika.
"""
import json
import warnings
from pathlib import Path

import numpy as np
import torch

from isolated_sign_trainer.data import build_splits, drop_short, kfold_splits, list_samples, resolve_features
from isolated_sign_trainer.embeddings import knn_predict, load_encoder
from isolated_sign_trainer.evaluate import embed_samples
from isolated_sign_trainer.train import _checkpoint_path


def growth_curves(embeddings, labels, index_of, train_part, val_part, folds, new_ids, orders, rng):
    """Wiersze [przebieg x (liczba dopisanych glos + 1)] accuracy starych, nowych i wszystkich glos."""
    old_rows, new_rows, all_rows = [], [], []
    ids = lambda samples: np.array([index_of[p] for p, _ in samples])  # noqa: E731
    reference_old, query_old = ids(train_part), ids(val_part)
    for reference, query in folds:
        reference_new, query_new = ids(reference), ids(query)
        for _ in range(orders):
            order = rng.permutation(new_ids)
            old_row, new_row, all_row = [], [], []
            for n in range(len(order) + 1):
                added = order[:n]
                dictionary = np.concatenate([reference_old, reference_new[np.isin(labels[reference_new], added)]])
                queries = np.concatenate([query_old, query_new[np.isin(labels[query_new], added)]])
                correct = knn_predict(embeddings[dictionary], labels[dictionary], embeddings[queries]) == labels[queries]
                old_row.append(correct[:len(query_old)].mean())
                new_row.append(correct[len(query_old):].mean() if n else np.nan)
                all_row.append(correct.mean())
            old_rows.append(old_row)
            new_rows.append(new_row)
            all_rows.append(all_row)
    return np.array(old_rows), np.array(new_rows), np.array(all_rows)


def new_glosses(encoders: list[str], data: str, new: str, out: str, split_seed: int = 42, folds: int = 5,
                orders: int = 10) -> dict:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    train_part, val_part, _ = build_splits(str(resolve_features(data)), seed=split_seed)
    train_part, val_part = drop_short(train_part), drop_short(val_part)
    old_names = {label for _, label in train_part}
    new_all = drop_short(list_samples(resolve_features(new)))
    new_samples = [s for s in new_all if s[1] not in old_names]
    new_names = sorted({label for _, label in new_samples})
    if not new_names:
        raise ValueError("Nowy zbiór nie ma glos spoza treningu.")
    new_folds, _ = kfold_splits(new_samples, folds=folds, seed=split_seed)
    label_map = {name: i for i, name in enumerate(sorted(old_names | set(new_names)))}
    new_ids = np.array([label_map[n] for n in new_names])
    rng = np.random.default_rng(0)

    curves = {"old": [], "new": [], "all": []}
    samples = train_part + val_part + new_samples
    index_of = {path: i for i, (path, _) in enumerate(samples)}
    for run in encoders:
        encoder, checkpoint = load_encoder(_checkpoint_path(run), device)
        embeddings, labels = embed_samples(encoder, samples, label_map, device,
                                           checkpoint["config"].get("normalize_embeddings", True))
        old, added, everything = growth_curves(embeddings, labels, index_of, train_part, val_part, new_folds,
                                               new_ids, orders, rng)
        curves["old"].append(old)
        curves["new"].append(added)
        curves["all"].append(everything)
        print(f"{run}: po dopisaniu {len(new_names)} glos stare {old[:, -1].mean():.1%}, "
              f"nowe {added[:, -1].mean():.1%}")

    summary = {"encoders": encoders, "data": data, "new": new, "new_glosses": new_names,
               "skipped_clips": len(new_all) - len(new_samples), "new_clips": len(new_samples),
               "folds": folds, "orders": orders}
    for key, rows in curves.items():
        rows = np.concatenate(rows) * 100
        with warnings.catch_warnings():  # przy zerze dopisanych glos kolumna nowych glos jest pusta
            warnings.simplefilter("ignore", RuntimeWarning)
            mean, std = np.nanmean(rows, axis=0), np.nanstd(rows, axis=0, ddof=1)
        summary[key] = {"mean": [None if np.isnan(v) else round(float(v), 2) for v in mean],
                        "std": [None if np.isnan(v) else round(float(v), 2) for v in std]}
    summary["runs"] = int(sum(len(r) for r in curves["old"]))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "new-glosses.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    figure(summary, out)
    return summary


def figure(summary: dict, out: Path, name: str = "asl-new-glosses"):
    import matplotlib.pyplot as plt

    from isolated_sign_trainer import thesis_figures as tf

    x = np.arange(len(summary["old"]["mean"]))
    fig, ax = plt.subplots(figsize=(tf.TEXT_WIDTH_IN * 0.8, 2.5))
    for key, color, style, label in (("old", tf.HEAD, "-", "glosy z treningu"),
                                     ("new", tf.ACCENT, "-", "dopisane glosy (bez treningu)"),
                                     ("all", tf.LINE, "--", "wszystkie glosy w słowniku")):
        mean = np.array([np.nan if v is None else v for v in summary[key]["mean"]])
        std = np.array([np.nan if v is None else v for v in summary[key]["std"]])
        ax.fill_between(x, mean - std, mean + std, color=color, alpha=0.15, linewidth=0)
        ax.plot(x, mean, marker="o", color=color, markersize=2.5, linewidth=1.0, linestyle=style, label=label)
    ax.set_xlabel("Liczba glos dopisanych do słownika")
    ax.set_ylabel("Accuracy 1-NN [%]")
    ax.set_xticks(range(0, len(x), 2))
    ax.set_xlim(-0.3, len(x) - 0.7)
    ax.set_ylim(40, 100)
    ax.yaxis.set_major_formatter(tf.COMMA_TICKS)
    ax.legend(frameon=False, loc="lower left")
    tf._save(fig, out, name)
