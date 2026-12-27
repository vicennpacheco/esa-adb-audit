"""Synthetic checks for the training audit."""

import numpy as np
from cortes import US, hit, periods, runs, sample


def test_bursts():
    counts = np.zeros(181, dtype=int)
    counts[[3, 180]] = [20, 2]
    assert periods(counts) == (3, 180)


def test_runs():
    gaps = np.array([[1, 8], [5, 12], [13, 14]])
    assert runs(gaps, 2).tolist() == [[5, 8]]
    assert runs(gaps, 1).tolist() == [[1, 14]]
    assert runs(gaps, 1, exact=True).tolist() == [[1, 4], [9, 14]]


def test_closed_endpoints():
    spans = np.array([[10, 20], [30, 40]])
    left = np.array([0, 20, 21, 21, 41])
    right = np.array([10, 20, 29, 30, 42])
    assert hit(spans, left, right).tolist() == [True, True, False, True, False]


def test_grid_across_batches():
    ticks = np.arange(0, 121, 30) * US
    values = np.full(5, np.nan)
    ages = np.full(5, np.inf)
    sample(ticks, values, ages, np.array([1, 30]) * US, np.array([1, 2]))
    sample(ticks, values, ages, np.array([30, 95]) * US, np.array([3, 4]))
    np.testing.assert_equal(values, [np.nan, 3, 3, 3, 4])
    np.testing.assert_equal(ages, [np.inf, 0, 30, 60, 25])
