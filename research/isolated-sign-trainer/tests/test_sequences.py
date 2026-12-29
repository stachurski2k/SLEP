"""Eksport sequences z data-collection: klipy wycięte z nagrań jak w dawnym eksporcie training."""
import json
import zipfile

import numpy as np

from isolated_sign_trainer.data import list_samples, resolve_features
from isolated_sign_trainer.sequences import load_sequences, to_training_features


def test_training_features_take_the_upper_body_and_both_hands():
    landmarks = np.arange(2 * 225, dtype=np.float32).reshape(2, 225) + 1
    features = to_training_features(landmarks)

    assert features.shape == (2, 144) and features.dtype == np.float32
    # Punkty pozy 11–16 (barki, łokcie, nadgarstki), potem lewa i prawa dłoń.
    np.testing.assert_array_equal(features[:, :18], landmarks[:, 33:51])
    np.testing.assert_array_equal(features[:, 18:], landmarks[:, 99:])


def test_training_features_mark_missing_points_as_nan():
    landmarks = np.full((2, 225), 0.5, dtype=np.float32)
    landmarks[0, 162:] = np.nan  # brak detekcji (obecne pliki)
    landmarks[1, 99:162] = 0  # brak detekcji (dawne pliki holistic)
    features = to_training_features(landmarks)

    assert np.isnan(features[0, 81:]).all() and not np.isnan(features[0, :81]).any()
    assert np.isnan(features[1, 18:81]).all() and not np.isnan(features[1, 81:]).any()


def _write_export(path, landmarks):
    clips = [
        {"clip_id": 4, "gloss": "dzień", "start_frame": 2, "end_frame": 5, "start_s": 0.2, "end_s": 0.5},
        {"clip_id": 5, "gloss": "dobry", "start_frame": 7, "end_frame": 9, "start_s": 0.7, "end_s": 0.9},
    ]
    with zipfile.ZipFile(path, "w") as z:
        for name, array in (("landmarks", landmarks), ("timestamps", np.arange(10) / 10)):
            with z.open(f"sequences/12/{name}.npy", "w") as f:
                np.save(f, array)
        z.writestr("sequences/12/clips.json", json.dumps(
            {"video_id": 12, "video_name": "v", "frame_count": 10, "fps": 10.0, "clips": clips}))


def test_sequences_export_gives_the_clips_of_the_former_training_export(tmp_path):
    landmarks = np.random.default_rng(0).normal(size=(10, 225)).astype(np.float32)
    archive = tmp_path / "dataset_1_export_3_sequences.zip"
    _write_export(archive, landmarks)

    features = resolve_features(archive, cache_dir=tmp_path / "cache")

    assert [(p.split("/")[-2:], label) for p, label in list_samples(features)] == [
        (["dobry", "12_5.npy"], "dobry"), (["dzień", "12_4.npy"], "dzień"),
    ]
    # Klatka końcowa należy do klipu.
    np.testing.assert_array_equal(np.load(features / "dzień" / "12_4.npy"), to_training_features(landmarks[2:6]))


def test_load_sequences_keeps_the_whole_recording(tmp_path):
    landmarks = np.zeros((10, 225), dtype=np.float32)
    archive = tmp_path / "export.zip"
    _write_export(archive, landmarks)
    with zipfile.ZipFile(archive) as z:
        z.extractall(tmp_path / "x")

    [sequence] = load_sequences(tmp_path / "x")

    assert sequence.video_id == 12 and sequence.landmarks.shape == (10, 225)
    assert sequence.timestamps.tolist() == (np.arange(10) / 10).tolist()
    assert [c["gloss"] for c in sequence.clips] == ["dzień", "dobry"]
