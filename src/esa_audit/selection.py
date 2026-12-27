"""Choose the memory configuration using training windows only."""

from collections.abc import Sequence
from itertools import pairwise

import pandas as pd

_KEYS = ["config_id", "detector", "window"]
_COUNTS = [
    "alerted_anomalies",  # anomalies alerted without memory
    "lost_anomalies",  # of those, the ones the memory silenced
    "alerted_known_rares",  # known rare events still alerted with memory
    "known_rares",  # all known rare events, alerted or not
    "silenced_notifications",
]


class NoEligibleConfiguration(ValueError):
    """Every configuration loses too many anomalies."""


def temporal_windows(
    boundaries: Sequence[pd.Timestamp], *, test_start: pd.Timestamp
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Return consecutive [start, end) windows; everything before a start is its history."""
    windows = list(pairwise(boundaries))
    if not windows or not all(start < end for start, end in windows):
        raise ValueError("Boundaries must be at least two increasing dates")
    if not boundaries[-1] <= test_start:
        raise ValueError(f"Boundary {boundaries[-1]} is after the test start {test_start}")
    return windows


def choose(results: pd.DataFrame, *, max_lost_fraction: float) -> str:
    """Return the config that repeats least among those losing few enough anomalies.

    `results` has one row of counts per config, detector and window (see `_KEYS` and `_COUNTS`).
    Episode parameters (`gap`, `wait`, `max_duration`) must be fixed before calling `choose`,
    so every config shares the same baseline `alerted_anomalies` per detector and window.
    Ties go to the config that silences least, then to the smallest `config_id`.
    """
    if not 0 <= max_lost_fraction <= 1:
        raise ValueError(f"max_lost_fraction must be between 0 and 1, got {max_lost_fraction}")
    if results[_KEYS + _COUNTS].isna().any(axis=None):
        raise ValueError("Results contain missing values")
    pairs = [results["detector"], results["window"]]
    if (pd.crosstab(results["config_id"], pairs) != 1).any(axis=None):
        raise ValueError("Every config needs exactly one row per detector and window")
    if (results.groupby(["detector", "window"])["known_rares"].nunique() != 1).any():
        raise ValueError("Known rare events must not depend on the config")
    if (results.groupby(["detector", "window"])["alerted_anomalies"].nunique() != 1).any():
        raise ValueError(
            "Baseline alerted_anomalies must not depend on the config; "
            "fix gap, wait, and max_duration before choosing memory parameters"
        )

    # Add up counts first: averaging percentages would give tiny windows too much weight.
    totals = results.groupby("config_id")[_COUNTS].sum()
    if (totals["known_rares"] == 0).any():
        raise ValueError("There are no known rare events to compare")

    # With no alerted anomalies this is 0/0 = NaN, which never passes: safety was not tested.
    lost_fraction = totals["lost_anomalies"] / totals["alerted_anomalies"]
    allowed = totals[lost_fraction <= max_lost_fraction].reset_index()
    if allowed.empty:
        raise NoEligibleConfiguration(
            f"No configuration loses at most {max_lost_fraction:.0%} of anomalies"
        )

    # `known_rares` is the same for every config, so fewer alerts means a lower repetition rate.
    order = ["alerted_known_rares", "silenced_notifications", "config_id"]
    return allowed.sort_values(order)["config_id"].iloc[0]
