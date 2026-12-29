"""Tests for the GlobalSTD anomaly detector."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from esa_audit.global_std import GlobalStdModel, detect, fit_global_std
from esa_audit.grid import STEP, flags_to_active


def _make_grid(data: dict[str, list[float]], *, start: str = "2020-01-01 00:00:00") -> pd.DataFrame:
    n = len(next(iter(data.values()))) if data else 0
    index = pd.date_range(start, periods=n, freq=STEP)
    return pd.DataFrame({k: np.array(v, dtype=np.float32) for k, v in data.items()}, index=index)


def test_fit_global_std_ignores_annotated_and_nan_cells() -> None:
    grid = _make_grid({"ch1": [np.nan, 10.0, 20.0, 1e9, 30.0]})
    annotated = pd.DataFrame(
        {"ch1": [False, False, False, True, False]},
        index=grid.index,
    )
    grid_copy = grid.copy(deep=True)
    ann_copy = annotated.copy(deep=True)

    model = fit_global_std(grid, annotated)

    assert isinstance(model, GlobalStdModel)
    expected_mean = 20.0
    expected_std = float(np.std([10.0, 20.0, 30.0], ddof=0))
    assert model.mean["ch1"] == pytest.approx(expected_mean)
    assert model.std["ch1"] == pytest.approx(expected_std)
    assert model.mean.dtype == np.float64
    assert model.std.dtype == np.float64
    pd.testing.assert_frame_equal(grid, grid_copy)
    pd.testing.assert_frame_equal(annotated, ann_copy)


def test_fit_global_std_constant_channel_uses_std_one() -> None:
    grid = _make_grid({"const_ch": [5.0, 5.0, 5.0, 5.0]})
    annotated = pd.DataFrame({"const_ch": [False, False, False, False]}, index=grid.index)

    model = fit_global_std(grid, annotated)

    assert model.mean["const_ch"] == pytest.approx(5.0)
    assert model.std["const_ch"] == pytest.approx(1.0)

    flags = detect(model, _make_grid({"const_ch": [5.0, 7.0, 7.5, 2.5]}), tol=2.0)
    assert flags["const_ch"].tolist() == [False, False, True, True]


def test_fit_global_std_no_valid_cells_raises_with_channel_name() -> None:
    grid = _make_grid({"ok_ch": [1.0, 2.0], "bad_ch": [np.nan, 100.0]})
    annotated = pd.DataFrame(
        {"ok_ch": [False, False], "bad_ch": [False, True]},
        index=grid.index,
    )

    with pytest.raises(ValueError, match="bad_ch"):
        fit_global_std(grid, annotated)


def test_fit_global_std_accumulates_in_float64() -> None:
    # Values around 1e7 with tiny 0.5 spacing would lose variance precision in float32.
    base = 10_000_000.0
    values = [base, base + 1.0, base + 2.0, base + 3.0] * 100
    index = pd.date_range("2020-01-01 00:00:00", periods=len(values), freq=STEP)
    grid = pd.DataFrame({"ch1": np.array(values, dtype=np.float64)}, index=index)
    annotated = pd.DataFrame({"ch1": np.zeros(len(values), dtype=bool)}, index=index)

    model = fit_global_std(grid, annotated)

    assert model.mean["ch1"] == pytest.approx(base + 1.5, rel=0.0, abs=1e-9)
    assert model.std["ch1"] == pytest.approx(np.sqrt(1.25), rel=0.0, abs=1e-9)


def test_detect_strict_threshold_and_nan_never_alerts() -> None:
    model = GlobalStdModel(
        mean=pd.Series({"ch1": 10.0}, dtype=np.float64),
        std=pd.Series({"ch1": 2.0}, dtype=np.float64),
    )
    # With tol=3.0, bounds are [4.0, 16.0]; exact boundary values must NOT alert.
    grid = _make_grid({"ch1": [np.nan, 4.0, 16.0, 3.999, 16.001, 10.0]})
    grid_copy = grid.copy(deep=True)

    flags = detect(model, grid, tol=3.0)

    assert list(flags.columns) == ["ch1"]
    assert flags.index.equals(grid.index)
    assert flags["ch1"].dtype == bool
    assert flags["ch1"].tolist() == [False, False, False, True, True, False]
    pd.testing.assert_frame_equal(grid, grid_copy)


def test_detect_matches_channels_by_name_not_position() -> None:
    model = GlobalStdModel(
        mean=pd.Series({"ch1": 0.0, "ch2": 100.0}, dtype=np.float64),
        std=pd.Series({"ch1": 1.0, "ch2": 10.0}, dtype=np.float64),
    )

    flags = detect(model, _make_grid({"ch2": [100.0, 0.0], "ch1": [0.0, 5.0]}), tol=3.0)

    assert flags["ch1"].tolist() == [False, True]
    assert flags["ch2"].tolist() == [False, True]


def test_detect_mismatched_channels_raises() -> None:
    model = GlobalStdModel(
        mean=pd.Series({"ch1": 0.0, "ch2": 0.0}, dtype=np.float64),
        std=pd.Series({"ch1": 1.0, "ch2": 1.0}, dtype=np.float64),
    )

    with pytest.raises(ValueError):
        detect(model, _make_grid({"ch1": [0.0]}), tol=3.0)

    with pytest.raises(ValueError):
        detect(model, _make_grid({"ch1": [0.0], "ch3": [0.0]}), tol=3.0)


def test_detect_negative_or_non_finite_tol_raises() -> None:
    model = GlobalStdModel(
        mean=pd.Series({"ch1": 0.0}, dtype=np.float64),
        std=pd.Series({"ch1": 1.0}, dtype=np.float64),
    )
    grid = _make_grid({"ch1": [0.0]})

    with pytest.raises(ValueError):
        detect(model, grid, tol=-1.0)

    with pytest.raises(ValueError):
        detect(model, grid, tol=float("nan"))


def test_leading_nan_never_produces_active_span() -> None:
    train_grid = _make_grid({"ch1": [np.nan, np.nan, 0.0, 2.0]})
    train_ann = pd.DataFrame({"ch1": [False, False, False, False]}, index=train_grid.index)
    model = fit_global_std(train_grid, train_ann)

    eval_grid = _make_grid({"ch1": [np.nan, np.nan, 1.0, 1.0]})
    flags = detect(model, eval_grid, tol=1.0)
    active = flags_to_active(flags)

    assert not flags.to_numpy().any()
    assert active.empty
