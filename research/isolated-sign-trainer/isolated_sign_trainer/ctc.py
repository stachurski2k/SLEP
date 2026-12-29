"""Eksperyment (gałąź experiment/ctc, nie do merge'a): rozpoznawanie ciągłe z funkcją straty CTC.

Dwa modele dają wynik dla każdej klatki (7 glos + blank):
- ``transformer``: enkoder Transformer z rozdz. 5 bez uśredniania po czasie, start z wag enkodera PJM;
  przetwarzanie wstępne jak w treningu (bez usuwania klatek statycznych i bez resamplingu do 60);
- ``gru``: jednokierunkowy GRU od zera, z przetwarzaniem przyczynowym (tylko przeszłe klatki), więc działa
  klatka po klatce.

Warianty danych testowych:
- ``A``: trening tylko na PJM (nagrania PL i sklejki klipów), test na wszystkich nagraniach P1 i P2;
- ``B``: jak A plus nagrania P1/P2 z drugiego fałdu (fałdy jak w continuous-eval), test na fałdzie.

Wszystko przy 12,5 klatki na sekundę. Ocena: te same miary co continuous-eval (wyrównanie, WER, czas decyzji),
offline (całe nagranie) i w symulacji kamery (tylko przeszłe klatki).
"""
import argparse
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from isolated_sign_trainer.continuous import (
    Decision, Stream, _unpacked, folds_of, resample_indices, score_stream, summarize,
)
from isolated_sign_trainer.models.transformer import TransformerEncoder
from isolated_sign_trainer.preprocessing import (
    Savitzky_Golay_filter, hands_activity, interpolate_position, normalization,
)
from isolated_sign_trainer.sequences import load_sequences, to_training_features

FPS = 12.5
ROOT = Path(__file__).resolve().parents[1]
DATA = {
    "PL": ROOT / "data/dc/PL-20261229-101106-export22_sequences.zip",
    "P1": ROOT / "data/dc/PJM-CONTINOUS-1-20261229-101120-export23_sequences.zip",
    "P2": ROOT / "data/dc/PJM-CONTINOUS-2-20261229-101648-export25_sequences.zip",
}
PJM_ENCODER = ROOT / "runs/packages/pjm/encoder/best_encoder.pt"
# Nagrania PL z kilkoma glosami odłożone do wyboru epoki (ciągi wszystkich 7 glos).
VAL_VIDEOS = {133, 136, 192}
MAX_FRAMES = 900  # osadzenia pozycji Transformera mają 1000 pozycji


# ── dane ────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Item:
    raw: np.ndarray        # [T x 144] cechy przy 12,5 kl/s, NaN gdy brak
    times: np.ndarray      # [T] sekundy
    labels: list[str]      # glosy w kolejności
    bounds: list[tuple[int, int]]  # klatki klipów (do przycinania)
    stream: Stream | None = None   # dla ewaluacji (P1/P2 i walidacja)


def load(name: str, fps: float = FPS, phase: float = 0.0) -> list[Item]:
    items = []
    for seq in load_sequences(_unpacked(DATA[name])):
        if seq.timestamps is None or not seq.clips:
            continue
        t = seq.timestamps
        grid = np.arange(t[0] + phase / fps, t[-1] + 1e-9, 1.0 / fps)
        idx = np.searchsorted(t, grid, side="right") - 1
        raw = to_training_features(seq.landmarks[idx])
        times = t[idx]
        bounds = []
        for c in seq.clips:
            s = int(np.searchsorted(times, c["start_s"]))
            e = max(s, int(np.searchsorted(times, c["end_s"], side="right")) - 1)
            bounds.append((s, e))
        hands = ~np.isnan(raw[:, 18:]).all(axis=1)
        stream = Stream(seq.video_id, name, tuple(c["gloss"] for c in seq.clips), raw, hands, times, seq.clips)
        items.append(Item(raw, times, [c["gloss"] for c in seq.clips], bounds, stream))
    return items


def prep_full(raw: np.ndarray) -> np.ndarray:
    """Przetwarzanie jak w treningu enkodera, bez usuwania klatek statycznych i resamplingu."""
    seq = hands_activity(raw)
    seq = interpolate_position(seq)
    seq = Savitzky_Golay_filter(seq)
    return np.nan_to_num(normalization(seq)).astype(np.float32)


def prep_causal(raw: np.ndarray) -> np.ndarray:
    """Przyczynowe: brak punktu zastępuje ostatnia znana wartość (albo 0), bez wygładzania."""
    seq = raw.copy()
    last = np.zeros(seq.shape[1], dtype=np.float32)
    known = np.zeros(seq.shape[1], dtype=bool)
    for i in range(len(seq)):
        row = seq[i]
        nan = np.isnan(row)
        last[~nan] = row[~nan]
        known |= ~nan
        seq[i] = np.where(nan, np.where(known, last, 0.0), row)
    out = normalization(seq)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def augment(x: np.ndarray, rng) -> np.ndarray:
    x = x * rng.uniform(0.9, 1.1)
    x = x + rng.normal(0, 0.02, size=x.shape).astype(np.float32)
    return x.astype(np.float32)


def crop(item: Item, rng) -> tuple[np.ndarray, list[str]]:
    """Losowy fragment nagrania z całymi klipami (granice w przerwach), żeby model nie zakładał,
    że strumień zaczyna się od początku nagrania."""
    n = len(item.labels)
    if n == 0 or rng.random() < 0.3:
        return item.raw, item.labels
    i = rng.integers(0, n)
    j = rng.integers(i, n)

    def between(a, b):  # losowa klatka w przerwie [a, b], także gdy klipy się stykają
        return int(rng.integers(min(a, b), max(a, b) + 1))

    lo = 0 if i == 0 else between(item.bounds[i - 1][1] + 1, item.bounds[i][0])
    hi = len(item.raw) if j == n - 1 else between(item.bounds[j][1] + 1, item.bounds[j + 1][0])
    return item.raw[lo:hi], item.labels[i:j + 1]


def sample_real(item: Item, rng) -> tuple[np.ndarray, list[str]]:
    for _ in range(20):
        raw, labels = crop(item, rng)
        if len(raw) <= MAX_FRAMES:
            return raw, labels
    s, e = item.bounds[0]
    return item.raw[max(0, s - 5):e + 6], item.labels[:1]


def synthetic(clips: list[tuple[np.ndarray, str]], rng) -> tuple[np.ndarray, list[str]]:
    """Sklejka 2–5 klipów PJM z interpolowanym przejściem 0,2–0,6 s; czasem spoczynek przed/po."""
    k = rng.integers(2, 6)
    parts, labels = [], []
    pick = [clips[i] for i in rng.integers(0, len(clips), size=k)]
    for n, (clip, gloss) in enumerate(pick):
        if n:
            gap = int(rng.uniform(0.2, 0.6) * FPS)
            a, b = parts[-1][-1], clip[0]
            w = np.linspace(0, 1, gap + 2)[1:-1, None]
            parts.append((1 - w) * a + w * b)
        parts.append(clip)
        labels.append(gloss)
    return np.concatenate(parts).astype(np.float32), labels


# ── modele ──────────────────────────────────────────────────────────────────────────────────


class TransformerCTC(nn.Module):
    def __init__(self, classes: int):
        super().__init__()
        self.enc = TransformerEncoder(hidden_dim=256, num_layers=2, dropout=0.3)
        self.head = nn.Linear(256, classes)

    def forward(self, x, mask):
        e = self.enc
        h = e.input_projection(x * e.input_weights) + e.pos_embedding[:, :x.size(1)]
        h = e.transformer(h, src_key_padding_mask=~mask)
        return self.head(h)


class GRUCTC(nn.Module):
    def __init__(self, classes: int, hidden: int = 192, layers: int = 2):
        super().__init__()
        weights = torch.ones(144)
        weights[18:] = 3.0
        self.register_buffer("w", weights)
        self.proj = nn.Linear(144, hidden)
        self.gru = nn.GRU(hidden, hidden, num_layers=layers, batch_first=True, dropout=0.2)
        self.head = nn.Linear(hidden, classes)

    def forward(self, x, mask, state=None, return_state=False):
        h, state = self.gru(torch.relu(self.proj(x * self.w)), state)
        out = self.head(h)
        return (out, state) if return_state else out


def build(kind: str, classes: int, device: str) -> nn.Module:
    if kind == "transformer":
        model = TransformerCTC(classes)
        ckpt = torch.load(PJM_ENCODER, map_location="cpu", weights_only=False)
        missing = model.enc.load_state_dict(ckpt["model_state"], strict=False)
        print(f"wagi enkodera PJM: brakujące {len(missing.missing_keys)}, nadmiarowe {len(missing.unexpected_keys)}")
    else:
        model = GRUCTC(classes)
    return model.to(device)


# ── dekodowanie i ocena ─────────────────────────────────────────────────────────────────────


def runs(logp: np.ndarray):
    """Odcinki zachłannej ścieżki: (etykieta, start, koniec, klatka piku, prawdopodobieństwo piku)."""
    best = logp.argmax(axis=1)
    out, i = [], 0
    while i < len(best):
        j = i
        while j + 1 < len(best) and best[j + 1] == best[i]:
            j += 1
        if best[i] != 0:
            k = i + int(np.argmax(logp[i:j + 1, best[i]]))
            out.append((int(best[i]), i, j, k, float(np.exp(logp[k, best[i]]))))
        i = j + 1
    return out


@torch.no_grad()
def logprobs(model, x: np.ndarray, device: str) -> np.ndarray:
    t = torch.tensor(x[None], device=device)
    m = torch.ones(1, len(x), dtype=torch.bool, device=device)
    return torch.log_softmax(model(t, m), -1)[0].cpu().numpy()


def offline(model, kind, item: Item, vocab, device) -> list[Decision]:
    prep = prep_full if kind == "transformer" else prep_causal
    lp = logprobs(model, prep(item.raw), device)
    return [Decision(float(item.times[k]), vocab[c], p, float("nan")) for c, _, _, k, p in runs(lp)]


@torch.no_grad()
def streaming(model, kind, item: Item, vocab, device, buffer_s=6.0, step_s=0.32, lag_s=1.0,
              dedup_s=0.8) -> list[Decision]:
    """Symulacja kamery: w chwili t model widzi tylko klatki do t.

    transformer: co step_s model na ostatnich buffer_s; odcinek zatwierdzany, gdy jego pik jest co najmniej
    lag_s przed końcem bufora. Każda klatka jest rozstrzygana raz: bufor zatwierdza tylko piki między linią
    poprzedniego bufora a swoją (lag_s przed końcem), więc piki przy lewym brzegu, z obciętego znaku, nie
    przechodzą. Ta sama glosa z pikiem bliżej niż dedup_s od zatwierdzonej to ten sam znak (pik przesunięty).
    gru: klatka po klatce ze stanem; odcinek zatwierdzany w klatce, w której się kończy.
    """
    decisions = []
    if kind == "gru":
        x = prep_causal(item.raw)  # przyczynowe: wartość klatki zależy tylko od przeszłości
        state, prev, run_peak = None, 0, None
        for i in range(len(x)):
            t = torch.tensor(x[i][None, None], device=device)
            out, state = model(t, None, state, return_state=True)
            lp = torch.log_softmax(out, -1)[0, 0].cpu().numpy()
            c = int(lp.argmax())
            if c != prev and prev != 0 and run_peak:
                decisions.append(Decision(float(item.times[i]), vocab[prev], run_peak[1], float("nan")))
                run_peak = None
            if c != 0:
                p = float(np.exp(lp[c]))
                if c != prev or run_peak is None:
                    run_peak = (i, p)
                elif p > run_peak[1]:
                    run_peak = (i, p)
            prev = c
        if prev != 0 and run_peak:
            decisions.append(Decision(float(item.times[-1]), vocab[prev], run_peak[1], float("nan")))
        return decisions
    n_buf, step, lag = int(round(buffer_s * FPS)), int(round(step_s * FPS)), int(round(lag_s * FPS))
    dedup = int(round(dedup_s * FPS))
    committed: list[tuple[int, int]] = []  # (etykieta, globalna klatka piku)
    prev_line = -1
    for end in range(step, len(item.raw) + step, step):
        end = min(end, len(item.raw))
        start = max(0, end - n_buf)
        lp = logprobs(model, prep_full(item.raw[start:end]), device)
        final = end == len(item.raw)
        line = len(item.raw) - 1 if final else end - 1 - lag
        for c, s, e, k, p in runs(lp):
            gk = start + k
            if not prev_line < gk <= line:
                continue
            if any(cc == c and abs(gk - kk) <= dedup for cc, kk in committed):
                continue
            if committed and gk <= committed[-1][1]:
                continue  # pik przed ostatnio zatwierdzonym: inna glosa w tym samym miejscu
            committed.append((c, gk))
            # Czas decyzji to chwila zatwierdzenia (koniec bufora), nie chwila piku.
            decisions.append(Decision(float(item.times[end - 1]), vocab[c], p, float("nan")))
        prev_line = line
        if final:
            break
    return decisions


def evaluate(model, kind, items: list[Item], vocab, device, mode="offline") -> list[dict]:
    model.eval()
    rows = []
    for it in items:
        d = offline(model, kind, it, vocab, device) if mode == "offline" else streaming(model, kind, it, vocab, device)
        rows += score_stream(it.stream, d)
    return rows


# ── trening ─────────────────────────────────────────────────────────────────────────────────


def train(kind: str, variant: str, fold: int | None, out: Path, epochs: int, device: str, seed: int = 0):
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    out.mkdir(parents=True, exist_ok=True)
    pl = load("PL")
    cont = load("P1") + load("P2")
    vocab = ["<blank>"] + sorted({g for it in pl for g in it.labels})
    index = {g: i for i, g in enumerate(vocab)}
    val = [it for it in pl if it.stream.video_id in VAL_VIDEOS]
    train_real = [it for it in pl if it.stream.video_id not in VAL_VIDEOS]
    fold_of = folds_of([it.stream for it in cont])
    if variant == "B":
        test = [it for it in cont if fold_of[it.stream.sequence_key] == fold]
        train_real += [it for it in cont if fold_of[it.stream.sequence_key] != fold]
    else:
        test = cont
    clips = [(it.raw[s:e + 1], g) for it in pl if it.stream.video_id not in VAL_VIDEOS
             for (s, e), g in zip(it.bounds, it.labels) if e - s >= 3]
    print(f"{kind} {variant}{'' if fold is None else f' fałd {fold}'}: trening {len(train_real)} nagrań "
          f"+ sklejki z {len(clips)} klipów, walidacja {len(val)}, test {len(test)}; {device}", flush=True)

    model = build(kind, len(vocab), device)
    if epochs == 0:  # tylko ocena zapisanego najlepszego modelu
        old = json.loads((out / "result.json").read_text())
        best, history = (old["val_wer"], old["best_epoch"]), old["history"]
        return finish(model, kind, variant, fold, out, best, history, test, vocab, device)
    lr = 3e-4 if kind == "transformer" else 1e-3
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    ctc = nn.CTCLoss(blank=0, zero_infinity=True)
    prep = prep_full if kind == "transformer" else prep_causal
    steps, batch = 40, 16
    best, history, t0 = (9.0, -1), [], time.time()
    for epoch in range(1, epochs + 1):
        model.train()
        losses = []
        for _ in range(steps):
            xs, ys = [], []
            for _ in range(batch):
                if rng.random() < 0.5:
                    raw, labels = sample_real(train_real[rng.integers(0, len(train_real))], rng)
                else:
                    raw, labels = synthetic(clips, rng)
                xs.append(augment(prep(raw), rng))
                ys.append([index[g] for g in labels])
            lens = torch.tensor([len(x) for x in xs])
            T = int(lens.max())
            x = torch.zeros(len(xs), T, 144)
            for i, a in enumerate(xs):
                x[i, :len(a)] = torch.tensor(a)
            mask = torch.arange(T)[None] < lens[:, None]
            logits = model(x.to(device), mask.to(device))
            lp = torch.log_softmax(logits, -1).transpose(0, 1)
            target = torch.tensor([c for y in ys for c in y])
            loss = ctc(lp, target, lens, torch.tensor([len(y) for y in ys]))
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            losses.append(loss.item())
        sched.step()
        v = summarize(evaluate(model, kind, val, vocab, device))
        history.append(dict(epoch=epoch, loss=float(np.mean(losses)), val_wer=v["wer"]))
        if v["wer"] <= best[0]:
            best = (v["wer"], epoch)
            torch.save(model.state_dict(), out / "best.pt")
        eta = (time.time() - t0) / epoch * (epochs - epoch)
        print(f"  epoka {epoch:3d}/{epochs}  strata {np.mean(losses):6.3f}  WER walidacji {v['wer']:.2f}"
              f"  (najlepszy {best[0]:.2f} w ep. {best[1]})  zostało ~{eta / 60:.1f} min", flush=True)

    return finish(model, kind, variant, fold, out, best, history, test, vocab, device)


def finish(model, kind, variant, fold, out, best, history, test, vocab, device):
    prep = prep_full if kind == "transformer" else prep_causal
    model.load_state_dict(torch.load(out / "best.pt", map_location=device))
    result = dict(kind=kind, variant=variant, fold=fold, best_epoch=best[1], val_wer=best[0], history=history)
    for mode in ("offline", "kamera"):
        rows = evaluate(model, kind, test, vocab, device, mode)
        for r in rows:
            r["mode"] = mode
        result[mode] = {p: summarize([r for r in rows if r["protocol"] == p]) for p in ("P1", "P2")}
        (out / f"decisions-{mode}.json").write_text(json.dumps(rows, ensure_ascii=False, default=str))
        print(f"  test {mode}: " + ", ".join(f"{p} WER {s['wer']:.2f} ({s['correct']}/{s['glosses']})"
                                             for p, s in result[mode].items()), flush=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    # Przykładowe prawdopodobieństwa klatek (rysunek w raporcie): pierwsze nagranie testowe z każdego protokołu.
    examples = {}
    for p in ("P1", "P2"):
        it = next(i for i in test if i.stream.protocol == p)
        examples[p] = dict(video=it.stream.video_id, times=it.times.tolist(),
                           probs=np.exp(logprobs(model, prep(it.raw), device)).tolist(),
                           clips=it.stream.clips)
    (out / "examples.json").write_text(json.dumps(dict(vocab=vocab, examples=examples), ensure_ascii=False))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["transformer", "gru"], required=True)
    ap.add_argument("--variant", choices=["A", "B"], required=True)
    ap.add_argument("--fold", type=int)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--out", default=str(ROOT / "runs/ctc"))
    a = ap.parse_args()
    name = f"{a.model}-{a.variant}" + ("" if a.fold is None else f"-fold{a.fold}")
    train(a.model, a.variant, a.fold, Path(a.out) / name, a.epochs, a.device)


if __name__ == "__main__":
    main()
