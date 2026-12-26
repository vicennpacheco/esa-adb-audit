"""Read Telemanom-ESA-Pruned published binary anomaly scores."""

from __future__ import annotations

import csv
import math
import numbers
import re
from collections.abc import Iterator, Mapping, Sequence
from itertools import islice
from typing import BinaryIO

import numpy as np
import pandas as pd

_UNIT_ORDER = {"s": 0, "ms": 1, "us": 2, "ns": 3}
_CHANNEL_PATTERN = re.compile(r"channel_(0|[1-9][0-9]*)")


def published_channel_names(target_channels: Sequence[str]) -> list[str]:
    """Map zero-based Telemanom channel names to one-based published names."""
    published: list[str] = []
    seen: set[str] = set()
    for channel in target_channels:
        if not isinstance(channel, str):
            raise ValueError(f"expected channel_N name, found {channel!r}")  # noqa: TRY004
        match = _CHANNEL_PATTERN.fullmatch(channel)
        if match is None:
            raise ValueError(f"expected channel_N name, found {channel!r}")
        if channel in seen:
            raise ValueError(f"duplicate channel name found: {channel!r}")
        seen.add(channel)
        published.append(f"channel_{int(match.group(1)) + 1}")
    return published


def _validate_timestamp(value: object, name: str) -> pd.Timestamp:
    if value is pd.NaT:
        raise ValueError(f"{name} must not be NaT")
    if not isinstance(value, pd.Timestamp):
        if isinstance(value, str):
            try:
                value = pd.Timestamp(value)
            except ValueError as exc:
                raise ValueError(f"{name} must be a valid timestamp, found {value!r}") from exc
        else:
            raise ValueError(  # noqa: TRY004
                f"{name} must be a timezone-naive pd.Timestamp, found {value!r}"
            )
    if pd.isna(value):
        raise ValueError(f"{name} must not be NaT")
    if value.tzinfo is not None:
        raise ValueError(f"{name} must be timezone-naive, found {value!r}")
    return value


def _validate_step(step: pd.Timedelta) -> pd.Timedelta:
    try:
        step_td = pd.Timedelta(step)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"step must be a positive Timedelta, found {step!r}") from exc
    if pd.isna(step_td):
        raise ValueError("step must not be NaT")
    if step_td <= pd.Timedelta(0):
        raise ValueError(f"step must be positive, found {step_td}")
    return step_td


def _target_channels(hyper_params: Mapping[str, object]) -> list[str]:
    if not isinstance(hyper_params, Mapping):
        raise ValueError(  # noqa: TRY004
            f"expected a mapping hyper_params, found {type(hyper_params).__name__}"
        )
    if "target_channels" not in hyper_params:
        raise ValueError("expected hyper_params['target_channels'], found missing key")
    raw_channels = hyper_params["target_channels"]
    if isinstance(raw_channels, (str, bytes)) or not isinstance(raw_channels, Sequence):
        raise ValueError(  # noqa: TRY004
            f"expected hyper_params['target_channels'] to be a sequence, found {raw_channels!r}"
        )
    if len(raw_channels) == 0:
        raise ValueError("expected hyper_params['target_channels'] to be non-empty, found 0")
    channels: list[str] = []
    for channel in raw_channels:
        if not isinstance(channel, str):
            raise ValueError(  # noqa: TRY004
                f"expected hyper_params['target_channels'] entries to be strings, found {channel!r}"
            )
        channels.append(channel)
    return channels


def _decoded_lines(stream: BinaryIO) -> Iterator[str]:
    for raw_line in stream:
        if isinstance(raw_line, bytes):
            try:
                yield raw_line.decode("ascii")
            except UnicodeDecodeError as exc:
                raise ValueError(f"expected ASCII scores, found {raw_line!r}") from exc
        else:
            yield raw_line


def _parse_binary_value(cell: str, row_index: int, column_index: int) -> bool:
    token = cell.strip()
    try:
        value = float(token)
    except ValueError:
        raise ValueError(
            f"expected 0 or 1, found {cell!r} at row {row_index}, column {column_index}"
        ) from None
    if not math.isfinite(value) or value not in (0.0, 1.0):
        raise ValueError(
            f"expected 0 or 1, found {cell!r} at row {row_index}, column {column_index}"
        )
    return value == 1.0


def read_scores(
    scores: BinaryIO,
    hyper_params: Mapping[str, object],
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    step: pd.Timedelta = pd.Timedelta("30s"),  # noqa: B008
    chunk_rows: int = 500_000,
) -> pd.DataFrame:
    """Read Telemanom binary score CSV chunks into closed active spans."""
    start_ts = _validate_timestamp(start, "start")
    end_ts = _validate_timestamp(end, "end")
    step_td = _validate_step(step)

    if isinstance(chunk_rows, bool) or not isinstance(chunk_rows, numbers.Integral):
        raise ValueError(  # noqa: TRY004
            f"expected a positive integer chunk_rows, found {chunk_rows!r}"
        )
    if chunk_rows <= 0:
        raise ValueError(f"chunk_rows must be positive, found {chunk_rows}")

    channels = _target_channels(hyper_params)
    expected_columns = len(channels)

    unit = max(
        (start_ts.unit, end_ts.unit, step_td.unit, "us"),
        key=_UNIT_ORDER.__getitem__,
    )
    start_i = int(start_ts.as_unit(unit).asm8.astype(np.int64))
    end_i = int(end_ts.as_unit(unit).asm8.astype(np.int64))
    step_i = int(step_td.as_unit(unit).asm8.astype(np.int64))

    if end_i < start_i:
        raise ValueError(f"end must be >= start, found end {end_ts} before start {start_ts}")
    span = end_i - start_i
    if span % step_i != 0:
        raise ValueError(
            f"expected start and end to span an integer number of steps, "
            f"found span {end_ts - start_ts} with step {step_td}"
        )
    expected_rows = span // step_i + 1

    one_us_i = int(pd.Timedelta("1us").as_unit(unit).asm8.astype(np.int64))

    reader = csv.reader(_decoded_lines(scores))
    streaks: list[tuple[int, int]] = []
    in_streak = False
    streak_start = 0
    row_index = 0

    while True:
        chunk = list(islice(reader, int(chunk_rows)))
        if not chunk:
            break
        for row in chunk:
            if len(row) != expected_columns:
                raise ValueError(
                    f"expected {expected_columns} columns, found {len(row)} at row {row_index}"
                )
            active_row = False
            for column_index, cell in enumerate(row):
                if _parse_binary_value(cell, row_index, column_index):
                    active_row = True
            if active_row:
                if not in_streak:
                    streak_start = row_index
                    in_streak = True
            elif in_streak:
                streaks.append((streak_start, row_index - 1))
                in_streak = False
            row_index += 1

    if in_streak:
        streaks.append((streak_start, row_index - 1))

    if row_index != expected_rows:
        raise ValueError(f"expected {expected_rows} rows, found {row_index}")

    dtype = np.dtype(f"datetime64[{unit}]")
    if not streaks:
        return pd.DataFrame(
            {
                "start": pd.Series(dtype=dtype),
                "end": pd.Series(dtype=dtype),
            }
        )

    starts = np.array([start_i + first * step_i for first, _ in streaks], dtype=np.int64).view(
        dtype
    )
    ends = np.array(
        [start_i + (last + 1) * step_i - one_us_i for _, last in streaks], dtype=np.int64
    ).view(dtype)
    return pd.DataFrame({"start": starts, "end": ends})
