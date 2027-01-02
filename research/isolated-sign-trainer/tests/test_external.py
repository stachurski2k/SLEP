"""Walidacja na osobie spoza treningu i stały podział przy kilku ziarnach treningu."""
import numpy as np

from isolated_sign_trainer import cli
from isolated_sign_trainer.data import kfold_splits, list_samples
from isolated_sign_trainer.external import isolated_summary, nearest
from isolated_sign_trainer.recognition import build_faiss_index


def test_nearest_uses_cosine_similarity_of_the_dictionary():
    dictionary = np.array([[1, 0], [0, 1], [10, 1]], dtype=np.float32)
    index = build_faiss_index(dictionary)
    names, scores = nearest(index, np.array([0, 1, 1]), np.array(["dzień", "dobry"]),
                            np.array([[5, 0.1], [0.1, 3]], dtype=np.float32))
    assert list(names) == ["dzień", "dobry"]
    assert scores[0] > 0.99 and scores[1] > 0.99


def test_isolated_summary_counts_per_gloss_and_lists_errors():
    rows = [dict(file="a.npy", true_label="do", predicted_label="do", correct=True),
            dict(file="b.npy", true_label="do", predicted_label="przepraszam", correct=False),
            dict(file="c.npy", true_label="dobry", predicted_label="dobry", correct=True)]
    s = isolated_summary(rows)
    assert (s["samples"], s["correct"]) == (3, 2)
    assert s["per_gloss"] == {"do": "1/2", "dobry": "1/1"}
    assert s["errors"] == ["b.npy: do -> przepraszam"]


def _dataset(tmp_path):
    for gloss in ("do", "dobry"):
        (tmp_path / gloss).mkdir(parents=True)
        for i in range(6):
            np.save(tmp_path / gloss / f"{i}.npy", np.zeros((20, 144), dtype=np.float32))
    return tmp_path


def _captured_runs(monkeypatch, argv):
    calls = []
    monkeypatch.setattr("isolated_sign_trainer.train.train", lambda config, split=None: calls.append((config, split)))
    cli.main(argv)
    return calls


def test_split_seed_keeps_folds_fixed_across_training_seeds(tmp_path, monkeypatch):
    data = _dataset(tmp_path / "data")
    calls = _captured_runs(monkeypatch, ["train", "--data", str(data), "--out", str(tmp_path / "runs"),
                                         "--seeds", "43", "44", "--split-seed", "42", "--folds", "3"])
    assert [c.seed for c, _ in calls] == [43] * 3 + [44] * 3
    expected, _ = kfold_splits(list_samples(data), folds=3, seed=42)
    for fold in range(3):
        for seed_offset in (0, 3):
            train_paths, val_paths, _ = calls[seed_offset + fold][1]
            assert (train_paths, val_paths) == expected[fold]


def test_without_split_seed_the_training_seed_sets_the_split(tmp_path, monkeypatch):
    data = _dataset(tmp_path / "data")
    calls = _captured_runs(monkeypatch, ["train", "--data", str(data), "--out", str(tmp_path / "runs"),
                                         "--seeds", "43", "--folds", "3"])
    expected, _ = kfold_splits(list_samples(data), folds=3, seed=43)
    assert [c[1][:2] for c in calls] == expected
    single = _captured_runs(monkeypatch, ["train", "--data", str(data), "--out", str(tmp_path / "one"),
                                          "--seeds", "43", "--split-seed", "42"])
    assert single[-1][0].split_seed == 42
