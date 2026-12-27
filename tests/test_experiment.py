from dataclasses import replace
from functools import partial

import numpy as np
import pandas as pd
import pytest

from esa_audit.descriptors import simple_descriptor
from esa_audit.evaluation import Rate
from esa_audit.experiment import Config, event_examples, prepare_window, run_window
from esa_audit.manifest import Manifest
from esa_audit.replay import AlwaysEmit

HOUR = pd.Timedelta("1h")
TIMES = pd.date_range("2000-01-01", periods=16, freq=HOUR)
SCALE = pd.Series({"x": 1.0})
CONFIG = Config(
    gap=0 * HOUR,
    wait=HOUR,
    max_duration=5 * HOUR,
    window=HOUR,
    reference=HOUR,
    threshold=0.1,
    contrast=True,
)


def manifest(*rows):
    events = pd.DataFrame(rows, columns=["event_id", "category", "start", "end"])
    events["start"] = TIMES[events.start]
    events["end"] = TIMES[events.end]
    events["event_class"] = "A"
    events["split"] = "train"
    return Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))


def signal():
    grid = pd.DataFrame({"x": 0.0}, index=TIMES)
    grid.loc[TIMES[[2, 5, 8]], "x"] = 1.0
    grid.loc[TIMES[11], "x"] = 10.0
    return grid


def describe(grid):
    return partial(simple_descriptor, grid, window=HOUR, reference=HOUR, scale=SCALE)


def history(data, grid, before=6):
    return event_examples(
        data, describe(grid), before=TIMES[before], offsets=[0 * HOUR, HOUR], window=HOUR
    )


def run(data, grid, starts, *, config=CONFIG, examples=(), start=4, end=12):
    active = pd.DataFrame(
        {"start": TIMES[starts], "end": TIMES[starts] + HOUR - pd.Timedelta("1us")}
    )
    return run_window(
        active,
        data,
        config,
        start=TIMES[start],
        end=TIMES[end],
        examples=examples,
        descriptor=describe(grid),
        test_start=TIMES[12],
    )


def test_rejects_windows_reaching_into_test_before_reading_inputs():
    with pytest.raises(ValueError, match="test"):
        run(None, None, [], end=13)


def test_history_needs_confirmation_finite_data_and_an_unambiguous_normal():
    data = manifest(
        ("early", "rare", 0, 0),
        ("normal", "rare", 1, 2),
        ("mixed", "rare", 3, 4),
        ("fault", "anomaly", 4, 4),
        ("pending", "rare", 5, 6),
    )
    examples = history(data, signal())
    assert [(e.key, e.label) for e in examples] == [
        ("normal@0h", "normal"),
        ("normal@1h", "normal"),
        ("fault@0h", "anomaly"),
    ]


def test_history_samples_a_finished_short_event_but_not_quiet_time_after_it():
    data = manifest(("short", "rare", 2, 2), ("split", "rare", 7, 10))
    data.intervals["end"] = data.intervals["start"] + pd.Timedelta("5min")
    examples = event_examples(
        data,
        describe(signal()),
        before=TIMES[12],
        offsets=[0 * HOUR, HOUR, 2 * HOUR, 20 * HOUR],
        window=HOUR,
    )
    assert [e.key for e in examples] == ["short@0h", "short@1h", "split@0h", "split@1h"]


def test_online_learning_removes_one_repeat_and_keeps_the_fault():
    data = manifest(("first", "rare", 4, 5), ("repeat", "rare", 7, 8), ("fault", "anomaly", 10, 11))
    result = run(data, signal(), [4, 7, 10])
    assert result.baseline.novel_rare_alerted == result.memory.novel_rare_alerted == Rate(1, 1)
    assert result.baseline.repetition == Rate(1, 1)
    assert result.memory.repetition == Rate(0, 1)
    assert result.baseline.anomaly_recall == result.memory.anomaly_recall == Rate(1, 1)
    assert result.comparison.lost_anomaly_ids == set()
    assert result.decisions.reason.tolist() == [None, "notification:0", None]


def test_changing_future_telemetry_activity_and_labels_preserves_past_decisions():
    grid = signal()
    past = [("first", "rare", 4, 5), ("repeat", "rare", 7, 8)]
    original = run(manifest(*past), grid, [4, 7])
    grid.loc[TIMES[9] :, "x"] = -100
    changed = run(manifest(*past, ("later", "anomaly", 9, 11)), grid, [4, 7, 9])
    pd.testing.assert_frame_equal(original.decisions, changed.decisions.iloc[:2])


def test_a_rare_crossing_the_right_edge_cannot_teach_during_the_window():
    data = manifest(("pending", "rare", 4, 13))
    result = run(data, signal(), [4, 7])
    assert result.decisions.emitted.tolist() == [True, True]


def test_contrast_protects_a_fault_close_to_a_normal():
    data = manifest(
        ("normal", "rare", 2, 2), ("fault", "anomaly", 5, 5), ("again", "anomaly", 7, 8)
    )
    grid = signal()
    grid.loc[TIMES[[5, 8]], "x"] = 1.1
    examples = history(data, grid)
    simple = run(
        data, grid, [7], start=6, examples=examples, config=replace(CONFIG, contrast=False)
    )
    contrast = run(data, grid, [7], start=6, examples=examples)
    assert simple.comparison.lost_anomaly_ids == {"again"}
    assert simple.decisions.reason.tolist() == ["normal@0h"]
    assert contrast.memory.anomaly_recall == Rate(1, 1)


def test_decisions_and_event_starts_use_half_open_bounds():
    data = manifest(
        ("prior", "rare", 1, 2),
        ("left", "anomaly", 3, 4),
        ("repeat", "rare", 5, 6),
        ("right", "anomaly", 10, 13),
        ("outside", "anomaly", 12, 14),
    )
    result = run(data, signal(), [1, 3, 5, 10, 11])
    assert result.decisions.notification_id.tolist() == [1, 2, 3]
    assert result.baseline.alerted_anomaly_ids == {"right"}
    assert result.baseline.anomaly_recall == Rate(1, 1)
    assert result.baseline.repetition == Rate(1, 1)
    assert result.baseline.unannotated_notifications == 0
    assert result.baseline.alarm_hours == 3
    assert result.baseline.alarm_fraction == 3 / 8
    assert set(data.events.split) == {"train"}


def test_no_decisions_still_counts_missed_events():
    result = run(manifest(("missed", "anomaly", 4, 5)), signal(), [])
    assert result.decisions.empty
    assert result.baseline.anomaly_recall == result.memory.anomaly_recall == Rate(0, 1)


def test_overlapping_invalid_time_is_excluded_once_from_both_durations():
    data = manifest(("gap", "gap", 4, 5), ("bad", "invalid", 4, 5))
    data.intervals["end"] -= pd.Timedelta("1us")
    result = run(data, signal(), [4, 7])
    assert result.baseline.alarm_hours == 1
    assert result.baseline.alarm_fraction == 1 / 7
    assert result.baseline.unannotated_notifications == 1


def test_any_function_from_instant_to_vector_works_as_descriptor():
    data = manifest(("first", "rare", 4, 5), ("repeat", "rare", 7, 8))
    active = pd.DataFrame({"start": TIMES[[4, 7]], "end": TIMES[[4, 7]]})
    asked = []

    def constant(time):
        asked.append(time)
        return np.array([1.0])

    result = run_window(
        active,
        data,
        CONFIG,
        start=TIMES[4],
        end=TIMES[12],
        examples=(),
        descriptor=constant,
        test_start=TIMES[12],
    )
    assert asked == list(TIMES[[5, 8]])  # only decision times, never later
    assert result.decisions.emitted.tolist() == [True, False]


def test_a_prepared_window_scores_several_policies_from_the_same_notifications():
    data = manifest(("first", "rare", 4, 5), ("repeat", "rare", 7, 8), ("fault", "anomaly", 10, 11))
    active = pd.DataFrame({"start": TIMES[[4, 7, 10]], "end": TIMES[[4, 7, 10]]})
    window = prepare_window(
        active, data, CONFIG, start=TIMES[4], end=TIMES[12], test_start=TIMES[12]
    )
    baseline, decisions = window.score(AlwaysEmit())
    assert decisions.emitted.all()
    assert baseline == window.report({0, 1, 2})
    assert window.report({0, 1}).anomaly_recall == Rate(0, 1)
