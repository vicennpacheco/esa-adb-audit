"""Read the published Telemanom-ESA-Pruned predictions, which are already binary."""

import hashlib
import re
from collections.abc import Mapping, Sequence
from typing import BinaryIO

import numpy as np
import pandas as pd

STEP = pd.Timedelta("30s")

# Telemanom-ESA parameters in kplabs-pl/ESA-ADB@c0b6b727:
# window_size=250, smoothing_window_size=30, batch_size=70.
# The first window decides cells < 250 + 30 * 70 = 2,350 up to 1,599 steps late.
INITIAL_DISCARD_STEPS = 2_350
# Steady-state worst delay: 69 steps within a 70-step batch plus 1 step on the
# boundary cell from the half-open slice thresholded_scores[start_idx:end_idx].
CAUSAL_DELAY_STEPS = 70
# Discard the last 2 * 70 = 140 cells: the final 70 would land past `end` after
# shifting, and [N - 140, N - 71] can leak up to 139 steps in the multi-channel
# TelemanomThresholding route when N % 70 != 0.
FINAL_DISCARD_STEPS = 140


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
    expected_sha256: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    step: pd.Timedelta = STEP,
    chunk_rows: int = 500_000,
) -> pd.DataFrame:
    """Verify a seekable CSV against a saved SHA-256, then return causal alarm spans."""
    if step <= pd.Timedelta(0) or end < start or (end - start) % step != pd.Timedelta(0):
        raise ValueError(
            f"Expected end to be a whole number of steps after start: {start}, {end}, {step}"
        )
    expected_rows = (end - start) // step + 1
    expected_columns = len(hyper_params["target_channels"])

    scores.seek(0)
    actual = hashlib.file_digest(scores, "sha256").hexdigest()
    if actual != expected_sha256.lower():
        raise ValueError(
            f"Telemanom CSV SHA-256 mismatch: expected {expected_sha256}, found {actual}"
        )
    scores.seek(0)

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

    valid_end = max(INITIAL_DISCARD_STEPS, len(alarms) - FINAL_DISCARD_STEPS)
    kept = alarms[INITIAL_DISCARD_STEPS:valid_end]

    # +1 where a run of alarms begins, -1 just after it ends.
    changes = np.diff(kept.astype(np.int8), prepend=0, append=0)
    shift = INITIAL_DISCARD_STEPS + CAUSAL_DELAY_STEPS
    first = np.flatnonzero(changes == 1) + shift
    after_last = np.flatnonzero(changes == -1) + shift
    return pd.DataFrame(
        {
            "start": start + first * step,
            "end": start + after_last * step - pd.Timedelta("1us"),
        }
    )
