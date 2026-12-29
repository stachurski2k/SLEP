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
            ax.text(bar.get_x() + bar.get_width() / 2, value, comma(value, 2), ha="center", va="bottom", fontsize=6.5)
        ax.set_title(title, loc="left")
        ax.set_ylim(0, max(v) * 1.18)
        ax.yaxis.set_major_formatter(COMMA_TICKS)
        ax.tick_params(axis="x", rotation=45)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("Średnia odległość")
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


# ── ocena na innym zbiorze (PJM): wynik `evaluate` i krzywa wzorców ─────────────────────────


# Poprawki pisowni nazw klas z data-collection na rysunkach (w DC klasa nazywa się „dziękuje”).
DISPLAY_FIXES = {"DZIĘKUJE": "DZIĘKUJĘ"}


def _display(name: str) -> str:
    return DISPLAY_FIXES.get(name.upper(), name.upper())


def eval_confusion(eval_dir, out, name="pjm-confusion-matrix"):
    data = np.load(Path(eval_dir) / "embeddings.npz", allow_pickle=True)
    names = [_display(str(n)) for n in data["id_to_label"]]
    cm = confusion_matrix(data["labels"], data["predictions"], labels=np.arange(len(names)))
    rows = cm.sum(axis=1, keepdims=True)
    norm = np.divide(cm, rows, out=np.zeros_like(cm, dtype=float), where=rows != 0)
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN * 0.55, TEXT_WIDTH_IN * 0.47))
    im = ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(names)), names, rotation=45, ha="right")
    ax.set_yticks(range(len(names)), names)
    ax.grid(False)
    for i in range(len(names)):
        for j in range(len(names)):
            if cm[i, j]:
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=7,
                        color="white" if norm[i, j] > 0.5 else "#222222")
    ax.set_xlabel("Glosa przewidziana")
    ax.set_ylabel("Glosa prawdziwa")
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    cbar.set_label("Odsetek nagrań glosy")
    cbar.ax.yaxis.set_major_formatter(COMMA_TICKS)
    _save(fig, Path(out), name)


def eval_tsne(eval_dir, out, name="pjm-tsne", seed=42):
    data = np.load(Path(eval_dir) / "embeddings.npz", allow_pickle=True)
    names = [_display(str(n)) for n in data["id_to_label"]]
    emb, labels = data["embeddings"], data["labels"]
    points = TSNE(n_components=2, perplexity=min(30, len(emb) // 4), random_state=seed, init="pca").fit_transform(emb)
    palette = [HEAD, ACCENT, "#5A8F6A", "#8F4F6F", "#D9A46A", "#7FA7C9", MUTED]
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN * 0.62, TEXT_WIDTH_IN * 0.45))
    for idx, label in enumerate(names):
        mask = labels == idx
        ax.scatter(points[mask, 0], points[mask, 1], s=9, color=palette[idx % len(palette)], label=label,
                   marker="os^Dv<>"[idx % 7], linewidths=0, alpha=0.9)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.grid(False)
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_color("#CCCCCC")
    ax.legend(frameon=False, bbox_to_anchor=(1.01, 1), loc="upper left", markerscale=1.3)
    _save(fig, Path(out), name)


def shots_figure(eval_dir, out, name="pjm-shots"):
    import json
    shots = json.loads((Path(eval_dir) / "shots.json").read_text())["shots"]
    metrics = json.loads((Path(eval_dir) / "metrics.json").read_text())
    k = np.array([int(x) for x in shots])
    mean = np.array([shots[x]["mean"] for x in shots]) * 100
    std = np.array([shots[x]["std"] for x in shots]) * 100
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN * 0.62, 2.1))
    ax.fill_between(k, mean - std, mean + std, color=HEAD, alpha=0.15, linewidth=0)
    ax.plot(k, mean, "o-", color=HEAD, markersize=3, linewidth=1.0)
    ax.axhline(metrics["accuracy_mean"] * 100, color=LINE, linestyle="--", linewidth=0.7)
    ax.text(k[-1], metrics["accuracy_mean"] * 100 + 1.5, "wszystkie wzorce", ha="right", va="bottom",
            fontsize=7, color=LINE)
    ax.set_xlabel("Liczba nagrań wzorcowych na glosę")
    ax.set_ylabel("Accuracy [%]")
    ax.set_ylim(30, 100)
    ax.set_xticks(k)
    ax.yaxis.set_major_formatter(COMMA_TICKS)
    _save(fig, Path(out), name)


def thesis_figures_eval(eval_dir, out):
    print(f"Rysunki oceny -> {out}")
    eval_confusion(eval_dir, out)
    eval_tsne(eval_dir, out)
    if (Path(eval_dir) / "shots.json").exists():
        shots_figure(eval_dir, out)


# --- Rozdział 6: testy z kamerą (CSV z `live`) ---

LIVE_MODES = {"segmentacja": ("Segmentacja", HEAD), "okno przesuwne": ("Okno przesuwne", ACCENT)}


def _live_rows(csv_paths):
    import csv
    rows = []
    for path in csv_paths:
        with open(path, newline="") as f:
            rows += [r for r in csv.DictReader(f) if r["predicted_label"] != "(pominięta)"]
    if not rows:
        raise ValueError("Brak prób w podanych plikach CSV")
    modes = [m for m in LIVE_MODES if any(r["mode"] == m for r in rows)]
    labels = sorted({r["true_label"] for r in rows})
    return rows, modes, labels


def live_accuracy(rows, modes, labels, out, name="live-accuracy"):
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN, 2.3))
    x = np.arange(len(labels))
    width = 0.8 / len(modes)
    for i, mode in enumerate(modes):
        title, color = LIVE_MODES[mode]
        mode_rows = [r for r in rows if r["mode"] == mode]
        acc = [100 * np.mean([r["correct"] == "True" for r in mode_rows if r["true_label"] == label])
               for label in labels]
        total = 100 * np.mean([r["correct"] == "True" for r in mode_rows])
        ax.bar(x + (i - (len(modes) - 1) / 2) * width, acc, width, color=color,
               label=f"{title} (łącznie {comma(total, 1)}%)")
    ax.set_xticks(x, [_display(label) for label in labels], rotation=45, ha="right")
    ax.set_ylabel("Accuracy [%]")
    ax.set_ylim(0, 100)
    ax.yaxis.set_major_formatter(COMMA_TICKS)
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(modes))
    _save(fig, Path(out), name)


def live_confusion(rows, modes, labels, out, name="live-confusion-matrices"):
    names = [_display(label) for label in labels]
    index = {label: i for i, label in enumerate(labels)}
    fig, axes = plt.subplots(1, len(modes), figsize=(TEXT_WIDTH_IN, TEXT_WIDTH_IN * 0.47 * (2 / len(modes)) ** 0.2))
    axes = np.atleast_1d(axes)
    for ax, mode, letter in zip(axes, modes, "abc"):
        cm = np.zeros((len(labels), len(labels)), dtype=int)
        for r in rows:
            if r["mode"] == mode and r["predicted_label"] in index:
                cm[index[r["true_label"]], index[r["predicted_label"]]] += 1
        rows_sum = cm.sum(axis=1, keepdims=True)
        norm = np.divide(cm, rows_sum, out=np.zeros_like(cm, dtype=float), where=rows_sum != 0)
        ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
        ax.set_xticks(range(len(names)), names, rotation=45, ha="right")
        ax.set_yticks(range(len(names)), names)
        ax.grid(False)
        for i in range(len(names)):
            for j in range(len(names)):
                if cm[i, j]:
                    ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=7,
                            color="white" if norm[i, j] > 0.5 else "#222222")
        ax.set_title(f"({letter}) {LIVE_MODES[mode][0].lower()}")
        ax.set_xlabel("Glosa przewidziana")
    axes[0].set_ylabel("Glosa prawdziwa")
    fig.tight_layout(w_pad=2.0)
    _save(fig, Path(out), name)


def live_score_margin(rows, modes, labels, out, name="live-score-margin"):
    fig, axes = plt.subplots(1, 2, figsize=(TEXT_WIDTH_IN, 2.3), sharey=True)
    x = np.arange(len(labels))
    width = 0.8 / len(modes)
    for ax, key, title in zip(axes, ["score", "margin"], ["(a) podobieństwo (score)", "(b) margines"]):
        for i, mode in enumerate(modes):
            label_name, color = LIVE_MODES[mode]
            values = [np.mean([float(r[key]) for r in rows if r["mode"] == mode and r["true_label"] == label
                               and r[key] not in ("", None)] or [np.nan]) for label in labels]
            ax.bar(x + (i - (len(modes) - 1) / 2) * width, values, width, color=color, label=label_name)
        ax.set_title(title)
        ax.set_xticks(x, [_display(label) for label in labels], rotation=45, ha="right")
        ax.set_ylim(0, 1.05)
        ax.yaxis.set_major_formatter(COMMA_TICKS)
    axes[0].set_ylabel("Średnia z prób")
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(modes))
    fig.tight_layout(w_pad=1.5)
    _save(fig, Path(out), name)


def live_trial_length(rows, modes, out, name="live-trial-length"):
    """Liczba klatek od początku próby do decyzji: poprawne i błędne predykcje w każdym trybie."""
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN * 0.7, 2.3))
    rng = np.random.default_rng(0)
    ticks = []
    for i, mode in enumerate(modes):
        ax.text(i * 2.5 + 0.5, -0.2, LIVE_MODES[mode][0], transform=ax.get_xaxis_transform(), ha="center",
                va="top", fontsize=8)
        for j, (correct, marker, label) in enumerate([("True", "o", "poprawne"), ("False", "x", "błędne")]):
            frames = [int(r["frames_in_trial"]) for r in rows if r["mode"] == mode and r["correct"] == correct]
            pos = i * 2.5 + j
            ticks.append((pos, f"{label} ({len(frames)})"))
            ax.scatter(pos + rng.uniform(-0.18, 0.18, len(frames)), frames, s=10, marker=marker,
                       color=LIVE_MODES[mode][1], linewidths=0.9 if marker == "x" else 0, alpha=0.85)
            if frames:
                ax.hlines(np.median(frames), pos - 0.3, pos + 0.3, color="#222222", linewidth=1.0)
    ax.set_xticks([t[0] for t in ticks], [t[1] for t in ticks])
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_ylabel("Klatki do decyzji")
    ax.grid(axis="x", visible=False)
    _save(fig, Path(out), name)


def thesis_figures_live(csv_paths, out):
    rows, modes, labels = _live_rows(csv_paths)
    print(f"Rysunki testu z kamerą ({len(rows)} prób) -> {out}")
    live_accuracy(rows, modes, labels, out)
    live_confusion(rows, modes, labels, out)
    live_score_margin(rows, modes, labels, out)
    live_trial_length(rows, modes, out)


# ── rozpoznawanie ciągłe (continuous-eval) ──────────────────────────────────────────────────

CONTINUOUS_METHODS = {"segmentacja": ("Segmentacja po pauzie", HEAD), "ruch": ("Segmentacja po ruchu", "#5A8F6A"),
                      "okno": ("Okno przesuwne", ACCENT), "faza": ("Okno w fazie migania", "#7A4E9A")}
CONTINUOUS_SHORT = {"segmentacja": "pauza", "ruch": "ruch", "okno": "okno", "faza": "faza"}
PROTOCOL_NAMES = {"P1": "z opuszczaniem rąk", "P2": "płynnie"}


def _continuous_rows(results_dir, fps=None, variant="dobrane"):
    import csv
    import json
    config = json.loads((Path(results_dir) / "config.json").read_text())
    fps = fps or config["fps"]
    with open(Path(results_dir) / "decisions.csv", newline="") as f:
        rows = [r for r in csv.DictReader(f) if float(r["fps"]) == fps and r["variant"] == variant]
    methods = [m for m in CONTINUOUS_METHODS if any(r["method"] == m for r in rows)]
    protocols = list(config["data"])
    labels = sorted({r["true_label"] for r in rows if r["true_label"]})
    return rows, methods, protocols, labels


def _protocol_title(protocol, letter):
    return f"({letter}) {protocol}: {PROTOCOL_NAMES.get(protocol, protocol)}"


def continuous_accuracy(rows, methods, protocols, labels, out, name="continuous-accuracy"):
    fig, axes = plt.subplots(1, len(protocols), figsize=(TEXT_WIDTH_IN, 2.5), sharey=True)
    axes = np.atleast_1d(axes)
    x = np.arange(len(labels))
    width = 0.8 / len(methods)
    for ax, protocol, letter in zip(axes, protocols, "abc"):
        for i, method in enumerate(methods):
            title, color = CONTINUOUS_METHODS[method]
            ref = [r for r in rows if r["method"] == method and r["protocol"] == protocol and r["true_label"]]
            acc = [100 * np.mean([r["op"] == "zgodność" for r in ref if r["true_label"] == label] or [np.nan])
                   for label in labels]
            ax.bar(x + (i - (len(methods) - 1) / 2) * width, acc, width, color=color, label=title)
        ax.set_title(_protocol_title(protocol, letter))
        ax.set_xticks(x, [_display(label) for label in labels], rotation=45, ha="right")
        ax.set_ylim(0, 100)
        ax.yaxis.set_major_formatter(COMMA_TICKS)
    axes[0].set_ylabel("Poprawnie rozpoznane [%]")
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(methods))
    fig.tight_layout(w_pad=1.5)
    _save(fig, Path(out), name)


def continuous_confusion(rows, methods, protocols, labels, out, name="continuous-confusion-matrices"):
    """Macierze z wyrównania: wiersze to glosy z anotacji i „wstawienie”, kolumny glosy przewidziane i „brak”."""
    true_names = [_display(label) for label in labels] + ["wstawienie"]
    pred_names = [_display(label) for label in labels] + ["brak"]
    index = {label: i for i, label in enumerate(labels)}
    # Wiersze to metody, kolumny protokoły (przy czterech metodach obok siebie tytuły się nie mieszczą).
    fig, axes = plt.subplots(len(methods), len(protocols),
                             figsize=(TEXT_WIDTH_IN * 0.8, TEXT_WIDTH_IN * 0.38 * len(methods)), squeeze=False)
    letters = iter("abcdefghi")
    for row_axes, method in zip(axes, methods):
        for ax, protocol in zip(row_axes, protocols):
            cm = np.zeros((len(labels) + 1, len(labels) + 1), dtype=int)
            for r in rows:
                if r["method"] != method or r["protocol"] != protocol:
                    continue
                i = index.get(r["true_label"], len(labels))
                j = index.get(r["predicted_label"], len(labels))
                cm[i, j] += 1
            rows_sum = cm.sum(axis=1, keepdims=True)
            norm = np.divide(cm, rows_sum, out=np.zeros_like(cm, dtype=float), where=rows_sum != 0)
            ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
            ax.set_xticks(range(len(pred_names)), pred_names, rotation=90, fontsize=5.5)
            ax.set_yticks(range(len(true_names)), true_names, fontsize=5.5)
            ax.axhline(len(labels) - 0.5, color=LINE, linewidth=0.6)
            ax.axvline(len(labels) - 0.5, color=LINE, linewidth=0.6)
            ax.grid(False)
            for i in range(len(true_names)):
                for j in range(len(pred_names)):
                    if cm[i, j]:
                        ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=5.5,
                                color="white" if norm[i, j] > 0.5 else "#222222")
            ax.set_title(f"({next(letters)}) {CONTINUOUS_METHODS[method][0]}, {protocol}", fontsize=7)
    for ax in axes[:, 0]:
        ax.set_ylabel("Glosa w nagraniu", fontsize=7)
    for ax in axes[-1, :]:
        ax.set_xlabel("Decyzja", fontsize=7)
    fig.tight_layout(w_pad=0.8, h_pad=1.0)
    _save(fig, Path(out), name)


def continuous_score_margin(rows, methods, protocols, out, name="continuous-score-margin"):
    """Średnie podobieństwo i margines decyzji poprawnych i błędnych (zamiany i wstawienia)."""
    fig, axes = plt.subplots(1, 2, figsize=(TEXT_WIDTH_IN, 2.3), sharey=True)
    groups = [(m, p) for m in methods for p in protocols]
    x = np.arange(len(groups))
    for ax, key, title in zip(axes, ["score", "margin"], ["(a) podobieństwo (score)", "(b) margines"]):
        for k, (ops, label, color) in enumerate([(("zgodność",), "poprawne", HEAD),
                                                 (("zamiana", "wstawienie"), "błędne", ACCENT)]):
            values = [np.mean([float(r[key]) for r in rows if r["method"] == m and r["protocol"] == p
                               and r["op"] in ops] or [np.nan]) for m, p in groups]
            ax.bar(x + (k - 0.5) * 0.38, values, 0.38, color=color, label=label)
        ax.set_title(title)
        ax.set_xticks(x, [f"{CONTINUOUS_SHORT[m]}\n{p}" for m, p in groups], fontsize=6.5)
        ax.set_ylim(0, 1.05)
        ax.yaxis.set_major_formatter(COMMA_TICKS)
    axes[0].set_ylabel("Średnia z decyzji")
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    fig.tight_layout(w_pad=1.5)
    _save(fig, Path(out), name)


def continuous_delay(rows, methods, protocols, out, name="continuous-decision-time"):
    """Czas decyzji od początku klipu glosy: poprawne i zamiany; wstawienia w przejściach i w klipach."""
    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN, 2.4))
    rng = np.random.default_rng(0)
    ticks, pos = [], 0
    for method in methods:
        color = CONTINUOUS_METHODS[method][1]
        for protocol in protocols:
            sel = [r for r in rows if r["method"] == method and r["protocol"] == protocol]
            for op, marker in [("zgodność", "o"), ("zamiana", "x")]:
                delays = [float(r["delay_s"]) for r in sel if r["op"] == op]
                ax.scatter(pos + rng.uniform(-0.18, 0.18, len(delays)), delays, s=9, marker=marker, color=color,
                           linewidths=0.9 if marker == "x" else 0, alpha=0.85)
                if delays:
                    ax.hlines(np.median(delays), pos - 0.3, pos + 0.3, color="#222222", linewidth=1.0)
                ticks.append((pos, f"{protocol} {'popr.' if op == 'zgodność' else 'zam.'} ({len(delays)})"))
                pos += 1
        ax.text(pos - 2.5, -0.32, CONTINUOUS_METHODS[method][0].replace(" ", "\n", 1), transform=ax.get_xaxis_transform(),
                ha="center", va="top", fontsize=7)
        pos += 0.8
    ax.set_xticks([t[0] for t in ticks], [t[1] for t in ticks], rotation=45, ha="right", fontsize=6.5)
    ax.axhline(0, color=LINE, linewidth=0.6)
    ax.set_ylabel("Czas od początku klipu [s]")
    ax.yaxis.set_major_formatter(COMMA_TICKS)
    ax.grid(axis="x", visible=False)
    _save(fig, Path(out), name)


def continuous_timeline(results_dir, rows, methods, out, sequence=None, name="continuous-timeline"):
    """Oś czasu nagrań jednej sekwencji (każdy protokół): klipy z anotacji i decyzje każdej metody."""
    import json
    from isolated_sign_trainer.continuous import _unpacked
    from isolated_sign_trainer.sequences import load_sequences

    config = json.loads((Path(results_dir) / "config.json").read_text())
    recordings = []
    for protocol, path in config["data"].items():
        for seq in load_sequences(_unpacked(Path(path))):
            recordings.append((protocol, seq))
    keys = [tuple(c["gloss"] for c in seq.clips) for _, seq in recordings]
    if sequence is None:  # sekwencja z największą liczbą błędów wszystkich metod
        errors = {}
        for r in rows:
            if r["op"] != "zgodność":
                key = next(k for (_, s), k in zip(recordings, keys) if str(s.video_id) == r["video_id"])
                errors[key] = errors.get(key, 0) + 1
        sequence = max(errors, key=errors.get)
    chosen = [(p, s) for (p, s), k in zip(recordings, keys) if k == tuple(sequence)]
    fig, axes = plt.subplots(len(chosen), 1, figsize=(TEXT_WIDTH_IN, 0.42 * (len(methods) + 1) * len(chosen) + 0.4))
    axes = np.atleast_1d(axes)
    for ax, (protocol, seq), letter in zip(axes, chosen, "abc"):
        lanes = ["Anotacja"] + [CONTINUOUS_METHODS[m][0] for m in methods]
        for clip in seq.clips:
            ax.barh(0, clip["end_s"] - clip["start_s"], left=clip["start_s"], height=0.6, color="#DDE6EF",
                    edgecolor=LINE, linewidth=0.5)
            ax.text((clip["start_s"] + clip["end_s"]) / 2, 0, _display(clip["gloss"]), ha="center", va="center",
                    fontsize=5.5)
        for lane, method in enumerate(methods, start=1):
            decided = sorted((float(r["time_s"]), r) for r in rows
                             if r["method"] == method and r["video_id"] == str(seq.video_id) and r["time_s"])
            for k, (t, r) in enumerate(decided):
                ok = r["op"] == "zgodność"
                ax.plot(t, lane, "o" if ok else "x", color=CONTINUOUS_METHODS[method][1] if ok else "#B03030",
                        markersize=3.5)
                # Podpisy na przemian pod i nad znacznikiem, żeby bliskie decyzje się nie nakładały.
                below = k % 2 == 0
                ax.text(t, lane + (0.22 if below else -0.22), _display(r["predicted_label"]), ha="center",
                        va="top" if below else "bottom", fontsize=5, color="#222222" if ok else "#B03030")
        ax.set_yticks(range(len(lanes)), lanes, fontsize=6.5)
        ax.set_ylim(len(lanes) - 0.35, -0.6)
        ax.set_xlim(0, seq.timestamps[-1] if seq.timestamps is not None else None)
        ax.set_title(f"({letter}) {protocol}: {PROTOCOL_NAMES.get(protocol, protocol)}, nagranie {seq.video_id}",
                     fontsize=7.5)
        ax.grid(axis="y", visible=False)
        ax.xaxis.set_major_formatter(COMMA_TICKS)
    axes[-1].set_xlabel("Czas nagrania [s]")
    fig.tight_layout(h_pad=0.8)
    _save(fig, Path(out), name)


def thesis_figures_continuous(results_dir, out):
    rows, methods, protocols, labels = _continuous_rows(results_dir)
    print(f"Rysunki oceny ciągłej ({len(rows)} wierszy) -> {out}")
    continuous_accuracy(rows, methods, protocols, labels, out)
    continuous_confusion(rows, methods, protocols, labels, out)
    continuous_score_margin(rows, methods, protocols, out)
    continuous_delay(rows, methods, protocols, out)
    continuous_timeline(results_dir, rows, methods, out)
