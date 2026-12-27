"""Causal summaries of telemetry around a notification."""

import numpy as np
import pandas as pd


def simple_descriptor(
    grid: pd.DataFrame,
    time: pd.Timestamp,
    *,
    window: pd.Timedelta,
    reference: pd.Timedelta,
    scale: pd.Series,
) -> np.ndarray:
    """Compare each channel's recent values with the preceding reference period."""
    if window <= pd.Timedelta(0) or reference <= pd.Timedelta(0):
        raise ValueError("Window and reference must be positive")
    scales = scale.reindex(grid.columns).to_numpy(dtype=float)
    if not np.isfinite(scales).all() or (scales <= 0).any():
        raise ValueError("Each channel needs a finite positive scale")

    boundary = time - window
    start, split, stop = grid.index.searchsorted(
        [boundary - reference, boundary, time], side="right"
    )
    past = grid.iloc[start:split]
    recent = grid.iloc[split:stop]
    result = np.full((len(grid.columns), 3), np.nan)
    for i, unit in enumerate(scales):
        baseline = past.iloc[:, i].dropna().to_numpy(dtype=float)
        values = recent.iloc[:, i].dropna().to_numpy(dtype=float)
        if not len(baseline) or not len(values):
            continue

        deviations = values - baseline.mean()
        peak = deviations[np.abs(deviations).argmax()]
        changes = np.array([deviations.mean(), peak]) / unit
        result[i, :2] = np.sign(changes) * np.log1p(np.abs(changes))
        smoothing = 0.01 * unit
        result[i, 2] = np.log((values.std() + smoothing) / (baseline.std() + smoothing))
    return result.ravel()
