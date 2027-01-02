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


# ── ablacja i metody bazowe ───────────────────────────────────────────────────────────────────

import pytest  # noqa: E402

from isolated_sign_trainer.baseline import knn_baselines  # noqa: E402
from isolated_sign_trainer.data import preprocess_ablation  # noqa: E402
from isolated_sign_trainer.preprocessing import (  # noqa: E402
    Savitzky_Golay_filter, hands_activity, interpolate_position, preprocess, remove_static_frames,
    resample_sequence,
)


def _moving_sequence(frames=40, seed=0):
    rng = np.random.default_rng(seed)
    return np.cumsum(rng.normal(0, 0.02, (frames, 144)), axis=0).astype(np.float32) + 0.5


def test_ablation_without_skips_is_the_original_preprocessing():
    seq = _moving_sequence()
    assert np.array_equal(preprocess_ablation(seq), preprocess(seq))
    manual = resample_sequence(Savitzky_Golay_filter(remove_static_frames(interpolate_position(hands_activity(seq)))),
                               60)
    assert np.allclose(preprocess_ablation(seq, ("normalization",)), manual)
    assert preprocess_ablation(seq, ("normalization", "temporal_filter")).shape == (60, 144)
    with pytest.raises(ValueError):
        preprocess_ablation(seq, ("mirror",))


def test_knn_baselines_on_separable_classes():
    x = np.concatenate([np.zeros((4, 60, 144)), np.ones((4, 60, 144))]).astype(np.float32)
    y = np.array([0] * 4 + [1] * 4)
    assert knn_baselines(x, y, x + 0.1, y) == {"sequence": 1.0, "time_mean": 1.0}


def test_softmax_ablation_trains_and_reports_both_accuracies(tmp_path):
    from isolated_sign_trainer.train import TrainConfig, train

    data = tmp_path / "data"
    for g, gloss in enumerate(("do", "dobry")):
        (data / gloss).mkdir(parents=True)
        for i in range(6):
            np.save(data / gloss / f"{i}.npy", _moving_sequence(seed=10 * g + i) + g)
    metrics = train(TrainConfig(data=str(data), out=str(tmp_path / "run"), epochs=2, loss="softmax",
                                preprocess_skip=("normalization",), p_train=2, k_train=2, p_val=2, k_val=1))
    assert metrics["loss"] == "softmax" and metrics["preprocess_skip"] == ["normalization"]
    assert 0.0 <= metrics["val_softmax_accuracy"] <= 1.0


# ── walidacja leave-one-group-out (osoba migająca poza treningiem) ───────────────────────────

import json  # noqa: E402

from isolated_sign_trainer.data import group_splits  # noqa: E402


def test_group_splits_leave_one_signer_out(tmp_path):
    data = tmp_path / "data"
    for gloss in ("do", "dobry"):
        (data / gloss).mkdir(parents=True)
        for vid in (16, 60, 133, 140):
            np.save(data / gloss / f"{vid}_{vid + 1}.npy", np.zeros((20, 144), dtype=np.float32))
    groups = tmp_path / "groups.json"
    groups.write_text(json.dumps({"B": [[55, 59], [133, 136]], "A": [[16, 54]], "C": [[60, 132], [137, 141]]}))
    splits, label_map, names = group_splits(list_samples(data), groups)
    assert names == ["A", "B", "C"] and label_map == {"do": 0, "dobry": 1}
    val_ids = [sorted({int(p.split("/")[-1].split("_")[0]) for p, _ in val}) for _, val in splits]
    assert val_ids == [[16], [133], [60, 140]]
    for train_part, val in splits:
        assert not set(train_part) & set(val) and len(train_part) + len(val) == 8
    groups.write_text(json.dumps({"A": [[16, 54]]}))
    with pytest.raises(ValueError):
        group_splits(list_samples(data), groups)


def test_train_with_groups_tags_each_fold(tmp_path, monkeypatch):
    data = tmp_path / "data"
    for gloss in ("do", "dobry"):
        (data / gloss).mkdir(parents=True)
        for vid in (1, 2, 3):
            np.save(data / gloss / f"{vid}_0.npy", np.zeros((20, 144), dtype=np.float32))
    groups = tmp_path / "g.json"
    groups.write_text(json.dumps({"X": [[1, 1]], "Y": [[2, 3]]}))
    calls = _captured_runs(monkeypatch, ["train", "--data", str(data), "--out", str(tmp_path / "r"),
                                         "--groups", str(groups)])
    assert [c.tags for c, _ in calls] == [{"fold": 0, "folds": 2, "group": "X"},
                                          {"fold": 1, "folds": 2, "group": "Y"}]


# ── dopisywanie glos bez treningu ─────────────────────────────────────────────────────────────

from isolated_sign_trainer.new_glosses import growth_curves  # noqa: E402


def test_growth_curves_track_old_and_added_glosses():
    # dwie glosy z treningu (0, 1) i dwie nowe (2, 3), osadzenia idealnie rozdzielne
    labels = np.array([0, 0, 1, 1, 2, 2, 3, 3])
    embeddings = np.eye(4, dtype=np.float32)[labels]
    paths = [f"{i}.npy" for i in range(8)]
    index_of = {p: i for i, p in enumerate(paths)}
    train_part, val_part = [(paths[0], "a"), (paths[2], "b")], [(paths[1], "a"), (paths[3], "b")]
    folds = [([(paths[4], "c"), (paths[6], "d")], [(paths[5], "c"), (paths[7], "d")])]
    old, new, everything = growth_curves(embeddings, labels, index_of, train_part, val_part, folds,
                                         np.array([2, 3]), orders=2, rng=np.random.default_rng(0))
    assert old.shape == (2, 3) and np.isnan(new[:, 0]).all()
    assert (old == 1).all() and (new[:, 1:] == 1).all() and (everything == 1).all()
