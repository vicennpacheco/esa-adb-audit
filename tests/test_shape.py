"""Synthetic checks of the TSPulse input and of its balance with memory A."""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_weights import DAY, START, SyntheticCase

from esa_audit.bench import CONFIG
from esa_audit.experiment import HOUR
from esa_audit.memory import Example, NearestMemory
from esa_audit.shape import CELL, CELLS, balance, cells
from esa_audit.training import Case
from esa_audit.weights import contributions, distance_scale, silence_trial

OPENING = START + 10 * DAY
BEGIN, END = OPENING - 3 * HOUR, OPENING + 6 * HOUR
RESULTS = Path(__file__).parents[1] / "docs" / "resultados"


def make_grid(step: str = "30s") -> pd.DataFrame:
    index = pd.date_range(BEGIN - HOUR, END + HOUR, freq=step)
    return pd.DataFrame(np.zeros((len(index), 2), dtype="float32"), index=index, columns=["a", "b"])


# The input of the model.


def test_the_cells_cover_the_nine_hours_exactly():
    assert CELLS * CELL == END - BEGIN
    assert cells(make_grid(), OPENING).shape == (512, 2)
    assert cells(make_grid(), OPENING).dtype == np.float32


@pytest.mark.parametrize(
    ("time", "cell", "value"),
    [
        (BEGIN, None, 0),  # The left end is out.
        (BEGIN + pd.Timedelta("30s"), 0, 3),  # The first cell holds the samples at 30 and 60 s.
        (END, 511, 2),  # The last one holds three: 60, 30 and 0 s before the end.
        (END + pd.Timedelta("30s"), None, 0),
    ],
)
def test_a_pulse_at_either_end_falls_in_its_cell(time, cell, value):
    grid = make_grid()
    grid.loc[time, "a"] = 6
    found = cells(grid, OPENING)
    expected = np.zeros((512, 2))
    if cell is not None:
        expected[cell, 0] = value  # The mean with the other samples, which are zero.
    np.testing.assert_array_equal(found, expected)


def test_a_sample_on_the_edge_of_two_cells_belongs_to_the_first():
    # 135 samples of 30 s are exactly 64 cells.
    grid = make_grid()
    grid.loc[BEGIN + 135 * pd.Timedelta("30s"), "a"] = 4
    found = cells(grid, OPENING)[:, 0]
    assert np.flatnonzero(found).tolist() == [63]


@pytest.mark.parametrize("step", ["30s", "18s"])
def test_every_sample_counts_once(step):
    grid = make_grid(step)
    inside = (grid.index > BEGIN) & (grid.index <= END)
    grid["a"] = np.arange(len(grid), dtype="float32")
    offsets = grid.index[inside] - BEGIN
    number = np.ceil(offsets / CELL).astype(int) - 1
    expected = [grid["a"][inside][number == i].mean() for i in range(CELLS)]
    np.testing.assert_allclose(cells(grid, OPENING)[:, 0], expected, rtol=1e-6)


def test_gaps_stay_empty_and_a_partial_cell_uses_what_it_has():
    grid = make_grid()
    grid["a"] = 5.0
    # Cells 1 and 2 end at 126.6 and 189.8 s. Cell 1 loses both samples and cell 2 one of two.
    grid.loc[BEGIN + pd.Timedelta("90s") : BEGIN + pd.Timedelta("150s"), "a"] = np.nan
    found = cells(grid, OPENING)
    assert np.flatnonzero(np.isnan(found[:, 0])).tolist() == [1]
    assert found[2, 0] == 5
    assert not np.isnan(found[:, 1]).any()


def test_the_future_does_not_change_the_cells():
    grid = make_grid()
    changed = grid.copy()
    changed.loc[changed.index > END] = 1000
    np.testing.assert_array_equal(cells(grid, OPENING), cells(changed, OPENING))


# The balance of the two blocks.


def moments(*events: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "key": [f"{event}@6h" for event in events],
            "event_id": events,
            "label": "normal",
            "opening": START,
        }
    )


ENDS = pd.Series(START, index=["x", "y", "z"])


def examples(*rows) -> list[Example]:
    names = zip(ENDS.index, rows, strict=False)
    return [Example(f"{name}@6h", np.array(row, dtype=float), "normal") for name, row in names]


def test_a_typical_difference_weighs_the_same_in_each_block():
    # The first block has three numbers and the second six, with far larger values.
    history = examples([0] * 3 + [100] * 6, [2] * 3 + [150] * 6)
    alerts = {0: np.array([2.0] * 3 + [100] * 6), 1: np.array([0.0] * 3 + [150] * 6)}
    vectors, kept, scales = balance(moments("x", "y"), history, alerts, ENDS, width=3)
    assert scales == pytest.approx([2, 50])
    memory = NearestMemory({}, threshold=1, contrast=True, examples=kept)
    # Each alert differs from each event in one whole block: sqrt((1 + 0) / 2).
    for vector in vectors.values():
        assert memory._distances(vector) == pytest.approx([np.sqrt(0.5)] * 2)
    assert distance_scale(np.stack([example.vector for example in kept])) == pytest.approx(1)
    blocks = {"simple": slice(0, 3), "shape": slice(3, None)}
    parts = contributions(kept[0].vector, kept[1].vector, blocks)
    assert parts == pytest.approx({"simple": 0.5, "shape": 0.5})


def test_only_the_simple_block_tells_amplitudes_apart():
    # The model gives the same shape to an event and to another ten times higher.
    history = examples([1] * 3 + [7] * 6, [10] * 3 + [7] * 6, [1] * 3 + [9] * 6)
    _, kept, _ = balance(moments("x", "y", "z"), history, {}, ENDS, width=3)
    combined = NearestMemory({}, threshold=1, contrast=True, examples=kept)
    alone = [Example(e.key, e.vector[3:], e.label) for e in history]
    shape = NearestMemory({}, threshold=1, contrast=True, examples=alone)
    assert shape._distances(alone[0].vector)[1] == 0
    assert combined._distances(kept[0].vector)[1] > 0.5


@pytest.mark.parametrize(
    "history",
    [
        [],
        examples([1, 1, 1, 2]),  # One event has no pairs.
        examples([1, 1, 1, 2], [3, 1, 1, 2]),  # The second block never changes.
        examples([1, 1, 1, 2], [1, 1, 1, 5]),  # The first one never changes.
    ],
)
def test_without_the_scale_of_a_block_nothing_can_be_compared(history):
    vectors, kept, scales = balance(moments("x", "y"), history, {0: np.ones(4)}, ENDS, width=3)
    assert None in scales
    assert kept == []
    assert np.isnan(vectors[0]).all()


def test_an_alert_without_shape_is_emitted_and_leaves_no_distances():
    case = ShapedCase(40, 80, 1.0, "clear")
    vectors, kept = case.shape_vectors()
    lost = next(iter(vectors))
    vectors[lost] = np.full(240, np.nan)
    trial = Case("smed", case.name, case.window, vectors, kept)
    parts = {"part_shape": slice(None)}
    _, _, [decided] = silence_trial([trial], [0.1], CONFIG, 0.5, repeats=1, parts=parts)
    row = decided.set_index("notification_id").loc[lost]
    assert row.emitted
    assert np.isnan(row.to_normal)
    assert not decided.emitted.all()


def test_the_scale_ignores_equal_events():
    history = examples([1, 1, 1, 2], [1, 1, 1, 2], [4, 4, 4, 3])
    assert balance(moments("x", "y", "z"), history, {}, ENDS, width=3)[2] == pytest.approx([3, 1])


# The whole measurement, with made-up shapes instead of the model.


def load_script():
    sys.path.insert(0, str(RESULTS))
    try:
        spec = importlib.util.spec_from_file_location("tspulse", RESULTS / "tspulse.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


class ShapedCase(SyntheticCase):
    """Rares and faults with a clear shape each, a useless one, or none for some alerts."""

    def __init__(self, first: int, last: int, noise: float, shape: str) -> None:
        super().__init__(first, last, noise)
        rng = np.random.default_rng(1)
        self.shapes = {}
        for event_id, kind in self.manifest.events[["event_id", "category"]].itertuples(
            index=False
        ):
            center = float(kind == "rare") if shape == "clear" else 0.0
            size = 0.0 if shape == "flat" else 0.01
            self.shapes[event_id] = center + size * rng.normal(size=240)
        self.missing = shape == "missing"

    def shape_vectors(self) -> tuple[dict[int, np.ndarray], list[Example]]:
        alerts = {
            row.notification_id: self.shapes[row.event_id]
            for row in self.window.matches.itertuples()
        }
        if self.missing:
            alerts = {i: np.full(240, np.nan) for i in alerts}
        rows = self.moments.itertuples()
        return alerts, [Example(row.key, self.shapes[row.event_id], row.label) for row in rows]


def measure(noise: float, shape: str) -> dict[str, pd.DataFrame]:
    script = load_script()
    cases = [ShapedCase(40, 80, noise, shape), ShapedCase(80, 120, noise, shape)]
    return script.run(cases, lambda case: case.shape_vectors(), repeats=200)


def test_the_first_row_that_meets_everything_stops_the_search():
    tables = measure(3.0, "clear")
    summary = tables["resumen"].set_index("bench")
    assert summary.R["3a"] == summary.R["3b"] == summary.rares["A"] > summary.R["A"]
    assert tables["silencios"].variant.unique().tolist() == ["3a"]
    assert tables["silencios"].chosen.sum() == 1
    # 3b is described, but its silences are not tried.
    assert set(tables["filtro"].variant) == {"3a", "3b"}
    parts = ["part_mean", "part_peak", "part_dispersion", "part_shape"]
    asked = tables["eventos"]
    np.testing.assert_allclose(asked[parts].sum(axis=1), asked.distance**2)
    assert asked.loc[asked.bench == "3b", parts[:3]].isna().all(axis=None)
    silences = tables["decisiones"][~tables["decisiones"].emitted]
    assert len(silences)
    np.testing.assert_allclose(silences[parts].sum(axis=1), silences.to_normal**2)
    assert set(zip(tables["cambios"]["from"], tables["cambios"]["to"], strict=True)) == {
        ("A", "3a"),
        ("A", "3b"),
        ("3a", "3b"),
    }


def test_the_second_row_is_measured_when_the_first_one_fails():
    tables = measure(0.0, "useless")  # A is already perfect, so nothing can improve it.
    assert {"A", "3a", "3b"} == set(tables["resumen"].bench)
    assert set(tables["filtro"].variant) == {"3a", "3b"}
    assert "silencios" not in tables


def test_a_model_that_never_changes_leaves_3a_without_scale():
    tables = measure(3.0, "flat")
    assert tables["escalas"][["block_shape", "3a", "3b"]].isna().all(axis=None)
    assert tables["escalas"].block_simple.notna().all()
    summary = tables["resumen"].set_index("bench")
    assert summary.R["3a"] == 0
    assert summary.abstained["3a"] == (tables["eventos"].bench == "3a").sum()


def test_alerts_without_shape_are_never_silenced():
    tables = measure(3.0, "missing")
    summary = tables["resumen"].set_index("bench")
    assert summary.abstained[["3a", "3b"]].tolist() == [summary.abstained["A"] + 40] * 2
    assert (summary.R[["3a", "3b"]] == 0).all()
    assert "silencios" not in tables


# Files between the two programs.


def test_vectors_must_come_from_these_cells(tmp_path):
    script = load_script()
    case = ShapedCase(40, 80, 1.0, "clear")
    folder = tmp_path / case.name
    folder.mkdir()
    alerts, archive = len(case.window.notes), len(case.moments)
    np.savez(folder / "cells.npz", alerts=np.zeros((alerts, 512, 1)))
    digest = script.sha256_file(folder / "cells.npz")
    vectors = np.ones((archive, 240), dtype="float32")
    vectors[0] = np.nan
    saved = {"alerts": np.ones((alerts, 240)), "examples": vectors, "revision": script.REVISION}
    np.savez(folder / "tspulse.npz", cells_sha256=digest, checked=True, **saved)
    found, kept = script.saved_vectors(tmp_path, case)
    assert list(found) == case.window.notes.notification_id.tolist()
    assert [example.key for example in kept] == case.moments.key.tolist()[1:]
    for wrong in [
        {"cells_sha256": "other", "checked": True},
        {"cells_sha256": digest, "checked": False},
        {"cells_sha256": digest, "checked": True, "revision": "other"},
    ]:
        np.savez(folder / "tspulse.npz", **(saved | wrong))
        with pytest.raises(ValueError, match="Extract"):
            script.saved_vectors(tmp_path, case)
