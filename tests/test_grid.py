"""Tests for 30-second grid resampling, annotation masking, and flag-to-active conversion."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from esa_audit.grid import (
    STEP,
    annotated_mask,
    flags_to_active,
    load_grid,
    resample_channel,
)


def _ts(value: str, unit: str = "us") -> pd.Timestamp:
    return pd.Timestamp(value).as_unit(unit)


def test_step_is_30_seconds() -> None:
    assert STEP == pd.Timedelta("30s")


def test_resample_channel_last_value_and_float32() -> None:
    channel = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                ["2020-01-01 00:00:00", "2020-01-01 00:00:20", "2020-01-01 00:01:00"]
            ),
            "value": [1.5, 2.5, 4.0],
        }
    )
    original = channel.copy(deep=True)
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:01:30", freq=STEP)

    result = resample_channel(channel, index)

    assert isinstance(result, pd.Series)
    assert result.dtype == np.float32
    assert result.index.equals(index)
    np.testing.assert_array_equal(
        result.to_numpy(), np.array([1.5, 2.5, 4.0, 4.0], dtype=np.float32)
    )
    pd.testing.assert_frame_equal(channel, original)


def test_resample_channel_leading_missing_stays_nan_no_backfill() -> None:
    channel = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2020-01-01 00:01:00", "2020-01-01 00:01:30"]),
            "value": [10.0, 20.0],
        }
    )
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:01:30", freq=STEP)

    result = resample_channel(channel, index)

    assert np.isnan(result.iloc[0])
    assert np.isnan(result.iloc[1])
    assert result.iloc[2] == np.float32(10.0)
    assert result.iloc[3] == np.float32(20.0)


def test_resample_channel_duplicate_timestamps_keep_last() -> None:
    channel = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                [
                    "2020-01-01 00:00:00",
                    "2020-01-01 00:00:00",
                    "2020-01-01 00:00:30",
                    "2020-01-01 00:00:30",
                ]
            ),
            "value": [1.0, 2.0, 3.0, 4.0],
        }
    )
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:00:30", freq=STEP)

    result = resample_channel(channel, index)

    np.testing.assert_array_equal(result.to_numpy(), np.array([2.0, 4.0], dtype=np.float32))


def test_resample_channel_unsorted_timestamps_raises() -> None:
    channel = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2020-01-01 00:01:00", "2020-01-01 00:00:30"]),
            "value": [1.0, 2.0],
        }
    )
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:01:00", freq=STEP)

    with pytest.raises(ValueError, match="sorted"):
        resample_channel(channel, index)


def test_resample_channel_changing_future_does_not_affect_past() -> None:
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:02:00", freq=STEP)
    base = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                ["2020-01-01 00:00:00", "2020-01-01 00:00:45", "2020-01-01 00:01:30"]
            ),
            "value": [1.0, 2.0, 3.0],
        }
    )
    altered = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                [
                    "2020-01-01 00:00:00",
                    "2020-01-01 00:00:45",
                    "2020-01-01 00:01:01",
                    "2020-01-01 00:01:30",
                ]
            ),
            "value": [1.0, 2.0, 999.0, -500.0],
        }
    )

    cutoff = pd.Timestamp("2020-01-01 00:01:00")
    res_base = resample_channel(base, index)
    res_altered = resample_channel(altered, index)

    pd.testing.assert_series_equal(res_base.loc[:cutoff], res_altered.loc[:cutoff])


def test_resample_channel_mixed_datetime_resolutions() -> None:
    channel = pd.DataFrame(
        {
            "timestamp": pd.Series(
                pd.to_datetime(["2020-01-01 00:00:00", "2020-01-01 00:00:25"])
            ).astype("datetime64[ns]"),
            "value": [5.0, 6.0],
        }
    )
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:00:30", freq=STEP, unit="s")

    result = resample_channel(channel, index)

    np.testing.assert_array_equal(result.to_numpy(), np.array([5.0, 6.0], dtype=np.float32))


def test_resample_channel_empty_channel_and_empty_index() -> None:
    empty_ch = pd.DataFrame(
        {
            "timestamp": pd.Series(dtype="datetime64[us]"),
            "value": pd.Series(dtype="float32"),
        }
    )
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:00:30", freq=STEP)
    res = resample_channel(empty_ch, index)
    assert res.dtype == np.float32
    assert res.isna().all()
    assert len(res) == 2

    empty_idx = pd.DatetimeIndex([], dtype="datetime64[us]")
    res_empty_idx = resample_channel(empty_ch, empty_idx)
    assert res_empty_idx.dtype == np.float32
    assert len(res_empty_idx) == 0


def test_load_grid_reads_channels_and_uses_pre_start_sample(tmp_path: Path) -> None:
    ch_a = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2020-01-01 00:00:00", "2020-01-01 00:01:30"]),
            "value": [10.0, 11.0],
        }
    )
    ch_b = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2020-01-01 00:01:30"]),
            "value": [20.0],
        }
    )
    ch_a.to_parquet(tmp_path / "channel_a.parquet", index=False)
    ch_b.to_parquet(tmp_path / "channel_b.parquet", index=False)

    grid = load_grid(
        tmp_path,
        ["channel_b", "channel_a"],
        start=pd.Timestamp("2020-01-01 00:01:00"),
        end=pd.Timestamp("2020-01-01 00:02:00"),
    )

    assert list(grid.columns) == ["channel_b", "channel_a"]
    expected_index = pd.date_range("2020-01-01 00:01:00", "2020-01-01 00:02:00", freq=STEP)
    assert grid.index.equals(expected_index)
    assert grid["channel_a"].dtype == np.float32
    assert grid["channel_b"].dtype == np.float32
    np.testing.assert_array_equal(
        grid["channel_a"].to_numpy(), np.array([10.0, 11.0, 11.0], dtype=np.float32)
    )
    assert np.isnan(grid["channel_b"].iloc[0])
    np.testing.assert_array_equal(
        grid["channel_b"].iloc[1:].to_numpy(), np.array([20.0, 20.0], dtype=np.float32)
    )


def test_load_grid_invalid_bounds_or_duplicate_channels(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        load_grid(
            tmp_path,
            ["channel_a"],
            start=pd.Timestamp("2020-01-01 00:02:00"),
            end=pd.Timestamp("2020-01-01 00:01:00"),
        )

    with pytest.raises(ValueError):
        load_grid(
            tmp_path,
            ["channel_a", "channel_a"],
            start=pd.Timestamp("2020-01-01 00:01:00"),
            end=pd.Timestamp("2020-01-01 00:02:00"),
        )


def test_annotated_mask_closed_intervals_per_channel() -> None:
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:02:00", freq=STEP)
    intervals = pd.DataFrame(
        {
            "event_id": ["e1", "e2", "e3"],
            "channel": ["ch1", "ch2", "ch_other"],
            "start": pd.to_datetime(
                ["2020-01-01 00:00:30", "2020-01-01 00:01:30", "2020-01-01 00:00:00"]
            ),
            "end": pd.to_datetime(
                ["2020-01-01 00:01:00", "2020-01-01 00:01:30", "2020-01-01 00:02:00"]
            ),
        }
    )
    original = intervals.copy(deep=True)

    mask = annotated_mask(intervals, index, ["ch1", "ch2", "ch3"])

    assert list(mask.columns) == ["ch1", "ch2", "ch3"]
    assert mask.index.equals(index)
    assert all(dtype == bool for dtype in mask.dtypes)
    assert mask["ch1"].tolist() == [False, True, True, False, False]
    assert mask["ch2"].tolist() == [False, False, False, True, False]
    assert mask["ch3"].tolist() == [False, False, False, False, False]
    pd.testing.assert_frame_equal(intervals, original)


def test_annotated_mask_empty_intervals() -> None:
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:01:00", freq=STEP)
    intervals = pd.DataFrame(
        {
            "event_id": pd.Series(dtype="object"),
            "channel": pd.Series(dtype="object"),
            "start": pd.Series(dtype="datetime64[us]"),
            "end": pd.Series(dtype="datetime64[us]"),
        }
    )

    mask = annotated_mask(intervals, index, ["ch1", "ch2"])

    assert mask.shape == (3, 2)
    assert not mask.to_numpy().any()


def test_flags_to_active_overlapping_channels_and_run_to_end() -> None:
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:02:30", freq=STEP, unit="s")
    flags = pd.DataFrame(
        {
            "ch1": [False, True, True, False, True, False],
            "ch2": [False, False, True, True, False, True],
        },
        index=index,
    )
    original = flags.copy(deep=True)

    active = flags_to_active(flags)

    assert list(active.columns) == ["start", "end"]
    assert len(active) == 1
    assert active.loc[0, "start"] == _ts("2020-01-01 00:00:30")
    assert active.loc[0, "end"] == _ts("2020-01-01 00:02:59.999999")
    pd.testing.assert_frame_equal(flags, original)


def test_flags_to_active_two_channels_overlapping_and_disjoint_run_at_end() -> None:
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:03:00", freq=STEP, unit="us")
    flags = pd.DataFrame(
        {
            "ch1": [True, True, False, False, False, True, True],
            "ch2": [False, True, True, False, False, False, True],
        },
        index=index,
    )

    active = flags_to_active(flags)

    assert len(active) == 2
    assert active.loc[0, "start"] == _ts("2020-01-01 00:00:00")
    assert active.loc[0, "end"] == _ts("2020-01-01 00:01:29.999999")
    assert active.loc[1, "start"] == _ts("2020-01-01 00:02:30")
    assert active.loc[1, "end"] == _ts("2020-01-01 00:03:29.999999")


def test_flags_to_active_no_alerts_returns_empty_table() -> None:
    index = pd.date_range("2020-01-01 00:00:00", "2020-01-01 00:01:00", freq=STEP)
    flags = pd.DataFrame({"ch1": [False, False, False], "ch2": [False, False, False]}, index=index)

    active = flags_to_active(flags)

    assert list(active.columns) == ["start", "end"]
    assert active.empty
    assert pd.api.types.is_datetime64_dtype(active["start"].dtype)
    assert pd.api.types.is_datetime64_dtype(active["end"].dtype)
