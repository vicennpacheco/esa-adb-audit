"""Put telemetry on a regular 30-second grid and turn alarm flags into spans."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

STEP = pd.Timedelta("30s")


def resample_channel(channel: pd.DataFrame, index: pd.DatetimeIndex) -> pd.Series:
    """Give each instant the last known value, never a later one."""
    if not channel["timestamp"].is_monotonic_increasing:
        raise ValueError("Channel timestamps must be sorted")
    latest = channel.drop_duplicates("timestamp", keep="last")
    values = latest.set_index("timestamp")["value"].astype("float32")
    return values.reindex(index, method="ffill")


def load_grid(
    directory: Path,
    channels: Sequence[str],
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    """Read one Parquet file per channel and return the grid from start to end, both included."""
    if start > end:
        raise ValueError(f"Expected start <= end, found {start} > {end}")
    index = pd.date_range(start, end, freq=STEP)
    columns = {
        name: resample_channel(pd.read_parquet(Path(directory) / f"{name}.parquet"), index)
        for name in channels
    }
    return pd.DataFrame(columns, index=index)


def annotated_mask(
    intervals: pd.DataFrame, index: pd.DatetimeIndex, channels: Sequence[str]
) -> pd.DataFrame:
    """Mark the cells that fall inside an annotated interval of their own channel."""
    mask = {name: np.zeros(len(index), dtype=bool) for name in channels}
    for row in intervals.itertuples():
        if row.channel in mask:
            first = index.searchsorted(row.start, side="left")
            after_last = index.searchsorted(row.end, side="right")
            mask[row.channel][first:after_last] = True
    return pd.DataFrame(mask, index=index)


def flags_to_active(flags: pd.DataFrame, *, step: pd.Timedelta = STEP) -> pd.DataFrame:
    """Return the closed spans in which any channel is flagged."""
    alarms = flags.to_numpy(dtype=bool).any(axis=1)
    # +1 where a run of alarms begins, -1 just after it ends.
    changes = np.diff(alarms.astype(np.int8), prepend=0, append=0)
    first = np.flatnonzero(changes == 1)
    last = np.flatnonzero(changes == -1) - 1
    return pd.DataFrame(
        {
            "start": flags.index[first],
            "end": flags.index[last] + step - pd.Timedelta("1us"),
        }
    )
