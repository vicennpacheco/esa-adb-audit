"""Synthetic checks of the three learned weights. Expected numbers were worked out by hand."""

import sys
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from esa_audit.bench import CONFIG as MAIN_CONFIG
from esa_audit.bench import archive_moments, first_alerts, vector_for
from esa_audit.evaluation import Rate, Report
from esa_audit.experiment import HOUR, Config, Window, prepare_window
from esa_audit.manifest import Manifest
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import AlwaysEmit
from esa_audit.training import Case
from esa_audit.verdict import evaluate_verdict
from esa_audit.weights import (
    choose_threshold,
    contributions,
    distance_scale,
    eligible,
    exact_chance,
    first_crops,
    fit_weights,
    improves,
    learn,
    near_edges,
    passes_filter,
    policy,
    silence_trial,
    weigh,
)

START = pd.Timestamp("2000-01-01")
DAY = pd.Timedelta("1D")


def archive(*rows: tuple[str, str, float, float]) -> pd.DataFrame:
    """Build first crops from (event, label, opening day, last day)."""
    return pd.DataFrame(
        {
            "event_id": [row[0] for row in rows],
            "label": [row[1] for row in rows],
            "opening": [START + row[2] * DAY for row in rows],
            "end": [START + row[3] * DAY for row in rows],
        }
    )


def vectors(*rows: tuple[float, float, float]) -> np.ndarray:
    return np.array(rows, dtype=float)


# The formula.


def test_weights_follow_the_formula():
    crops = archive(("n1", "normal", 0, 1), ("n2", "normal", 2, 3), ("f", "anomaly", 4, 5))
    # n2 asks n1: squares 1, 4, 1. f asks n1 (9, 0, 1) and n2 (4, 4, 0): means 6.5, 2, 0.5.
    fit = fit_weights(crops, vectors((0, 0, 0), (1, 2, 1), (3, 0, 1)))
    assert fit.learned
    assert (fit.anomalies, fit.normals) == (1, 1)
    np.testing.assert_allclose(fit.weights, [1 + 5.5 / 7.5, 1 - 2 / 6, 1 - 0.5 / 1.5])


def test_equal_differences_give_weight_one_and_so_does_nothing_at_all():
    crops = archive(("n1", "normal", 0, 1), ("n2", "normal", 2, 3), ("f", "anomaly", 2, 3))
    fit = fit_weights(crops, vectors((0, 0, 0), (2, 1, 0), (-2, 1, 0)))
    assert fit.learned
    assert fit.weights.tolist() == [1, 1, 1]


def test_each_event_weighs_the_same_however_many_pairs_it_has():
    crops = archive(
        ("n1", "normal", 0, 1),
        ("f1", "anomaly", 2, 3),  # One pair, with a square of 4.
        ("n2", "normal", 4, 5),  # One pair: 1.
        ("f2", "anomaly", 6, 7),  # Two pairs, 16 and 9: 12.5.
    )
    values = vectors((0, 0, 0), (2, 0, 0), (1, 0, 0), (4, 0, 0))
    difference = (4 + 12.5) / 2
    fit = fit_weights(crops, values)
    assert fit.weights[0] == pytest.approx(1 + (difference - 1) / (difference + 1))
    assert (fit.anomalies, fit.normals) == (2, 1)


@pytest.mark.parametrize(
    "crops",
    [
        archive(("n1", "normal", 0, 1), ("f", "anomaly", 2, 3)),  # No normal has a precedent.
        archive(("n1", "normal", 0, 1), ("n2", "normal", 2, 3)),  # No anomaly.
        archive(("f", "anomaly", 0, 1), ("n1", "normal", 2, 3)),  # Nobody has a precedent.
    ],
)
def test_without_pairs_of_both_kinds_the_window_uses_a(crops):
    values = np.arange(3.0 * len(crops)).reshape(-1, 3)
    fit = fit_weights(crops, values)
    assert not fit.learned
    assert fit.weights.tolist() == [1, 1, 1]
    np.testing.assert_array_equal(weigh(values, fit.weights), values)


def test_if_every_weight_is_zero_the_window_uses_a():
    # The anomaly equals the only normal known by then. The other normal does not.
    crops = archive(("n1", "normal", 0, 1), ("n2", "normal", 2, 9), ("f", "anomaly", 4, 5))
    fit = fit_weights(crops, vectors((0, 0, 0), (1, 1, 1), (0, 0, 0)))
    assert (fit.anomalies, fit.normals) == (1, 1)
    assert not fit.learned
    assert fit.weights.tolist() == [1, 1, 1]


@pytest.mark.parametrize(("opening", "used"), [(1.0, False), (1.01, True)])
def test_a_normal_only_counts_once_it_is_over(opening, used):
    crops = archive(("n1", "normal", 0, 1), ("n2", "normal", 5, 6), ("f", "anomaly", opening, 6))
    assert fit_weights(crops, np.eye(3)).learned is used


@pytest.mark.parametrize(("opening", "used"), [(0.25, False), (0.26, True)])
def test_a_normal_only_counts_once_its_crop_was_decided(opening, used):
    # n1 ends after 0.1 days, but its crop is complete six hours after it opens.
    crops = archive(("n1", "normal", 0, 0.1), ("n2", "normal", 5, 6), ("f", "anomaly", opening, 6))
    assert fit_weights(crops, np.eye(3)).learned is used


# The distance.


def test_the_weighted_distance_is_the_root_of_the_weighted_mean():
    weights = np.array([2.0, 1.0, 0.0])
    a, b = np.array([1.0, 2, 3, 0, 0, 0]), np.zeros(6)
    memory = NearestMemory(
        {}, threshold=1, contrast=True, examples=[Example("n@0h", weigh(b, weights), "normal")]
    )
    # Means of the two channels: 0.5, 2 and 4.5. Weighted: (2 * 0.5 + 1 * 2) / 3 = 1.
    assert memory._distances(weigh(a, weights)) == pytest.approx([1.0])
    parts = contributions(weigh(a, weights), weigh(b, weights))
    assert list(parts.values()) == pytest.approx([1 / 3, 2 / 3, 0])


def test_moving_whole_channels_changes_neither_weights_nor_distances():
    rng = np.random.default_rng(0)
    values = rng.normal(size=(8, 5 * 3))
    labels = ["normal", "anomaly"] * 4
    crops = archive(*((f"id_{i}", label, i, i + 0.5) for i, label in enumerate(labels)))
    order = rng.permutation(5)
    moved = values.reshape(8, 5, 3)[:, order].reshape(8, 15)
    fit, other = fit_weights(crops, values), fit_weights(crops, moved)
    np.testing.assert_allclose(other.weights, fit.weights)
    first, second = (weigh(v, fit.weights) for v in (values, moved))
    np.testing.assert_allclose(
        np.linalg.norm(first[1:] - first[0], axis=1),
        np.linalg.norm(second[1:] - second[0], axis=1),
    )
    assert distance_scale(second) == pytest.approx(distance_scale(first))


def test_the_scale_is_the_median_of_the_positive_distances():
    # Distances: 0, 3, 3, 9, 9 and 6. Without the zero, the median is 6.
    assert distance_scale(vectors((0, 0, 0), (0, 0, 0), (3, 3, 3), (9, 9, 9))) == pytest.approx(6)
    assert distance_scale(vectors((1, 1, 1), (1, 1, 1))) is None
    assert distance_scale(vectors((1, 1, 1))) is None
    assert distance_scale(np.empty((0, 3))) is None


@pytest.mark.parametrize(("fraction", "height"), [(0.25, -0.75), (0.5, -1.5)])
def test_an_alert_exactly_at_the_threshold_is_silenced(fraction, height):
    # The two past events are at 3. Rounding the scale in another way would emit the alert.
    scale = distance_scale(vectors((0, 0, 0), (3, 3, 3)))
    examples = [Example("n@0h", np.zeros(3), "normal"), Example("f@0h", np.full(3, 3), "anomaly")]
    alerts = {i: np.full(3, height) for i in range(3)}
    case = replace(small_case(), vectors=alerts, examples=examples)
    decision = policy(case, CONFIG, fraction, scale).decide(0, START)
    assert not decision.emit
    decided = silence_trial([case], [scale], CONFIG, fraction, repeats=5)[2][0]
    assert decided.near_threshold.all()
    assert not decided.near_contrast.any()


def test_a_decision_next_to_the_contrast_is_counted():
    # The memory emits from 1e-9 before the tie, so that is the edge that matters.
    assert near_edges(1.0, 1.0 + 1e-9, 5.0) == (False, True)
    assert near_edges(1.0, 1.0 + 1e-6, 5.0) == (False, False)
    assert near_edges(1.0, np.inf, 1.0 + 1e-13) == (True, False)
    assert near_edges(np.inf, np.inf, 1.0) == (False, False)


def test_an_archive_without_valid_examples_learns_nothing_and_emits():
    moments = pd.DataFrame(columns=["key", "event_id", "label", "opening"])
    fit, scale = learn(moments, [], pd.Series(dtype="datetime64[us]"))
    assert not fit.learned and fit.weights.tolist() == [1, 1, 1]
    assert (fit.anomalies, fit.normals, scale) == (0, 0, None)
    assert isinstance(policy(small_case(), CONFIG, 0.5, scale), AlwaysEmit)


def test_the_first_valid_crop_of_each_event_is_used():
    moments = pd.DataFrame(
        {
            "key": ["a@6h", "a@8h", "b@6h"],
            "event_id": ["a", "a", "b"],
            "label": "normal",
            "opening": [START, START + 2 * HOUR, START],
        }
    )
    ends = pd.Series({"a": START + DAY, "b": START + 2 * DAY})
    values = vectors((np.nan, 0, 0), (1, 1, 1), (2, 2, 2))
    crops, kept = first_crops(moments, values, ends)
    assert crops.key.tolist() == ["a@8h", "b@6h"]
    assert crops.end.tolist() == [START + DAY, START + 2 * DAY]
    assert kept.tolist() == [[1, 1, 1], [2, 2, 2]]


# Nothing learned or decided looks ahead.


def make_archive(later: bool):
    """Return the first crops at day 30. If `later`, everything after it is different."""
    rows = [("n1", "rare", 10), ("f1", "anomaly", 14), ("n2", "rare", 18), ("f2", "anomaly", 22)]
    if later:
        rows += [("n3", "rare", 30.5), ("f3", "anomaly", 32)]
    names, kinds, days = zip(*rows, strict=True)
    starts = [START + day * DAY for day in days]
    ends = [start + 3 * HOUR for start in starts]
    events = pd.DataFrame(
        {
            "event_id": names,
            "category": kinds,
            "event_class": "x",
            "start": starts,
            "end": ends,
            "split": "train",
        }
    )
    intervals = events[["event_id", "start", "end"]].assign(channel="a")
    index = pd.date_range(START, START + 40 * DAY, freq="10min")
    rng = np.random.default_rng(3)
    grid = pd.DataFrame(rng.normal(size=(len(index), 2)), index=index, columns=["a", "b"])
    for start, height in zip(starts[:4], [3, 9, 4, 1], strict=True):
        grid.loc[start : start + 3 * HOUR, "a"] += height
    before = START + 30 * DAY
    if later:
        grid.loc[grid.index >= before] = 1000.0
    moments = archive_moments(Manifest(events, intervals), before)
    scale = pd.Series({"a": 1.0, "b": 1.0})
    values = np.array([vector_for("A", grid, opening, scale=scale) for opening in moments.opening])
    return first_crops(moments, values, events.set_index("event_id")["end"])


def test_the_future_changes_neither_weights_nor_scale():
    (crops, values), (other_crops, other) = make_archive(False), make_archive(True)
    fit = fit_weights(crops, values)
    assert fit.learned
    assert not np.allclose(fit.weights, 1)
    pd.testing.assert_frame_equal(crops, other_crops)
    assert fit_weights(other_crops, other).weights.tolist() == fit.weights.tolist()
    assert distance_scale(other) == distance_scale(values)


def small_case(last: float = 0.0, end: float = 1.5) -> Case:
    """Three alerts of three rare events. `last` and `end` change what comes after the second."""
    names = ["r0", "r1", "r2"]
    times = [START + i * DAY for i in range(3)]
    notes = pd.DataFrame(
        {
            "notification_id": range(3),
            "window_start": times,
            "decision_time": [time + 6 * HOUR for time in times],
        }
    )
    events = pd.DataFrame(
        {
            "event_id": names,
            "category": "rare",
            "event_class": "x",
            "start": times,
            "end": [times[0] + HOUR, START + end * DAY, times[2] + HOUR],
            "split": "test",
        }
    )
    matches = pd.DataFrame({"notification_id": range(3), "event_id": names})
    window = Window(notes, matches, events, set(names), set(), 100.0, 3.0)
    alerts = {0: np.zeros(3), 1: np.full(3, 0.4), 2: np.full(3, last)}
    return Case("smed", "w", window, alerts, [Example("n@0h", np.ones(3), "normal")])


CONFIG = Config(HOUR, 6 * HOUR, DAY, 9 * HOUR, 7 * DAY, 9.0, True)


def test_the_future_does_not_change_a_decision():
    _, _, first = silence_trial([small_case()], [1.0], CONFIG, 0.5, repeats=5)
    _, _, second = silence_trial([small_case(last=50, end=9)], [1.0], CONFIG, 0.5, repeats=5)
    # The first alert is at 1 from the example. The second is at 0.4 from the first.
    assert first[0].emitted.tolist() == [True, False, False]
    assert second[0].emitted.tolist()[:2] == [True, False]


def test_the_threshold_is_a_fraction_of_the_scale_and_no_scale_means_emit():
    case = small_case()
    assert policy(case, CONFIG, 0.25, 2.0)._threshold == 0.5
    assert isinstance(policy(case, CONFIG, 0.25, None), AlwaysEmit)


# First filter.


def bench(window: str, hits: int, rares: int, confused: int, faults: int, own=1, archive=10):
    """Make a bench where `own` of the `archive` events are rares of the class asked for."""
    return pd.DataFrame(
        {
            "window": window,
            "event_id": [f"{window}{i}" for i in range(rares + faults)],
            "category": ["rare"] * rares + ["anomaly"] * faults,
            "clear": True,
            "hit": [i < hits for i in range(rares)] + [False] * faults,
            "confused": [False] * rares + [i < confused for i in range(faults)],
            "abstained": False,
            "own_class": own,
            "normals": archive - 1,
            "anomalies": 1,
        }
    )


@pytest.mark.parametrize(
    ("hits", "confusions", "expected"),
    [(1, 0, True), (1, -1, True), (0, -1, True), (0, 0, False), (5, 1, False), (-1, -9, False)],
)
def test_one_measure_must_improve_without_harming_the_other(hits, confusions, expected):
    assert improves(hits, confusions) is expected


def test_the_filter_repeats_the_comparison_without_each_window():
    before = pd.concat([bench("a", 1, 4, 3, 5), bench("b", 2, 4, 3, 5)])
    both = pd.concat([bench("a", 2, 4, 3, 5), bench("b", 2, 4, 2, 5)])
    table = passes_filter(before, both)
    assert table.without.tolist() == ["none", "a", "b"]
    assert table[["R_change", "C_change"]].to_numpy().tolist() == [[1, -1], [0, -1], [1, 0]]
    assert table.passes.all()
    # Everything gained comes from window a.
    single = passes_filter(before, pd.concat([bench("a", 3, 4, 3, 5), bench("b", 2, 4, 3, 5)]))
    assert single.passes.tolist() == [True, False, True]


@pytest.mark.parametrize(("hits", "expected"), [(8, False), (9, True)])
def test_a_tie_with_chance_does_not_pass(hits, expected):
    # Six rares in each window: 3 + 1.5 + 2 + 1.5 = 8. As floats the sum falls just below 8.
    chances = [(6, 12), (3, 12), (4, 12), (3, 12)]
    before, after = (
        pd.concat([bench(str(i), n, 6, c, 5, *chance) for i, chance in enumerate(chances)])
        for n, c in [(1, 3), (2, 2)]
    )
    after.loc[(after.window == "0") & (after.category == "rare"), "hit"] = [
        i < hits - 6 for i in range(6)
    ]
    assert after.hit.sum() == hits
    assert exact_chance(after) == 8
    assert passes_filter(before, after).passes.iloc[0] == expected


def test_an_abstention_has_no_chance():
    table = bench("a", 0, 4, 0, 0, own=1, archive=3)
    table.loc[0, "abstained"] = True
    assert exact_chance(table) == Fraction(3, 3)


def test_an_unclear_rare_does_not_count_in_the_filter():
    before, after = bench("a", 1, 4, 3, 5), bench("a", 2, 4, 3, 5)
    before.loc[1, "clear"] = after.loc[1, "clear"] = False
    assert passes_filter(before, after).R_change.iloc[0] == 0


# Second filter.


def report(avoided: int, lost: int, rares: int = 25, faults: int = 48) -> Report:
    return Report(
        Rate(faults - lost, 53),
        Rate(rares - avoided, 30),
        Rate(0, 0),
        Rate(0, 0),
        0,
        None,
        0.0,
        None,
        frozenset(f"f{i}" for i in range(lost, faults)),
        frozenset(f"r{i}" for i in range(avoided, rares)),
    )


def verdict(avoided: int = 13, lost: int = 1, as_good: int = 99, **base: int):
    """Give `as_good` of 2000 draws the result of the memory and nothing to the others."""
    draws = [report(avoided, lost, **base)] * as_good + [report(0, lost, **base)] * (2000 - as_good)
    return evaluate_verdict(report(0, 0, **base), report(avoided, lost, **base), draws)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, True),
        ({"avoided": 12}, False),
        ({"rares": 24, "avoided": 12}, True),  # Half, rounded up, whatever the denominator.
        ({"rares": 24, "avoided": 11}, False),
        ({"rares": 27, "avoided": 13}, False),
        ({"rares": 27, "avoided": 14}, True),
        ({"lost": 0}, True),
        ({"lost": 2}, False),
        ({"as_good": 100}, False),
        ({"faults": 10}, True),
        ({"faults": 9}, False),
        ({"rares": 9, "avoided": 9}, False),
    ],
)
def test_every_limit_must_hold(changes, expected):
    assert eligible(verdict(**changes), set()) is expected


def test_anomalies_hidden_by_an_edge_can_veto_a_useful_verdict():
    assert verdict(lost=1).status == "useful"  # The verdict itself does not know about them.
    assert not eligible(verdict(lost=1), {"edge"})
    assert not eligible(verdict(lost=0), {"edge", "other"})
    assert eligible(verdict(lost=0), {"edge"})


def test_ties_between_thresholds_follow_the_written_order():
    rows = pd.DataFrame(
        {
            "fraction": [0.25, 0.5],
            "eligible": True,
            "lost_total": [1, 1],
            "avoided": [13, 14],
            "silenced": [20, 30],
        }
    )
    assert choose_threshold(rows) == 0.5
    assert choose_threshold(rows.assign(lost_total=[0, 1])) == 0.25
    assert choose_threshold(rows.assign(avoided=13)) == 0.25
    assert choose_threshold(rows.assign(avoided=13, silenced=20)) == 0.25
    assert choose_threshold(rows.assign(eligible=[True, False])) == 0.25
    assert choose_threshold(rows.assign(eligible=False)) is None


# The whole measurement, with made-up events and vectors.


class SyntheticCase:
    """Rares and faults every two days. They differ in the mean; the peak is only noise."""

    def __init__(self, first: int, last: int, noise: float) -> None:
        days = np.arange(0, 120, 2)
        starts = [START + int(day) * DAY for day in days]
        kinds = np.where(days % 4 == 0, "rare", "anomaly")
        events = pd.DataFrame(
            {
                "event_id": [f"id_{day}" for day in days],
                "category": kinds,
                "event_class": np.where(kinds == "rare", "x", "y"),
                "start": starts,
                "end": [start + 2 * HOUR for start in starts],
                "split": "train",
            }
        )
        intervals = events[["event_id", "start", "end"]].assign(channel="a")
        self.name, self.start = f"{first}-{last}", START + first * DAY
        self.manifest = Manifest(events, intervals)
        end = START + last * DAY
        self.window = prepare_window(
            intervals[["start", "end"]],
            self.manifest,
            MAIN_CONFIG,
            start=self.start,
            end=end,
            test_start=end,
        )
        self.moments = archive_moments(self.manifest, self.start)
        self.first = first_alerts(self.window)
        self.classes = events.set_index("event_id")["event_class"]
        rng = np.random.default_rng(0)
        peaks = pd.Series(rng.normal(scale=noise, size=len(days)), index=events.event_id)
        means = pd.Series(np.where(kinds == "rare", 0.0, 1.0), index=events.event_id)
        self.values = {i: np.array([means[i], peaks[i], 0.1 * peaks[i]]) for i in events.event_id}

    def vectors(self, name: str) -> tuple[dict[int, np.ndarray], list[Example]]:
        assert name == "A"
        matches = self.window.matches.itertuples()
        alerts = {row.notification_id: self.values[row.event_id] for row in matches}
        rows = self.moments.itertuples()
        return alerts, [Example(row.key, self.values[row.event_id], row.label) for row in rows]


def run_script(cases):
    sys.path.insert(0, str(Path(__file__).parents[1] / "docs" / "resultados"))
    try:
        from pesos import run
    finally:
        sys.path.pop(0)
    return run(cases, repeats=200)


def test_the_measurement_runs_from_the_archive_to_the_choice():
    tables = run_script([SyntheticCase(40, 80, 3.0), SyntheticCase(80, 120, 3.0)])
    fit = tables["ajuste"]
    assert fit.learned.all()
    assert (fit.weight_mean > 1).all() and (fit.weight_mean > fit.weight_peak).all()
    assert tables["filtro"].passes.all()
    trials = tables["silencios"]
    assert trials.fraction.tolist() == [0.25, 0.5]
    assert trials.known_rares.tolist() == [20, 20]
    assert trials.chosen.sum() == trials.eligible.any()
    assert (trials.lost_total == trials.lost + trials.lost_at_edges).all()

    # The three parts add up to the squared distance, for each winner and each silence.
    parts = ["part_mean", "part_peak", "part_dispersion"]
    asked = tables["eventos"]
    np.testing.assert_allclose(asked[parts].sum(axis=1), asked.distance**2)
    silences = tables["decisiones"][~tables["decisiones"].emitted]
    assert len(silences)
    np.testing.assert_allclose(silences[parts].sum(axis=1), silences.to_normal**2)

    summary = tables["resumen"].set_index("bench")
    assert summary.R["P"] > summary.R["A"]
    # There is only one class of rares, so shuffling classes changes nothing.
    assert (summary.permuted_as_good == 1000).all()
    assert {"near_contrast", "R_chance", "C_chance"} <= set(summary)
    assert tables["clases"].groupby("bench").R.sum().to_dict() == summary.R.to_dict()
    assert set(tables["silencios_clase"].columns) >= {"event_class", "avoided", "lost"}


def test_no_silence_is_tried_if_nothing_is_better_recognized():
    # Without noise A is already perfect, so there is nothing to improve.
    tables = run_script([SyntheticCase(40, 80, 0.0), SyntheticCase(80, 120, 0.0)])
    assert not tables["filtro"].passes.any()
    assert "silencios" not in tables


def test_the_candidate_is_compared_with_its_own_chance():
    before = pd.concat([bench(name, 0, 2, 0, 0, own=1, archive=2) for name in ("a", "b")])
    before = before.reset_index(drop=True)
    after = before.copy()
    after.loc[[0, 2], "hit"] = True
    after.loc[1, "abstained"] = True
    # Two hits beat the 3/2 expected of three answers, but not the 2 expected of all four.
    assert passes_filter(before, after).passes.all()
