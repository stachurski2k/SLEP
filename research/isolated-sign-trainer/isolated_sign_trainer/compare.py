"""Zestawienie wielu przebiegów: średnia ± odchylenie w grupach (np. enkoder x ziarna).

Grupa to pole ``variant`` z metrics.json (model, dopisek przy dostrajaniu albo nazwa podana w --variant;
w ocenie: enkoder), chyba że podano --group-by z nazwą innego pola. Nie można mieszać przebiegów treningu
z ocenami. Wynik: table.csv, table.md, table.tex i wykres.
"""
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from isolated_sign_trainer.report import MODEL_NAMES, _save, load_metrics

# (klucz w metrics.json przebiegu treningu, nagłówek, mnożnik, miejsca po przecinku)
TRAIN_COLUMNS = [
    ("val_accuracy", "Dokładność 1-NN [\\%]", 100, 2),
    ("val_loss", "Strata (walidacja)", 1, 4),
    # odległości jak w treningu: średnia z partii po 64 nagrania walidacji (distances.py)
    ("val_d_pos", "Odl. par poz. (partie)", 1, 4),
    ("val_d_neg", "Odl. par neg. (partie)", 1, 4),
    ("val_margin", "Margines (partie)", 1, 4),
    ("best_epoch", "Najlepsza epoka", 1, 0),
]
EVAL_COLUMNS = [
    ("accuracy_mean", "Dokładność 1-NN [\\%]", 100, 2),
    # odległości po wszystkich parach zbioru (evaluate.py)
    ("all_d_pos", "Odl. par poz. (wszystkie)", 1, 4),
    ("all_d_neg", "Odl. par neg. (wszystkie)", 1, 4),
    ("all_diff", "Margines (wszystkie)", 1, 4),
]


def _fmt(values, scale, digits):
    values = np.asarray(values, dtype=float) * scale
    if len(values) == 1:
        return f"{values[0]:.{digits}f}"
    return f"{values.mean():.{digits}f} ± {values.std(ddof=1):.{digits}f}"


def compare(run_dirs: list[Path], out: Path, group_by: str | None = None) -> list[dict]:
    groups = defaultdict(list)
    for run in sorted(Path(r) for r in run_dirs):
        if not (run / "metrics.json").exists():
            continue
        metrics = load_metrics(run)
        key = str(metrics.get(group_by or "variant", run.parent.name))
        groups[key].append(metrics)
    if not groups:
        raise ValueError("Brak katalogów z metrics.json")

    kinds = {"accuracy_mean" in m for runs in groups.values() for m in runs}
    if len(kinds) > 1:
        raise ValueError("Nie mieszaj przebiegów treningu (train) z ocenami (evaluate) w jednym zestawieniu")
    is_eval = kinds.pop()
    columns = EVAL_COLUMNS if is_eval else TRAIN_COLUMNS
    order = sorted(groups, key=lambda g: -np.mean([m[columns[0][0]] for m in groups[g]]))

    rows = []
    for group in order:
        runs = groups[group]
        row = {"group": MODEL_NAMES.get(group, group), "runs": len(runs)}
        for key, header, scale, digits in columns:
            row[header] = _fmt([m[key] for m in runs], scale, digits)
        rows.append(row)

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    headers = ["group", "runs"] + [c[1] for c in columns]
    with open(out / "table.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    md = ["| " + " | ".join(h.replace("\\%", "%") for h in headers) + " |",
          "|" + "---|" * len(headers)]
    md += ["| " + " | ".join(str(r[h]) for h in headers) + " |" for r in rows]
    (out / "table.md").write_text("\n".join(md) + "\n")

    tex = ["\\hline", " & ".join(["\\textbf{Wariant}", "\\textbf{N}"] + [f"\\textbf{{{c[1]}}}" for c in columns])
           + " \\tabularnewline", "\\hline"]
    tex += [" & ".join([r["group"], str(r["runs"])] + [r[c[1]].replace(".", "{,}").replace("±", "$\\pm$") for c in columns])
            + " \\tabularnewline" for r in rows]
    tex.append("\\hline")
    (out / "table.tex").write_text("\n".join(tex) + "\n")

    key, header, scale, _ = columns[0]
    means = [np.mean([m[key] for m in groups[g]]) * scale for g in order]
    stds = [np.std([m[key] for m in groups[g]], ddof=1) * scale if len(groups[g]) > 1 else 0 for g in order]
    fig, ax = plt.subplots(figsize=(max(4, 0.9 * len(order) + 1), 3))
    ax.bar([MODEL_NAMES.get(g, g) for g in order], means, yerr=stds, capsize=4, color="#3b6ea5")
    ax.set_ylabel(header.replace("\\%", "%"))
    low = min(m - s for m, s in zip(means, stds))
    ax.set_ylim(max(0, low - 5), 100 if scale == 100 else None)
    ax.grid(axis="y", alpha=0.3)
    _save(fig, out, "accuracy")

    print((out / "table.md").read_text())
    return rows
