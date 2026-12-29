"""Rysunki i tabela do raportu z eksperymentu CTC (gałąź experiment/ctc)."""
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from isolated_sign_trainer.thesis_figures import ACCENT, HEAD, LINE, TEXT_WIDTH_IN, _display  # noqa: F401 (styl)

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs/ctc"


def pooled(rows):
    n = sum(r["op"] != "wstawienie" for r in rows)
    err = sum(r["op"] != "zgodność" for r in rows)
    ok = sum(r["op"] == "zgodność" for r in rows)
    ins = sum(r["op"] == "wstawienie" for r in rows)
    dele = sum(r["op"] == "usunięcie" for r in rows)
    sub = sum(r["op"] == "zamiana" for r in rows)
    delays = [float(r["delay_s"]) for r in rows if r["op"] == "zgodność" and r.get("delay_s") not in ("", None)]
    return dict(glosses=n, correct=ok, wer=err / n if n else float("nan"), sub=sub, dele=dele, ins=ins,
                delay=float(np.median(delays)) if delays else float("nan"))


def table():
    out = {}
    for model in ("transformer", "gru"):
        for variant, names in (("A", [f"{model}-A"]), ("B", [f"{model}-B-fold0", f"{model}-B-fold1"])):
            for mode in ("offline", "kamera"):
                rows = []
                for n in names:
                    path = RUNS / n / f"decisions-{mode}.json"
                    if path.exists():
                        rows += json.loads(path.read_text())
                if rows:
                    for p in ("P1", "P2"):
                        out[(model, variant, mode, p)] = pooled([r for r in rows if r["protocol"] == p])
    return out


def curves(out_dir):
    fig, axes = plt.subplots(1, 2, figsize=(TEXT_WIDTH_IN, 2.4), sharey=True)
    for ax, model in zip(axes, ("transformer", "gru")):
        for name, color, label in ((f"{model}-A", HEAD, "A"), (f"{model}-B-fold0", ACCENT, "B, fałd 0"),
                                   (f"{model}-B-fold1", "#5A8F6A", "B, fałd 1")):
            path = RUNS / name / "result.json"
            if not path.exists():
                continue
            h = json.loads(path.read_text())["history"]
            ax.plot([e["epoch"] for e in h], [e["val_wer"] for e in h], color=color, lw=1, label=label)
        ax.set_title("Transformer + CTC" if model == "transformer" else "GRU + CTC (jednokierunkowy)")
        ax.set_xlabel("Epoka")
        ax.set_ylim(0, 1.05)
    axes[0].set_ylabel("WER na walidacji (3 nagrania PJM)")
    axes[0].legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out_dir / "ctc-curves.png", dpi=200)
    plt.close(fig)


def probs(out_dir, name="transformer-B-fold0"):
    data = json.loads((RUNS / name / "examples.json").read_text())
    vocab = data["vocab"]
    fig, axes = plt.subplots(2, 1, figsize=(TEXT_WIDTH_IN, 4.2))
    colors = plt.cm.tab10(np.arange(len(vocab)))
    for ax, (protocol, ex) in zip(axes, data["examples"].items()):
        t = np.array(ex["times"])
        p = np.array(ex["probs"])
        ax.fill_between(t, 0, p[:, 0], color="#DDDDDD", lw=0, label="blank")
        for c in range(1, len(vocab)):
            ax.plot(t, p[:, c], color=colors[c], lw=1.1, label=_display(vocab[c]))
        for clip in ex["clips"]:
            ax.axvspan(clip["start_s"], clip["end_s"], ymin=0.93, ymax=1.0, color="#2F5F8F", alpha=0.35)
            ax.text((clip["start_s"] + clip["end_s"]) / 2, 1.08, _display(clip["gloss"]), ha="center", fontsize=6)
        ax.set_ylim(0, 1.15)
        ax.set_xlim(t[0], t[-1])
        ax.set_ylabel("Prawdopodobieństwo")
        ax.set_title(f"{protocol}, nagranie {ex['video']}", fontsize=8, loc="left")
    axes[-1].set_xlabel("Czas nagrania [s]")
    axes[0].legend(frameon=False, fontsize=6, ncol=8, loc="upper center", bbox_to_anchor=(0.5, 1.45))
    fig.tight_layout()
    fig.savefig(out_dir / f"ctc-probs-{name}.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    t = table()
    (out / "table.json").write_text(json.dumps({"|".join(k): v for k, v in t.items()}, indent=1, ensure_ascii=False))
    for k, v in sorted(t.items()):
        print(k, f"WER {v['wer']:.2f} popr. {v['correct']}/{v['glosses']} Z{v['sub']} U{v['dele']} W{v['ins']} "
                 f"czas {v['delay']:.1f}")
    curves(out)
    for name in ("transformer-B-fold0", "gru-B-fold0", "transformer-A"):
        if (RUNS / name / "examples.json").exists():
            probs(out, name)
