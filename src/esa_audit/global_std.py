"""GlobalSTD anomaly detector on a 30-second telemetry grid.

This implementation does not include the official sample restoration step because it
uses test labels; the official replica is implemented separately.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class GlobalStdModel:
    """Per-channel mean and standard deviation parameters for GlobalSTD."""

    mean: pd.Series
    std: pd.Series


def fit_global_std(grid: pd.DataFrame, annotated: pd.DataFrame) -> GlobalStdModel:
    """Fit per-channel mean and ddof=0 std in float64 on unannotated, non-NaN cells."""
    if not grid.index.equals(annotated.index):
        raise ValueError("grid and annotated must have identical indices")
    if not grid.columns.equals(annotated.columns):
        raise ValueError("grid and annotated must have identical columns")

    means: dict[str, float] = {}
    stds: dict[str, float] = {}
    for col in grid.columns:
        values = grid[col].to_numpy(dtype=np.float64, copy=False)
        is_annotated = annotated[col].to_numpy(dtype=bool, copy=False)
        valid = (~is_annotated) & (~np.isnan(values))
        if not valid.any():
            raise ValueError(f"Channel {col!r} has no valid unannotated cells")

        clean = values[valid]
        ch_mean = float(np.mean(clean, dtype=np.float64))
        ch_std = float(np.std(clean, ddof=0, dtype=np.float64))
        if ch_std == 0.0:
            ch_std = 1.0

        means[col] = ch_mean
        stds[col] = ch_std

    return GlobalStdModel(
        mean=pd.Series(means, index=grid.columns, dtype=np.float64),
        std=pd.Series(stds, index=grid.columns, dtype=np.float64),
    )


def detect(model: GlobalStdModel, grid: pd.DataFrame, *, tol: float) -> pd.DataFrame:
    """Flag cells strictly outside [mean - tol * std, mean + tol * std]; NaN yields False."""
    if not np.isfinite(tol) or tol < 0.0:
        raise ValueError(f"tol must be finite and >= 0, got {tol!r}")

    if not model.mean.index.equals(model.std.index):
        raise ValueError("model.mean and model.std must have identical channel indices")

    model_channels = list(model.mean.index)
    grid_channels = list(grid.columns)
    if len(grid_channels) != len(set(grid_channels)) or set(grid_channels) != set(model_channels):
        raise ValueError(
            f"grid channels {grid_channels!r} do not match model channels {model_channels!r}"
        )

    flags: dict[str, np.ndarray] = {}
    for col in grid_channels:
        ch_mean = float(model.mean[col])
        ch_std = float(model.std[col])
        upper = ch_mean + tol * ch_std
        lower = ch_mean - tol * ch_std
        values = grid[col].to_numpy(dtype=np.float64, copy=False)
        flags[col] = (values > upper) | (values < lower)

    return pd.DataFrame(flags, index=grid.index, columns=grid.columns, dtype=bool)
