"""Read the published Telemanom-ESA-Pruned predictions, which are already binary."""

import re
from collections.abc import Mapping, Sequence
from typing import BinaryIO

import numpy as np
import pandas as pd

STEP = pd.Timedelta("30s")


def published_channel_names(target_channels: Sequence[str]) -> list[str]:
    """Convert channel names numbered from 0 to the dataset names, numbered from 1."""
    if len(set(target_channels)) != len(target_channels):
        raise ValueError(f"Found duplicate channel names: {list(target_channels)}")
    names = []
    for channel in target_channels:
        match = re.fullmatch(r"channel_(0|[1-9][0-9]*)", channel)
        if match is None:
            raise ValueError(f"Expected a channel_N name, found {channel!r}")
        names.append(f"channel_{int(match[1]) + 1}")
    return names


def read_scores(
    scores: BinaryIO,
    hyper_params: Mapping[str, object],
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    step: pd.Timedelta = STEP,
    chunk_rows: int = 500_000,
) -> pd.DataFrame:
    """Return the closed spans in which any channel raises an alarm."""
    if step <= pd.Timedelta(0) or end < start or (end - start) % step != pd.Timedelta(0):
        raise ValueError(
            f"Expected end to be a whole number of steps after start: {start}, {end}, {step}"
        )
    expected_rows = (end - start) // step + 1
    expected_columns = len(hyper_params["target_channels"])

    row_alarms = []
    chunks = pd.read_csv(
        scores, header=None, dtype="float32", chunksize=chunk_rows, skip_blank_lines=False
    )
    for chunk in chunks:
        if chunk.shape[1] != expected_columns:
            raise ValueError(f"Expected {expected_columns} columns, found {chunk.shape[1]}")
        values = chunk.to_numpy()
        invalid = values[(values != 0) & (values != 1)]
        if invalid.size:
            raise ValueError(f"Expected 0 or 1, found {invalid[0]}")
        row_alarms.append(values.any(axis=1))

    alarms = np.concatenate(row_alarms)
    if len(alarms) != expected_rows:
        raise ValueError(f"Expected {expected_rows} rows, found {len(alarms)}")

    # +1 where a run of alarms begins, -1 just after it ends.
    changes = np.diff(alarms.astype(np.int8), prepend=0, append=0)
    first = np.flatnonzero(changes == 1)
    after_last = np.flatnonzero(changes == -1)
    return pd.DataFrame(
        {
            "start": start + first * step,
            "end": start + after_last * step - pd.Timedelta("1us"),
        }
    )
