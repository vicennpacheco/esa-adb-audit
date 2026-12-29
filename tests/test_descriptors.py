import numpy as np
import pandas as pd
import pytest

from esa_audit.descriptors import channel_size, simple_descriptor

TIMES = pd.date_range("2000", periods=6, freq="30s").as_unit("us")
MINUTE = pd.Timedelta("1min")


def describe(grid, scale):
    return simple_descriptor(grid, TIMES[4], window=MINUTE, reference=MINUTE, scale=scale)


def test_closed_right_edges_signed_peak_and_channel_order():
    grid = pd.DataFrame(
        {"b": [99, 2, 4, -3, 5, 90], "a": [0, 1, 1, 2, 2, 0]}, index=TIMES, dtype="float32"
    )
    scale = pd.Series({"a": 1, "b": 2})
    before = grid.copy()
    result = describe(grid, scale)
    pd.testing.assert_frame_equal(grid, before)
    np.testing.assert_allclose(
        result, [-np.log(2), -np.log(4), np.log(4.02 / 1.02), np.log(2), np.log(2), 0]
    )
    grid.loc[TIMES[5]] = -999
    np.testing.assert_array_equal(describe(grid, scale), result)


def test_reference_ignores_leading_nan():
    grid = pd.DataFrame({"x": [np.nan, np.nan, 1, 2, 2, 2]}, index=TIMES)
    result = describe(grid, pd.Series({"x": 1}))
    np.testing.assert_allclose(result, [np.log(2), np.log(2), 0])


def test_magnitude_is_preserved_and_missing_channels_stay_unknown():
    grid = pd.DataFrame(
        {"x": [0, 0, 0, 1, 2, 3], "y": [np.nan] * 3 + [1, 2, 3]}, index=TIMES, dtype="float32"
    )
    scale = pd.Series({"x": 1, "y": 1})
    result = describe(grid, scale)
    assert np.isnan(result[3:]).all()
    assert describe(grid * 10, scale)[1] > result[1]
    assert np.isnan(describe(grid.iloc[:3], scale)).all()


@pytest.mark.parametrize("value", [0, -1, np.nan, np.inf])
def test_invalid_scale(value):
    with pytest.raises(ValueError):
        describe(pd.DataFrame({"x": np.ones(6)}, index=TIMES), pd.Series({"x": value}))


def test_channel_size_is_the_root_mean_square_of_its_three_numbers():
    vector = np.array([3.0, 0, 0, 1, -1, 1])
    np.testing.assert_allclose(channel_size(vector), [np.sqrt(3), 1])
    np.testing.assert_allclose(channel_size(np.stack([vector, -vector])), [[np.sqrt(3), 1]] * 2)
