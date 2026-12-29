"""Zgodność z research/test_version i model-service: przeniesiony kod ma działać identycznie."""
import importlib.util
import sys
import types
import zipfile
from pathlib import Path

import numpy as np
import pytest

from isolated_sign_trainer import augmentation, distances, preprocessing, sampler
from isolated_sign_trainer.data import kfold_splits, list_samples, resolve_features
from isolated_sign_trainer.models import MODELS

ROOT = Path(__file__).resolve().parents[3]
TEST_VERSION = ROOT / "research" / "test_version"
MODEL_SERVICE = ROOT / "src" / "model-service"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _random_sequence(rng, frames=80):
    seq = rng.normal(0.5, 0.1, size=(frames, 144)).astype(np.float32)
    seq[rng.random(frames) < 0.2, 18:81] = np.nan       # brak lewej dłoni w części klatek
    seq[rng.random(frames) < 0.1, 81:144] = np.nan      # brak prawej dłoni
    seq[:5, :] = seq[5, :]                               # klatki statyczne na początku
    return seq


@pytest.mark.skipif(not (MODEL_SERVICE / "app" / "landmarks.py").exists(), reason="brak model-service")
def test_preprocess_matches_model_service():
    service = _load(MODEL_SERVICE / "app" / "landmarks.py", "service_landmarks")
    rng = np.random.default_rng(0)
    for _ in range(20):
        seq = _random_sequence(rng, frames=int(rng.integers(12, 150)))
        np.testing.assert_array_equal(preprocessing.preprocess(seq), service.preprocess(seq))


@pytest.mark.skipif(not TEST_VERSION.exists(), reason="brak research/test_version")
@pytest.mark.parametrize("ours, theirs", [
    (preprocessing, "DataProcessing/preprocessing.py"),
    (augmentation, "DataProcessing/augmentation.py"),
    (sampler, "TrainModel/balanced_sampler.py"),
    (distances, "TrainModel/emb_quality.py"),
])
def test_copied_modules_unchanged(ours, theirs):
    assert Path(ours.__file__).read_text() == (TEST_VERSION / theirs).read_text()


@pytest.mark.skipif(not TEST_VERSION.exists(), reason="brak research/test_version")
@pytest.mark.parametrize("name, theirs", [
    ("transformer", "Transformer_encoder.py"), ("lstm", "LSTM_encoder.py"), ("bilstm", "BiLSTM_encoder.py"),
    ("gru", "GRU_encoder.py"), ("bigru", "BiGRU_encoder.py"),
])
def test_models_unchanged(name, theirs):
    module = sys.modules[MODELS[name].__module__]
    assert Path(module.__file__).read_text() == (TEST_VERSION / "Models" / theirs).read_text()


def _write_features(root: Path, labels=("A", "B", "C"), per_label=10, width=144):
    rng = np.random.default_rng(1)
    for label in labels:
        (root / label).mkdir(parents=True)
        for i in range(per_label):
            np.save(root / label / f"{i}.npy", rng.normal(size=(30, width)).astype(np.float32))


def test_resolve_features_from_dc_training_zip(tmp_path):
    _write_features(tmp_path / "src" / "Features")
    archive = tmp_path / "dataset_1_export_2_training.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for f in (tmp_path / "src").rglob("*.npy"):
            z.write(f, f.relative_to(tmp_path / "src"))
    features = resolve_features(archive, cache_dir=tmp_path / "cache")
    assert features.name == "Features"
    assert len(list_samples(features)) == 30


def test_resolve_features_rejects_raw_export(tmp_path):
    _write_features(tmp_path / "raw", width=225)
    with pytest.raises(ValueError, match="sequences"):
        resolve_features(tmp_path / "raw")


def test_kfold_splits_are_stratified_and_disjoint(tmp_path):
    _write_features(tmp_path / "f")
    samples = list_samples(tmp_path / "f")
    splits, label_map = kfold_splits(samples, folds=5, seed=42)
    seen = []
    for train, val in splits:
        assert not set(train) & set(val)
        assert sorted({label for _, label in val}) == ["A", "B", "C"]
        seen += val
    assert sorted(seen) == sorted(samples)
    assert label_map == {"A": 0, "B": 1, "C": 2}


OLD_CHECKPOINTS = {name: TEST_VERSION / "Models" / f"{cls}Encoder_Checkpoints" / "best_encoder.pt"
                   for name, cls in [("transformer", "Transformer"), ("lstm", "LSTM"), ("bilstm", "BiLSTM"),
                                     ("gru", "GRU"), ("bigru", "BiGRU")]}


@pytest.mark.parametrize("name", list(OLD_CHECKPOINTS))
def test_model_inferred_from_old_checkpoint(name):
    if not OLD_CHECKPOINTS[name].exists():
        pytest.skip("brak starego checkpointu")
    from isolated_sign_trainer.embeddings import load_encoder
    model, checkpoint = load_encoder(OLD_CHECKPOINTS[name], "cpu")
    assert type(model) is MODELS[name]


def test_publish_rejects_non_transformer(tmp_path):
    if not OLD_CHECKPOINTS["lstm"].exists():
        pytest.skip("brak starego checkpointu")
    from isolated_sign_trainer.publish import publish
    with pytest.raises(ValueError, match="Transformer"):
        publish(str(OLD_CHECKPOINTS["lstm"]), str(tmp_path / "pkg"), "pjm")


def test_compare_groups_by_variant_and_rejects_mixing(tmp_path):
    import json
    from isolated_sign_trainer.compare import compare
    base = {"val_loss": 1.0, "val_d_pos": 0.5, "val_d_neg": 1.0, "val_margin": 0.5, "best_epoch": 10}
    runs = []
    for i, (variant, acc) in enumerate([("transformer", 0.9), ("transformer", 0.8), ("lstm", 0.7)]):
        run = tmp_path / "runs" / "seed42" / f"fold{i}"   # wspólny katalog nadrzędny nie może łączyć grup
        run.mkdir(parents=True)
        (run / "metrics.json").write_text(json.dumps({**base, "variant": variant, "val_accuracy": acc}))
        runs.append(run)
    rows = compare(runs, tmp_path / "out")
    assert [(r["group"], r["runs"]) for r in rows] == [("Transformer", 2), ("LSTM", 1)]
    evaluation = tmp_path / "eval"
    evaluation.mkdir()
    (evaluation / "metrics.json").write_text(json.dumps({"variant": "x", "accuracy_mean": 0.5}))
    with pytest.raises(ValueError, match="mieszaj"):
        compare(runs + [evaluation], tmp_path / "out2")


def test_run_dir_is_not_overwritten_by_default(tmp_path):
    from isolated_sign_trainer.train import prepare_run_dir
    (tmp_path / "metrics.json").write_text("{}")
    with pytest.raises(FileExistsError):
        prepare_run_dir(tmp_path, overwrite=False)
    prepare_run_dir(tmp_path, overwrite=True)
    assert not (tmp_path / "metrics.json").exists()
