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
