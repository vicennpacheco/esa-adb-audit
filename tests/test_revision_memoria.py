"""Independent review tests for operator memory, episodes, replay, and evaluation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from esa_audit.combined import block_scale, combined_descriptor
from esa_audit.controls import PerfectClassMemory, random_silence
from esa_audit.descriptors import simple_descriptor
from esa_audit.episodes import build_notifications, match_notifications
from esa_audit.evaluation import Rate, compare, evaluate
from esa_audit.experiment import Config, event_examples, run_window
from esa_audit.manifest import TEST_START, Manifest, build_manifest
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import Decision, replay
from esa_audit.selection import choose, temporal_windows

HOUR = pd.Timedelta("1h")
MIN = pd.Timedelta("1min")
TICK = pd.Timedelta("1us")

SELECTION_COLUMNS = [
    "config_id",
    "detector",
    "window",
    "alerted_anomalies",
    "lost_anomalies",
    "alerted_known_rares",
    "known_rares",
    "silenced_notifications",
]


def _decided_prefix(
    active: pd.DataFrame,
    grid: pd.DataFrame,
    manifest: Manifest,
    config: Config,
    *,
    win_start: pd.Timestamp,
    win_end: pd.Timestamp,
    t_cut: pd.Timestamp,
    examples: list[Example],
    scale: pd.Series,
) -> pd.DataFrame:
    res = run_window(
        active,
        grid,
        manifest,
        config,
        start=win_start,
        end=win_end,
        examples=examples,
        scale=scale,
        test_start=win_end,
    )
    clipped = active[active.start < win_end].copy()
    clipped["end"] = clipped.end.clip(upper=win_end - TICK)
    notes = build_notifications(
        clipped,
        gap=config.gap,
        wait=config.wait,
        max_duration=config.max_duration,
    )
    notes = notes[notes.decision_time.between(win_start, win_end, inclusive="left")]
    merged = notes[["notification_id", "window_start", "decision_time"]].merge(
        res.decisions, on="notification_id"
    )
    return merged[merged.decision_time <= t_cut][
        ["window_start", "decision_time", "emitted", "reason"]
    ].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Failures demonstrated with strict xfail
# ---------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason=(
        "episodes.build_notifications uses bisect_left on span ends: a future span "
        "within `gap` retroactively creates a past notification at w_start + max_duration"
    ),
)
def test_future_alarm_retroactively_creates_past_notification_in_run_window() -> None:
    times = pd.date_range("2000-01-01", periods=12, freq=HOUR)
    grid = pd.DataFrame({"x": 0.0}, index=times, dtype="float32")
    grid.loc[times[[4, 6]], "x"] = 1.0
    scale = pd.Series({"x": 1.0})

    # Rare event touches times[3] (end of span 1) and repeats at [times[5], times[6]].
    events = pd.DataFrame(
        [
            ("r_touch", "rare", "A", "s", times[3], times[3], "train"),
            ("r_future", "rare", "A", "s", times[5], times[6], "train"),
        ],
        columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
    )
    manifest = Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))
    config = Config(
        gap=3 * HOUR,
        wait=HOUR,
        max_duration=2 * HOUR,
        window=HOUR,
        reference=HOUR,
        threshold=0.1,
        contrast=True,
    )
    # Span 1 ends at exact w_start + max_duration (01:00 + 2h = 03:00).
    past_only = pd.DataFrame({"start": [times[1]], "end": [times[3]]})
    with_future = pd.DataFrame({"start": [times[1], times[5]], "end": [times[3], times[6]]})

    # Adding an active span at 05:00 must not create a notification decided at 04:00.
    res_past = run_window(
        past_only,
        grid,
        manifest,
        config,
        start=times[0],
        end=times[10],
        examples=(),
        scale=scale,
        test_start=times[10],
    )
    res_future = run_window(
        with_future,
        grid,
        manifest,
        config,
        start=times[0],
        end=times[10],
        examples=(),
        scale=scale,
        test_start=times[10],
    )
    notes_future = build_notifications(
        with_future, gap=config.gap, wait=config.wait, max_duration=config.max_duration
    )
    past_ids = set(notes_future.loc[notes_future.decision_time <= times[4], "notification_id"])
    future_prefix = res_future.decisions[res_future.decisions.notification_id.isin(past_ids)]
    pd.testing.assert_frame_equal(res_past.decisions, future_prefix.reset_index(drop=True))


@pytest.mark.xfail(
    strict=True,
    reason=(
        "episodes.build_notifications with wait=0 decides at w_start + max_duration "
        "by peeking whether the active span continues strictly past that instant"
    ),
)
def test_zero_wait_peeks_past_max_duration_at_exact_boundary() -> None:
    t0 = pd.Timestamp("2000-01-01 01:00:00")
    t1 = pd.Timestamp("2000-01-01 03:00:00")
    exact = pd.DataFrame({"start": [t0], "end": [t1]})
    extended = pd.DataFrame({"start": [t0], "end": [t1 + pd.Timedelta("1s")]})

    n_exact = build_notifications(exact, gap=HOUR, wait=pd.Timedelta(0), max_duration=2 * HOUR)
    n_ext = build_notifications(extended, gap=HOUR, wait=pd.Timedelta(0), max_duration=2 * HOUR)
    pd.testing.assert_frame_equal(
        n_exact[n_exact.decision_time <= t1].reset_index(drop=True),
        n_ext[n_ext.decision_time <= t1].reset_index(drop=True),
    )


@pytest.mark.xfail(
    strict=True,
    reason=(
        "experiment.event_examples computes rare/anomaly overlap using unconfirmed "
        "events whose end >= before, leaking future labels into history and decisions"
    ),
)
def test_event_examples_leaks_category_of_unconfirmed_ongoing_anomaly() -> None:
    times = pd.date_range("2000-01-01", periods=14, freq=HOUR)
    grid = pd.DataFrame({"x": 0.0}, index=times, dtype="float32")
    grid.loc[times[[2, 7]], "x"] = 1.0
    scale = pd.Series({"x": 1.0})
    config = Config(
        gap=0 * HOUR,
        wait=HOUR,
        max_duration=5 * HOUR,
        window=HOUR,
        reference=HOUR,
        threshold=0.1,
        contrast=True,
    )
    active = pd.DataFrame({"start": [times[6]], "end": [times[7] - TICK]})

    def run_with_ongoing(category: str) -> tuple[list[str], list[bool]]:
        events = pd.DataFrame(
            [
                ("r_done", "rare", "A", "s", times[2], times[4], "train"),
                # Starts before 06:00, ends at 10:00 (after the 07:00 decision).
                ("u_ongoing", category, "B", "s", times[3], times[10], "train"),
                ("r_repeat", "rare", "A", "s", times[6], times[7], "train"),
            ],
            columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
        )
        manifest = Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))
        examples = event_examples(
            manifest,
            grid,
            before=times[6],
            offsets=[0 * HOUR],
            window=HOUR,
            reference=HOUR,
            scale=scale,
        )
        result = run_window(
            active,
            grid,
            manifest,
            config,
            start=times[6],
            end=times[12],
            examples=examples,
            scale=scale,
            test_start=times[12],
        )
        return [e.key for e in examples], result.decisions["emitted"].tolist()

    ex_rare, dec_rare = run_with_ongoing("rare")
    ex_anom, dec_anom = run_with_ongoing("anomaly")
    assert ex_rare == ex_anom
    assert dec_rare == dec_anom


@pytest.mark.xfail(
    strict=True,
    reason=(
        "selection.choose does not validate consistent alerted_anomalies across configs, "
        "allowing a blind episode configuration to win with 0 lost anomalies"
    ),
)
def test_choose_rejects_blind_episode_config_with_mismatched_alerted_anomalies() -> None:
    results = pd.DataFrame(
        [
            ("working", "std", 1, 20, 2, 6, 20, 16),
            ("blind", "std", 1, 1, 0, 1, 20, 0),
        ],
        columns=SELECTION_COLUMNS,
    )
    with pytest.raises(ValueError, match="alerted_anomalies"):
        choose(results, max_lost_fraction=0.1)


@pytest.mark.xfail(
    strict=True,
    reason="selection.temporal_windows bypasses its test guard when test_start is NaT",
)
def test_temporal_windows_rejects_nat_test_start() -> None:
    with pytest.raises(ValueError):
        temporal_windows(
            [pd.Timestamp("2025-01-01"), pd.Timestamp("2030-01-01")],
            test_start=pd.NaT,
        )


@pytest.mark.xfail(
    strict=True,
    reason="selection.choose accepts max_lost_fraction > 1 (e.g. 10 instead of 0.10) silently",
)
def test_choose_rejects_out_of_range_max_lost_fraction() -> None:
    results = pd.DataFrame(
        [
            ("safe", "std", 1, 20, 0, 10, 20, 10),
            ("silences_all", "std", 1, 20, 20, 0, 20, 40),
        ],
        columns=SELECTION_COLUMNS,
    )
    with pytest.raises(ValueError):
        choose(results, max_lost_fraction=10)


@pytest.mark.xfail(
    strict=True,
    reason="memory.NearestMemory silently treats unknown labels such as 'rare' as 'anomaly'",
)
def test_nearest_memory_rejects_unknown_feedback_label() -> None:
    vec = np.array([1.0, 2.0])
    with pytest.raises(ValueError, match="rare"):
        NearestMemory(
            {0: vec},
            threshold=0.5,
            contrast=True,
            examples=[Example("r1", vec, "rare")],  # type: ignore[arg-type]
        )


@pytest.mark.xfail(
    strict=True,
    reason=(
        "replay.replay accepts NaT in events['end'] and silently falls back to "
        "delivering operator feedback immediately at decision_time"
    ),
)
def test_replay_rejects_nat_event_end() -> None:
    events = pd.DataFrame({"event_id": ["e1"], "category": ["rare"], "end": [pd.NaT]})
    notifications = pd.DataFrame(
        {
            "notification_id": [0, 1],
            "decision_time": [pd.Timestamp("2005-01-01 01:00"), pd.Timestamp("2005-01-01 02:00")],
        }
    )
    matches = pd.DataFrame({"notification_id": [0], "event_id": ["e1"]})
    policy = NearestMemory({0: np.array([1.0]), 1: np.array([1.0])}, threshold=0.1, contrast=True)
    with pytest.raises(ValueError, match="NaT"):
        replay(notifications, matches, events, policy)


@pytest.mark.xfail(
    strict=True,
    reason="descriptors.simple_descriptor lets unsorted grid.index leak future samples via searchsorted",
)
def test_simple_descriptor_rejects_unsorted_grid() -> None:
    times = pd.date_range("2000-01-01", periods=6, freq="30s").as_unit("us")
    unsorted_index = pd.DatetimeIndex(
        [
            times[0],
            times[1],
            times[2],
            times[5],  # future timestamp (> times[4]) with outlier 100.0
            times[3],
            times[4],
            times[4] + pd.Timedelta("10s"),
            times[4] + pd.Timedelta("20s"),
        ]
    )
    grid = pd.DataFrame(
        {"x": [0.0, 0.0, 0.0, 100.0, 1.0, 1.0, 0.0, 0.0]},
        index=unsorted_index,
        dtype="float32",
    )
    with pytest.raises(ValueError):
        simple_descriptor(grid, times[4], window=MIN, reference=MIN, scale=pd.Series({"x": 1.0}))


@pytest.mark.xfail(
    strict=True,
    reason="descriptors.simple_descriptor accepts window=pd.NaT silently because NaT <= 0 is False",
)
def test_simple_descriptor_rejects_nat_window() -> None:
    times = pd.date_range("2000-01-01", periods=6, freq="30s").as_unit("us")
    grid = pd.DataFrame({"x": [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]}, index=times, dtype="float32")
    with pytest.raises(ValueError):
        simple_descriptor(grid, times[4], window=pd.NaT, reference=MIN, scale=pd.Series({"x": 1.0}))


@pytest.mark.xfail(
    strict=True,
    reason=(
        "experiment.run_window scores events by start in [start, end) and notifications "
        "by decision_time in [start, end): silencing an anomaly near a window boundary "
        "yields 0 lost_anomalies in both consecutive windows"
    ),
)
def test_silenced_boundary_anomaly_is_counted_across_consecutive_windows() -> None:
    times = pd.date_range("2000-01-01", periods=24, freq=HOUR)
    grid = pd.DataFrame({"x": 0.0}, index=times, dtype="float32")
    grid.loc[times[[2, 12]], "x"] = 1.0
    scale = pd.Series({"x": 1.0})
    config = Config(
        gap=0 * HOUR,
        wait=HOUR,
        max_duration=5 * HOUR,
        window=HOUR,
        reference=HOUR,
        threshold=0.1,
        contrast=True,
    )
    events = pd.DataFrame(
        [
            ("r_hist", "rare", "A", "s", times[2], times[2], "train"),
            (
                "a_edge",
                "anomaly",
                "A",
                "s",
                times[11] + 30 * MIN,
                times[12] + 30 * MIN,
                "train",
            ),
        ],
        columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
    )
    manifest = Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))
    active = pd.DataFrame({"start": [times[11] + 30 * MIN], "end": [times[12] + 30 * MIN - TICK]})

    ex1 = event_examples(
        manifest,
        grid,
        before=times[4],
        offsets=[0 * HOUR],
        window=HOUR,
        reference=HOUR,
        scale=scale,
    )
    w1 = run_window(
        active,
        grid,
        manifest,
        config,
        start=times[4],
        end=times[12],
        examples=ex1,
        scale=scale,
        test_start=times[20],
    )
    ex2 = event_examples(
        manifest,
        grid,
        before=times[12],
        offsets=[0 * HOUR],
        window=HOUR,
        reference=HOUR,
        scale=scale,
    )
    w2 = run_window(
        active,
        grid,
        manifest,
        config,
        start=times[12],
        end=times[20],
        examples=ex2,
        scale=scale,
        test_start=times[20],
    )

    assert w2.decisions["emitted"].tolist() == [False]
    assert (w1.comparison.lost_anomaly_ids | w2.comparison.lost_anomaly_ids) == {"a_edge"}


@pytest.mark.xfail(
    strict=True,
    reason=(
        "manifest.build_manifest assigns split='test' for start > TEST_START while "
        "experiment.run_window uses half-open [start, test_start), dropping start == TEST_START"
    ),
)
def test_event_starting_at_exact_test_start_belongs_to_either_train_window_or_test() -> None:
    t_split = TEST_START["mission1"]
    manifest = build_manifest(
        pd.DataFrame(
            [
                {
                    "ID": "a_exact",
                    "Channel": "channel_41",
                    "StartTime": "2007-01-01T00:00:00Z",
                    "EndTime": "2007-01-01T01:00:00Z",
                }
            ]
        ),
        pd.DataFrame(
            [
                {
                    "ID": "a_exact",
                    "Class": "C1",
                    "Subclass": "S1",
                    "Category": "Anomaly",
                    "Dimensionality": "Univariate",
                    "Locality": "Local",
                    "Length": "Subsequence",
                }
            ]
        ),
        pd.DataFrame([{"Channel": "channel_41", "Target": "YES"}]),
        mission="mission1",
        subset="light",
    )
    grid = pd.DataFrame(
        {"channel_41": np.zeros(8, dtype="float32")},
        index=pd.date_range(t_split - 4 * HOUR, periods=8, freq=HOUR),
    )
    config = Config(
        gap=0 * HOUR,
        wait=HOUR,
        max_duration=5 * HOUR,
        window=HOUR,
        reference=HOUR,
        threshold=0.1,
        contrast=True,
    )
    empty_active = pd.DataFrame(
        {
            "start": pd.Series(dtype="datetime64[us]"),
            "end": pd.Series(dtype="datetime64[us]"),
        }
    )
    last_train = run_window(
        empty_active,
        grid,
        manifest,
        config,
        start=t_split - 2 * HOUR,
        end=t_split,
        examples=(),
        scale=pd.Series({"channel_41": 1.0}),
        test_start=t_split,
    )
    in_test_split = int((manifest.events["split"] == "test").sum())
    assert in_test_split + last_train.baseline.anomaly_recall.total == 1


@pytest.mark.parametrize(
    "case",
    ["sub_us_invalid_gap", "ns_active_near_end"],
)
@pytest.mark.xfail(
    strict=True,
    reason="experiment._hours and active clipping hardcode TICK=1us, failing on nanosecond spans",
)
def test_run_window_handles_nanosecond_spans(case: str) -> None:
    times = pd.date_range("2000-01-01", periods=10, freq=HOUR)
    grid = pd.DataFrame({"x": np.zeros(10, dtype="float32")}, index=times)
    scale = pd.Series({"x": 1.0})
    config = Config(
        gap=0 * HOUR,
        wait=HOUR,
        max_duration=5 * HOUR,
        window=HOUR,
        reference=HOUR,
        threshold=0.1,
        contrast=True,
    )
    if case == "sub_us_invalid_gap":
        events = pd.DataFrame(
            [
                ("g1", "gap", "c", "s", times[4], times[6], "train"),
                ("g2", "gap", "c", "s", times[6] + pd.Timedelta("500ns"), times[8], "train"),
            ],
            columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
        )
        active = pd.DataFrame(
            {"start": pd.Series(dtype="datetime64[ns]"), "end": pd.Series(dtype="datetime64[ns]")}
        )
    else:
        events = pd.DataFrame(
            columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"]
        )
        events["start"] = pd.Series(dtype="datetime64[ns]")
        events["end"] = pd.Series(dtype="datetime64[ns]")
        active = pd.DataFrame(
            {
                "start": pd.Series([times[8] - pd.Timedelta("500ns")], dtype="datetime64[ns]"),
                "end": pd.Series([times[9]], dtype="datetime64[ns]"),
            }
        )
    manifest = Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))
    result = run_window(
        active,
        grid,
        manifest,
        config,
        start=times[4],
        end=times[8],
        examples=(),
        scale=scale,
        test_start=times[8],
    )
    assert result.baseline.alarm_hours >= 0.0


@pytest.mark.parametrize("case", ["nan_hours", "alarm_gt_valid", "duplicate_event_id"])
@pytest.mark.xfail(
    strict=True,
    reason="evaluation.evaluate silently accepts NaN hours, alarm_hours > valid_hours, and duplicate event_ids",
)
def test_evaluate_rejects_invalid_hours_and_duplicate_events(case: str) -> None:
    row_a = {
        "event_id": "E1",
        "category": "anomaly",
        "event_class": "c",
        "subclass": "s",
        "start": pd.Timestamp("2007-02-01"),
        "end": pd.Timestamp("2007-02-01"),
        "split": "test",
    }
    row_r = {**row_a, "category": "rare"}
    events = pd.DataFrame([row_a, row_r] if case == "duplicate_event_id" else [row_a])
    notes = pd.DataFrame({"notification_id": [0]})
    matches = pd.DataFrame({"notification_id": [0], "event_id": ["E1"]})
    valid_h = float("nan") if case == "nan_hours" else 10.0
    alarm_h = 20.0 if case == "alarm_gt_valid" else 1.0

    with pytest.raises(ValueError):
        evaluate(
            events,
            notes,
            matches,
            {0},
            known_rare={"E1"},
            overlapping_rare=set(),
            valid_hours=valid_h,
            alarm_hours=alarm_h,
        )


@pytest.mark.xfail(
    strict=True,
    reason="evaluation.compare does not verify that baseline and policy share the same denominators",
)
def test_compare_rejects_mismatched_denominators() -> None:
    events = pd.DataFrame(
        [
            {
                "event_id": "A1",
                "category": "anomaly",
                "event_class": "c",
                "subclass": "s",
                "start": pd.Timestamp("2007-02-01"),
                "end": pd.Timestamp("2007-02-01"),
                "split": "test",
            },
            {
                "event_id": "R1",
                "category": "rare",
                "event_class": "c",
                "subclass": "s",
                "start": pd.Timestamp("2007-02-02"),
                "end": pd.Timestamp("2007-02-02"),
                "split": "test",
            },
        ]
    )
    notes = pd.DataFrame({"notification_id": [0, 1]})
    matches = pd.DataFrame({"notification_id": [0, 1], "event_id": ["A1", "R1"]})
    base = evaluate(
        events,
        notes,
        matches,
        {0, 1},
        known_rare={"R1"},
        overlapping_rare=set(),
        valid_hours=10.0,
        alarm_hours=1.0,
    )
    other = evaluate(
        events,
        notes,
        matches,
        {0, 1},
        known_rare=set(),
        overlapping_rare=set(),
        valid_hours=10.0,
        alarm_hours=1.0,
    )
    with pytest.raises(ValueError):
        compare(base, other)


@pytest.mark.xfail(
    strict=True,
    reason="combined.combined_descriptor accepts an empty block without raising ValueError",
)
def test_combined_descriptor_rejects_empty_block() -> None:
    with pytest.raises(ValueError):
        combined_descriptor(
            np.array([]),
            np.array([1.0, 2.0]),
            simple_scale=1.0,
            tspulse_scale=1.0,
        )


# ---------------------------------------------------------------------------
# Passing tests adding new end-to-end and boundary coverage
# ---------------------------------------------------------------------------


def test_run_window_end_to_end_causality_randomized() -> None:
    """Changing future telemetry, activity, and labels after t must not alter past decisions.

    Uses flags_to_active-style spans (ending at -1us) and confirmed-only history so
    the known episodes.bisect_left and event_examples bugs are not triggered here.
    """
    rng = np.random.default_rng(20261227)
    base = pd.Timestamp("2005-01-01")
    times = pd.date_range(base, periods=90, freq=MIN)
    scale = pd.Series({"c1": 1.0, "c2": 2.0})
    win_start = base + 25 * MIN
    win_end = base + 75 * MIN

    for case in range(40):
        grid = pd.DataFrame(
            {
                "c1": rng.normal(0.0, 1.0, size=len(times)).astype("float32"),
                "c2": rng.normal(0.0, 2.0, size=len(times)).astype("float32"),
            },
            index=times,
        )
        act_rows = []
        for _ in range(int(rng.integers(1, 10))):
            s_i = int(rng.integers(0, 80))
            d_i = int(rng.choice([1, 2, 5, 10, 15]))
            act_rows.append((base + s_i * MIN, base + min(89, s_i + d_i) * MIN - TICK))
        active = pd.DataFrame(act_rows, columns=["start", "end"])

        ev_rows, iv_rows = [], []
        for i in range(int(rng.integers(2, 10))):
            cat = str(rng.choice(["anomaly", "rare", "gap", "invalid"], p=[0.35, 0.4, 0.15, 0.1]))
            cls = str(rng.choice(["C1", "C2"]))
            s_min, e_max = None, None
            for _ in range(int(rng.integers(1, 3))):
                s_i = int(rng.integers(0, 80))
                d_i = int(rng.choice([0, 2, 8, 20]))
                s_t = base + s_i * MIN
                e_t = base + min(89, s_i + d_i) * MIN
                iv_rows.append((f"e{i}", str(rng.choice(["c1", "c2"])), s_t, e_t))
                s_min = s_t if s_min is None else min(s_min, s_t)
                e_max = e_t if e_max is None else max(e_max, e_t)
            ev_rows.append((f"e{i}", cat, cls, "sub", s_min, e_max, "train"))
        events = pd.DataFrame(
            ev_rows,
            columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
        )
        intervals = pd.DataFrame(iv_rows, columns=["event_id", "channel", "start", "end"])
        manifest = Manifest(events, intervals)

        wait = int(rng.choice([1, 3, 5])) * MIN
        config = Config(
            gap=int(rng.choice([0, 2, 10])) * MIN,
            wait=wait,
            max_duration=wait + int(rng.choice([3, 7, 12])) * MIN,
            window=5 * MIN,
            reference=5 * MIN,
            threshold=float(rng.choice([0.5, 2.0, 5.0])),
            contrast=bool(rng.integers(0, 2)),
        )
        t_cut = base + int(rng.integers(30, 70)) * MIN

        confirmed = events[events.end < win_start].copy()
        confirmed_iv = intervals[intervals.event_id.isin(confirmed.event_id)].copy()
        examples = event_examples(
            Manifest(confirmed, confirmed_iv),
            grid,
            before=win_start,
            offsets=[0 * MIN, 2 * MIN],
            window=config.window,
            reference=config.reference,
            scale=scale,
        )

        orig = _decided_prefix(
            active,
            grid,
            manifest,
            config,
            win_start=win_start,
            win_end=win_end,
            t_cut=t_cut,
            examples=examples,
            scale=scale,
        )

        grid_fut = grid.copy()
        grid_fut.loc[grid_fut.index > t_cut, :] = -500.0
        act_fut = active[active.start <= t_cut].copy()
        act_fut.loc[act_fut.end > t_cut, "end"] += 10 * MIN
        act_fut = pd.concat(
            [
                act_fut,
                pd.DataFrame(
                    {
                        "start": [t_cut + 2 * MIN, t_cut + 5 * MIN],
                        "end": [t_cut + 4 * MIN - TICK, t_cut + 12 * MIN - TICK],
                    }
                ),
            ],
            ignore_index=True,
        )
        ev_fut = events[events.start <= t_cut].copy()
        iv_fut = intervals[
            intervals.event_id.isin(ev_fut.event_id) & (intervals.start <= t_cut)
        ].copy()
        for idx in ev_fut.index:
            if ev_fut.at[idx, "end"] >= t_cut:
                ev_fut.at[idx, "category"] = (
                    "anomaly" if ev_fut.at[idx, "category"] != "anomaly" else "rare"
                )
                ev_fut.at[idx, "end"] += 10 * MIN
                eid = ev_fut.at[idx, "event_id"]
                iv_fut.loc[(iv_fut.event_id == eid) & (iv_fut.end >= t_cut), "end"] += 10 * MIN
        ev_fut = pd.concat(
            [
                ev_fut,
                pd.DataFrame(
                    [("e_fut", "anomaly", "C1", "sub", t_cut + MIN, t_cut + 5 * MIN, "train")],
                    columns=events.columns,
                ),
            ],
            ignore_index=True,
        )
        iv_fut = pd.concat(
            [
                iv_fut,
                pd.DataFrame(
                    [("e_fut", "c1", t_cut + MIN, t_cut + 5 * MIN)],
                    columns=intervals.columns,
                ),
            ],
            ignore_index=True,
        )
        pert = _decided_prefix(
            act_fut,
            grid_fut,
            Manifest(ev_fut, iv_fut),
            config,
            win_start=win_start,
            win_end=win_end,
            t_cut=t_cut,
            examples=examples,
            scale=scale,
        )
        pd.testing.assert_frame_equal(orig, pert, obj=f"Causality failure in case {case}")


def test_operator_waits_for_last_interval_of_multi_channel_event_in_run_window() -> None:
    """Feedback for a multi-channel rare event arrives only after its latest interval ends."""
    times = pd.date_range("2000-01-01", periods=14, freq=HOUR)
    grid = pd.DataFrame({"c1": 0.0, "c2": 0.0}, index=times, dtype="float32")
    grid.loc[times[[4, 7, 10]], "c1"] = 2.0
    scale = pd.Series({"c1": 1.0, "c2": 1.0})

    # r_multi has ch1=[03:00, 04:00] and ch2=[08:00, 08:30], so overall event.end = 08:30.
    # Notification 1 at 07:00 is unannotated (no feedback), so only notification 0 can teach.
    events = pd.DataFrame(
        [
            ("r_multi", "rare", "A", "s", times[3], times[8] + 30 * MIN, "train"),
            ("r_after_end", "rare", "A", "s", times[9], times[10], "train"),
        ],
        columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
    )
    intervals = pd.DataFrame(
        [
            ("r_multi", "c1", times[3], times[4]),
            ("r_multi", "c2", times[8], times[8] + 30 * MIN),
            ("r_after_end", "c1", times[9], times[10]),
        ],
        columns=["event_id", "channel", "start", "end"],
    )
    active = pd.DataFrame(
        {
            "start": [times[3], times[6], times[9]],
            "end": [times[4] - TICK, times[7] - TICK, times[10] - TICK],
        }
    )
    config = Config(
        gap=0 * HOUR,
        wait=HOUR,
        max_duration=5 * HOUR,
        window=HOUR,
        reference=HOUR,
        threshold=0.1,
        contrast=True,
    )
    result = run_window(
        active,
        grid,
        Manifest(events, intervals),
        config,
        start=times[2],
        end=times[12],
        examples=(),
        scale=scale,
        test_start=times[12],
    )
    # 04:00 emits (feedback arrives at 08:30); 07:00 emits (too early); 10:00 is silenced by 0.
    assert result.decisions["emitted"].tolist() == [True, True, False]
    assert result.decisions["reason"].tolist() == [None, None, "notification:0"]


def test_overlapping_rare_and_multi_notification_fault_accounting() -> None:
    """Verify overlapping rare exclusion, anomaly feedback precedence, and single fault loss."""
    times = pd.date_range("2000-01-01", periods=16, freq=HOUR)
    events = pd.DataFrame(
        [
            ("r_train", "rare", "A", "s", times[0], times[1], "train"),
            ("r_ov", "rare", "A", "s", times[4], times[5], "test"),
            ("a_ov", "anomaly", "B", "s", times[5], times[6], "test"),
            ("a_multi", "anomaly", "B", "s", times[8], times[12], "test"),
        ],
        columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
    )
    intervals = pd.DataFrame(
        [
            ("r_train", "c1", times[0], times[1]),
            ("r_ov", "c1", times[4], times[5]),
            ("a_ov", "c2", times[5], times[6]),
            ("a_multi", "c1", times[8], times[12]),
        ],
        columns=["event_id", "channel", "start", "end"],
    )
    active = pd.DataFrame(
        {
            "start": [times[4], times[8], times[11]],
            "end": [times[5], times[9] - TICK, times[12] - TICK],
        }
    )
    notes = build_notifications(active, gap=0 * HOUR, wait=HOUR, max_duration=5 * HOUR)
    matches = match_notifications(notes, active, intervals)
    assert set(matches.loc[matches.notification_id == 0, "event_id"]) == {"r_ov", "a_ov"}

    # Notification 0 emits; operator responds "anomaly" at 06:00 (not "normal"), so 1 & 2 still emit.
    mem_prec = NearestMemory(
        {0: np.array([0.0]), 1: np.array([0.0]), 2: np.array([0.0])},
        threshold=0.5,
        contrast=True,
        examples=[Example("hist_far", np.array([1.0]), "normal")],
    )
    dec_prec = replay(notes, matches, events, mem_prec)
    assert dec_prec["emitted"].tolist() == [True, True, True]

    # Silencing 1 of 2 notifications on a_multi loses 0; silencing both loses a_multi once.
    base = evaluate(
        events,
        notes,
        matches,
        {0, 1, 2},
        known_rare={"r_ov"},
        overlapping_rare={"r_ov"},
        valid_hours=10.0,
        alarm_hours=3.0,
    )
    partial = evaluate(
        events,
        notes,
        matches,
        {0, 2},
        known_rare={"r_ov"},
        overlapping_rare={"r_ov"},
        valid_hours=10.0,
        alarm_hours=3.0,
    )
    both_silenced = evaluate(
        events,
        notes,
        matches,
        {0},
        known_rare={"r_ov"},
        overlapping_rare={"r_ov"},
        valid_hours=10.0,
        alarm_hours=3.0,
    )
    assert base.repetition == Rate(0, 0)
    assert base.overlapping_rare_alerted == Rate(1, 1)
    assert compare(base, partial).lost_anomaly_ids == frozenset()
    assert compare(base, both_silenced).lost_anomaly_ids == frozenset({"a_multi"})


def test_combined_descriptor_balances_blocks_end_to_end_with_memory() -> None:
    """Combined descriptor weights a typical simple difference and TSPulse difference equally."""
    hist_simple = np.array([[0.0, 0.0], [3.0, 4.0], [6.0, 8.0]])
    hist_tspulse = np.full((3, 240), 500.0)
    hist_tspulse[1, 0] += 2.0
    hist_tspulse[2, 0] += 4.0
    s_scale = block_scale(hist_simple)
    t_scale = block_scale(hist_tspulse)

    base_vec = combined_descriptor(
        hist_simple[0], hist_tspulse[0], simple_scale=s_scale, tspulse_scale=t_scale
    )
    shift_simple = combined_descriptor(
        hist_simple[1], hist_tspulse[0], simple_scale=s_scale, tspulse_scale=t_scale
    )
    shift_tspulse = combined_descriptor(
        hist_simple[0], hist_tspulse[1], simple_scale=s_scale, tspulse_scale=t_scale
    )
    policy = NearestMemory(
        {0: shift_simple, 1: shift_tspulse},
        threshold=0.71,
        contrast=True,
        examples=[Example("base", base_vec, "normal")],
    )
    assert policy.decide(0, pd.Timestamp("2005-01-01")) == Decision(False, "base")
    assert policy.decide(1, pd.Timestamp("2005-01-01")) == Decision(False, "base")


def test_controls_random_silence_parity_and_perfect_class_oracle_asymmetry() -> None:
    """random_silence matches pool & count fairly; PerfectClassMemory knows undetected rares."""
    t0 = pd.Timestamp("2005-01-01")
    events = pd.DataFrame(
        [
            ("r_missed", "rare", "new_cls", "s", t0, t0 + HOUR, "test"),
            ("r_second", "rare", "new_cls", "s", t0 + 3 * HOUR, t0 + 4 * HOUR, "test"),
        ],
        columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
    )
    notes = pd.DataFrame(
        {
            "notification_id": [0],
            "episode_id": [0],
            "window_start": [t0 + 3 * HOUR],
            "decision_time": [t0 + 4 * HOUR],
        }
    )
    matches = pd.DataFrame({"notification_id": [0], "event_id": ["r_second"]})

    mem = NearestMemory({0: np.array([1.0])}, threshold=1.0, contrast=True, examples=())
    assert replay(notes, matches, events, mem)["emitted"].tolist() == [True]

    oracle = PerfectClassMemory(
        {0: [("new_cls", t0 + 3 * HOUR)]},
        {"new_cls": t0 + HOUR},
    )
    assert replay(notes, matches, events, oracle)["emitted"].tolist() == [False]
    assert random_silence(notes["notification_id"], silenced=1, seed=7) == set()


@pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
def test_simple_descriptor_mixed_units_and_strict_future_invariance(unit: str) -> None:
    times = pd.date_range("2000-01-01", periods=6, freq="30s").as_unit(unit)
    grid = pd.DataFrame({"x": [1.0, 1.0, 1.0, 3.0, 3.0, 9.0]}, index=times, dtype="float32")
    scale = pd.Series({"x": 2.0})
    t_dec = pd.Timestamp(times[4])

    d1 = simple_descriptor(grid, t_dec, window=MIN, reference=MIN, scale=scale)
    grid_future = grid.copy()
    grid_future.loc[times[5], "x"] = -12345.0
    d2 = simple_descriptor(grid_future, t_dec, window=MIN, reference=MIN, scale=scale)

    np.testing.assert_array_equal(d1, d2)
    np.testing.assert_allclose(d1, [np.log(2.0), np.log(2.0), 0.0])
