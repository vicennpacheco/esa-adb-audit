"""End-to-end check of the training measurement on small synthetic telemetry."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from esa_audit import dilution, training
from esa_audit.evaluation import Rate
from esa_audit.experiment import HOUR, prepare_window
from esa_audit.grid import STEP
from esa_audit.manifest import TEST_START, Manifest
from esa_audit.replay import AlwaysEmit
from esa_audit.selection import NoEligibleConfiguration
from esa_audit.training import (
    MISSIONS,
    Case,
    choose_main,
    configurations,
    confirmed_before,
    edge_silenced,
    leave_one_window_out,
    load_manifest,
    main,
    open_telemetry,
    pool,
    random_reports,
    run_global_std,
    usual_sizes,
    window_name,
)
from esa_audit.verdict import random_silence_reports

START, FIRST, SECOND, LIMIT = pd.to_datetime(
    ["2006-10-01", "2006-11-01", "2006-12-01", "2007-01-01"]
)
# The same calendar for Mission2, whose test begins on 2001-10-01: also 92 days later.
START_2 = pd.Timestamp("2001-07-01")
CHANNELS = ["channel_1", "channel_2"]
# (id, category, class, first day counted from START). Days 92 and later belong to the test.
EVENTS = [
    ("rare_1", "Rare Event", "class_1", 10),
    ("fault_1", "Anomaly", "class_2", 18),
    ("rare_2", "Rare Event", "class_1", 35),
    ("fault_2", "Anomaly", "class_2", 45),
    ("rare_3", "Rare Event", "class_1", 65),
    ("fault_3", "Anomaly", "class_2", 75),
    ("rare_test", "Rare Event", "class_1", 100),
]


def write_dataset(directory, *, poison=False, start=START):
    """Rare events push both channels up; faults push channel_2 down. Each lasts 5 hours."""
    (directory / "channels").mkdir(parents=True)
    (directory / "smed").mkdir()
    beginning, limit = start, start + pd.Timedelta(days=92)
    times = pd.date_range(beginning, limit + pd.Timedelta(days=31), freq="10min")
    values = np.random.default_rng(0).normal(0, 1, (len(times), 2))
    labels, types = [], []
    for name, category, event_class, day in EVENTS:
        start = beginning + pd.Timedelta(days=day)
        end = start + 5 * HOUR
        inside = (times >= start) & (times <= end)
        values[inside] += (30, 30) if category == "Rare Event" else (0, -30)
        types.append((name, event_class, "subclass_1", category))
        for channel in CHANNELS:
            labels.append((name, channel, f"{start.isoformat()}Z", f"{end.isoformat()}Z"))
    if poison:
        values[times >= limit] = 1e9
        labels = [row for row in labels if row[0] != "rare_test"]
    for i, name in enumerate(CHANNELS):
        pd.DataFrame({"timestamp": times, "value": values[:, i]}).to_parquet(
            directory / "channels" / f"{name}.parquet"
        )
    pd.DataFrame(labels, columns=["ID", "Channel", "StartTime", "EndTime"]).to_csv(
        directory / "labels.csv", index=False
    )
    pd.DataFrame(types, columns=["ID", "Class", "Subclass", "Category"]).to_csv(
        directory / "anomaly_types.csv", index=False
    )
    pd.DataFrame({"Channel": CHANNELS, "Target": "YES"}).to_csv(
        directory / "channels.csv", index=False
    )
    edges = [beginning + pd.DateOffset(months=n) for n in (1, 2, 3)]
    for first, last, day in [(*edges[:2], 35), (*edges[1:], 65)]:
        name = window_name(first, last)
        alarm = beginning + pd.Timedelta(days=day)
        pd.DataFrame({"start": [alarm], "end": [alarm + HOUR]}).to_parquet(
            directory / "smed" / f"{name}.parquet"
        )
    return directory


def run(data, out, *options, mission="mission1", start=START):
    edges = [start + pd.DateOffset(months=n) for n in (1, 2, 3)]
    main(
        ["--mission", mission, "--data", str(data), "--out", str(out)]
        + ["--repeats", "20", "--history-start", str(start)]
        + ["--boundaries", *(str(date.date()) for date in edges)]
        + list(options)
    )
    return {path.name: pd.read_csv(path) for path in sorted(out.glob("*.csv"))}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    root = tmp_path_factory.mktemp("training")
    return root, run(write_dataset(root / "mission1"), root / "out")


def test_end_to_end_silences_the_repeats_and_keeps_the_faults(results):
    root, tables = results
    grid = tables["configurations.csv"]
    assert len(grid) == len(configurations()) * 2 * 2  # detectors x windows
    metadata = json.loads((root / "out" / "run.json").read_text(encoding="utf8"))
    assert {"commit", "versions", "parameters", "seconds", "peak_memory_mb"} <= set(metadata)
    assert "TRAINING" in (root / "out" / "gap1h-wait1h-smed.svg").read_text(encoding="utf8")
    # One choice per gap and wait, never one between them.
    assert sorted(metadata["chosen"]) == [
        "gap1h-wait1h",
        "gap1h-wait6h",
        "gap6h-wait1h",
        "gap6h-wait6h",
    ]
    for pair, name in metadata["chosen"].items():
        assert name.startswith(pair)
        chosen = grid[(grid.config_id == name) & (grid.detector == "global_std")]
        assert chosen.alerted_anomalies.sum() == 2
        assert chosen.lost_anomalies.sum() == 0
        assert chosen.baseline_known_rares.sum() == chosen.known_rares.sum() == 2
        assert chosen.alerted_known_rares.sum() == 0


def test_summary_has_every_variant_and_control(results):
    summary = results[1]["summary.csv"]
    assert summary.groupby(["pair", "detector"]).size().tolist() == [11] * 8
    std = summary[(summary.detector == "global_std") & (summary.pair == "gap1h-wait1h")]
    std = std.set_index("policy")
    assert std.loc["always_emit", "alerted_known_rares"] == 2
    assert std.loc["perfect_class", "alerted_known_rares"] == 0
    # Each window starts empty and has a single repeat, so an empty memory never helps here.
    assert std.loc["empty+contrast", "alerted_known_rares"] == 2
    assert set(std.verdict) == {"not_evaluable"}


def test_tables_say_what_was_chosen_here(results):
    tables = results[1]
    assert set(tables["configurations.csv"].selection) == {"candidate"}
    for name in ("summary", "policies", "decisions", "robustness", "leave_one_window_out"):
        assert set(tables[f"{name}.csv"].selection) == {"chosen"}
    figure = (results[0] / "out" / "gap1h-wait6h-smed.svg").read_text(encoding="utf8")
    assert "mission1, chosen, memory A" in figure


def test_robustness_covers_both_error_rates(results):
    trials = results[1]["robustness.csv"]
    assert set(trials.loc[trials.scenario == "random", "p"]) == {0.05, 0.1}
    assert set(trials.pair) == set(results[1]["summary.csv"].pair)


def test_nothing_from_the_test_period_changes_the_results(results, tmp_path):
    poisoned = run(write_dataset(tmp_path / "mission1", poison=True), tmp_path / "out")
    assert poisoned.keys() == results[1].keys()
    for name, table in poisoned.items():
        pd.testing.assert_frame_equal(table, results[1][name])


def test_focus_compares_the_channels_that_stand_out(results, tmp_path):
    # Values after the limit are huge here: learning from them would hide every channel.
    focused = run(write_dataset(tmp_path / "mission1", poison=True), tmp_path / "out", "--focus")
    # The detector is the same and both channels stand out in every rare, so it still works.
    summary = focused["summary.csv"].set_index(["pair", "detector", "policy"])
    before = results[1]["summary.csv"].set_index(["pair", "detector", "policy"])
    assert summary.notifications.equals(before.notifications)
    main_policy = summary.xs("history+learning+contrast", level="policy")
    assert (main_policy.lost_anomalies == 0).all()
    assert (main_policy.xs("global_std", level="detector").alerted_known_rares == 0).all()
    decisions = focused["decisions.csv"]
    assert decisions.moved_channels.between(0, 2).all()
    silenced = decisions[~decisions.emitted & decisions.policy.str.contains("learning|frozen")]
    assert (silenced.moved_channels > 0).all()
    assert "moved_channels" not in results[1]["decisions.csv"]
    cases = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf8"))["focus_cases"]
    assert len(cases) == 4 * 2 * 2 * 2  # Pairs, references, windows and detectors.
    assert all(100 <= case["quiet_instants"] <= 300 for case in cases)
    for case in cases:
        assert (case["mean_moved_channels"] is None) == (case["unannotated_notifications"] == 0)


def test_the_dilution_diagnosis_reads_a_finished_run(results, tmp_path, capsys):
    root = results[0]
    (tmp_path / "run.json").write_text('{"parameters": {"focus": true}}', encoding="utf8")
    dilution.main(
        ["--data", str(root / "mission1"), "--run", str(root / "out"), "--focus-run", str(tmp_path)]
        + ["--out", str(tmp_path / "table.csv"), "--targets", "global_std:rare_2", "smed:rare_3"]
    )
    # A silenced both repeats. They move both channels a lot, so F recognizes them too.
    table = pd.read_csv(tmp_path / "table.csv").set_index("event_id")
    assert set(table.index) == {"rare_2", "rare_3"}
    assert (table.outcome == "still silenced").all()
    assert (table.moved_channels == 2).all()
    assert "smed:rare_3: the new distance alone lifts 0/1 silences of A" in capsys.readouterr().out


def test_usual_sizes_ignore_annotated_and_later_instants():
    first, start = pd.to_datetime(["2000-01-01", "2000-01-31"])
    event = pd.to_datetime(["2000-01-10 00:00", "2000-01-11 23:00"])
    # The second event is still open when the window starts, so nobody has confirmed it.
    intervals = pd.DataFrame(
        {
            "event_id": ["done", "open"],
            "channel": "x",
            "start": [event[0], start - 10 * HOUR],
            "end": [event[1], start + HOUR],
        }
    )
    seen = []

    def descriptor(time):
        seen.append(time)
        # Channel 1 grows from 0 to 300. Channel 2 never moves.
        return np.array([(time - first) / (start - first) * 300] * 3 + [0.0] * 3)

    usual, quiet = usual_sizes(descriptor, intervals, first=first, start=start, window=HOUR)
    # About 1 % of the quiet instants go beyond the limit: the last three, from 297 to 299.
    assert usual[0] == pytest.approx(297, abs=1)
    assert usual[1] == 0
    assert first <= min(seen) and max(seen) < start
    assert not any(event[0] <= time < event[1] + HOUR for time in seen)
    # The descriptor leaves out the left edge of its window, so this instant sees no annotation.
    assert event[1] + HOUR in seen
    assert quiet == len(seen) == 280  # One every 2.4 hours; 20 of them see the event.


def test_usual_sizes_need_enough_quiet_instants():
    first, start = pd.to_datetime(["2000-01-01", "2000-01-31"])
    always = pd.DataFrame(
        {"event_id": ["e"], "channel": ["x"], "start": [first], "end": [start - HOUR]}
    )
    with pytest.raises(ValueError, match="quiet"):
        usual_sizes(lambda time: np.zeros(3), always, first=first, start=start, window=HOUR)


def test_loaders_stop_before_the_limit(tmp_path):
    data = write_dataset(tmp_path / "mission1", poison=True)
    grid = open_telemetry(
        data / "channels", CHANNELS, tmp_path / "grid.npy", start=START, end=LIMIT, step=STEP
    )
    assert grid.index[-1] == LIMIT - pd.Timedelta("30s")
    assert grid.to_numpy().max() < 1000
    clean = load_manifest(write_dataset(tmp_path / "clean"), "mission1", before=LIMIT)
    assert "rare_test" not in set(clean.events.event_id)
    assert (clean.intervals.start < LIMIT).all()


def test_missing_smed_window_stops_the_run(tmp_path):
    data = write_dataset(tmp_path / "mission1")
    shutil.rmtree(data / "smed")
    with pytest.raises(FileNotFoundError):
        run(data, tmp_path / "out")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mission", "mission2"),
        ("warmup_start", FIRST.isoformat()),
        ("score_start", START.isoformat()),
        ("score_end", LIMIT.isoformat()),
    ],
)
def test_wrong_smed_origin_stops_before_reading_telemetry(tmp_path, field, value):
    data = write_dataset(tmp_path / "mission1")
    sidecar = data / "smed" / f"{window_name(FIRST, SECOND)}.json"
    dates = {
        "warmup_start": START.isoformat(),
        "score_start": FIRST.isoformat(),
        "score_end": SECOND.isoformat(),
    }
    )
    note = {"mission": "mission1", "dates": dates}
    (note if field == "mission" else dates)[field] = value
    sidecar.write_text(json.dumps(note), encoding="utf-8")
    with pytest.raises(ValueError, match=field):
        run(data, tmp_path / "out", "--configs", TRANSFERRED[0], "--first-alerts")
    assert not (tmp_path / "out" / "grid.npy").exists()


def test_boundaries_in_the_test_period_are_rejected_before_reading(tmp_path):
    for mission, end in [("mission1", "2007-01-02"), ("mission2", "2001-10-02")]:
        data = tmp_path / mission
        with pytest.raises(ValueError, match="test start"):
            main(
                ["--mission", mission, "--data", str(data), "--out", str(tmp_path)]
                + ["--boundaries", "2000-06-01", end]
            )


def test_each_mission_has_its_own_windows_and_grid():
    for name, mission in MISSIONS.items():
        assert mission.name == name
        assert mission.boundaries[-1] == mission.test_start == TEST_START[name]
    assert [mission.step.total_seconds() for mission in MISSIONS.values()] == [30, 18]


def test_the_folder_must_be_the_one_of_the_mission(tmp_path, capsys):
    # Otherwise --mission mission1 would read the test period of Mission2.
    data = write_dataset(tmp_path / "mission2")
    with pytest.raises(SystemExit):
        run(data, tmp_path / "out", mission="mission1")
    assert "mission1" in capsys.readouterr().err


TRANSFERRED = ["gap1h-wait6h-ref168h-t0.5-contrast", "gap6h-wait1h-ref24h-t1-contrast"]


def test_mission2_never_uses_its_test_period(tmp_path):
    options = {"mission": "mission2", "start": START_2}
    runs = []
    for poison in (False, True):
        folder = tmp_path / str(poison)
        data = write_dataset(folder / "mission2", poison=poison, start=START_2)
        runs.append(run(data, folder / "out", "--configs", *TRANSFERRED, **options))
        grid = np.load(folder / "out" / "grid.npy", mmap_mode="r")
        assert grid.shape == (92 * 4800, 2)  # One cell every 18 seconds.
        assert np.nanmax(grid) < 1000
    clean, poisoned = runs
    assert clean.keys() == poisoned.keys()
    for name, table in clean.items():
        pd.testing.assert_frame_equal(table, poisoned[name])

    # Given configurations are used as they are: nothing is chosen here.
    assert set(clean["configurations.csv"].config_id) == set(TRANSFERRED)
    assert "leave_one_window_out.csv" not in clean
    metadata = json.loads((folder / "out" / "run.json").read_text(encoding="utf8"))
    assert "chosen" not in metadata
    assert sorted(metadata["transferred"].values()) == sorted(TRANSFERRED)
    assert all((table["selection"] == "transferred").all() for table in clean.values())
    figure = (folder / "out" / "gap1h-wait6h-smed.svg").read_text(encoding="utf8")
    assert "mission2, transferred, memory A" in figure
    assert metadata["parameters"]["mission"] == "mission2"
    summary = clean["summary.csv"].set_index(["detector", "pair", "policy"])
    main_row = summary.loc[("global_std", "gap1h-wait6h", "history+learning+contrast")]
    assert (main_row.alerted_anomalies, main_row.lost_anomalies) == (2, 0)
    assert (main_row.baseline_known_rares, main_row.alerted_known_rares) == (2, 0)


@pytest.mark.parametrize(
    "names",
    [
        [TRANSFERRED[0], TRANSFERRED[0].replace("t0.5", "t1")],  # Two for the same pair.
        [TRANSFERRED[0].replace("contrast", "simple")],  # The main memory always has contrast.
    ],
)
def test_configurations_that_cannot_be_transferred(tmp_path, names):
    with pytest.raises(SystemExit):
        run(tmp_path / "mission1", tmp_path / "out", "--configs", *names)


def test_a_measurement_never_overwrites_another(tmp_path, capsys):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "summary.csv").write_text("earlier", encoding="utf8")
    with pytest.raises(SystemExit):
        run(tmp_path / "mission1", tmp_path / "out")
    assert "empty" in capsys.readouterr().err
    assert (tmp_path / "out" / "summary.csv").read_text(encoding="utf8") == "earlier"


def test_a_pair_without_an_eligible_configuration_is_reported(tmp_path, monkeypatch, capsys):
    few = {name: configurations()[name] for name in TRANSFERRED}
    monkeypatch.setattr(training, "configurations", lambda: few)
    choose = training.choose_main

    def never_for_the_second_pair(results, max_lost_fraction):
        if results.config_id.iloc[0] == TRANSFERRED[1]:
            raise NoEligibleConfiguration("none")
        return choose(results, max_lost_fraction)

    monkeypatch.setattr(training, "choose_main", never_for_the_second_pair)
    tables = run(write_dataset(tmp_path / "mission1"), tmp_path / "out")
    assert set(tables["summary.csv"].pair) == set(tables["robustness.csv"].pair) == {"gap1h-wait6h"}
    held_out = tables["leave_one_window_out.csv"].groupby("pair").config_id.agg(set)
    assert held_out["gap1h-wait6h"] == {TRANSFERRED[0]}
    metadata = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf8"))
    assert metadata["chosen"] == {"gap1h-wait6h": TRANSFERRED[0], "gap6h-wait1h": None}
    assert "gap6h-wait1h: no eligible configuration" in capsys.readouterr().out


def test_leave_one_out_says_when_nothing_is_eligible():
    row = ("a-contrast", "std", 10, 9, 5, 5, 5)
    columns = ["config_id", "detector", "alerted_anomalies", "lost_anomalies"]
    columns += ["alerted_known_rares", "known_rares", "silenced_notifications"]
    table = pd.DataFrame([row, row], columns=columns).assign(window=["w1", "w2"])
    held_out = leave_one_window_out(table, 0.1)
    assert held_out.window.tolist() == ["w1", "w2"]
    assert held_out.config_id.tolist() == ["none eligible"] * 2


def test_alarms_last_one_cell_of_the_grid():
    index = pd.date_range(FIRST, periods=8, freq="18s")
    grid = pd.DataFrame({"x": np.array([0, 1, 0, 1, 0, 9, 0, 1], dtype="float32")}, index=index)
    none = pd.DataFrame(columns=["event_id", "channel", "start", "end"])
    active, _ = run_global_std(grid, none, start=index[4], end=index[7])
    assert active.end.tolist() == [index[6] - pd.Timedelta("1us")]


def test_global_std_only_learns_from_before_the_window():
    index = pd.date_range(FIRST, periods=8, freq="30s")
    grid = pd.DataFrame({"x": np.array([0, 1, 0, 1, 0, 9, 0, 1], dtype="float32")}, index=index)
    none = pd.DataFrame(columns=["event_id", "channel", "start", "end"])
    active, scale = run_global_std(grid, none, start=index[4], end=index[7])
    assert scale["x"] == 0.5
    assert active.start.tolist() == [index[5]]
    grid.loc[index[7], "x"] = 1000
    assert run_global_std(grid, none, start=index[4], end=index[7])[0].equals(active)


def test_only_events_already_finished_count_as_annotated():
    index = pd.date_range(FIRST, periods=8, freq="30s")
    grid = pd.DataFrame({"x": np.array([0, 1, 0, 9, 0, 1, 0, 1], dtype="float32")}, index=index)
    # One interval ended before the window, but its event goes on in another channel.
    event = pd.DataFrame(
        {
            "event_id": "open",
            "channel": ["x", "y"],
            "start": index[3],
            "end": index[[3, 5]],
        }
    )
    assert confirmed_before(event, index[5]).empty  # It ends exactly when the window starts.
    assert len(confirmed_before(event, index[6])) == 2
    open_scale = run_global_std(grid, event, start=index[4], end=index[7])[1]["x"]
    assert open_scale == pytest.approx(np.std([0, 1, 0, 9]))
    closed = event.assign(end=index[3])
    closed_scale = run_global_std(grid, closed, start=index[4], end=index[7])[1]["x"]
    assert closed_scale == pytest.approx(np.std([0, 1, 0]))


def test_every_configuration_looks_further_back_than_it_waits():
    grid = configurations()
    assert len(grid) == 64
    # Otherwise a spike at the instant that opens the notification would be invisible.
    assert all(config.window > config.wait for config in grid.values())


def test_leave_one_window_out_never_scores_the_window_used_to_choose():
    columns = ["config_id", "detector", "window", "alerted_anomalies", "lost_anomalies"]
    columns += ["alerted_known_rares", "known_rares", "silenced_notifications"]
    table = pd.DataFrame(
        [
            ("a-contrast", "std", "w1", 10, 0, 0, 5, 5),
            ("a-contrast", "std", "w2", 10, 9, 5, 5, 5),
            ("b-contrast", "std", "w1", 10, 0, 4, 5, 1),
            ("b-contrast", "std", "w2", 10, 0, 4, 5, 1),
            # Better in both windows, but the main memory always has contrast.
            ("c-simple", "std", "w1", 10, 0, 0, 5, 1),
            ("c-simple", "std", "w2", 10, 0, 0, 5, 1),
        ],
        columns=columns,
    )
    held_out = leave_one_window_out(table, 0.1)
    # Without w1, "a" loses too much; without w2, "a" looks perfect and then fails on w2.
    assert held_out.window.tolist() == ["w1", "w2"]
    assert held_out.config_id.tolist() == ["b-contrast", "a-contrast"]
    assert held_out.lost_anomalies.tolist() == [0, 9]
    assert choose_main(table, 0.1) == "b-contrast"


def small_window(hours, *, start, end, name="w"):
    """An old rare, a repeat at 20 h and a fault from 40 h to 43 h, with alarms at `hours`."""
    times = pd.date_range(FIRST, periods=80, freq=HOUR)
    events = pd.DataFrame(
        {
            "event_id": ["old", "rare", "fault"],
            "category": ["rare", "rare", "anomaly"],
            "event_class": ["A", "A", "B"],
            "start": times[[0, 20, 40]],
            "end": times[[1, 21, 43]],
            "split": "train",
        }
    )
    truth = Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))
    active = pd.DataFrame({"start": times[hours], "end": times[hours] + HOUR / 2})
    config = configurations()["gap1h-wait1h-ref24h-t0.125-contrast"]
    window = prepare_window(
        active, truth, config, start=times[start], end=times[end], test_start=times[-1]
    )
    return Case("std", name, window, {}, [])


def test_fast_random_control_matches_the_official_one():
    window = small_window([12, 20, 30, 40, 50], start=10, end=60).window
    official = random_silence_reports(
        window.events,
        window.notes,
        window.matches,
        silenced=2,
        known_rare=window.known_rare,
        overlapping_rare=window.overlapping_rare,
        valid_hours=window.valid_hours,
        alarm_hours=window.alarm_hours,
        repetitions=50,
        seed=7,
    )
    fast = random_reports(window, silenced=2, repeats=50, seed=7)
    keys = ["anomaly_recall", "repetition", "alerted_anomaly_ids", "alerted_known_rare_ids"]
    for key in keys:
        assert [getattr(r, key) for r in fast] == [getattr(r, key) for r in official]
    assert len({r.anomaly_recall for r in fast}) == 2  # The draws do differ.


def test_pooling_adds_counts_and_joins_ids():
    first = small_window([20], start=10, end=35).window.baseline
    second = small_window([40], start=35, end=60).window.baseline
    total = pool([first, second])
    assert (total.anomaly_recall, total.repetition) == (Rate(1, 1), Rate(1, 1))
    assert total.alerted_anomaly_ids == {"fault"}


def test_judge_rejects_repeated_or_overlapping_windows_even_without_shared_events():
    first = small_window([20], start=10, end=35, name="a")
    second = small_window([40], start=34, end=60, name="b")
    for other in (first, second):
        cases = [first, other]
        decisions = [case.window.score(AlwaysEmit())[1] for case in cases]
        with pytest.raises(ValueError, match="window"):
            training.judge(cases, decisions, repeats=2, seed=0)


def test_judge_rejects_repeated_scored_ids_even_without_hits():
    first = small_window([12], start=10, end=35, name="a")
    second = small_window([50], start=35, end=60, name="b")
    first.window.events.loc[first.window.events.event_id == "rare", "event_id"] = "fault"
    decisions = [case.window.score(AlwaysEmit())[1] for case in (first, second)]
    with pytest.raises(ValueError, match="event"):
        training.judge([first, second], decisions, repeats=2, seed=0)


def test_judge_needs_one_boolean_decision_per_notification():
    case = small_window([20, 40], start=10, end=60)
    decisions = pd.DataFrame({"notification_id": [0, 1], "emitted": [False, True]})
    for invalid in (
        decisions[decisions.emitted],
        pd.concat([decisions, decisions.iloc[:1]]),
        decisions.assign(notification_id=[999, 1]),
        decisions.assign(emitted=[0, 1]),
        decisions.assign(emitted=pd.array([None, True], dtype="boolean")),
    ):
        with pytest.raises(ValueError, match="decision"):
            training.judge([case], [invalid], repeats=2, seed=0)


def test_judge_checks_the_requested_draw_count(monkeypatch):
    case = small_window([20], start=10, end=35)
    decisions = case.window.score(AlwaysEmit())[1]
    monkeypatch.setattr(training, "random_reports", lambda window, **kw: [window.baseline])
    with pytest.raises(ValueError, match="2000"):
        training.judge([case], [decisions], repeats=2000, seed=0)


def test_an_anomaly_silenced_across_the_edge_is_reported():
    # The fault starts at 40 h, before the edge at 41 h. Its notification is decided after it.
    before = small_window([20, 40], start=10, end=41, name="a")
    after = small_window([40], start=41, end=60, name="b")
    assert before.window.baseline.alerted_anomaly_ids == set()
    assert after.window.baseline.anomaly_recall.total == 0
    emitted = [case.window.score(AlwaysEmit())[1] for case in (before, after)]
    assert edge_silenced([before, after], emitted) == set()
    silenced = [emitted[0], emitted[1].assign(emitted=False)]
    assert edge_silenced([before, after], silenced) == {"fault"}


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strings_in(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for key, value in obj.items():
            yield from _strings_in(key)
            yield from _strings_in(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _strings_in(item)


def test_run_json_records_hashes_legacy_smed_and_no_absolute_paths(results):
    root, _ = results
    data = root / "mission1"
    out = root / "out"
    metadata = json.loads((out / "run.json").read_text(encoding="utf-8"))

    assert "data_dir" not in metadata
    for text in _strings_in(metadata):
        assert not training.Path(text).is_absolute(), f"Absolute path leaked in run.json: {text!r}"
        assert root.name not in text

    assert metadata["labels_sha256"] == {
        name: _sha256(data / name) for name in ("labels.csv", "anomaly_types.csv", "channels.csv")
    }
    assert metadata["channels_sha256"] == {
        f"{name}.parquet": _sha256(data / "channels" / f"{name}.parquet") for name in CHANNELS
    }
    smed_parquets = sorted((data / "smed").glob("*.parquet"))
    assert metadata["smed_sha256"] == {p.name: _sha256(p) for p in smed_parquets}
    assert metadata["smed_json_sha256"] == {
        p.with_suffix(".json").name: "origin not recorded" for p in smed_parquets
    }
    expected_outputs = {
        p.name: _sha256(p) for p in out.iterdir() if p.name not in ("run.json", "grid.npy")
    }
    assert "summary.csv" in expected_outputs
    assert metadata["outputs_sha256"] == expected_outputs


def test_run_json_records_smed_json_hash_when_present(tmp_path):
    data = write_dataset(tmp_path / "mission1")
    parquets = sorted((data / "smed").glob("*.parquet"))
    sidecar = parquets[0].with_suffix(".json")
    sidecar.write_text('{"mission": "mission1"}\n', encoding="utf-8")

    out = tmp_path / "out"
    run(data, out, "--configs", TRANSFERRED[0])
    metadata = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert metadata["smed_json_sha256"] == {
        sidecar.name: _sha256(sidecar),
        parquets[1].with_suffix(".json").name: "origin not recorded",
    }


def _link_dir(link, target):
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True)
    else:
        os.symlink(target, link, target_is_directory=True)


def test_linked_data_root_works_but_linked_subfolders_are_rejected(tmp_path):
    real_data = tmp_path / "real_data"
    write_dataset(real_data / "mission1")

    # Linking the entire data/ folder (worktree layout) resolves consistently inside mission1.
    worktree_data = tmp_path / "worktree" / "data"
    worktree_data.parent.mkdir()
    _link_dir(worktree_data, real_data)
    tables = run(worktree_data / "mission1", tmp_path / "out_ok", "--configs", TRANSFERRED[0])
    assert not tables["summary.csv"].empty

    # Linking only channels/ (even into another mission1 folder) resolves outside work_m1.
    work_m1 = write_dataset(tmp_path / "scratch" / "mission1")
    shutil.rmtree(work_m1 / "channels")
    _link_dir(work_m1 / "channels", real_data / "mission1" / "channels")
    with pytest.raises(SystemExit):
        run(work_m1, tmp_path / "out_bad_ch", "--configs", TRANSFERRED[0])

    # Linking only smed/ outside the mission folder is also rejected.
    work_m1_smed = write_dataset(tmp_path / "scratch2" / "mission1")
    shutil.rmtree(work_m1_smed / "smed")
    _link_dir(work_m1_smed / "smed", real_data / "mission1" / "smed")
    with pytest.raises(SystemExit):
        run(work_m1_smed, tmp_path / "out_bad_smed", "--configs", TRANSFERRED[0])


def test_first_alert_export(tmp_path):
    data = write_dataset(tmp_path / "mission1")
    tables = run(data, tmp_path / "out", "--configs", TRANSFERRED[0], "--first-alerts")
    assert set(tables["decisions.csv"].policy) == {"history+learning+contrast", "cooldown_1d"}
    assert "robustness.csv" not in tables
    matches = tables["matches.csv"]
    assert set(matches.category) == {"anomaly", "rare"}
    for row in tables["configurations.csv"].itertuples():
        own = matches[(matches.window == row.window) & (matches.detector == row.detector)]
        assert own[own.category == "anomaly"].event_id.nunique() == row.alerted_anomalies
        assert own[own.category == "rare"].event_id.nunique() == row.baseline_known_rares


def test_scored_matches_do_not_rescue_a_fault_in_the_next_window():
    # The fault spans hours 40 to 43. Only the decision at 41 belongs to its window.
    before = small_window([40], start=10, end=42)
    after = small_window([42], start=42, end=60)
    assert training.scored_matches(before).event_id.tolist() == ["fault"]
    assert after.window.matches.event_id.tolist() == ["fault"]
    assert training.scored_matches(after).empty


def test_the_mean_of_lost_anomalies_by_chance_is_not_that_of_avoided_rares():
    case = small_window([30, 40], start=25, end=60)  # A fault and an alert without annotation.
    case = replace(case, vectors={i: np.zeros(3) for i in case.window.notes.notification_id})
    config = configurations()["gap1h-wait1h-ref24h-t0.125-contrast"]
    _, totals, _, _ = training.evaluate_chosen([case], config, repeats=20, seed=7)
    row = totals.set_index("policy").loc["cooldown_1d"]
    draws = random_reports(case.window, silenced=1, repeats=20, seed=7)
    lost = sum(not report.alerted_anomaly_ids for report in draws)
    assert row.random_mean_lost == lost / 20 > 0
    assert row.random_mean_avoided == 0
