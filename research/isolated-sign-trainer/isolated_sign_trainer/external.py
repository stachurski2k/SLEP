"""Walidacja na osobie spoza treningu: gotowy model na nagraniach nowej osoby, bez żadnego doboru na nich.

- Izolowane: każdy klip jest osadzany enkoderem i rozpoznawany metodą 1-NN w słowniku modelu (indeks FAISS
  z ``load_package``, jak w model-service). Słownik to osadzenia treningowe przebiegu albo słownik pakietu
  z ``publish --index-data`` (np. enkoder ASL ze słownikiem z klipów PJM).
- Ciągłe: nagrania przechodzą przez te same metody co w ``continuous-eval``, z parametrami ``all_data``
  z jego ``best_params.json`` (dobranymi na innych nagraniach, np. P1 i P2).
"""
import csv
import json
from collections import Counter
from pathlib import Path

import faiss
import numpy as np

from isolated_sign_trainer.continuous import (
    METHODS, Engine, _unpacked, _write_csv, make_stream, score_stream, summarize,
)
from isolated_sign_trainer.data import drop_short, fingerprint, list_samples, resolve_features
from isolated_sign_trainer.evaluate import embed_samples, mean_pair_distances
from isolated_sign_trainer.sequences import load_sequences
from isolated_sign_trainer.train import write_json

PROTOCOL = "zewnętrzna"


def nearest(index, db_labels, id_to_label, queries: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Glosa najbliższego wzorca i podobieństwo kosinusowe (jak wyszukiwanie w model-service)."""
    q = np.ascontiguousarray(queries, dtype=np.float32).copy()
    faiss.normalize_L2(q)
    scores, idx = index.search(q, 1)
    names = np.array([str(id_to_label[int(db_labels[i])]) for i in idx[:, 0]])
    return names, scores[:, 0]


def isolated_summary(rows: list[dict]) -> dict:
    total = Counter(r["true_label"] for r in rows)
    correct = Counter(r["true_label"] for r in rows if r["correct"])
    return dict(
        samples=len(rows),
        correct=sum(correct.values()),
        accuracy=sum(correct.values()) / len(rows) if rows else float("nan"),
        per_gloss={g: f"{correct[g]}/{total[g]}" for g in sorted(total)},
        errors=[f"{r['file']}: {r['true_label']} -> {r['predicted_label']}" for r in rows if not r["correct"]],
    )


def external_isolated(engine: Engine, data: str) -> tuple[list[dict], dict]:
    features_dir = resolve_features(data)
    samples = drop_short(list_samples(features_dir))
    label_map = {name: i for i, name in enumerate(sorted({label for _, label in samples}))}
    embeddings, labels = embed_samples(engine.bundle.model, samples, label_map, engine.device,
                                       engine.bundle.normalize_embeddings)
    names, scores = nearest(engine.index, engine.db_labels, engine.id_to_label, embeddings)
    rows = [dict(file=Path(path).name, true_label=label, predicted_label=str(pred), correct=str(pred) == label,
                 score=round(float(score), 4))
            for (path, label), pred, score in zip(samples, names, scores)]
    summary = isolated_summary(rows)
    summary["data_fingerprint"] = fingerprint(list_samples(features_dir))
    summary.update({f"all_{k}": v for k, v in mean_pair_distances(embeddings, labels).items()})
    return rows, summary


def external_continuous(engine: Engine, data: str, params_file: str, fps: float, compare_fps, methods,
                        params_fps: float | None = None):
    best = json.loads(Path(params_file).read_text())
    sequences = load_sequences(_unpacked(Path(data)))
    decision_rows, results = [], {}
    for rate in [fps] + [r for r in compare_fps if r != fps]:
        streams = sorted((make_stream(s, PROTOCOL, rate) for s in sequences), key=lambda s: s.video_id)
        for method in methods:
            key = f"{method}@{rate:g}"
            source = f"{method}@{params_fps or rate:g}"
            if source not in best:
                raise SystemExit(f"{params_file}: brak parametrów {source}; uruchom continuous-eval z tym tempem")
            params = best[source]["all_data"]
            rows = []
            for stream in streams:
                rows += score_stream(stream, engine.run(stream, method, params, rate))
            decision_rows += [dict(fps=rate, method=method, **r) for r in rows]
            results[key] = dict(params=params, **summarize(rows))
            s = results[key]
            print(f"  {rate:>4g} kl/s {method:<12} WER {s['wer']:.2f} (Z {s['substitutions']}, "
                  f"U {s['deletions']}, W {s['insertions']}), poprawne {s['correct']}/{s['glosses']}")
    return decision_rows, results, len(sequences)


def external_rest(engine: Engine, data: str, params_file: str, fps: float, compare_fps, methods,
                  params_fps: float | None = None):
    """Nagrania bez migania (spoczynek): klipy z eksportu są pomijane, każda decyzja jest fałszywa."""
    best = json.loads(Path(params_file).read_text())
    sequences = load_sequences(_unpacked(Path(data)))
    decision_rows, results = [], {}
    for rate in [fps] + [r for r in compare_fps if r != fps]:
        streams = sorted((make_stream(s, "spoczynek", rate) for s in sequences), key=lambda s: s.video_id)
        minutes = sum(float(s.times[-1] - s.times[0]) for s in streams) / 60
        for method in methods:
            key = f"{method}@{rate:g}"
            source = f"{method}@{params_fps or rate:g}"
            if source not in best:
                raise SystemExit(f"{params_file}: brak parametrów {source}; uruchom continuous-eval z tym tempem")
            params = best[source]["all_data"]
            per_recording = {}
            for stream in streams:
                decisions = engine.run(stream, method, params, rate)
                per_recording[stream.video_id] = len(decisions)
                decision_rows += [dict(fps=rate, method=method, video_id=stream.video_id, time_s=d.time_s,
                                       predicted_label=d.label, score=d.score, margin=d.margin) for d in decisions]
            total = sum(per_recording.values())
            results[key] = dict(params=params, decisions=total, minutes=round(minutes, 3),
                                per_minute=total / minutes if minutes else float("nan"), per_recording=per_recording)
            print(f"  {rate:>4g} kl/s {method:<12} fałszywe decyzje {total} ({results[key]['per_minute']:.1f}/min)")
    return decision_rows, results, len(sequences)


def external_eval(package: str, out: str, isolated: str | None = None, continuous: str | None = None,
                  params: str | None = None, fps: float = 12.5, compare_fps=(30.0,), methods=METHODS,
                  variant: str | None = None, rest: str | None = None, params_fps: float | None = None) -> dict:
    if not isolated and not continuous and not rest:
        raise SystemExit("Podaj --isolated, --continuous albo --rest")
    if (continuous or rest) and not params:
        raise SystemExit("--continuous i --rest wymagają --params (best_params.json z continuous-eval)")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    engine = Engine(Path(package))
    metrics = dict(kind="external", variant=variant or Path(package).name, package=str(package))

    if isolated:
        rows, summary = external_isolated(engine, isolated)
        with open(out / "isolated.csv", "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        # accuracy_mean i all_* jak w `evaluate`, żeby `compare` zestawiał średnią ± odchylenie po przebiegach.
        metrics.update(isolated=str(isolated), accuracy_mean=summary["accuracy"], **summary)
        print(f"Izolowane: {summary['correct']}/{summary['samples']} = {summary['accuracy']:.1%}")
        for error in summary["errors"]:
            print(f"  błąd {error}")

    if continuous:
        decision_rows, results, recordings = external_continuous(engine, continuous, params, fps, compare_fps,
                                                                 methods, params_fps)
        _write_csv(out / "continuous.csv", decision_rows)
        metrics.update(continuous=str(continuous), params_file=str(params), params_fps=params_fps,
                       recordings=recordings,
                       continuous_results=results)

    if rest:
        decision_rows, results, recordings = external_rest(engine, rest, params, fps, compare_fps, methods, params_fps)
        _write_csv(out / "rest.csv", decision_rows)
        metrics.update(rest=str(rest), params_file=str(params), rest_recordings=recordings, rest_results=results)

    write_json(out / "metrics.json", metrics)
    print(f"Wyniki: {out}")
    return metrics
