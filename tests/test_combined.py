import numpy as np
import pytest

from esa_audit.combined import block_scale, combined_descriptor


def test_equal_distance_for_one_typical_change_in_either_block():
    small = np.array([3.0, 4.0])
    large = np.full(240, 100.0)
    scales = {
        "simple_scale": block_scale([small, small, 10 * small]),
        "tspulse_scale": block_scale([large, large, large]),
    }
    for a, b in [(small, large * 0), (small * 0, large), (small, large)]:
        vector = combined_descriptor(a, b, **scales)
        distance = np.linalg.norm(vector) / np.sqrt(vector.size)
        assert distance == pytest.approx(1 if a.any() and b.any() else np.sqrt(0.5))


@pytest.mark.parametrize("a,b", [(np.nan, 1), (1, np.inf)])
def test_invalid_block_stays_invalid(a, b):
    vector = combined_descriptor(np.array([a]), np.array([b]), simple_scale=1, tspulse_scale=1)
    assert not np.isfinite(vector).all()


def test_scale_uses_only_complete_examples():
    assert block_scale([[3, 4], [np.nan, 9]]) == 5
    with pytest.raises(ValueError):
        block_scale([[0, 0]])
