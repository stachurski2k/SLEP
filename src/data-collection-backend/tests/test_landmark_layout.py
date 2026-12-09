from types import SimpleNamespace

import numpy as np
import pytest

from app.services.landmark_extraction import LANDMARK_ROW_SIZE, to_current_layout


def test_current_files_are_unchanged():
    landmarks = np.arange(2 * 225, dtype=np.float32).reshape(2, 225)
    assert to_current_layout(landmarks) is landmarks


def test_legacy_files_lose_the_face_columns():
    # Legacy row: pose 0–98, face 99–1532, left hand 1533–1595, right hand 1596–1658.
    legacy = np.arange(3 * 1659, dtype=np.float32).reshape(3, 1659)

    current = to_current_layout(legacy)

    assert current.shape == (3, LANDMARK_ROW_SIZE)
    np.testing.assert_array_equal(current[:, :99], legacy[:, :99])
    np.testing.assert_array_equal(current[:, 99:], legacy[:, 1533:])


def test_unknown_layout_is_rejected():
    with pytest.raises(ValueError):
        to_current_layout(np.zeros((1, 144), dtype=np.float32))


def test_training_features_take_the_upper_body_and_both_hands():
    from app.services.landmark_extraction import TRAINING_FEATURE_SIZE, to_training_features

    landmarks = np.arange(2 * 225, dtype=np.float32).reshape(2, 225) + 1
    features = to_training_features(landmarks)

    assert features.shape == (2, TRAINING_FEATURE_SIZE)
    assert features.dtype == np.float32
    # Pose points 11–16 (shoulders, elbows, wrists), then the left and the right hand.
    np.testing.assert_array_equal(features[:, :18], landmarks[:, 33:51])
    np.testing.assert_array_equal(features[:, 18:], landmarks[:, 99:])


def test_training_features_mark_missing_points_as_nan():
    from app.services.landmark_extraction import to_training_features

    landmarks = np.full((2, 225), 0.5, dtype=np.float32)
    landmarks[0, 162:] = np.nan  # not detected (current files)
    landmarks[1, 99:162] = 0  # not detected (former holistic files)
    features = to_training_features(landmarks)

    assert np.isnan(features[0, 81:]).all() and not np.isnan(features[0, :81]).any()
    assert np.isnan(features[1, 18:81]).all() and not np.isnan(features[1, 81:]).any()


def _point(x, y):
    return SimpleNamespace(x=x, y=y, z=0.0)


def _hand(x, y, label):
    return [_point(x, y)] * 21, [SimpleNamespace(category_name=label)]


def _results(hands, pose=True):
    pose_points = [_point(0.5, 0.5)] * 33
    pose_points[15] = _point(0.8, 0.5)  # the person's left wrist (right side of the image)
    pose_points[16] = _point(0.2, 0.5)
    hands_result = SimpleNamespace(
        hand_landmarks=[hand for hand, _ in hands], handedness=[label for _, label in hands]
    )
    return hands_result, SimpleNamespace(pose_landmarks=[pose_points] if pose else [])


def test_hands_go_to_the_nearer_wrist_like_in_the_training():
    from app.services.landmark_extraction import landmark_row

    # One hand by the left wrist, whatever its handedness label.
    row = landmark_row(*_results([_hand(0.79, 0.5, "Left")]))
    assert row.shape == (225,)
    assert row[99] == pytest.approx(0.79) and np.isnan(row[162:]).all()

    # Two hands: the pairing with the smaller total distance.
    row = landmark_row(*_results([_hand(0.21, 0.5, "Left"), _hand(0.81, 0.5, "Right")]))
    assert row[99] == pytest.approx(0.81) and row[162] == pytest.approx(0.21)


def test_without_a_body_the_mirrored_label_decides_and_the_pose_is_nan():
    from app.services.landmark_extraction import landmark_row

    row = landmark_row(*_results([_hand(0.3, 0.5, "Right")], pose=False))
    assert np.isnan(row[:99]).all()
    # The hand model assumes a mirrored image: "Right" is the person's left hand.
    assert row[99] == pytest.approx(0.3) and np.isnan(row[162:]).all()
