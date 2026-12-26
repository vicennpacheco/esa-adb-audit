"""Resampling telemetry channels to a 30-second grid, annotation masks, and active spans."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

STEP = pd.Timedelta("30s")
_ONE_US = pd.Timedelta("1us")


def _validate_naive_datetime_index(index: pd.DatetimeIndex, name: str) -> np.ndarray:
    """Validate a timezone-naive DatetimeIndex with no NaT and return its NumPy array."""
    if not isinstance(index, pd.DatetimeIndex):
        raise TypeError(f"{name} must be a DatetimeIndex, got {type(index).__name__}")
    if index.tz is not None:
        raise ValueError(f"{name} must be timezone-naive, got {index.dtype}")
    arr = index.to_numpy(copy=False)
    if len(arr) > 0 and np.isnat(arr).any():
        raise ValueError(f"{name} contains NaT values")
    return arr


def _validate_naive_datetime_series(series: pd.Series, name: str) -> np.ndarray:
    """Validate a timezone-naive datetime64 Series with no NaT and return its NumPy array."""
    if getattr(series.dtype, "tz", None) is not None:
        raise ValueError(f"{name} must be timezone-naive datetime64, got {series.dtype}")
    if not pd.api.types.is_datetime64_dtype(series.dtype):
        raise ValueError(f"{name} must have datetime64 dtype, got {series.dtype}")
    arr = series.to_numpy(copy=False)
    if len(arr) > 0 and np.isnat(arr).any():
        raise ValueError(f"{name} contains NaT values")
    return arr


def _validate_unique_channels(channels: Sequence[str]) -> list[str]:
    """Convert channels to a list and ensure there are no duplicate names."""
    channel_list = list(channels)
    if len(set(channel_list)) != len(channel_list):
        raise ValueError("channels must not contain duplicate names")
    return channel_list


def resample_channel(channel: pd.DataFrame, index: pd.DatetimeIndex) -> pd.Series:
    """Resample a channel table onto index using the last value with timestamp <= t."""
    if "timestamp" not in channel.columns or "value" not in channel.columns:
        raise ValueError("channel must contain 'timestamp' and 'value' columns")

    idx_arr = _validate_naive_datetime_index(index, "index")
    ts_arr = _validate_naive_datetime_series(channel["timestamp"], "channel['timestamp']")

    ts_int_raw = ts_arr.view(np.int64)
    if len(ts_int_raw) > 1 and (ts_int_raw[1:] < ts_int_raw[:-1]).any():
        raise ValueError("channel timestamps must be sorted in non-decreasing order")

    if len(index) == 0:
        return pd.Series(np.empty(0, dtype=np.float32), index=index, dtype=np.float32)

    if len(ts_arr) == 0:
        return pd.Series(
            np.full(len(index), np.nan, dtype=np.float32), index=index, dtype=np.float32
        )

    common_dtype = np.result_type(ts_arr.dtype, idx_arr.dtype)
    ts_common = ts_arr.astype(common_dtype, copy=False).view(np.int64)
    idx_common = idx_arr.astype(common_dtype, copy=False).view(np.int64)

    pos = np.searchsorted(ts_common, idx_common, side="right") - 1
    values = channel["value"].to_numpy(dtype=np.float32, copy=False)

    out = np.full(len(index), np.nan, dtype=np.float32)
    valid = pos >= 0
    out[valid] = values[pos[valid]]
    return pd.Series(out, index=index, dtype=np.float32)


def load_grid(
    directory: Path,
    channels: Sequence[str],
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    """Load channel Parquet files one by one and resample onto a 30-second grid [start, end]."""
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end)
    if pd.isna(start_ts) or pd.isna(end_ts):
        raise ValueError("start and end must not be NaT")
    if start_ts.tzinfo is not None or end_ts.tzinfo is not None:
        raise ValueError("start and end must be timezone-naive")
    if start_ts > end_ts:
        raise ValueError(f"start must be <= end, got {start_ts} > {end_ts}")

    channel_list = _validate_unique_channels(channels)
    index = pd.date_range(start=start_ts, end=end_ts, freq=STEP)
    base_dir = Path(directory)

    columns: dict[str, pd.Series] = {}
    for name in channel_list:
        df = pd.read_parquet(base_dir / f"{name}.parquet", columns=["timestamp", "value"])
        columns[name] = resample_channel(df, index)
        del df

    return pd.DataFrame(columns, index=index)


def annotated_mask(
    intervals: pd.DataFrame,
    index: pd.DatetimeIndex,
    channels: Sequence[str],
) -> pd.DataFrame:
    """Return a boolean grid mask that is True where index falls in any interval of that channel."""
    for col in ("channel", "start", "end"):
        if col not in intervals.columns:
            raise ValueError(f"intervals must contain {col!r} column")

    idx_arr = _validate_naive_datetime_index(index, "index")
    channel_list = _validate_unique_channels(channels)
    start_arr = _validate_naive_datetime_series(intervals["start"], "intervals['start']")
    end_arr = _validate_naive_datetime_series(intervals["end"], "intervals['end']")

    bounds_dtype = np.result_type(start_arr.dtype, end_arr.dtype)
    start_bounds = start_arr.astype(bounds_dtype, copy=False)
    end_bounds = end_arr.astype(bounds_dtype, copy=False)
    if len(start_bounds) > 0 and (start_bounds > end_bounds).any():
        raise ValueError("Found interval with start > end")

    mask_data = {ch: np.zeros(len(index), dtype=bool) for ch in channel_list}
    if len(index) == 0 or intervals.empty or not channel_list:
        return pd.DataFrame(mask_data, index=index, columns=channel_list, dtype=bool)

    common_dtype = np.result_type(idx_arr.dtype, bounds_dtype)
    idx_int = idx_arr.astype(common_dtype, copy=False).view(np.int64)
    starts_int = start_arr.astype(common_dtype, copy=False).view(np.int64)
    ends_int = end_arr.astype(common_dtype, copy=False).view(np.int64)

    is_sorted = len(idx_int) <= 1 or not (idx_int[1:] < idx_int[:-1]).any()
    if is_sorted:
        idx_sorted = idx_int
        order: np.ndarray | None = None
    else:
        order = np.argsort(idx_int, kind="mergesort")
        idx_sorted = idx_int[order]

    channel_set = set(channel_list)
    interval_channels = intervals["channel"].to_numpy(copy=False)

    grouped_indices: dict[str, list[int]] = {}
    for row_idx, ch in enumerate(interval_channels):
        if ch in channel_set:
            grouped_indices.setdefault(ch, []).append(row_idx)

    for ch, row_indices in grouped_indices.items():
        col_mask = np.zeros(len(index), dtype=bool)
        for row_idx in row_indices:
            lo = int(np.searchsorted(idx_sorted, starts_int[row_idx], side="left"))
            hi = int(np.searchsorted(idx_sorted, ends_int[row_idx], side="right"))
            if lo < hi:
                col_mask[lo:hi] = True
        if order is None:
            mask_data[ch] = col_mask
        else:
            out_mask = np.zeros(len(index), dtype=bool)
            out_mask[order] = col_mask
            mask_data[ch] = out_mask

    return pd.DataFrame(mask_data, index=index, columns=channel_list, dtype=bool)


def flags_to_active(flags: pd.DataFrame, *, step: pd.Timedelta = STEP) -> pd.DataFrame:
    """Convert a boolean flag grid into closed active spans [start, end] across all channels."""
    step_td = pd.Timedelta(step)
    if pd.isna(step_td) or step_td < _ONE_US:
        raise ValueError(f"step must be >= 1us, got {step_td}")

    idx_arr = _validate_naive_datetime_index(flags.index, "flags.index")
    idx_int = idx_arr.view(np.int64)
    if len(idx_int) > 1 and (idx_int[1:] < idx_int[:-1]).any():
        raise ValueError("flags.index must be sorted in non-decreasing order")

    out_dtype = np.result_type(
        idx_arr.dtype,
        step_td.to_timedelta64().dtype,
        _ONE_US.to_timedelta64().dtype,
    )
    empty = pd.DataFrame(
        {
            "start": pd.Series(dtype=out_dtype),
            "end": pd.Series(dtype=out_dtype),
        }
    )
    if flags.empty:
        return empty

    if all(dtype == bool for dtype in flags.dtypes):
        any_flag = flags.to_numpy(copy=False).any(axis=1)
    else:
        any_flag = flags.any(axis=1).to_numpy(dtype=bool)

    padded = np.concatenate(([False], any_flag, [False]))
    diffs = np.diff(padded.astype(np.int8))
    run_starts = np.flatnonzero(diffs == 1)
    if len(run_starts) == 0:
        return empty

    run_ends = np.flatnonzero(diffs == -1) - 1
    idx_out = idx_arr.astype(out_dtype, copy=False)
    delta = (step_td - _ONE_US).to_timedelta64()

    starts = idx_out[run_starts]
    ends = idx_out[run_ends] + delta
    return pd.DataFrame({"start": starts, "end": ends})
