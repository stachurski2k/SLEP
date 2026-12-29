"""Ocena rozpoznawania ciągłego na nagraniach z eksportu ``sequences`` (kilka glos pod rząd).

Strumień punktów z nagrania jest przerzedzany do zadanego tempa (domyślnie 12,5 klatki/s jak w teście z kamerą)
i przechodzi klatka po klatce przez te same klasy co w teście z kamerą (``GestureSegmenter``,
``SlidingWindowRecognizer``) oraz przez ``MotionSegmenter``. Decyzje są wyrównywane z glosami z anotacji
(odległość edycyjna), co daje WER (zamiany, usunięcia, wstawienia) i czas każdej decyzji względem klipu.

Parametry metod są w sekundach i przeliczane na klatki dla tempa strumienia (``frames``). Parametry z rozdziału 6
(w klatkach) są punktem odniesienia. Dobór parametrów to walidacja krzyżowa po sekwencjach: ta sama sekwencja glos
we wszystkich protokołach jest w tym samym fałdzie, a każde nagranie jest oceniane parametrami dobranymi na drugim
fałdzie (najmniejszy WER łącznie dla wszystkich protokołów).

Wynik enkodera zależy tylko od zawartości bufora, a bufory obu metod to ciągłe odcinki strumienia, więc wynik
jest zapamiętywany dla (nagranie, tempo, pierwsza klatka, ostatnia klatka) i dzielony między ustawieniami siatki.
"""
import csv
import itertools
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch

from isolated_sign_trainer.data import DEFAULT_CACHE
from isolated_sign_trainer.recognition import (
    SEGMENTER_PARAMS,
    SLIDING_PARAMS,
    TARGET_LEN,
    GestureSegmenter,
    MotionSegmenter,
    PhaseGatedWindowRecognizer,
    SigningPhase,
    SlidingWindowRecognizer,
    load_package,
)
from isolated_sign_trainer.sequences import Sequence, load_sequences, to_training_features

METHODS = ("segmentacja", "ruch", "okno", "faza")
TIME_TOLERANCE_S = 0.5

# Siatki w sekundach. Pozostałe parametry: wartości z rozdziału 6 przeliczone na sekundy przy 12,5 klatki/s.
GRIDS = {
    "segmentacja": dict(activity_start_s=[0.24], activity_end_s=[0.24, 0.4, 0.8], min_gesture_s=[0.3, 0.6],
                        max_gesture_s=[6.0]),
    "ruch": dict(activity_start_s=[0.16], activity_end_s=[0.24], still_speed=[0.2, 0.35, 0.5],
                 still_s=[0.16, 0.32], min_gesture_s=[0.3, 0.6], max_gesture_s=[6.0]),
    "okno": dict(window_s=[0.4, 0.8, 1.2, 1.6], step_s=[0.08, 0.16, 0.32], votes=["2/3", "3/4"],
                 min_score=[0.6, 0.75, 0.85], activity_end_s=[0.24], cooldown_s=[0.24]),
    # Okno z ustawieniem wybranym dla model-service, oceniane tylko w fazie migania (siatka dotyczy fazy;
    # rest_level 99 = bez linii spoczynku).
    "faza": dict(window_s=[1.2], step_s=[0.16], votes=["3/4"], min_score=[0.85], activity_end_s=[0.24],
                 cooldown_s=[0.24], open_speed=[0.2, 0.3, 0.5], still_speed=[0.1, 0.2],
                 close_s=[0.4, 0.8, 1.2], rest_level=[0.6, 0.8, 1.0, 99.0]),
}


@dataclass
class Decision:
    time_s: float
    label: str
    score: float
    margin: float


def frames(seconds: float, fps: float, minimum: int = 1) -> int:
    """Czas w sekundach jako liczba klatek strumienia o tempie fps (co najmniej ``minimum``)."""
    return max(minimum, int(round(seconds * fps)))


def recognizer_kwargs(method: str, params: dict, fps: float) -> dict:
    """Argumenty klasy rozpoznawania dla ustawienia w sekundach; ``params["frames"]`` to parametry w klatkach."""
    if "frames" in params:
        return dict(params["frames"])
    if method == "segmentacja":
        return dict(activity_start_frames=frames(params["activity_start_s"], fps),
                    activity_end_frames=frames(params["activity_end_s"], fps),
                    min_gesture_frames=frames(params["min_gesture_s"], fps),
                    max_buffer_frames=frames(params["max_gesture_s"], fps), target_len=TARGET_LEN)
    if method == "ruch":
        return dict(activity_start_frames=frames(params["activity_start_s"], fps),
                    activity_end_frames=frames(params["activity_end_s"], fps),
                    still_speed=params["still_speed"], still_frames=frames(params["still_s"], fps),
                    min_gesture_frames=frames(params["min_gesture_s"], fps),
                    max_buffer_frames=frames(params["max_gesture_s"], fps), fps=fps, target_len=TARGET_LEN)
    if method == "faza":
        kwargs = recognizer_kwargs("okno", params, fps)
        kwargs["phase"] = SigningPhase(fps=fps, open_speed=params["open_speed"], still_speed=params["still_speed"],
                                       close_frames=frames(params["close_s"], fps), rest_level=params["rest_level"],
                                       open_frames=frames(0.16, fps))
        return kwargs
    required, window = (int(v) for v in params["votes"].split("/"))
    base = {k: v for k, v in SLIDING_PARAMS.items()}
    base.update(window_frames=frames(params["window_s"], fps, minimum=2),
                step_frames=frames(params["step_s"], fps), stability_window=window, required_votes=required,
                switch_required_votes=window, min_score=params["min_score"],
                activity_end_frames=frames(params["activity_end_s"], fps),
                cooldown_frames=frames(params["cooldown_s"], fps))
    return base


BASELINE = {  # rozdział 6: parametry w klatkach, bez względu na tempo strumienia
    "segmentacja": {"frames": SEGMENTER_PARAMS},
    "okno": {"frames": SLIDING_PARAMS},
}


def grid(method: str) -> list[dict]:
    keys = list(GRIDS[method])
    return [dict(zip(keys, values)) for values in itertools.product(*(GRIDS[method][k] for k in keys))]


def describe(params: dict) -> str:
    if "frames" in params:
        return "rozdział 6 (klatki)"
    return ", ".join(f"{k}={v}" for k, v in params.items())


# ── strumień ────────────────────────────────────────────────────────────────────────────────


@dataclass
class Stream:
    video_id: int
    protocol: str
    sequence_key: tuple
    features: np.ndarray  # [klatki x 144]
    hands: np.ndarray     # [klatki] czy widać którąś dłoń
    times: np.ndarray     # [klatki] sekundy
    clips: list[dict]


def resample_indices(times: np.ndarray, fps: float) -> np.ndarray:
    """Klatki strumienia o tempie fps: w chwili t ostatnia klatka nagrania wyświetlona do t (jak kamera na żywo).
    Przy tempie bliskim tempu nagrania (lub wyższym) zostają wszystkie klatki."""
    native = (len(times) - 1) / (times[-1] - times[0]) if len(times) > 1 else fps
    if fps >= native * 0.95:
        return np.arange(len(times))
    grid_times = np.arange(times[0], times[-1] + 1e-9, 1.0 / fps)
    return np.searchsorted(times, grid_times, side="right") - 1


def make_stream(sequence: Sequence, protocol: str, fps: float) -> Stream:
    if sequence.timestamps is None:
        raise ValueError(f"Nagranie {sequence.video_id} nie ma czasów klatek")
    idx = resample_indices(sequence.timestamps, fps)
    features = to_training_features(sequence.landmarks[idx])
    hands = ~np.isnan(features[:, 18:144]).all(axis=1)
    return Stream(sequence.video_id, protocol, tuple(c["gloss"] for c in sequence.clips), features, hands,
                  sequence.timestamps[idx], sequence.clips)


class Engine:
    """Pakiet modelu i pamięć wyników enkodera dla odcinków strumienia."""

    def __init__(self, package: Path, device: str | None = None):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.bundle, self.index, self.db_labels, self.id_to_label, self.index_kind = load_package(package, self.device)
        self.cache: dict = {}

    def run(self, stream: Stream, method: str, params: dict, fps: float) -> list[Decision]:
        common = dict(encoder_bundle=self.bundle, faiss_index=self.index, train_labels=self.db_labels,
                      id_to_label=self.id_to_label, device=self.device)
        kwargs = recognizer_kwargs(method, params, fps)
        if method == "segmentacja":
            recognizer = GestureSegmenter(**common, **kwargs)
        elif method == "ruch":
            recognizer = MotionSegmenter(**common, **kwargs)
        elif method == "faza":
            recognizer = PhaseGatedWindowRecognizer(**common, **kwargs, is_custom_database=self.index_kind == "custom")
        else:
            recognizer = SlidingWindowRecognizer(**common, **kwargs, is_custom_database=self.index_kind == "custom")

        position = {"i": 0}
        # Pamiętany jest sam wynik enkodera (metoda ENCODE_METHOD), a nie decyzja bramki fazy migania.
        encode_method = getattr(recognizer, "ENCODE_METHOD", "_recognize")
        recognize = getattr(recognizer, encode_method)

        def cached(sequence):
            end = position["i"]
            key = (stream.video_id, fps, end - len(sequence) + 1, end)
            if key not in self.cache:
                self.cache[key] = recognize(sequence)
            return self.cache[key]

        setattr(recognizer, encode_method, cached)
        decisions = []
        for i, (feature_vector, hand) in enumerate(zip(stream.features, stream.hands)):
            position["i"] = i
            result = recognizer.update(feature_vector, bool(hand))
            if result is not None:
                decisions.append(Decision(float(stream.times[i]), result.label, result.score, result.margin))
        return decisions


# ── wyrównanie i miary ──────────────────────────────────────────────────────────────────────


def align(reference: list[str], hypothesis: list[str], near=None) -> list[tuple[int | None, int | None]]:
    """Wyrównanie o najmniejszej odległości edycyjnej: pary (indeks glosy, indeks decyzji); None to usunięcie
    albo wstawienie. Spośród wyrównań o tej samej liczbie edycji wybierane jest to, które paruje najmniej decyzji
    z glosą, przy której nie zapadły (``near(i, j)``: decyzja j w czasie klipu i); dalej zgodność i zamiana
    przed usunięciem i wstawieniem."""
    n, m = len(reference), len(hypothesis)
    near = near or (lambda i, j: True)
    big = (10**9, 10**9)
    cost = [[big] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = (0, 0)
    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 and j == 0:
                continue
            options = []
            if i > 0 and j > 0:
                e, f = cost[i - 1][j - 1]
                options.append((e + (reference[i - 1] != hypothesis[j - 1]), f + (not near(i - 1, j - 1))))
            if i > 0:
                e, f = cost[i - 1][j]
                options.append((e + 1, f))
            if j > 0:
                e, f = cost[i][j - 1]
                options.append((e + 1, f))
            cost[i][j] = min(options)
    pairs, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0:
            e, f = cost[i - 1][j - 1]
            if cost[i][j] == (e + (reference[i - 1] != hypothesis[j - 1]), f + (not near(i - 1, j - 1))):
                pairs.append((i - 1, j - 1))
                i, j = i - 1, j - 1
                continue
        if i > 0 and cost[i][j] == (cost[i - 1][j][0] + 1, cost[i - 1][j][1]):
            pairs.append((i - 1, None))
            i -= 1
        else:
            pairs.append((None, j - 1))
            j -= 1
    return pairs[::-1]


def _in_time(clip: dict, time_s: float) -> bool:
    return clip["start_s"] - TIME_TOLERANCE_S <= time_s <= clip["end_s"] + TIME_TOLERANCE_S


def score_stream(stream: Stream, decisions: list[Decision]) -> list[dict]:
    """Wiersze wyniku: jeden na glosę z anotacji (zgodność, zamiana, usunięcie) i jeden na wstawienie."""
    reference = [c["gloss"] for c in stream.clips]
    rows = []
    near = lambda i, j: _in_time(stream.clips[i], decisions[j].time_s)  # noqa: E731
    for ref, hyp in align(reference, [d.label for d in decisions], near):
        clip = stream.clips[ref] if ref is not None else None
        decision = decisions[hyp] if hyp is not None else None
        if decision is None:
            op = "usunięcie"
        elif clip is None:
            op = "wstawienie"
        else:
            op = "zgodność" if decision.label == clip["gloss"] else "zamiana"
        row = dict(video_id=stream.video_id, protocol=stream.protocol, op=op,
                   true_label=clip["gloss"] if clip else "", predicted_label=decision.label if decision else "",
                   clip_start_s=clip["start_s"] if clip else "", clip_end_s=clip["end_s"] if clip else "",
                   time_s=decision.time_s if decision else "", score=decision.score if decision else "",
                   margin=decision.margin if decision else "")
        if decision is not None:
            row["in_clip"] = any(_in_time(c, decision.time_s) for c in stream.clips)
            if clip is not None:
                row["delay_s"] = decision.time_s - clip["start_s"]
                row["in_time"] = _in_time(clip, decision.time_s)
        rows.append(row)
    return rows


def summarize(rows: list[dict]) -> dict:
    ops = [r["op"] for r in rows]
    n = sum(op != "wstawienie" for op in ops)
    counts = {op: ops.count(op) for op in ("zgodność", "zamiana", "usunięcie", "wstawienie")}
    errors = counts["zamiana"] + counts["usunięcie"] + counts["wstawienie"]
    correct = [r for r in rows if r["op"] == "zgodność"]
    wrong = [r for r in rows if r["op"] in ("zamiana", "wstawienie")]
    decided = correct + wrong

    def mean(values):
        return float(np.mean(values)) if values else float("nan")

    return dict(glosses=n, correct=counts["zgodność"], substitutions=counts["zamiana"],
                deletions=counts["usunięcie"], insertions=counts["wstawienie"],
                wer=errors / n if n else float("nan"), accuracy=counts["zgodność"] / n if n else float("nan"),
                correct_in_time=sum(bool(r.get("in_time")) for r in correct),
                mean_score=mean([r["score"] for r in decided]), mean_margin=mean([r["margin"] for r in decided]),
                median_delay_s=float(np.median([r["delay_s"] for r in correct])) if correct else float("nan"))


# ── dobór parametrów i całość ───────────────────────────────────────────────────────────────


def folds_of(streams: list[Stream], folds: int = 2) -> dict:
    """Fałd każdej sekwencji glos: kolejne sekwencje (w kolejności pierwszego nagrania) na zmianę."""
    order = []
    for stream in sorted(streams, key=lambda s: s.video_id):
        if stream.sequence_key not in order:
            order.append(stream.sequence_key)
    return {key: i % folds for i, key in enumerate(order)}


def evaluate(engine: Engine, streams: list[Stream], method: str, params: dict, fps: float) -> list[dict]:
    rows = []
    for stream in streams:
        rows += score_stream(stream, engine.run(stream, method, params, fps))
    return rows


def continuous_eval(package: str, data: dict[str, str], out: str, fps: float = 12.5, compare_fps=(30.0,),
                    methods=METHODS, folds: int = 2) -> Path:
    """data: protokół -> zip eksportu sequences (albo katalog). Zapisuje grid.csv, decisions.csv, summary.csv
    i best_params.json w ``out``."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    engine = Engine(Path(package))
    sequences = {protocol: load_sequences(_unpacked(Path(path))) for protocol, path in data.items()}
    rates = [fps] + [r for r in compare_fps if r != fps]
    streams = {rate: [make_stream(seq, protocol, rate) for protocol, seqs in sequences.items() for seq in seqs]
               for rate in rates}
    fold_of = folds_of(streams[fps], folds)
    print(f"{sum(len(s) for s in sequences.values())} nagrań, {len(fold_of)} sekwencji glos, {folds} fałdy; "
          f"model {package} ({engine.device})")

    grid_rows, decision_rows, summary_rows, best = [], [], [], {}
    for rate in rates:
        for method in methods:
            settings = grid(method)
            per_setting = []
            for k, params in enumerate(settings):
                rows = evaluate(engine, streams[rate], method, params, rate)
                per_setting.append(rows)
                for fold in range(folds):
                    fold_rows = [r for r in rows if fold_of[_key(streams[rate], r["video_id"])] == fold]
                    grid_rows.append(dict(fps=rate, method=method, setting=k, params=json.dumps(params),
                                          fold=fold, **summarize(fold_rows)))
            # Walidacja krzyżowa: fałd testowy oceniany ustawieniem najlepszym na pozostałych fałdach.
            tuned_rows, chosen = [], []
            for fold in range(folds):
                def train_wer(k):
                    rows = [r for r in per_setting[k] if fold_of[_key(streams[rate], r["video_id"])] != fold]
                    s = summarize(rows)
                    return (s["wer"], s["median_delay_s"])
                k_best = min(range(len(settings)), key=train_wer)
                chosen.append(settings[k_best])
                tuned_rows += [r for r in per_setting[k_best] if fold_of[_key(streams[rate], r["video_id"])] == fold]
            k_all = min(range(len(settings)), key=lambda k: (summarize(per_setting[k])["wer"],
                                                             summarize(per_setting[k])["median_delay_s"]))
            best[f"{method}@{rate:g}"] = dict(cross_validation=chosen, all_data=settings[k_all],
                                              all_data_summary=summarize(per_setting[k_all]))
            variants = [("dobrane", tuned_rows, " | ".join(describe(p) for p in chosen))]
            if method in BASELINE:
                variants.append(("rozdział 6", evaluate(engine, streams[rate], method, BASELINE[method], rate),
                                 describe(BASELINE[method])))
            for variant, rows, params_text in variants:
                for r in rows:
                    decision_rows.append(dict(fps=rate, method=method, variant=variant,
                                              fold=fold_of[_key(streams[rate], r["video_id"])], **r))
                for protocol in data:
                    s = summarize([r for r in rows if r["protocol"] == protocol])
                    summary_rows.append(dict(fps=rate, method=method, variant=variant, protocol=protocol,
                                             params=params_text, **s))
                    print(f"  {rate:>4g} kl/s {method:<12} {variant:<10} {protocol:<6} WER {s['wer']:.2f} "
                          f"(Z {s['substitutions']}, U {s['deletions']}, W {s['insertions']}), "
                          f"poprawne {s['correct']}/{s['glosses']}")

    _write_csv(out / "grid.csv", grid_rows)
    _write_csv(out / "decisions.csv", decision_rows)
    _write_csv(out / "summary.csv", summary_rows)
    (out / "best_params.json").write_text(json.dumps(best, indent=2, ensure_ascii=False))
    (out / "config.json").write_text(json.dumps(dict(package=str(package), data=data, fps=fps, compare_fps=rates[1:],
                                                     folds=folds, grids=GRIDS, tolerance_s=TIME_TOLERANCE_S,
                                                     baseline={k: v["frames"] for k, v in BASELINE.items()}),
                                                indent=2, ensure_ascii=False))
    print(f"Wyniki: {out}")
    return out


def _key(streams: list[Stream], video_id: int) -> tuple:
    return next(s.sequence_key for s in streams if s.video_id == video_id)


def _unpacked(path: Path) -> Path:
    """Katalog z ``sequences/`` dla zipa eksportu (rozpakowanie do data/cache, jak przy treningu)."""
    if path.is_dir():
        return path
    import hashlib
    import shutil
    import zipfile

    target = DEFAULT_CACHE / f"{path.stem}-{hashlib.sha256(path.read_bytes()).hexdigest()[:10]}"
    if not target.exists():
        tmp = target.with_name(target.name + ".tmp")
        if tmp.exists():
            shutil.rmtree(tmp)
        with zipfile.ZipFile(path) as archive:
            archive.extractall(tmp)
        tmp.rename(target)
    return target


def _write_csv(path: Path, rows: list[dict]):
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
