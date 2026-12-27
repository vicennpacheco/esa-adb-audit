"""GlobalSTD detector: flag values far from the training mean.

The official preparation also restores annotated samples lost when resampling. That uses
test labels, so it is left out here; the official replica will be a separate step.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class GlobalStdModel:
    """Training mean and standard deviation of each channel."""

    mean: pd.Series
    std: pd.Series


def fit_global_std(grid: pd.DataFrame, annotated: pd.DataFrame) -> GlobalStdModel:
    """Learn each channel's normal range from cells without annotations."""
    if not (grid.index.equals(annotated.index) and grid.columns.equals(annotated.columns)):
        raise ValueError("Grid and annotations must have the same rows and columns")
    mean, std = {}, {}
    for name in grid.columns:
        values = grid[name].to_numpy(dtype="float64")
        values = values[~annotated[name].to_numpy() & ~np.isnan(values)]
        if not len(values):
            raise ValueError(f"Channel {name} has no valid unannotated cells")
        mean[name] = values.mean()
        std[name] = values.std() or 1.0  # A constant channel gets 1, as in the official code.
    return GlobalStdModel(pd.Series(mean, dtype="float64"), pd.Series(std, dtype="float64"))


def detect(model: GlobalStdModel, grid: pd.DataFrame, *, tol: float) -> pd.DataFrame:
    """Flag values more than tol standard deviations away from the mean."""
    if not grid.columns.is_unique or set(grid.columns) != set(model.mean.index):
        raise ValueError(f"Expected channels {list(model.mean.index)}, found {list(grid.columns)}")
    if not tol >= 0:  # Also rejects NaN, which would silently disable the detector.
        raise ValueError(f"Expected tol >= 0, found {tol}")
    flags = {}
    for name in grid.columns:
        values = grid[name].to_numpy(dtype="float64")
        margin = tol * model.std[name]
        # Comparisons with missing values are False, so they never raise an alarm.
        flags[name] = (values > model.mean[name] + margin) | (values < model.mean[name] - margin)
    return pd.DataFrame(flags, index=grid.index)
