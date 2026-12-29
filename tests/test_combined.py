import numpy as np
import pytest

from esa_audit.combined import block_scale, combined_descriptor


def test_typical_difference_counts_the_same_in_either_block():
    # The second block is far from zero but varies as little as TSPulse vectors do.
    small = np.array([[0.0, 0.0], [3.0, 4.0]])
    large = np.full((2, 240), 1000.0)
    large[1, 0] += 2
    scales = {"simple_scale": block_scale(small), "tspulse_scale": block_scale(large)}

    def distance(i, j):
        first = combined_descriptor(small[0], large[0], **scales)
        second = combined_descriptor(small[i], large[j], **scales)
        return np.linalg.norm(first - second) / np.sqrt(first.size)

    assert distance(1, 0) == pytest.approx(np.sqrt(0.5))
    assert distance(0, 1) == pytest.approx(np.sqrt(0.5))
    assert distance(1, 1) == pytest.approx(1)


@pytest.mark.parametrize("a,b", [(np.nan, 1), (1, np.inf)])
def test_invalid_block_stays_invalid(a, b):
    vector = combined_descriptor(np.array([a]), np.array([b]), simple_scale=1, tspulse_scale=1)
    assert not np.isfinite(vector).all()


def test_scale_uses_only_complete_examples():
    assert block_scale([[0, 0], [3, 4], [np.nan, 9]]) == 5


@pytest.mark.parametrize("history", [[[3, 4], [np.nan, 9]], [[1, 1], [1, 1]]])
def test_scale_needs_two_different_examples(history):
    with pytest.raises(ValueError):
        block_scale(history)


def test_the_scale_is_the_median_and_not_the_mean():
    assert block_scale([[0.0], [1.0], [10.0]]) == pytest.approx(9)  # Distances 1, 9 and 10.


@pytest.mark.parametrize("scales", [(0, 1), (1, 0)])
def test_a_zero_scale_is_refused(scales):
    simple, tspulse = scales
    with pytest.raises(ValueError):
        combined_descriptor(np.ones(1), np.ones(1), simple_scale=simple, tspulse_scale=tspulse)
