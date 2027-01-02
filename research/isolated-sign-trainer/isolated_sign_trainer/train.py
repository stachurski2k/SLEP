"""Trening enkodera (uczenie metryki).

Pętla treningowa, strata, sampler, EMA, harmonogram i wybór najlepszej epoki są przeniesione bez zmian
z research/test_version/TrainModel/train.py. Zmiany:
- konfiguracja jest w ``TrainConfig`` (domyślne wartości = stałe z test_version), a nie w stałych modułu;
- każdy przebieg zapisuje się do własnego katalogu, z config.json, split.json i metrics.json;
- można podać gotowy podział (walidacja krzyżowa) i wagi startowe (dostrajanie, np. ASL -> PJM);
- waga straty rekonstrukcji i współczynnik uczenia są parametrami (domyślnie jak w test_version).

``train(config)`` jest jedynym wejściem; woła je CLI, a w przyszłości zadanie treningu w data-collection.
"""
import json
import os
import random
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")  # wymagane przez deterministyczne algorytmy CUDA

import numpy as np
import torch
import torch.nn.functional as F
from pytorch_metric_learning import losses
from torch.optim.swa_utils import AveragedModel
from torch.utils.data import DataLoader

from isolated_sign_trainer.augmentation import SequenceAugmentor
from isolated_sign_trainer.data import (
    GestureDataset,
    build_splits,
    drop_short,
    fingerprint,
    list_samples,
    resolve_features,
)
from isolated_sign_trainer.distances import embedding_distances
from isolated_sign_trainer.embeddings import (
    EarlyStopping,
    atomic_np_savez,
    atomic_torch_save,
    evaluate_knn,
    export_model_state,
    load_encoder,
    save_embeddings,
)
from isolated_sign_trainer.models import model_class
from isolated_sign_trainer.sampler import BalancedBatchSampler


@dataclass
class TrainConfig:
    data: str                               # katalog <glosa>/*.npy, katalog z Features/ albo zip z DC
    out: str                                # katalog przebiegu
    model: str = "transformer"
    seed: int = 42
    # Ziarno podziału 80/20 (domyślnie = seed). Stałe przy kilku ziarnach: zmienia się tylko losowość treningu.
    split_seed: int | None = None
    # MODEL
    input_dim: int = 144
    hidden_dim: int = 256
    num_layers: int = 2
    dropout: float = 0.3
    # TRAINING
    epochs: int = 250
    val_ratio: float = 0.2
    normalize_embeddings: bool = True
    rec_weight: float = 0.25                # waga MSE rekonstrukcji w złożonej stracie
    # LOSS
    ms_alpha: float = 2.0
    ms_beta: float = 50.0
    ms_base: float = 0.5
    # SAMPLER (batch = P*K)
    p_train: int = 20
    k_train: int = 4
    p_val: int = 20
    k_val: int = 4
    # OPTIMIZER / SCHEDULER
    learning_rate: float = 3e-4
    min_lr: float = 1e-6
    scheduler_t0: int = 30
    scheduler_t_mult: int = 2
    # EMA
    ema_decay: float = 0.98
    ema_start_epoch: int = 30
    # EARLY STOPPING
    early_stop_patience: int = 50
    early_stop_delta: float = 0.002
    # AUGMENTATION
    aug_noise_std: float = 0.01
    aug_stretch_range: tuple = (0.9, 1.1)
    aug_warp_prob: float = 0.4
    aug_warp_std: float = 0.05
    aug_scale_range: tuple = (0.95, 1.05)
    aug_mirror_prob: float = 0.5
    aug_dropout_prob: float = 0.03
    augment: bool = True
    # ABLACJA (domyślnie jak w test_version): strata "multi_similarity" albo "softmax" (warstwa liniowa
    # i entropia krzyżowa na osadzeniu), pominięte kroki przetwarzania wstępnego (data.PREPROCESS_STEPS)
    loss: str = "multi_similarity"
    preprocess_skip: tuple = ()
    # DOSTRAJANIE: katalog przebiegu albo plik checkpointu z wagami startowymi
    init: str | None = None
    # Nazwa wariantu w tabelach `compare` (domyślnie model, z dopiskiem przy dostrajaniu)
    variant: str | None = None
    # Etykiety zapisywane w config.json i metrics.json (np. numer podziału walidacji krzyżowej)
    tags: dict = field(default_factory=dict)
    # Nadpisanie istniejącego katalogu przebiegu
    overwrite: bool = False


class SoftmaxHead(torch.nn.Module):
    """Ablacja: klasyfikator liniowy na osadzeniu (przed normalizacją) i entropia krzyżowa zamiast
    straty Multi-Similarity. Enkoder, osadzenie i ocena 1-NN pozostają te same."""

    def __init__(self, embedding_dim: int, classes: int):
        super().__init__()
        self.fc = torch.nn.Linear(embedding_dim, classes)

    def forward(self, embedding, labels):
        return F.cross_entropy(self.fc(embedding), labels)


@torch.no_grad()
def softmax_accuracy(model, head, loader, device) -> float:
    """Accuracy klasyfikatora softmax (argmax), dla porównania z 1-NN na tych samych osadzeniach."""
    module = head.module if isinstance(head, AveragedModel) else head
    correct = total = 0
    for seq, labels in loader:
        embedding, _ = model(seq.to(device))
        correct += (module.fc(embedding).argmax(1).cpu() == labels).sum().item()
        total += len(labels)
    return correct / max(total, 1)


def _git_commit() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=Path(__file__).parent, text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return None


def _checkpoint_path(run_or_file: str | Path) -> Path:
    """Katalog przebiegu, pakiet z `publish` (encoder/best_encoder.pt) albo sam plik checkpointu."""
    path = Path(run_or_file)
    if path.is_dir():
        packaged = path / "encoder" / "best_encoder.pt"
        return packaged if packaged.exists() else path / "best_encoder.pt"
    return path


RUN_FILES = ["config.json", "split.json", "best_encoder.pt", "training_logs.npz", "train_embeddings.npz",
             "val_embeddings.npz", "metrics.json"]


def prepare_run_dir(run_dir: Path, overwrite: bool) -> None:
    """Nie miesza wyników dwóch przebiegów w jednym katalogu."""
    existing = [name for name in RUN_FILES + ["figures"] if (run_dir / name).exists()]
    if existing and not overwrite:
        raise FileExistsError(f"{run_dir} zawiera już wyniki ({', '.join(existing)}); użyj --overwrite albo innego --out")
    for name in existing:
        target = run_dir / name
        shutil.rmtree(target) if target.is_dir() else target.unlink()
    run_dir.mkdir(parents=True, exist_ok=True)


def seed_worker(worker_id):
    worker_seed = torch.initial_seed() % 2**32
    np.random.seed(worker_seed)
    random.seed(worker_seed)


def _json_default(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value))


def write_json(path: Path, payload) -> None:
    Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default) + "\n")


def train(config: TrainConfig, split=None) -> dict:
    """Trenuje jeden przebieg. ``split`` = (train_paths, val_paths, label_map) zastępuje losowy podział."""
    SEED = config.seed
    np.random.seed(SEED)
    random.seed(SEED)
    torch.manual_seed(SEED)
    torch.cuda.manual_seed_all(SEED)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    torch.use_deterministic_algorithms(True)

    DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model_encoder = model_class(config.model)

    run_dir = Path(config.out)
    prepare_run_dir(run_dir, config.overwrite)
    best_encoder_file     = run_dir / "best_encoder.pt"
    train_embeddings_file = run_dir / "train_embeddings.npz"
    val_embeddings_file   = run_dir / "val_embeddings.npz"
    training_logs_file    = run_dir / "training_logs.npz"

    # ── DATA ─────────────────────────────────────────────────────────────
    features_dir = resolve_features(config.data)
    if split is None:
        train_paths, val_paths, label_map = build_splits(
            str(features_dir), val_ratio=config.val_ratio,
            seed=SEED if config.split_seed is None else config.split_seed,
        )
    else:
        train_paths, val_paths, label_map = split
    train_paths, val_paths = drop_short(train_paths), drop_short(val_paths)

    write_json(run_dir / "config.json", {
        **asdict(config),
        "features_dir": str(features_dir),
        "data_fingerprint": fingerprint(list_samples(features_dir)),
        "git_commit": _git_commit(),
        "device": str(DEVICE),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    write_json(run_dir / "split.json", {
        "label_map": label_map,
        "train": [[os.path.relpath(p, features_dir), label] for p, label in train_paths],
        "val": [[os.path.relpath(p, features_dir), label] for p, label in val_paths],
    })

    augmentor = SequenceAugmentor(
        noise_std     = config.aug_noise_std,
        stretch_range = tuple(config.aug_stretch_range),
        warp_prob     = config.aug_warp_prob,
        warp_std      = config.aug_warp_std,
        scale_range   = tuple(config.aug_scale_range),
        mirror_prob   = config.aug_mirror_prob,
        dropout_prob  = config.aug_dropout_prob,
    ) if config.augment else None

    skip = tuple(config.preprocess_skip)
    train_ds      = GestureDataset(train_paths, label_map, augmentor=augmentor, preprocess_skip=skip)
    val_ds        = GestureDataset(val_paths, label_map, preprocess_skip=skip)
    train_eval_ds = GestureDataset(train_paths, label_map, preprocess_skip=skip)

    # P nie może przekraczać liczby glos (np. PJM ma 7 glos, a domyślne P=20).
    p_train = min(config.p_train, len(set(train_ds.labels)))
    p_val = min(config.p_val, len(set(val_ds.labels)))
    train_sampler = BalancedBatchSampler(train_ds.labels, P=p_train, K=config.k_train)
    val_sampler   = BalancedBatchSampler(val_ds.labels,   P=p_val,   K=config.k_val)

    g = torch.Generator()
    g.manual_seed(SEED)
    pin = DEVICE.type == "cuda"

    train_loader = DataLoader(
        train_ds, batch_sampler=train_sampler, num_workers=0, pin_memory=pin, worker_init_fn=seed_worker, generator=g
    )
    val_loader = DataLoader(
        val_ds, batch_sampler=val_sampler, num_workers=0, pin_memory=pin, worker_init_fn=seed_worker, generator=g
    )
    train_eval_loader = DataLoader(
        train_eval_ds, batch_size=64, shuffle=False, num_workers=0, pin_memory=pin, worker_init_fn=seed_worker, generator=g
    )
    val_eval_loader = DataLoader(
        val_ds, batch_size=64, shuffle=False, num_workers=0, pin_memory=pin, worker_init_fn=seed_worker, generator=g
    )

    # ── MODEL ─────────────────────────────────────────────────────────────
    model = model_encoder(config.input_dim, config.hidden_dim, config.num_layers, config.dropout).to(DEVICE)
    if config.init:
        init_model, init_checkpoint = load_encoder(_checkpoint_path(config.init), DEVICE, model=config.model)
        model.load_state_dict(init_model.state_dict())
        print(f"Wagi startowe: {_checkpoint_path(config.init)}")
    criterion = losses.MultiSimilarityLoss(alpha=config.ms_alpha, beta=config.ms_beta, base=config.ms_base)
    head = ema_head = None
    if config.loss == "softmax":
        head = SoftmaxHead(model.embedding_head[-1].out_features, len(label_map)).to(DEVICE)
        optimizer = torch.optim.Adam([*model.parameters(), *head.parameters()], lr=config.learning_rate)
        ema_head = AveragedModel(head, multi_avg_fn=torch.optim.swa_utils.get_ema_multi_avg_fn(config.ema_decay))
    elif config.loss == "multi_similarity":
        optimizer = torch.optim.Adam(model.parameters(), lr=config.learning_rate)
    else:
        raise ValueError(f"Nieznana strata: {config.loss}")
    ema_model = AveragedModel(
        model, multi_avg_fn=torch.optim.swa_utils.get_ema_multi_avg_fn(config.ema_decay)
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingWarmRestarts(
        optimizer, T_0=config.scheduler_t0, T_mult=config.scheduler_t_mult, eta_min=config.min_lr
    )
    early_stopping = EarlyStopping(patience=config.early_stop_patience, min_delta=config.early_stop_delta)

    print("-" * 90)
    print(f"Model: {model_encoder.__name__}  hidden={config.hidden_dim}  layers={config.num_layers}  "
          f"dropout={config.dropout}  device={DEVICE}  seed={SEED}")
    print(f"Data: {features_dir}  train={len(train_ds)}  val={len(val_ds)}  classes={len(label_map)}")
    print(f"Batch: train P={p_train} x K={config.k_train}, val P={p_val} x K={config.k_val}")
    print("-" * 90)

    # ── LOGS VARIABLES ─────────────────────────────────────────────
    best_val_accuracy  = 0.0
    best_val_loss      = float("inf")
    best_epoch         = 0
    train_loss_history = []
    val_loss_history   = []
    val_acc_history    = []
    train_dists_history = []
    val_dists_history = []
    best_train_dists = {"d_pos": float("nan"), "d_neg": float("nan"), "diff": float("nan")}
    best_val_dists = {"d_pos": float("nan"), "d_neg": float("nan"), "diff": float("nan")}
    lr_history = []

    best_prediction = np.array([], dtype=np.int64)
    best_labels = np.array([], dtype=np.int64)
    best_softmax_accuracy = float("nan")
    started = time.time()

    for epoch in range(1, config.epochs + 1):

        # ── TRAINING LOOP ─────────────────────────────────────────────────
        model.train()
        train_loss    = 0.0
        train_batches = 0

        for seq, labels in train_loader:
            seq    = seq.to(DEVICE)
            labels = labels.to(DEVICE)

            embedding, reconstructed = model(seq)

            embeddings = F.normalize(embedding, dim=1)

            loss_ms = head(embedding, labels) if head is not None else criterion(embeddings, labels)
            rec_loss = F.mse_loss(reconstructed, seq)

            loss = loss_ms + config.rec_weight * rec_loss

            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()

            if epoch >= config.ema_start_epoch:
                ema_model.update_parameters(model)
                if ema_head is not None:
                    ema_head.update_parameters(head)

            train_loss    += loss.item()
            train_batches += 1

        train_loss /= max(train_batches, 1)

        # ── VALIDATION LOOP ───────────────────────────────────────────────
        current_eval_model = ema_model if epoch >= config.ema_start_epoch else model
        current_eval_model.eval()
        current_head = (ema_head if epoch >= config.ema_start_epoch else head) if head is not None else None
        if current_head is not None:
            current_head.eval()

        val_loss    = 0.0
        val_batches = 0

        with torch.no_grad():
            for seq, labels in val_loader:
                seq    = seq.to(DEVICE)
                labels = labels.to(DEVICE)

                embedding, reconstructed = current_eval_model(seq)
                if current_head is not None:
                    loss_ms = current_head(embedding, labels)
                embedding = F.normalize(embedding, p=2, dim=1)
                if current_head is None:
                    loss_ms = criterion(embedding, labels)
                rec_loss = F.mse_loss(reconstructed, seq)
                loss = loss_ms + config.rec_weight * rec_loss

                val_loss += loss.item()
                val_batches += 1

        val_loss /= max(val_batches, 1)

        # ── KNN EVALUATION ────────────────────────────────────────────────
        val_accuracy, val_labels, val_prediction = evaluate_knn(
            current_eval_model, train_eval_loader, val_eval_loader,
            DEVICE, normalize=config.normalize_embeddings
        )

        scheduler.step()
        lr = optimizer.param_groups[0]["lr"]
        lr_history.append(lr)

        is_best = (
            val_accuracy > best_val_accuracy or
            (val_accuracy == best_val_accuracy and val_loss < best_val_loss)
        )

        train_loss_history.append(train_loss)
        val_loss_history.append(val_loss)
        val_acc_history.append(val_accuracy)

        # ── SAVE BEST MODEL ───────────────────────────────────────────────
        saved = ""

        if is_best:
            best_val_accuracy = val_accuracy
            best_val_loss = val_loss
            best_epoch = epoch
            best_labels = val_labels.copy()
            best_prediction = val_prediction.copy()
            if current_head is not None:
                best_softmax_accuracy = softmax_accuracy(current_eval_model, current_head, val_eval_loader, DEVICE)
            model_state, model_state_source = export_model_state(current_eval_model)

            checkpoint = {
                "model_state": model_state,
                "label_map": label_map,
                "train_embeddings": str(train_embeddings_file),
                "val_embeddings": str(val_embeddings_file),
                "model_state_source": model_state_source,
                "config": {
                    "model": config.model,
                    "input_dim": config.input_dim,
                    "hidden_dim": config.hidden_dim,
                    "num_layers": config.num_layers,
                    "dropout": config.dropout,
                    "normalize_embeddings": config.normalize_embeddings,
                    **({"preprocess_skip": list(skip)} if skip else {}),
                },
                "metadata": {
                    "optimizer": "Adam",
                    "scheduler": "CosineAnnealingWarmRestarts",
                    "lr": config.learning_rate,
                    "min_lr": config.min_lr,
                    "loss": "MultiSimilarityLoss" if head is None else "CrossEntropy (softmax)",
                    "alpha": config.ms_alpha,
                    "beta": config.ms_beta,
                    "base": config.ms_base,
                    "rec_weight": config.rec_weight,
                    "p_train": p_train,
                    "k_train": config.k_train,
                    "p_val": p_val,
                    "k_val": config.k_val,
                    "selection_metric": "val_1nn_accuracy",
                    "val_acc": val_accuracy,
                    "val_loss": val_loss,
                    "best_epoch": best_epoch,
                    "seed": SEED,
                    "init": config.init,
                },
            }

            atomic_torch_save(checkpoint, best_encoder_file)
            saved = "  <- best"

        # ── EMBEDDING DISTANCES  ─────────────────────────────────────────────
        with torch.no_grad():
            train_dists = embedding_distances(current_eval_model, train_eval_loader, DEVICE)
            val_dists   = embedding_distances(current_eval_model, val_eval_loader,   DEVICE)

            train_dists_history.append([train_dists["d_pos"], train_dists["d_neg"], train_dists["diff"]])
            val_dists_history.append([val_dists["d_pos"], val_dists["d_neg"], val_dists["diff"]])

        if is_best:
            best_train_dists = train_dists.copy()
            best_val_dists   = val_dists.copy()

        # ── SAVE LOGS ───────────────────────────────────────────────────
        atomic_np_savez(
            training_logs_file,
            epochs = np.arange(1, len(train_loss_history) + 1),
            train_loss = np.array(train_loss_history, dtype=np.float32),
            val_loss = np.array(val_loss_history, dtype=np.float32),
            val_acc = np.array(val_acc_history, dtype=np.float32),
            lr = np.array(lr_history, dtype=np.float32),
            train_dists = np.array(train_dists_history, dtype=np.float32),
            val_dists = np.array(val_dists_history, dtype=np.float32),
            best_train_dists = np.array([best_train_dists["d_pos"], best_train_dists["d_neg"], best_train_dists["diff"]], dtype=np.float32),
            best_val_dists = np.array([best_val_dists["d_pos"], best_val_dists["d_neg"], best_val_dists["diff"]], dtype=np.float32),
            best_epoch = np.array(best_epoch, dtype=np.int32),
            best_val_loss = np.array(best_val_loss, dtype=np.float32),
            best_val_accuracy = np.array(best_val_accuracy, dtype=np.float32),
            best_prediction = np.array(best_prediction),
            best_labels = np.array(best_labels),
        )

        print(
            f"Epoch {epoch:3d} | train: {train_loss:.4f} | val: {val_loss:.4f} | "
            f"lr: {lr:.2e} | val_acc: {val_accuracy:.2%}{saved}"
        )

        if early_stopping.step(val_accuracy, is_best=is_best):
            print(f"Early stopping at epoch {epoch}")
            break

    # ── ARTEFAKTY NAJLEPSZEJ EPOKI ───────────────────────────────────────
    best_model, _ = load_encoder(best_encoder_file, DEVICE, model=config.model)
    save_embeddings(best_model, train_eval_ds, train_paths, label_map, DEVICE, train_embeddings_file,
                    normalize=config.normalize_embeddings)
    save_embeddings(best_model, val_ds, val_paths, label_map, DEVICE, val_embeddings_file,
                    normalize=config.normalize_embeddings)

    metrics = {
        "kind": "train",
        "variant": config.variant or (f"{config.model} (dostrajanie)" if config.init else config.model),
        "model": config.model,
        "seed": SEED,
        "best_epoch": int(best_epoch),
        "epochs_run": len(train_loss_history),
        "val_accuracy": float(best_val_accuracy),
        "val_loss": float(best_val_loss),
        "train_loss": float(train_loss_history[best_epoch - 1]) if best_epoch else float("nan"),
        "train_d_pos": float(best_train_dists["d_pos"]),
        "train_d_neg": float(best_train_dists["d_neg"]),
        "val_d_pos": float(best_val_dists["d_pos"]),
        "val_d_neg": float(best_val_dists["d_neg"]),
        "val_margin": float(best_val_dists["diff"]),
        "train_size": len(train_ds),
        "val_size": len(val_ds),
        "classes": len(label_map),
        "loss": config.loss,
        "preprocess_skip": list(skip),
        **({"val_softmax_accuracy": best_softmax_accuracy} if head is not None else {}),
        "seconds": round(time.time() - started, 1),
        **{f"tag_{k}": v for k, v in config.tags.items()},
    }
    write_json(run_dir / "metrics.json", metrics)
    print(f"Best epoch {best_epoch}: val_acc={best_val_accuracy:.2%}  -> {run_dir}")
    return metrics
