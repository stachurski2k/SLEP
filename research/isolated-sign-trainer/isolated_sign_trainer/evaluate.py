"""Ocena enkodera na dowolnym zbiorze, bez treningu (np. enkoder z ASL, nagrania PJM).

Enkoder jest stały, a „indeks” (nagrania wzorcowe) pochodzi z ocenianego zbioru: w każdym podziale
walidacji krzyżowej część nagrań jest wzorcami, a reszta zapytaniami rozpoznawanymi metodą 1-NN.
To ten sam mechanizm co w model-service, gdzie nowy słownik powstaje z osadzeń nagrań wzorcowych.
"""
import os
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

import json

from isolated_sign_trainer.data import (
    GestureDataset, drop_short, fingerprint, group_splits, kfold_splits, list_samples, resolve_features,
)
from isolated_sign_trainer.embeddings import (
    atomic_np_savez, checkpoint_model, eval_loader, get_embeddings, knn_predict, load_encoder,
)
from isolated_sign_trainer.train import _checkpoint_path, write_json


def embed_samples(encoder, samples, label_map, device, normalize=True):
    dataset = GestureDataset(samples, label_map)
    embeddings, _, labels = get_embeddings(encoder, eval_loader(dataset, device), device, normalize=normalize)
    return embeddings, labels


def mean_pair_distances(embeddings: np.ndarray, labels: np.ndarray) -> dict:
    """Średnia odległość euklidesowa par tej samej glosy i par różnych glos (po normalizacji L2)."""
    emb = torch.from_numpy(embeddings)
    emb = F.normalize(emb, p=2, dim=1)
    dist = torch.cdist(emb, emb)
    lab = torch.from_numpy(labels)
    same = lab[:, None] == lab[None, :]
    eye = torch.eye(len(lab), dtype=torch.bool)
    d_pos = dist[same & ~eye].mean().item()
    d_neg = dist[~same].mean().item()
    return {"d_pos": d_pos, "d_neg": d_neg, "diff": d_neg - d_pos}


def _training_fingerprint(checkpoint_path: Path) -> str | None:
    config_file = checkpoint_path.parent / "config.json"
    if config_file.exists():
        return json.loads(config_file.read_text()).get("data_fingerprint")
    return None


def evaluate(encoder_run: str, data: str, out: str, folds: int = 5, seed: int = 42,
             variant: str | None = None, groups: str | None = None) -> dict:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    checkpoint_path = _checkpoint_path(encoder_run)
    encoder, checkpoint = load_encoder(checkpoint_path, device)
    normalize = checkpoint["config"].get("normalize_embeddings", True)

    features_dir = resolve_features(data)
    samples = drop_short(list_samples(features_dir))
    data_fingerprint = fingerprint(list_samples(features_dir))
    same_data = _training_fingerprint(checkpoint_path) == data_fingerprint
    if same_data:
        print("UWAGA: enkoder był trenowany na tym samym zbiorze; wynik nie mierzy przenoszenia na nowe dane.")
    if groups:
        splits, label_map, group_names = group_splits(samples, groups)
        folds = len(splits)
    else:
        splits, label_map = kfold_splits(samples, folds=folds, seed=seed)
        group_names = None
    id_to_label = np.array(sorted(label_map, key=label_map.get))

    # Enkoder się nie zmienia, więc osadzenia liczymy raz dla całego zbioru.
    embeddings, labels = embed_samples(encoder, samples, label_map, device, normalize)
    index_of = {path: i for i, (path, _) in enumerate(samples)}

    predictions = np.full(len(samples), -1)
    fold_of = np.full(len(samples), -1)
    fold_acc = []
    for fold, (reference, query) in enumerate(splits):
        ref_idx = np.array([index_of[p] for p, _ in reference])
        qry_idx = np.array([index_of[p] for p, _ in query])
        pred = knn_predict(embeddings[ref_idx], labels[ref_idx], embeddings[qry_idx])
        predictions[qry_idx] = pred
        fold_of[qry_idx] = fold
        fold_acc.append(float((pred == labels[qry_idx]).mean()))

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    atomic_np_savez(
        out / "embeddings.npz",
        embeddings=embeddings.astype(np.float32),
        labels=labels.astype(np.int64),
        predictions=predictions.astype(np.int64),
        folds=fold_of.astype(np.int64),
        paths=np.array([os.path.relpath(p, features_dir) for p, _ in samples]),
        id_to_label=id_to_label,
    )
    model = checkpoint_model(checkpoint)
    metrics = {
        "kind": "evaluate",
        "variant": variant or f"{model}: {checkpoint_path.parent.parent.name}/{checkpoint_path.parent.name}",
        "encoder": str(checkpoint_path),
        "encoder_model": model,
        "trained_on_same_data": same_data,
        "data": str(data),
        "data_fingerprint": data_fingerprint,
        "folds": folds,
        "seed": seed,
        "samples": len(samples),
        "classes": len(label_map),
        "fold_accuracy": fold_acc,
        **({"fold_groups": group_names} if group_names else {}),
        "accuracy_mean": float(np.mean(fold_acc)),
        "accuracy_std": float(np.std(fold_acc, ddof=1)) if folds > 1 else 0.0,
        "accuracy_pooled": float((predictions == labels).mean()),
        **{f"all_{k}": v for k, v in mean_pair_distances(embeddings, labels).items()},
    }
    write_json(out / "metrics.json", metrics)
    print(f"1-NN: {metrics['accuracy_mean']:.2%} ± {metrics['accuracy_std']:.2%} ({folds} podziałów) -> {out}")
    return metrics


def shots_curve(encoder_run: str, data: str, out: str, shots=(1, 2, 3, 5, 10, 20), repeats: int = 20,
                folds: int = 5, seed: int = 42) -> dict:
    """Accuracy 1-NN w zależności od liczby nagrań wzorcowych na glosę (enkoder bez treningu).

    W każdym podziale walidacji krzyżowej zapytaniami są nagrania części walidacyjnej, a wzorce losuje
    się ``repeats`` razy z części treningowej: po ``k`` nagrań każdej glosy. Odpowiada to pytaniu, ile
    nagrań trzeba dodać do słownika, żeby nowa glosa była rozpoznawana.
    """
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    checkpoint_path = _checkpoint_path(encoder_run)
    encoder, checkpoint = load_encoder(checkpoint_path, device)
    normalize = checkpoint["config"].get("normalize_embeddings", True)
    features_dir = resolve_features(data)
    samples = drop_short(list_samples(features_dir))
    splits, label_map = kfold_splits(samples, folds=folds, seed=seed)
    embeddings, labels = embed_samples(encoder, samples, label_map, device, normalize)
    index_of = {path: i for i, (path, _) in enumerate(samples)}
    rng = np.random.default_rng(seed)

    results = {}
    for k in shots:
        accuracies = []
        for reference, query in splits:
            ref_idx = np.array([index_of[p] for p, _ in reference])
            qry_idx = np.array([index_of[p] for p, _ in query])
            per_label = {lab: ref_idx[labels[ref_idx] == lab] for lab in np.unique(labels)}
            if any(len(v) < k for v in per_label.values()):
                continue
            for _ in range(repeats):
                chosen = np.concatenate([rng.choice(v, size=k, replace=False) for v in per_label.values()])
                pred = knn_predict(embeddings[chosen], labels[chosen], embeddings[qry_idx])
                accuracies.append(float((pred == labels[qry_idx]).mean()))
        if accuracies:
            results[str(k)] = {"mean": float(np.mean(accuracies)), "std": float(np.std(accuracies, ddof=1)),
                               "trials": len(accuracies)}
            print(f"k={k:3d}: {np.mean(accuracies):.2%} ± {np.std(accuracies, ddof=1):.2%}")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    payload = {"encoder": str(checkpoint_path), "data": str(data), "folds": folds, "repeats": repeats,
               "seed": seed, "shots": results}
    write_json(out / "shots.json", payload)
    return payload
