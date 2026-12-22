"""Wykresy przebiegu treningu albo oceny (PNG i PDF w <katalog>/figures/), z polskimi podpisami.

Odpowiada wykresom z dawnych notatników research/test_version/Diagnostic/training_*.ipynb.
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.manifold import TSNE
from sklearn.metrics import confusion_matrix, recall_score

MODEL_NAMES = {"transformer": "Transformer", "lstm": "LSTM", "bilstm": "BiLSTM", "gru": "GRU", "bigru": "BiGRU"}

plt.rcParams.update({"figure.dpi": 150, "savefig.bbox": "tight", "font.size": 9})


def _save(fig, out_dir: Path, name: str):
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(out_dir / f"{name}.{ext}")
    plt.close(fig)


def plot_confusion(y_true, y_pred, names, out_dir, name="confusion-matrix", title=None):
    cm = confusion_matrix(y_true, y_pred, labels=np.arange(len(names)))
    rows = cm.sum(axis=1, keepdims=True)
    norm = np.divide(cm, rows, out=np.zeros_like(cm, dtype=float), where=rows != 0)
    size = max(4.0, 0.28 * len(names) + 2)
    fig, ax = plt.subplots(figsize=(size, size))
    im = ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(names)), names, rotation=90)
    ax.set_yticks(range(len(names)), names)
    ax.set_xlabel("Glosa przewidziana")
    ax.set_ylabel("Glosa prawdziwa")
    if len(names) <= 12:
        for i in range(len(names)):
            for j in range(len(names)):
                if cm[i, j]:
                    ax.text(j, i, cm[i, j], ha="center", va="center",
                            color="white" if norm[i, j] > 0.5 else "black", fontsize=8)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Odsetek wiersza")
    if title:
        ax.set_title(title)
    _save(fig, out_dir, name)


def plot_recall(y_true, y_pred, names, out_dir, name="recall-per-class"):
    recall = recall_score(y_true, y_pred, labels=np.arange(len(names)), average=None, zero_division=0)
    order = np.argsort(recall)
    fig, ax = plt.subplots(figsize=(6, max(2.5, 0.22 * len(names) + 1)))
    ax.barh(np.array(names)[order], recall[order], color="#3b6ea5")
    ax.set_xlim(0, 1)
    ax.set_xlabel("Czułość (recall)")
    ax.grid(axis="x", alpha=0.3)
    _save(fig, out_dir, name)


def plot_tsne(embeddings, labels, names, out_dir, name, seed=42):
    if len(embeddings) < 5:
        return
    perplexity = min(30, max(2, len(embeddings) // 4), len(embeddings) - 1)  # sklearn wymaga perplexity < n
    points = TSNE(n_components=2, perplexity=perplexity, random_state=seed, init="pca").fit_transform(embeddings)
    cmap = plt.get_cmap("tab20" if len(names) > 10 else "tab10")
    fig, ax = plt.subplots(figsize=(6.5, 5))
    for idx, label in enumerate(names):
        mask = labels == idx
        ax.scatter(points[mask, 0], points[mask, 1], s=10, color=cmap(idx % cmap.N), label=label,
                   marker="o" if idx < 20 else "^")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.legend(fontsize=6, ncol=2 if len(names) > 16 else 1, bbox_to_anchor=(1.02, 1), loc="upper left",
              markerscale=1.5, frameon=False)
    _save(fig, out_dir, name)


def report_train_run(run_dir: Path):
    run_dir = Path(run_dir)
    out = run_dir / "figures"
    logs = np.load(run_dir / "training_logs.npz", allow_pickle=True)
    train = np.load(run_dir / "train_embeddings.npz", allow_pickle=True)
    val = np.load(run_dir / "val_embeddings.npz", allow_pickle=True)
    names = [str(n) for n in train["id_to_label"]]
    epochs = logs["epochs"]
    best = int(logs["best_epoch"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9, 3.2))
    ax1.plot(epochs, logs["train_loss"], label="trening")
    ax1.plot(epochs, logs["val_loss"], label="walidacja")
    ax1.set_xlabel("Epoka")
    ax1.set_ylabel("Złożona funkcja straty")
    ax1.legend()
    ax2.plot(epochs, logs["val_acc"] * 100, color="#2a7d4f")
    ax2.axvline(best, color="gray", linestyle="--", linewidth=0.8)
    ax2.set_xlabel("Epoka")
    ax2.set_ylabel("Dokładność 1-NN na walidacji [%]")
    for ax in (ax1, ax2):
        ax.grid(alpha=0.3)
    _save(fig, out, "curves")

    fig, axes = plt.subplots(1, 3, figsize=(10, 3))
    for ax, col, title in zip(axes, range(3), ["Pary pozytywne", "Pary negatywne", "Margines"]):
        ax.plot(epochs, logs["train_dists"][:, col], label="trening")
        ax.plot(epochs, logs["val_dists"][:, col], label="walidacja")
        ax.set_title(title)
        ax.set_xlabel("Epoka")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("Średnia odległość")
    axes[0].legend()
    _save(fig, out, "distances")

    fig, ax = plt.subplots(figsize=(6, 2.6))
    ax.plot(epochs, logs["lr"])
    ax.set_xlabel("Epoka")
    ax.set_ylabel("Współczynnik uczenia")
    ax.grid(alpha=0.3)
    _save(fig, out, "lr-schedule")

    plot_confusion(logs["best_labels"], logs["best_prediction"], names, out)
    plot_recall(logs["best_labels"], logs["best_prediction"], names, out)
    plot_tsne(train["embeddings"], train["labels"], names, out, "tsne-train")
    plot_tsne(val["embeddings"], val["labels"], names, out, "tsne-val")
    return out


def report_eval_run(eval_dir: Path):
    eval_dir = Path(eval_dir)
    out = eval_dir / "figures"
    data = np.load(eval_dir / "embeddings.npz", allow_pickle=True)
    names = [str(n) for n in data["id_to_label"]]
    plot_confusion(data["labels"], data["predictions"], names, out)
    plot_recall(data["labels"], data["predictions"], names, out)
    plot_tsne(data["embeddings"], data["labels"], names, out, "tsne")
    return out


def report(path: Path):
    path = Path(path)
    if (path / "training_logs.npz").exists():
        return report_train_run(path)
    if (path / "embeddings.npz").exists():
        return report_eval_run(path)
    raise ValueError(f"{path} nie jest katalogiem przebiegu ani oceny")


def load_metrics(path: Path) -> dict:
    return json.loads((Path(path) / "metrics.json").read_text())


def report_live(csv_path: Path):
    """Wykresy i podsumowanie testu z kamerą (CSV z live_app), jak dawny live_diagnostic.ipynb."""
    import csv as _csv

    csv_path = Path(csv_path)
    rows = [r for r in _csv.DictReader(open(csv_path)) if r["predicted_label"] != "(pominięta)"]
    if not rows:
        raise ValueError(f"{csv_path}: brak rozpoznanych prób")
    out = csv_path.with_suffix("")
    names = sorted({r["true_label"] for r in rows} | {r["predicted_label"] for r in rows})
    idx = {n: i for i, n in enumerate(names)}
    y_true = np.array([idx[r["true_label"]] for r in rows])
    y_pred = np.array([idx[r["predicted_label"]] for r in rows])
    plot_confusion(y_true, y_pred, names, out)

    truth = sorted({r["true_label"] for r in rows})
    score = [np.mean([float(r["score"]) for r in rows if r["true_label"] == t]) for t in truth]
    margin = [np.mean([float(r["margin"]) for r in rows if r["true_label"] == t and r["margin"]] or [np.nan])
              for t in truth]
    fig, ax = plt.subplots(figsize=(max(4, 0.8 * len(truth) + 1), 3))
    x = np.arange(len(truth))
    ax.bar(x - 0.2, score, 0.4, label="średni score", color="#2a7d4f")
    ax.bar(x + 0.2, margin, 0.4, label="średni margines", color="#3b6ea5")
    ax.set_xticks(x, truth, rotation=45, ha="right")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    _save(fig, out, "score-margin")

    def stat(key):
        values = np.array([float(r[key]) for r in rows if r[key] not in ("", None)])
        return {"mean": float(values.mean()), "p50": float(np.median(values)), "p95": float(np.percentile(values, 95))} \
            if len(values) else None

    summary = {
        "trials": len(rows),
        "accuracy": float((y_true == y_pred).mean()),
        "decision_ms": stat("decision_ms"),
        "mediapipe_ms_mean": stat("mediapipe_ms_mean"),
        "client_fps": stat("client_fps"),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return out
