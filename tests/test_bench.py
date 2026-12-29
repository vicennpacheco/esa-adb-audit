"""Synthetic checks of the retrieval bench. Expected numbers were worked out by hand."""

import json

import numpy as np
import pandas as pd
import pytest

from esa_audit.bench import (
    HALF,
    archive_moments,
    channel_shares,
    coverage,
    crop_descriptor,
    first_alerts,
    has_sample,
    last_active,
    lost_together,
    open_grid,
    permuted_hits,
    ranking,
    run_bench,
    sees,
    unordered,
    vector_for,
    viability,
)
from esa_audit.descriptors import simple_descriptor
from esa_audit.experiment import HOUR, Config, prepare_window
from esa_audit.manifest import Manifest
from esa_audit.memory import Example, NearestMemory

DAY = pd.Timedelta("1D")
START = pd.Timestamp("2000-01-11")
CONFIG = Config(HOUR, 6 * HOUR, DAY, 9 * HOUR, 7 * DAY, 0.5, True)


def example(key: str, value: float, label: str = "normal") -> Example:
    return Example(key, np.array([value]), label)


def memory(*examples: Example, usual: np.ndarray | None = None) -> NearestMemory:
    return NearestMemory({}, threshold=np.inf, contrast=True, examples=examples, usual=usual)


def queries(**columns: list) -> pd.DataFrame:
    return pd.DataFrame({"notification_id": range(len(columns["event_id"])), **columns})


def spans(*rows: tuple[str, float, float]) -> pd.DataFrame:
    """Build intervals from (event, first hour, last hour), counted from START."""
    return pd.DataFrame(
        {
            "event_id": [row[0] for row in rows],
            "channel": "a",
            "start": [START + row[1] * HOUR for row in rows],
            "end": [START + row[2] * HOUR for row in rows],
        }
    )


def make_manifest(kinds: dict[str, tuple[str, str]], intervals: pd.DataFrame) -> Manifest:
    limits = intervals.groupby("event_id").agg(start=("start", "min"), end=("end", "max"))
    events = limits.reset_index()
    events["category"] = [kinds[name][0] for name in events.event_id]
    events["event_class"] = [kinds[name][1] for name in events.event_id]
    return Manifest(events.assign(subclass=None, split="train"), intervals)


def make_grid(hours: float = 24 * 12, **pulses: list[tuple[float, float, float]]) -> pd.DataFrame:
    """Alternate 1 and -1 every 30 s from ten days before START, adding (first, last, height)."""
    begin = START - 10 * DAY
    index = pd.date_range(begin, begin + hours * HOUR, freq="30s")
    values = {}
    for name, changes in pulses.items():
        signal = np.where(np.arange(len(index)) % 2, 1.0, -1.0)
        for first, last, height in changes:
            inside = (index > START + first * HOUR) & (index <= START + last * HOUR)
            signal[inside] += height
        values[name] = signal.astype("float32")
    return pd.DataFrame(values, index=index)


# One event is one place and one vote.


def test_five_crops_of_an_event_take_one_place():
    crops = [example(f"id_1@{i}h", 1.0 + i) for i in range(5)]
    table = ranking(memory(*crops, example("id_2@6h", 1.5)), np.array([0.0]))
    assert table.event_id.tolist() == ["id_1", "id_2"]
    assert table.distance.tolist() == [1.0, 1.5]
    assert table.crops.tolist() == [5, 1]
    assert table.key.tolist() == ["id_1@0h", "id_2@6h"]


def test_three_notifications_of_an_event_give_one_query():
    # 70 hours of alarm: notifications open at 0, 24 and 48 h.
    intervals = spans(("old", -100, -99), ("id_1", 0, 70))
    manifest = make_manifest({"old": ("rare", "c"), "id_1": ("rare", "c")}, intervals)
    active = intervals.loc[[1], ["start", "end"]]
    window = prepare_window(
        active, manifest, CONFIG, start=START, end=START + 9 * DAY, test_start=START + 9 * DAY
    )
    assert len(window.matches) == 3
    table = first_alerts(window)
    assert table.event_id.tolist() == ["id_1"]
    assert table.window_start.tolist() == [START]


# The winner follows the rules of the memory.


def test_a_tie_with_an_anomaly_favors_emitting_and_normals_keep_their_order():
    table = ranking(
        memory(example("n1@0h", 1), example("n2@0h", -1), example("f@0h", 1 + 5e-10, "anomaly")),
        np.array([0.0]),
    )
    assert table.event_id.tolist() == ["f", "n1", "n2"]
    further = ranking(
        memory(example("n1@0h", 1), example("f@0h", 1 + 1e-6, "anomaly")), np.array([0.0])
    )
    assert further.event_id.tolist() == ["n1", "f"]


@pytest.mark.parametrize("usual", [None, np.full(4, 0.8)])
def test_the_winner_agrees_with_the_real_memory(usual):
    rng = np.random.default_rng(0)
    examples = [
        Example(f"id_{i % 9}@{i}h", rng.normal(size=12), "anomaly" if i % 9 < 4 else "normal")
        for i in range(30)
    ]
    for _ in range(100):
        vector = rng.normal(size=12)
        real = NearestMemory(
            {0: vector}, threshold=np.inf, contrast=True, examples=examples, usual=usual
        )
        decision = real.decide(0, START)
        table = ranking(real, vector)
        if table.empty:
            assert decision.emit
            continue
        winner = table.iloc[0]
        assert decision.emit == (winner.label == "anomaly")
        assert decision.emit or decision.reason == winner.key


def test_there_is_no_ranking_without_a_usable_vector():
    known = Example("n@0h", np.ones(3), "normal")
    assert ranking(memory(known), np.array([np.nan, 0, 0])).empty
    assert ranking(memory(), np.zeros(3)).empty
    assert ranking(memory(known, usual=np.array([0.5])), np.full(3, 0.1)).empty


# R, C and chance.


def small_bench(vectors: dict[int, np.ndarray]) -> pd.DataFrame:
    """Two normal events of classes x and y and one fault, asked about a rare and a fault."""
    examples = [example("n1@0h", 0), example("n2@0h", 10), example("f@0h", 20, "anomaly")]
    asked = queries(
        event_id=["r", "a"], category=["rare", "anomaly"], event_class=["x", "y"], clear=True
    )
    classes = pd.Series({"n1": "x", "n2": "y", "f": "y"})
    return run_bench(asked, vectors, memory(*examples), classes).set_index("event_id")


def test_chance_with_two_normals_and_one_anomaly():
    table = small_bench({0: np.array([1.0]), 1: np.array([19.0])})
    assert table.loc["r", "chance_hit"] == pytest.approx(1 / 3)
    assert table.loc["a", "chance_confused"] == pytest.approx(2 / 3)
    assert table.loc["r", "hit"] and not table.loc["a", "confused"]
    assert table.loc["a", ["to_normal", "to_anomaly"]].tolist() == [9.0, 1.0]


def test_a_fault_next_to_a_rare_of_its_own_class_is_confused():
    table = small_bench({0: np.array([9.0]), 1: np.array([11.0])})
    assert table.loc["a", "confused"]
    # n2 is nearer than n1, the only rare of class x, which is second.
    assert not table.loc["r", "hit"]
    assert table.loc["r", "reciprocal_rank"] == 0.5


def test_a_query_without_vector_counts_as_a_miss_and_not_as_confused():
    table = small_bench({0: np.array([np.nan]), 1: np.array([np.nan])})
    assert table.abstained.all()
    assert not table.hit.any() and not table.confused.any()
    assert table[["chance_hit", "chance_confused", "reciprocal_rank"]].eq(0).all(axis=None)
    assert table.loc["r", "own_class"] == 1  # The precedent exists even if it was not used.


def test_permutations_move_classes_between_rare_events_only():
    table = small_bench({0: np.array([1.0]), 1: np.array([19.0])}).reset_index()
    rares = pd.Series({"n1": "x", "n2": "y"})
    hits = permuted_hits([(table, rares)], repeats=1000, seed=0)
    # n1 keeps class x in half of the shuffles.
    assert set(hits) == {0, 1}
    assert 440 < hits.sum() < 560
    same = permuted_hits([(table, pd.Series({"n1": "x", "n2": "x"}))], repeats=50, seed=0)
    assert same.tolist() == [1] * 50


# Crops and references.


def test_a_crop_next_to_its_reference_gives_the_usual_descriptor():
    rng = np.random.default_rng(1)
    grid = make_grid(a=[], b=[]) + rng.normal(size=(24 * 12 * 120 + 1, 2))
    scale = pd.Series({"a": 1.0, "b": 2.0})
    time = START + 6 * HOUR + pd.Timedelta("7s")
    expected = simple_descriptor(grid, time, window=9 * HOUR, reference=7 * DAY, scale=scale)
    found = crop_descriptor(
        grid, time - 9 * HOUR, time, reference_end=time - 9 * HOUR, reference=7 * DAY, scale=scale
    )
    np.testing.assert_array_equal(found, expected)


def test_an_early_pulse_fills_the_first_hour_and_is_diluted_in_nine():
    grid, scale = make_grid(a=[(0, 1, 18)]), pd.Series({"a": 1.0})
    first = vector_for("H", grid, START, scale=scale)
    whole = vector_for("A", grid, START, scale=scale)
    assert first == pytest.approx([np.log(19), np.log(20), 0], abs=1e-6)
    assert whole[:2] == pytest.approx([np.log(3), np.log(20)], abs=1e-6)  # 18/9 = 2.


def test_a_late_pulse_is_only_seen_by_the_last_active_hour():
    grid, scale = make_grid(a=[(4, 5, 18)]), pd.Series({"a": 1.0})
    first = vector_for("H", grid, START, scale=scale)
    last = vector_for("U", grid, START, scale=scale, last=START + 5 * HOUR)
    assert first == pytest.approx([0, np.log(2), 0], abs=1e-6)  # The hour begins with a 1.
    assert last == pytest.approx([np.log(19), np.log(20), 0], abs=1e-6)


def test_the_last_active_sample_is_known_at_the_decision():
    active = spans(("x", -1, 2), ("x", 3, 4), ("x", 5, 90), ("x", 95, 99))
    assert last_active(active, START + 4.5 * HOUR) == START + 4 * HOUR
    assert last_active(active, START + 6 * HOUR) == START + 6 * HOUR


def test_order_tells_a_rise_from_a_fall():
    scale = pd.Series({"a": 1.0})
    rise = vector_for("O", make_grid(a=[(0.5, 1, 9)]), START, scale=scale)
    fall = vector_for("O", make_grid(a=[(0, 0.5, 9)]), START, scale=scale)
    assert rise == pytest.approx([0, np.log(10)], abs=1e-6)
    assert fall == pytest.approx([np.log(10), 0], abs=1e-6)
    np.testing.assert_allclose(unordered(rise), unordered(fall), atol=1e-6)
    assert unordered(np.array([3.0, 1.0, 2.0, 5.0])).tolist() == [1, 3, 2, 5]
    assert HALF == HOUR / 2


def test_an_old_event_shifts_the_week_but_not_the_last_day():
    # 16.8 hours at 20 are a tenth of the week that ends three hours before START.
    grid, scale = make_grid(a=[(-100, -83.2, 20)]), pd.Series({"a": 1.0})
    week = vector_for("A", grid, START, scale=scale)
    day = vector_for("A24", grid, START, scale=scale)
    assert week[0] == pytest.approx(-np.log(3), abs=1e-6)  # A mean of 2 instead of 0.
    assert day[0] == pytest.approx(0, abs=1e-6)
    # Deviation of the week: sqrt(1 + 20**2 * 0.1 * 0.9) = sqrt(37).
    assert week[2] == pytest.approx(np.log(1.01 / (np.sqrt(37) + 0.01)), abs=1e-6)
    assert day[2] == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("name", ["A", "A24", "H", "U", "O"])
def test_the_future_does_not_change_a_descriptor(name):
    grid, scale = make_grid(a=[(0, 5, 3)]), pd.Series({"a": 1.0})
    time = START + 6 * HOUR
    changed = grid.copy()
    changed.loc[changed.index > time] = 1000.0
    active = spans(("x", 0, 5), ("x", 7, 9))
    earlier = active[active.start <= time]
    before, after = (
        vector_for(name, g, START, scale=scale, last=last_active(a, time))
        for g, a in [(grid, earlier), (changed, active)]
    )
    np.testing.assert_array_equal(before, after)


# Archive.


def test_the_archive_keeps_only_what_was_decided_and_confirmed_before_the_window():
    kinds = {"done": ("rare", "c"), "late": ("rare", "c"), "open": ("anomaly", "d")}
    intervals = spans(("done", -100, -99.5), ("late", -5, -4), ("open", -90, 1))
    table = archive_moments(make_manifest(kinds, intervals), START)
    # "late" would be decided after START and "open" was not over yet.
    assert table.key.tolist() == ["done@6h", "done@8h"]
    assert table.opening.tolist() == [START - 100 * HOUR, START - 98 * HOUR]
    assert table.first_hour_sees.tolist() == [True, False]
    assert table.label.tolist() == ["normal", "normal"]


def test_a_crop_sees_an_event_only_inside_its_limits():
    event = spans(("x", 1, 2))
    assert sees(event, START, START + HOUR)
    assert not sees(event, START + 2 * HOUR, START + 3 * HOUR)
    assert not sees(event, START, START + 0.9 * HOUR)


def test_an_annotation_between_two_samples_holds_none():
    step, second = pd.Timedelta("30s"), 1 / 3600
    between, on_time = spans(("x", second, 2 * second)), spans(("x", 29 * second, 31 * second))
    assert sees(between, START, START + HOUR)
    assert not has_sample(between, START, START + HOUR, step)
    assert has_sample(on_time, START, START + HOUR, step)
    # The crop leaves out its first instant and keeps the last one.
    assert not has_sample(spans(("x", 0, 0)), START, START + HOUR, step)
    assert has_sample(spans(("x", 1, 1)), START, START + HOUR, step)
    assert not has_sample(on_time, START, START + pd.Timedelta("29s"), step)


# What explains an error, seen afterwards.


def test_channel_shares_split_the_squared_distance():
    a, b = np.zeros(9), np.array([2.0, 0, 0, 1, 0, 0, 0, 0, 1])
    # Squares by channel: 4, 1 and 1. Sizes of b: 1.15, 0.58 and 0.58.
    shares = channel_shares(a, b, usual=np.array([1.0, 1.0, 1.0]))
    assert shares == {"moved": 1, "moved_share": pytest.approx(4 / 6), "channels_for_half": 1}


def shared_window():
    """Rare r1 alone; r2 shares its only alert with fault f; r3 comes after the answer to r1."""
    intervals = spans(("r1", 1, 2), ("r2", 30, 31), ("f", 32, 33), ("r3", 60, 61), ("o", -99, -98))
    kinds = {name: ("rare", "x") for name in ["r1", "r2", "r3", "o"]} | {"f": ("anomaly", "x")}
    manifest = make_manifest(kinds, intervals)
    active = intervals.loc[[0, 1, 2, 3], ["start", "end"]]
    active.loc[1, "end"] = START + 33 * HOUR
    return prepare_window(
        active, manifest, CONFIG, start=START, end=START + 9 * DAY, test_start=START + 9 * DAY
    )


def test_viability_counts_precedents_and_shared_alerts():
    window = shared_window()
    vectors = {i: np.zeros(3) for i in window.notes.notification_id}
    empty = viability(window, vectors, set()).set_index("event_id")
    assert empty.any_normal.to_dict() == {"r1": False, "r2": True, "r3": True}
    assert empty.own_class.to_dict() == {"r1": False, "r2": True, "r3": True}
    assert empty.shares_anomaly.to_dict() == {"r1": False, "r2": True, "r3": False}
    assert empty.would_lose.to_dict() == {"r1": "", "r2": "f", "r3": ""}
    other = viability(window, vectors, {"y"}).set_index("event_id")
    assert other.any_normal.all() and not other.own_class["r1"]


@pytest.mark.parametrize(("end", "in_time"), [(39.9, True), (40, False)])
def test_an_answer_at_the_very_instant_of_the_decision_is_too_late(end, in_time):
    # r1 is alerted at hour 0 and answered when it ends. r2 opens at 34 and is decided at 40.
    intervals = spans(("r1", 0, end), ("r2", 35, 36), ("o", -99, -98))
    manifest = make_manifest(dict.fromkeys(["r1", "r2", "o"], ("rare", "x")), intervals)
    active = spans(("r1", 0, 1), ("r2", 34, 36))[["start", "end"]]
    window = prepare_window(
        active, manifest, CONFIG, start=START, end=START + 9 * DAY, test_start=START + 9 * DAY
    )
    table = viability(window, {0: np.zeros(3), 1: np.zeros(3)}, set()).set_index("event_id")
    assert table.any_normal.to_dict() == {"r1": False, "r2": in_time}


def test_two_rares_can_lose_together_a_fault_that_neither_loses_alone():
    # One long fault with two alerts. Each alert also covers a different rare event.
    # The fault has two pieces, because a rare event that overlaps it would not be scored.
    intervals = spans(("r1", 1, 2), ("r2", 31, 32), ("f", 0, 0.5), ("f", 33, 40), ("o", -99, -98))
    kinds = {name: ("rare", "x") for name in ["r1", "r2", "o"]} | {"f": ("anomaly", "x")}
    window = prepare_window(
        spans(("r1", 0, 2), ("r2", 31, 34))[["start", "end"]],
        make_manifest(kinds, intervals),
        CONFIG,
        start=START,
        end=START + 9 * DAY,
        test_start=START + 9 * DAY,
    )
    table = viability(window, {0: np.zeros(3), 1: np.zeros(3)}, {"x"})
    assert table.would_lose.tolist() == ["", ""]
    assert lost_together(window, {"r1"}) == lost_together(window, {"r2"}) == set()
    assert lost_together(window, {"r1", "r2"}) == {"f"}


def test_an_unusable_vector_is_not_a_precedent():
    window = shared_window()
    vectors = {i: np.full(3, np.nan) for i in window.notes.notification_id}
    assert not viability(window, vectors, set()).any_normal.any()
    assert not viability(window, vectors, {"x"}).any_normal.any()  # Nor can it be compared.


def test_coverage_shows_what_the_bench_leaves_out():
    window = shared_window()
    table = first_alerts(window)
    counts = coverage(window, table)
    assert counts["alerted_known_rares"] == 3
    assert counts["alerted_anomalies"] == 1
    assert counts["first_alert_shared_with_anomaly"] == 1
    assert counts["several_rare_classes"] == 0
    assert table.set_index("event_id").clear["r2"]


def test_an_alert_with_rares_of_two_classes_is_not_clear():
    intervals = spans(("r1", 1, 2), ("r2", 2, 3), ("o", -99, -98), ("p", -89, -88))
    kinds = {"r1": ("rare", "x"), "r2": ("rare", "y"), "o": ("rare", "x"), "p": ("rare", "y")}
    window = prepare_window(
        intervals.loc[[0, 1], ["start", "end"]],
        make_manifest(kinds, intervals),
        CONFIG,
        start=START,
        end=START + 9 * DAY,
        test_start=START + 9 * DAY,
    )
    table = first_alerts(window)
    assert not table.clear.any()
    assert coverage(window, table)["several_rare_classes"] == 2


# Saved telemetry.


def save_run(folder, rows: int) -> None:
    parameters = {
        "mission": "mission2",
        "boundaries": ["2000-04-01", "2000-10-01", "2001-04-01", "2001-10-01"],
        "history_start": "2001-09-30",
        "channels": ["a"],
    }
    folder.mkdir()
    (folder / "run.json").write_text(json.dumps({"parameters": parameters}), encoding="utf8")
    np.save(folder / "grid.npy", np.zeros((rows, 1), dtype="float32"))


def test_the_saved_grid_must_belong_to_the_mission(tmp_path):
    save_run(tmp_path / "good", 4800)  # One day at 18 s.
    grid, start = open_grid(tmp_path / "good", "mission2")
    assert start == grid.index[0] == pd.Timestamp("2001-09-30")
    assert grid.index[-1] < pd.Timestamp("2001-10-01")
    with pytest.raises(ValueError, match="does not match"):
        open_grid(tmp_path / "good", "mission1")
    save_run(tmp_path / "bad", 2880)  # One day at 30 s.
    with pytest.raises(ValueError, match="Shape"):
        open_grid(tmp_path / "bad", "mission2")


def test_ambiguous_queries_do_not_take_part_in_the_shuffles():
    table = small_bench({0: np.array([1.0]), 1: np.array([19.0])}).reset_index()
    classes = pd.Series({"n1": "x", "n2": "x"})  # Every shuffle would hit.
    hits = permuted_hits([(table.assign(clear=False), classes)], repeats=1, seed=0)
    assert hits.tolist() == [0]
