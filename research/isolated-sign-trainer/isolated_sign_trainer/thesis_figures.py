"""Rysunki do rozdziału 5 pracy: porównanie enkoderów i analiza wybranego przebiegu.

Jeden styl dla wszystkich rysunków: szerokość tekstu pracy (15 cm), czcionka bezszeryfowa 8–9 pt,
paleta z figures/thesis-style.tex, podpisy po polsku i przecinek dziesiętny. Zapis jako PDF (wektorowo)
i PNG (podgląd).
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter
from sklearn.manifold import TSNE
from sklearn.metrics import confusion_matrix, recall_score

from isolated_sign_trainer.report import MODEL_NAMES, load_metrics

TEXT_WIDTH_IN = 15 / 2.54
HEAD = "#2F5F8F"      # diaghead
LINE = "#5A6B7D"      # diagline
MUTED = "#7A8794"     # diagmuted
ACCENT = "#C8783A"
MODEL_ORDER = ["transformer", "bigru", "gru", "bilstm", "lstm"]
MODEL_COLORS = {"transformer": HEAD, "bigru": ACCENT, "gru": "#D9A46A", "bilstm": "#5A8F6A", "lstm": "#9CBFA6"}

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans"],
    "font.size": 8,
    "axes.titlesize": 8.5,
    "axes.labelsize": 8,
    "xtick.labelsize": 7.5,
    "ytick.labelsize": 7.5,
    "legend.fontsize": 7.5,
    "axes.edgecolor": LINE,
    "axes.labelcolor": "#222222",
    "xtick.color": LINE,
    "ytick.color": LINE,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": "#DDDDDD",
    "grid.linewidth": 0.5,
    "axes.axisbelow": True,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
    "pdf.fonttype": 42,
})


def comma(value, digits=None):
    text = f"{value:.{digits}f}" if digits is not None else f"{value:g}"
    return text.replace(".", ",").replace("-", "−")


COMMA_TICKS = FuncFormatter(lambda v, _: comma(round(v, 6)))


def _save(fig, out: Path, name: str):
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / f"{name}.pdf")
    fig.savefig(out / f"{name}.png", dpi=200)
    plt.close(fig)
    print(f"  {name}.pdf")


def _runs_by_model(run_dirs):
    runs = {}
    for run in map(Path, run_dirs):
        if (run / "metrics.json").exists():
            runs[load_metrics(run)["model"]] = run
    return {m: runs[m] for m in MODEL_ORDER if m in runs}


# ── porównanie enkoderów ────────────────────────────────────────────────────────────────────


def encoders_accuracy(runs, out):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(TEXT_WIDTH_IN, 2.4), gridspec_kw={"width_ratios": [1, 1.5]})
    models = sorted(runs, key=lambda m: -load_metrics(runs[m])["val_accuracy"])
    acc = [load_metrics(runs[m])["val_accuracy"] * 100 for m in models]
    bars = ax1.bar([MODEL_NAMES[m] for m in models], acc, color=[MODEL_COLORS[m] for m in models], width=0.65)
    for bar, value in zip(bars, acc):
        ax1.text(bar.get_x() + bar.get_width() / 2, value + 0.3, comma(value, 2), ha="center", va="bottom", fontsize=7)
    ax1.set_ylim(np.floor(min(acc) / 5) * 5 - 5, 100)
    ax1.set_ylabel("Accuracy [%]")
    ax1.yaxis.set_major_formatter(COMMA_TICKS)
    ax1.grid(axis="x", visible=False)
    ax1.tick_params(axis="x", rotation=45)
    ax1.set_title("(a) najlepsza epoka", loc="left")

    for m in MODEL_ORDER:
        if m not in runs:
            continue
        logs = np.load(runs[m] / "training_logs.npz")
        ax2.plot(logs["epochs"], logs["val_acc"] * 100, color=MODEL_COLORS[m], linewidth=1.1 if m == "transformer" else 0.8,
                 label=MODEL_NAMES[m], zorder=3 if m == "transformer" else 2)
        best = int(logs["best_epoch"])
        ax2.plot(best, logs["val_acc"][best - 1] * 100, "o", color=MODEL_COLORS[m], markersize=3, zorder=4)
    ax2.set_xlabel("Epoka")
    ax2.set_ylabel("Accuracy [%]")
    ax2.set_ylim(40, 100)
    ax2.yaxis.set_major_formatter(COMMA_TICKS)
    ax2.legend(ncol=1, frameon=False, loc="lower right")
    ax2.set_title("(b) przebieg na zbiorze walidacyjnym (punkt: najlepsza epoka)", loc="left")
    fig.tight_layout(w_pad=2)
    _save(fig, out, "encoders-accuracy")


def encoders_loss(runs, out):
    models = list(runs)
    fig, axes = plt.subplots(1, len(models), figsize=(TEXT_WIDTH_IN, 1.9), sharey=True)
    for ax, m in zip(np.atleast_1d(axes), models):
        logs = np.load(runs[m] / "training_logs.npz")
        ax.plot(logs["epochs"], logs["train_loss"], color=MUTED, linewidth=0.8, label="trening")
        ax.plot(logs["epochs"], logs["val_loss"], color=MODEL_COLORS[m], linewidth=0.9, label="walidacja")
        ax.axvline(int(logs["best_epoch"]), color=LINE, linestyle=":", linewidth=0.7)
        ax.set_title(MODEL_NAMES[m])
        ax.set_xlabel("Epoka")
        ax.yaxis.set_major_formatter(COMMA_TICKS)
    np.atleast_1d(axes)[0].set_ylabel("Złożona funkcja straty")
    np.atleast_1d(axes)[0].legend(frameon=False, loc="upper right")
    fig.tight_layout(w_pad=0.6)
    _save(fig, out, "encoders-loss")


def encoders_distances(runs, out):
    models = list(runs)
    values = {m: np.load(runs[m] / "training_logs.npz")["best_val_dists"] for m in models}
    titles = ["(a) pary tej samej glosy ↓", "(b) pary różnych glos ↑", "(c) margines ↑"]
    fig, axes = plt.subplots(1, 3, figsize=(TEXT_WIDTH_IN, 2.0))
    for col, (ax, title) in enumerate(zip(axes, titles)):
        v = [values[m][col] for m in models]
        bars = ax.bar([MODEL_NAMES[m] for m in models], v, color=[MODEL_COLORS[m] for m in models], width=0.65)
        for bar, value in zip(bars, v):
            ax.text(bar.get_x() + bar.get_width() / 2, value, comma(value, 3), ha="center", va="bottom", fontsize=6.5)
        ax.set_title(title, loc="left")
        ax.set_ylim(0, max(v) * 1.18)
        ax.yaxis.set_major_formatter(COMMA_TICKS)
        ax.tick_params(axis="x", rotation=45)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("Średnia odległość osadzeń")
    fig.tight_layout(w_pad=1.2)
    _save(fig, out, "encoders-distances")


# ── analiza jednego przebiegu (Transformer) ─────────────────────────────────────────────────


def confusion(run, out):
    logs = np.load(run / "training_logs.npz")
    names = [str(n) for n in np.load(run / "val_embeddings.npz", allow_pickle=True)["id_to_label"]]
    y_true, y_pred = logs["best_labels"], logs["best_prediction"]
    cm = confusion_matrix(y_true, y_pred, labels=np.arange(len(names)))
    rows = cm.sum(axis=1, keepdims=True)
    norm = np.divide(cm, rows, out=np.zeros_like(cm, dtype=float), where=rows != 0)
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN * 0.78, TEXT_WIDTH_IN * 0.72))
    im = ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(names)), names, rotation=90, fontsize=6)
    ax.set_yticks(range(len(names)), names, fontsize=6)
    ax.grid(False)
    for i in range(len(names)):
        for j in range(len(names)):
            if cm[i, j] and i != j:  # pomyłki opisane liczbą; przekątna widoczna z koloru
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=5.5, color="#8A2A2A")
    ax.set_xlabel("Glosa przewidziana")
    ax.set_ylabel("Glosa prawdziwa")
    cbar = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cbar.set_label("Odsetek nagrań glosy")
    cbar.ax.yaxis.set_major_formatter(COMMA_TICKS)
    _save(fig, out, "confusion-matrix")


def recall_per_class(run, out):
    logs = np.load(run / "training_logs.npz")
    names = np.array([str(n) for n in np.load(run / "val_embeddings.npz", allow_pickle=True)["id_to_label"]])
    recall = recall_score(logs["best_labels"], logs["best_prediction"], labels=np.arange(len(names)),
                          average=None, zero_division=0)
    order = np.argsort(-recall, kind="stable")
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN, 2.2))
    colors = [HEAD if r == 1 else ACCENT if r < 0.8 else MUTED for r in recall[order]]
    ax.bar(names[order], recall[order] * 100, color=colors, width=0.7)
    ax.axhline(recall.mean() * 100, color=LINE, linestyle="--", linewidth=0.7)
    ax.text(len(names) - 0.5, recall.mean() * 100 + 1, f"średnia {comma(recall.mean() * 100, 1)}%", ha="right",
            va="bottom", fontsize=7, color=LINE)
    ax.set_ylabel("Recall [%]")
    ax.set_ylim(0, 105)
    ax.tick_params(axis="x", rotation=90, labelsize=6.5)
    ax.grid(axis="x", visible=False)
    _save(fig, out, "recall-per-class")


def tsne_pair(run, out, seed=42):
    fig, axes = plt.subplots(1, 2, figsize=(TEXT_WIDTH_IN, TEXT_WIDTH_IN * 0.5))
    cmap = plt.get_cmap("tab20")
    for ax, split, title in zip(axes, ["train", "val"], ["(a) zbiór treningowy", "(b) zbiór walidacyjny"]):
        data = np.load(run / f"{split}_embeddings.npz", allow_pickle=True)
        emb, labels, names = data["embeddings"], data["labels"], [str(n) for n in data["id_to_label"]]
        points = TSNE(n_components=2, perplexity=30, random_state=seed, init="pca").fit_transform(emb)
        for idx, name in enumerate(names):
            mask = labels == idx
            color = cmap(idx % 20)
            ax.scatter(points[mask, 0], points[mask, 1], s=9, color=color, marker="os^D"[idx // 20 % 4],
                       linewidths=0, alpha=0.9)
            if mask.any():  # nazwa glosy nad jej skupiskiem zamiast legendy z 32 pozycjami
                cx, cy = np.median(points[mask], axis=0)
                ax.annotate(name, (cx, cy), xytext=(0, 4), textcoords="offset points", fontsize=5,
                            ha="center", va="bottom", color="#333333")
        ax.set_title(title, loc="left")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.grid(False)
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color("#CCCCCC")
    fig.tight_layout(w_pad=1)
    _save(fig, out, "tsne")


def distances_over_epochs(run, out):
    logs = np.load(run / "training_logs.npz")
    epochs = logs["epochs"]
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN * 0.75, 2.2))
    ax.plot(epochs, logs["train_dists"][:, 0], color=HEAD, linewidth=0.8, linestyle="--", label="pary tej samej glosy, trening")
    ax.plot(epochs, logs["val_dists"][:, 0], color=HEAD, linewidth=1.0, label="pary tej samej glosy, walidacja")
    ax.plot(epochs, logs["train_dists"][:, 1], color=ACCENT, linewidth=0.8, linestyle="--", label="pary różnych glos, trening")
    ax.plot(epochs, logs["val_dists"][:, 1], color=ACCENT, linewidth=1.0, label="pary różnych glos, walidacja")
    ax.axvline(int(logs["best_epoch"]), color=LINE, linestyle=":", linewidth=0.7)
    ax.set_xlabel("Epoka")
    ax.set_ylabel("Średnia odległość osadzeń")
    ax.yaxis.set_major_formatter(COMMA_TICKS)
    ax.legend(frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.28))
    _save(fig, out, "pos-neg-distances")


def lr_schedule(run, out):
    logs = np.load(run / "training_logs.npz")
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN * 0.65, 1.8))
    ax.plot(logs["epochs"], logs["lr"] * 1e4, color=HEAD, linewidth=1.0)
    ax.set_xlabel("Epoka")
    ax.set_ylabel(r"Współczynnik uczenia [$10^{-4}$]")
    ax.yaxis.set_major_formatter(COMMA_TICKS)
    _save(fig, out, "lr-schedule")


def thesis_figures(run_dirs, out, main_model="transformer"):
    runs = _runs_by_model(run_dirs)
    if not runs:
        raise ValueError("Brak przebiegów z metrics.json")
    out = Path(out)
    print(f"Rysunki -> {out}")
    encoders_accuracy(runs, out)
    encoders_loss(runs, out)
    encoders_distances(runs, out)
    main = runs.get(main_model) or next(iter(runs.values()))
    confusion(main, out)
    recall_per_class(main, out)
    tsne_pair(main, out)
    distances_over_epochs(main, out)
    lr_schedule(main, out)
