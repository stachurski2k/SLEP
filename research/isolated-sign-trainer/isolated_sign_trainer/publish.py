"""Pakiet dla model-service: enkoder z jednego przebiegu + osadzenia wzorców z dowolnego zbioru.

Układ jak w src/model-service/storage:
    <dest>/encoder/best_encoder.pt
    <dest>/embeddings/train_embeddings.npz   (klucze: embeddings, labels, id_to_label, paths, label_names)
    <dest>/manifest.json                      (język, skąd pochodzi enkoder i słownik)
    <dest>/<język>.zip                        (te trzy pliki; do `upload` i `release`, patrz deploy.py)

Bez --index-data słownikiem są osadzenia treningowe przebiegu (jak dotąd). Z --index-data słownik
powstaje z nagrań innego zbioru, np. enkoder z ASL i słownik PJM, bez ponownego treningu; jak w dawnym
build_index_from_videos pomijane są sekwencje krótsze niż 8 klatek.
model-service buduje zawsze TransformerEncoder, więc innych enkoderów się nie publikuje.
"""
import os
import shutil
import time
from pathlib import Path

import numpy as np
import torch

from isolated_sign_trainer.deploy import write_package_zip
from isolated_sign_trainer.data import drop_short, fingerprint, list_samples, resolve_features
from isolated_sign_trainer.embeddings import atomic_np_savez, atomic_torch_save, checkpoint_model, load_encoder
from isolated_sign_trainer.evaluate import embed_samples
from isolated_sign_trainer.train import _checkpoint_path, write_json

MIN_INDEX_FRAMES = 8  # jak test_version/Recognition/build_faiss_db.py


def publish(encoder_run: str, dest: str, language: str, index_data: str | None = None) -> Path:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    checkpoint_path = _checkpoint_path(encoder_run)
    encoder, checkpoint = load_encoder(checkpoint_path, device)
    model = checkpoint_model(checkpoint)
    if model != "transformer":
        raise ValueError(f"model-service wczytuje tylko enkoder Transformer, a ten checkpoint to {model}.")
    if checkpoint["config"].get("preprocess_skip"):
        raise ValueError("Enkoder z ablacji przetwarzania wstępnego: model-service liczy pełne przetwarzanie.")

    dest = Path(dest)
    (dest / "encoder").mkdir(parents=True, exist_ok=True)
    (dest / "embeddings").mkdir(parents=True, exist_ok=True)
    embeddings_file = dest / "embeddings" / "train_embeddings.npz"

    if index_data is None:
        source_embeddings = checkpoint_path.parent / "train_embeddings.npz"
        if not source_embeddings.exists():
            source_embeddings = checkpoint_path.parent.parent / "embeddings" / "train_embeddings.npz"
        if not source_embeddings.exists():
            raise FileNotFoundError(f"Brak train_embeddings.npz obok {checkpoint_path}; podaj --index-data")
        if source_embeddings.resolve() != embeddings_file.resolve():
            shutil.copyfile(source_embeddings, embeddings_file)
        with np.load(source_embeddings, allow_pickle=True) as data:
            names = [str(n) for n in data["id_to_label"]]
        label_map = {name: idx for idx, name in enumerate(names)}
        index_info = {"source": str(source_embeddings), "kind": "training"}
    else:
        features_dir = resolve_features(index_data)
        samples = drop_short(list_samples(features_dir), MIN_INDEX_FRAMES)
        names = sorted({label for _, label in samples})
        label_map = {name: idx for idx, name in enumerate(names)}
        normalize = checkpoint["config"].get("normalize_embeddings", True)
        embeddings, labels = embed_samples(encoder, samples, label_map, device, normalize)
        atomic_np_savez(
            embeddings_file,
            embeddings=embeddings.astype(np.float32),
            labels=labels.astype(np.int64),
            paths=np.array([os.path.relpath(p, features_dir) for p, _ in samples]),
            label_names=np.array([label for _, label in samples]),
            id_to_label=np.array(names),
        )
        index_info = {"source": str(index_data), "kind": "custom", "data_fingerprint": fingerprint(samples),
                      "samples": len(samples), "classes": len(names)}

    # label_map w checkpoincie opisuje słownik, z którym enkoder jest publikowany.
    published = dict(checkpoint)
    published["label_map"] = label_map
    published["config"] = {**checkpoint["config"], "model": model}
    atomic_torch_save(published, dest / "encoder" / "best_encoder.pt")
    write_json(dest / "manifest.json", {
        "language": language,
        "encoder": str(checkpoint_path),
        "encoder_model": model,
        "index": index_info,
        "classes": sorted(label_map, key=label_map.get),
        "published_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    archive = write_package_zip(dest, language)
    print(f"Pakiet model-service ({language}): {dest} ({len(label_map)} glos), zip: {archive}")
    return dest
