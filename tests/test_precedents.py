"""Synthetic checks of the precedents. Expected numbers were worked out by hand."""

import importlib.util
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_shape import ShapedCase

from esa_audit.bench import CONFIG, first_alerts
from esa_audit.experiment import HOUR, prepare_window
from esa_audit.manifest import Manifest
from esa_audit.memory import Example
from esa_audit.precedents import (
    ONLY_NORMAL,
    judge,
    make_panels,
    past_cases,
    permutations,
    score_events,
    summary,
    upper_limit,
)

RESULTS = Path(__file__).parents[1] / "docs" / "resultados"
DAY = pd.Timedelta("1D")
START = pd.Timestamp("2000-01-11")


def ranked(*cases: tuple[str, str | None, float], alert: int = 0) -> pd.DataFrame:
    """List the cases of one alert as (unit, class of a normal or None for an anomaly, distance)."""
    return pd.DataFrame(
        {
            "notification_id": alert,
            "unit": [unit for unit, _, _ in cases],
            "anomaly": [kind is None for _, kind, _ in cases],
            "event_class": [kind for _, kind, _ in cases],
            "known_since": [START + n * DAY for n in range(len(cases))],
            "distance": [distance for _, _, distance in cases],
        }
    )


def query(category: str, event_class: str = "x", alert: int = 0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "event_id": [f"{category}{alert}"],
            "category": [category],
            "event_class": [event_class],
            "clear": [category == "rare"],
            "notification_id": [alert],
        }
    )


# Which cases exist at each decision.


def small_window(*rows: tuple[str, str, str, float, float]):
    """Build a window from (event, category, class, first hour, last hour); SMED sees them all."""
    intervals = pd.DataFrame(
        {
            "event_id": [row[0] for row in rows],
            "channel": "a",
            "start": [START + row[3] * HOUR for row in rows],
            "end": [START + row[4] * HOUR for row in rows],
        }
    )
    events = intervals[["event_id", "start", "end"]].assign(
        category=[row[1] for row in rows],
        event_class=[row[2] for row in rows],
        subclass=None,
        split="train",
    )
    end = START + 9 * DAY
    return prepare_window(
        intervals[["start", "end"]],
        Manifest(events, intervals),
        CONFIG,
        start=START,
        end=end,
        test_start=end,
    )


def run_cases(window, values: dict[int, float], *archive: tuple[str, str, float]):
    vectors = {i: np.array([value]) for i, value in values.items()}
    examples = [Example(key, np.array([value]), label) for key, label, value in archive]
    events = [key.split("@")[0] for key, _, _ in archive]
    history = pd.DataFrame(
        {"event_class": "x", "end": START - DAY}, index=pd.Index(list(dict.fromkeys(events)))
    )
    return past_cases(window, vectors, examples, history)


@pytest.mark.parametrize(
    ("end", "shown"), [(59.9, ["episode:1", "episode:0", "old"]), (60, ["episode:0", "old"])]
)
def test_an_answer_can_be_shown_only_after_it_arrives(end, shown):
    # r2 alerts at hour 30 and again at hour 54. The last alert is decided at hour 60: an answer
    # that arrives at that very instant is too late.
    window = small_window(("r1", "rare", "x", 1, 2), ("r2", "rare", "y", 30, end))
    assert window.notes.decision_time.tolist() == [START + h * HOUR for h in (7, 36, 60)]
    cases = run_cases(window, {0: 1.0, 1: 2.0, 2: 4.0}, ("old@6h", "normal", 0.0))
    found = cases.groupby("notification_id").unit.agg(list).to_dict()
    assert found == {0: ["old"], 1: ["episode:0", "old"], 2: shown}


def test_crops_of_an_event_take_one_place_and_a_tie_puts_the_anomaly_first():
    window = small_window(("r1", "rare", "x", 1, 2))
    cases = run_cases(
        window,
        {0: 0.0},
        ("n@6h", "normal", 5.0),
        ("n@8h", "normal", 1.0),
        ("a@6h", "anomaly", -1.0),
    )
    assert cases.unit.tolist() == ["a", "n"]
    assert cases.distance.tolist() == [1.0, 1.0]
    # Also when rounding puts the normal case a little closer.
    cases = run_cases(window, {0: 0.0}, ("n@6h", "normal", 1.0), ("a@6h", "anomaly", 1 + 5e-10))
    assert cases.unit.tolist() == ["a", "n"]


def test_alerts_of_an_episode_take_one_place_and_one_anomaly_is_enough():
    # The detector stays active for four days, so the same episode alerts several times.
    window = small_window(
        ("r1", "rare", "x", 1, 20), ("f", "anomaly", "y", 40, 90), ("r2", "rare", "x", 150, 151)
    )
    notes = window.notes.assign(episode_id=[0] * (len(window.notes) - 1) + [1])
    object.__setattr__(window, "notes", notes)
    values = {i: float(i) for i in notes.notification_id}
    cases = run_cases(window, values)
    last = cases[cases.notification_id == notes.notification_id.iloc[-1]]
    assert last.unit.tolist() == ["episode:0"]
    assert last.anomaly.tolist() == [True]


def test_an_anomaly_that_cannot_be_compared_still_marks_its_episode():
    window = small_window(
        ("r1", "rare", "x", 1, 20), ("f", "anomaly", "y", 40, 45), ("r2", "rare", "x", 150, 151)
    )
    object.__setattr__(window, "notes", window.notes.assign(episode_id=[0, 0, 1]))
    [case] = (
        run_cases(window, {0: 0.0, 1: np.nan, 2: 0.0}).query("notification_id == 2").itertuples()
    )
    assert (case.unit, case.anomaly, case.distance) == ("episode:0", True, 0)
    assert case.known_since == window.notes.decision_time[1]


@pytest.mark.parametrize(
    ("first", "second", "anomaly", "event_class"),
    [
        (("anomaly", "x"), ("rare", "x"), True, None),
        (("rare", "x"), ("rare", "y"), False, None),
        (("rare", "x"), ("rare", "x"), False, "x"),
    ],
)
def test_an_episode_remembers_its_earlier_answers(first, second, anomaly, event_class):
    window = small_window(
        ("one", *first, 1, 2), ("two", *second, 40, 41), ("last", "rare", "x", 150, 151)
    )
    object.__setattr__(window, "notes", window.notes.assign(episode_id=[0, 0, 1]))
    cases = run_cases(window, {0: 0.0, 1: 0.0, 2: 0.0})
    [case] = cases[cases.notification_id == 2].itertuples()
    assert (case.anomaly, case.event_class) == (anomaly, event_class)


def test_a_normal_answer_about_several_classes_has_no_class():
    window = small_window(
        ("r1", "rare", "x", 1, 2), ("r2", "rare", "y", 1, 2), ("r3", "rare", "x", 60, 61)
    )
    cases = run_cases(window, {i: 0.0 for i in window.notes.notification_id})
    assert cases.event_class.isna().all() and not cases.anomaly.any()


def test_an_alert_without_vector_shows_nothing_and_is_never_shown():
    window = small_window(("r1", "rare", "x", 1, 2), ("r2", "rare", "x", 60, 61))
    assert run_cases(window, {0: np.nan, 1: 0.0}).empty
    assert (
        run_cases(window, {0: 0.0, 1: np.nan}, ("old@6h", "normal", 0.0))
        .notification_id.eq(0)
        .all()
    )


# The panel.


def test_the_panel_stops_at_the_limit_and_at_three():
    cases = ranked(("a", "x", 1), ("b", "x", 2), ("c", "x", 3), ("d", "x", 4))
    for limit, shown in [(0.5, ""), (2, "a b"), (3, "a b c"), (np.inf, "a b c")]:
        [panel] = make_panels(cases, [0], limit).itertuples()
        assert panel.shown_units == shown
        assert panel.only_normal_contrast is (shown != "")
        assert panel.contrast == ""


def test_three_normals_bring_the_nearest_anomaly_only_inside_the_limit():
    cases = ranked(("a", "x", 1), ("b", "x", 2), ("c", "x", 3), ("f", None, 4), ("g", None, 5))
    [near] = make_panels(cases, [0], 4).itertuples()
    assert (near.contrast, near.only_normal_contrast, near.only_normal) == ("f", False, True)
    [far] = make_panels(cases, [0], 3.9).itertuples()
    assert (far.contrast, far.only_normal_contrast, far.only_normal) == ("", True, True)


def test_an_anomaly_among_the_three_needs_no_contrast():
    cases = ranked(("a", "x", 1), ("f", None, 2), ("c", "x", 3), ("g", None, 4))
    [panel] = make_panels(cases, [0], np.inf).itertuples()
    assert (panel.contrast, panel.only_normal_contrast, panel.only_normal) == ("", False, False)


def test_without_scale_the_panel_is_empty():
    [panel] = make_panels(ranked(("a", "x", 0)), [0], None).itertuples()
    assert panel.shown == 0 and not panel.only_normal_contrast


# Scores and chance.


def scored(cases: pd.DataFrame, limit: float, asked: pd.DataFrame) -> pd.Series:
    return score_events(asked, cases, make_panels(cases, [0], limit), limit).iloc[0]


def test_a_hit_needs_a_normal_of_the_same_class_among_those_shown():
    cases = ranked(("a", "y", 1), ("b", "x", 2), ("c", "y", 3), ("d", "x", 4))
    row = scored(cases, np.inf, query("rare"))
    assert row.hit and row.reciprocal_rank == 0.5
    # Two of four normals are right: missing with three draws is impossible.
    assert row.chance_hit == 1
    assert not scored(cases, 1, query("rare")).hit
    assert scored(cases, 1, query("rare")).chance_hit == Fraction(1, 2)
    assert scored(cases, 0, query("rare")).chance_hit == 0


def test_chance_of_only_normal_contrasts_counts_every_case_that_must_be_normal():
    cases = ranked(("a", "x", 1), ("b", "x", 2), ("c", "x", 3), ("d", "x", 4), ("f", None, 9))
    row = scored(cases, 4, query("anomaly"))
    assert row.only_normal_contrast and row.only_normal
    # Four normals of five cases. Three are shown, but the four within the limit must be normal.
    assert row.chance_only_normal == Fraction(4, 10)
    assert row.chance_only_normal_contrast == Fraction(1, 5)
    assert scored(cases, np.inf, query("anomaly")).chance_only_normal_contrast == 0


def test_chance_agrees_with_shuffling_the_labels():
    cases = ranked(("a", "x", 1), ("b", "x", 2), ("c", "y", 3), ("d", "y", 4), ("f", None, 9))
    asked = pd.concat([query("rare"), query("anomaly")], ignore_index=True)
    panels = make_panels(cases, [0], 4)
    events = score_events(asked, cases, panels, 4)
    found = permutations(events, cases, 4, repeats=20000, rng=np.random.default_rng(0))
    fault = events.set_index("category").loc["anomaly"]
    assert found["only_normal_contrast"].mean() == pytest.approx(
        float(fault.chance_only_normal_contrast), abs=0.02
    )
    bare = float(fault.chance_only_normal)
    assert found["only_normal"].mean() == pytest.approx(bare, abs=0.02)
    # Classes move between the four normals: missing needs both x in the one place not shown.
    assert (found["hit"] == 1).all()


def test_a_shuffle_is_shared_by_the_alerts_of_a_window():
    cases = pd.concat([ranked(("a", "x", 1), ("b", "y", 2), alert=i) for i in (0, 1)])
    asked = pd.concat([query("rare", alert=0), query("rare", alert=1)], ignore_index=True)
    panels = make_panels(cases, [0, 1], 1)
    events = score_events(asked, cases, panels, 1)
    hits = permutations(events, cases, 1, repeats=200, rng=np.random.default_rng(0))["hit"]
    assert set(hits) == {0, 2}


def test_the_recent_control_ignores_the_signal():
    cases = ranked(("a", "x", 9), ("b", "y", 1), ("c", "y", 2), ("d", "y", 3), ("f", None, 4))
    assert not scored(cases, np.inf, query("rare")).recent_hit  # a is the oldest normal.
    assert scored(cases, np.inf, query("rare", "y")).recent_hit


def test_cases_known_at_once_are_told_apart_without_the_signal():
    found = set()
    for distance in (1, 9):
        cases = ranked(("a", "x", distance), ("b", "y", 2), ("c", "y", 3), ("d", "y", 4))
        cases = cases.assign(known_since=START).sort_values("distance", ignore_index=True)
        found.add(scored(cases, np.inf, query("rare")).recent_hit)
    assert len(found) == 1


def test_what_is_shown_is_what_is_scored():
    # The anomaly wins the tie but is beyond the limit, so only the normal case is shown.
    cases = ranked(("f", None, 1 + 5e-10), ("a", "x", 1))
    panels = make_panels(cases, [0], 1)
    events = score_events(query("rare"), cases, panels, 1)
    assert panels.shown_units[0] == "a" and events.hit[0]
    shuffled = permutations(events, cases, 1, repeats=50, rng=np.random.default_rng(0))
    assert (shuffled["hit"] == 1).all()  # There is only one class to deal.


def test_the_class_plays_no_part_in_the_draw_of_anomalies():
    found = []
    for second in ("x", None):
        cases = pd.concat(
            [
                ranked(("e", "x", 1), ("f", None, 2), alert=0),
                ranked(("e", "x", 1), ("f", None, 2), alert=1).assign(event_class=[second, None]),
            ]
        )
        asked = pd.concat([query("anomaly", alert=i) for i in (0, 1)], ignore_index=True)
        events = score_events(asked, cases, make_panels(cases, [0, 1], 1), 1)
        rng = np.random.default_rng(0)
        found.append(permutations(events, cases, 1, repeats=500, rng=rng)["only_normal"])
    np.testing.assert_array_equal(*found)
    assert 400 < found[0].sum() < 600  # One of two cases, for two alerts, in 500 draws.


def test_a_rare_of_several_classes_scores_nothing():
    cases = ranked(("a", "x", 1), ("b", "y", 2))
    asked = query("rare").assign(clear=False)
    events = score_events(asked, cases, make_panels(cases, [0], 1), 1)
    assert not events.hit[0] and not events.recent_hit[0] and events.chance_hit[0] == 0
    shuffled = permutations(events, cases, 1, repeats=50, rng=np.random.default_rng(0))
    assert (shuffled["hit"] == 0).all()


def test_a_draw_that_ties_counts_as_good():
    cases = pd.concat([ranked(("a", "x", 1), alert=0), ranked(("a", "x", 1), alert=1)])
    asked = pd.concat([query("rare"), query("anomaly", alert=1)], ignore_index=True)
    panels = make_panels(cases, [0, 1], 1)
    events = score_events(asked, cases, panels, 1)
    none = pd.DataFrame({"notification_id": [], "event_id": []})
    draws = {"hit": np.array([0, 1, 2])} | dict.fromkeys(ONLY_NORMAL, np.array([0, 1, 2]))
    row = summary(events, panels, none, draws)
    assert (row["hit"], row["hit_as_good"]) == (1, 2)
    assert (row["only_normal"], row["only_normal_as_good"]) == (1, 2)


def test_the_class_with_most_rares_is_left_out():
    cases = pd.concat([ranked(("a", "x", 1), ("b", "y", 2), alert=i) for i in range(3)])
    asked = [query("rare", "x", 0), query("rare", "x", 1), query("rare", "y", 2)]
    panels = make_panels(cases, [0, 1, 2], np.inf)
    events = score_events(pd.concat(asked, ignore_index=True), cases, panels, np.inf)
    none = pd.DataFrame({"notification_id": [], "event_id": []})
    row = summary(events, panels, none, {})
    assert (row["main_class"], row["rest_rares"], row["rest_hit"]) == ("x", 1, 1)
    assert row["rest_chance_hit"] == 1


def test_exact_upper_limit():
    assert upper_limit(0, 13) == pytest.approx(1 - 0.025 ** (1 / 13))
    assert upper_limit(7, 48) == pytest.approx(0.27764, abs=1e-5)  # As SciPy says.
    assert upper_limit(5, 5) == 1


# The verdict.


def outcome(**changes) -> dict:
    """Return the counts of a panel that meets everything, just at each limit when possible."""
    good = {
        "rares": 24,
        "hit": 12,
        "chance_hit": Fraction(84, 10),  # Exactly 15 points of 24 below the hits.
        "rest_hit": 5,
        "rest_chance_hit": Fraction(4),
        "faults": 48,
        "only_normal": 7,
        "chance_only_normal": Fraction(8),
        "hit_as_good": 99,
        "only_normal_as_good": 99,
        "rares_covered": 12,
        "unannotated": 40,
        "unannotated_covered": 20,
    }
    return good | changes


FREE = {"hit": 13, "only_normal": 9}  # Without limit: 1/24 more hits, 2/48 more failures.


def test_a_panel_just_at_every_limit_passes():
    assert judge(outcome(), FREE).passes.all()


@pytest.mark.parametrize(
    ("changes", "failed"),
    [
        ({"hit": 11, "only_normal": 5}, "a"),
        ({"chance_hit": Fraction(8401, 1000)}, "a"),
        ({"rest_hit": 4}, "a"),
        ({"only_normal": 8, "chance_only_normal": Fraction(9), "hit": 13}, "b"),
        ({"chance_only_normal": Fraction(7)}, "b"),
        ({"hit_as_good": 100}, "c"),
        ({"only_normal_as_good": 100}, "c"),
        ({"rares_covered": 11}, "d"),
        ({"unannotated_covered": 21}, "d"),
        ({"faults": 9, "only_normal": 1}, "evaluable"),
    ],
)
def test_each_limit_can_fail_alone(changes, failed):
    table = judge(outcome(**changes), FREE)
    assert set(table.criterion[~table.passes]) == {failed}


def test_the_limit_must_remove_failures_at_least_as_much_as_hits():
    table = judge(outcome(), {"hit": 13, "only_normal": 8})
    assert table.what[~table.passes].tolist() == [
        "the limit removes failures at least as much as hits"
    ]


def test_without_failures_beyond_the_limit_the_last_part_does_not_apply():
    assert judge(outcome(), {"hit": 24, "only_normal": 0}).passes.all()


# The whole measurement, with made-up events and vectors.


def load_script():
    sys.path.insert(0, str(RESULTS))
    try:
        spec = importlib.util.spec_from_file_location("precedentes", RESULTS / "precedentes.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


def test_the_measurement_describes_both_variants_and_judges_only_a():
    cases = [ShapedCase(40, 80, 0.1, "clear"), ShapedCase(80, 120, 0.1, "clear")]
    tables = load_script().run(cases, lambda case: case.shape_vectors(), repeats=200)
    found = tables["resumen"].set_index(["variant", "limit"])
    assert set(found.index) == {(v, x) for v in ("A", "3b") for x in ("half", "none")}
    # Rares and faults never look alike here and there is one class of each.
    assert (found.hit == found.rares).all() and (found.rares == 20).all()
    assert found.only_normal_contrast["A", "half"] == 0
    assert tables["criterios"].variant.unique().tolist() == ["A"]
    assert found.hit_as_good["A", "half"] == 200  # One class: shuffling it changes nothing.
    assert tables["ventanas"].groupby(["variant", "limit"]).hit.sum().eq(20).all()
    assert tables["clases"].groupby(["variant", "limit"]).faults.sum().eq(20).all()
    scale = tables["escalas"]
    assert (scale.limit == scale.usual_distance / 2).all()


def test_the_future_does_not_change_an_earlier_panel():
    early = ShapedCase(40, 60, 1.0, "clear")
    late = ShapedCase(40, 80, 1.0, "clear")
    tables = []
    for case in (early, late):
        vectors, examples = case.vectors("A")
        history = case.manifest.events.set_index("event_id")
        cases = past_cases(case.window, vectors, examples, history)
        tables.append(cases[cases.notification_id < 9].reset_index(drop=True))
    pd.testing.assert_frame_equal(*tables)


def test_summary_counts_alerts_after_the_first_one():
    window = small_window(("f", "anomaly", "y", 1, 60), ("r", "rare", "x", 100, 101))
    notes = window.notes.notification_id.tolist()
    assert len(notes) > 2
    # The first alert of f shows an anomaly and its second one only a normal case.
    cases = pd.concat([ranked(("g", None, 1), alert=0), ranked(("a", "x", 1), alert=1)])
    panels = make_panels(cases, notes, np.inf)
    events = score_events(first_alerts(window), cases, panels, np.inf)
    row = summary(events, panels, window.matches, {})
    assert (row["only_normal"], row["any_alert_only_normal"]) == (0, 1)
    assert row["any_alert_only_normal_ids"] == "f"
