"""Osadzenia, ocena 1-NN i zapis plików.

``get_embeddings``, ``save_embeddings``, ``evaluate_knn``, ``EarlyStopping`` i ``export_model_state``
są przeniesione bez zmian z research/test_version/TrainModel/train_utils.py. Pliki ``*_embeddings.npz``
mają te same klucze co w test_version, bo czyta je model-service (``embeddings``, ``labels``,
``id_to_label``).
"""
import os
import tempfile
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import accuracy_score
from sklearn.neighbors import KNeighborsClassifier
from torch.optim.swa_utils import AveragedModel
from torch.utils.data import DataLoader

from isolated_sign_trainer.models import model_class


class EarlyStopping:
    def __init__(self, patience=15, min_delta=0.001):
        self.patience   = patience
        self.min_delta  = min_delta
        self.best_acc   = 0.0
        self.counter    = 0
        self.should_stop = False

    def step(self, val_acc, is_best=False):
        if val_acc > self.best_acc + self.min_delta or is_best:
            self.best_acc = max(self.best_acc, val_acc)
            self.counter  = 0
        else:
            self.counter += 1
            if self.counter == self.patience:
                self.should_stop = True
        return self.should_stop


def _atomic(path, write):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    os.close(fd)
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def atomic_torch_save(payload, path):
    _atomic(path, lambda tmp: torch.save(payload, tmp))


def atomic_np_savez(path, **arrays):
    def write(tmp):
        with open(tmp, "wb") as file:
            np.savez(file, **arrays)
    _atomic(path, write)


def get_embeddings(model, loader, device, normalize=True):
    model.eval()

    all_embeddings = []
    all_seq = []
    all_labels = []

    with torch.no_grad():
        for seq, labels in loader:
            seq = seq.to(device)

            embedding, reconstructed = model(seq)

            if normalize:
                embedding = F.normalize(embedding, p=2, dim=1)

            all_embeddings.append(embedding.cpu().numpy())
            all_seq.append(reconstructed.cpu().numpy())
            all_labels.append(labels.numpy())

    return np.concatenate(all_embeddings), np.concatenate(all_seq), np.concatenate(all_labels)


def eval_loader(dataset, device):
    return DataLoader(dataset, batch_size=64, shuffle=False, num_workers=0,
                      pin_memory=str(device).startswith("cuda"))


def save_embeddings(model, dataset, paths_with_labels, label_map, device, save_path, normalize=True):
    embeddings, sequence, labels = get_embeddings(model, eval_loader(dataset, device), device, normalize=normalize)
    paths = np.array([path for path, _ in paths_with_labels])
    label_names = np.array([label for _, label in paths_with_labels])
    id_to_label = np.array(
        [label for label, _ in sorted(label_map.items(), key=lambda item: item[1])]
    )

    atomic_np_savez(
        save_path,
        embeddings=embeddings.astype(np.float32),
        sequence=sequence.astype(np.float32),
        labels=labels.astype(np.int64),
        paths=paths,
        label_names=label_names,
        id_to_label=id_to_label,
    )


def knn_predict(reference_embeddings, reference_labels, query_embeddings):
    knn = KNeighborsClassifier(n_neighbors=1, metric="euclidean")
    knn.fit(reference_embeddings, reference_labels)
    return knn.predict(query_embeddings)


def evaluate_knn(model, train_eval_loader, val_eval_loader, device, normalize=True):
    train_embeddings, _, train_labels = get_embeddings(model, train_eval_loader, device, normalize=normalize)
    val_embeddings, _, val_labels = get_embeddings(model, val_eval_loader, device, normalize=normalize)

    predictions = knn_predict(train_embeddings, train_labels, val_embeddings)
    accuracy = accuracy_score(val_labels, predictions)

    return accuracy, val_labels, predictions


def export_model_state(eval_model):
    if isinstance(eval_model, AveragedModel):
        return eval_model.module.state_dict(), "ema"
    return eval_model.state_dict(), "raw"


def infer_model(state: dict) -> str:
    """Rodzaj enkodera z nazw wag (checkpointy z test_version nie zapisują nazwy modelu)."""
    keys = set(state)
    if any(k.startswith("transformer.") for k in keys):
        return "transformer"
    for rnn in ("lstm", "gru"):
        if f"{rnn}.weight_ih_l0" in keys:
            return f"bi{rnn}" if f"{rnn}.weight_ih_l0_reverse" in keys else rnn
    raise ValueError("Nie rozpoznano rodzaju enkodera w checkpoincie")


def checkpoint_model(checkpoint: dict) -> str:
    return checkpoint["config"].get("model") or infer_model(checkpoint["model_state"])


def load_encoder(checkpoint_path, device, model: str | None = None):
    """Wczytuje enkoder z checkpointu (formatu test_version i tego pakietu)."""
    checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=False)
    config = checkpoint["config"]
    name = model or checkpoint_model(checkpoint)
    encoder = model_class(name)(
        config["input_dim"], config["hidden_dim"], config["num_layers"], config["dropout"]
    ).to(device)
    encoder.load_state_dict(checkpoint["model_state"])
    encoder.eval()
    return encoder, checkpoint
