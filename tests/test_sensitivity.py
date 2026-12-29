"""Tests for one-step margin and extended-mask sensitivity analyses.

All telemetry, alarms, and annotations here are synthetic with hand-calculated expectations.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from esa_audit import training
from esa_audit.evaluation import Rate
from esa_audit.experiment import HOUR, Config, prepare_window
from esa_audit.grid import annotated_mask
from esa_audit.manifest import Manifest
from esa_audit.memory import NearestMemory
from esa_audit.replay import Decision, FeedbackLabel
from esa_audit.sensitivity import (
    apply_margin,
    compare_mask_scales,
    evaluate_margin_sensitivity,
    extended_mask,
    main,
    match_diagnostics,
    prepare_window_with_margin,
    widen_intervals,
)
from esa_audit.training import window_name

STEP_M1 = pd.Timedelta("30s")
STEP_M2 = pd.Timedelta("18s")
TICK = pd.Timedelta("1us")

BASE_CONFIG = Config(
    gap=pd.Timedelta(0),
    wait=HOUR,
    max_duration=5 * HOUR,
    window=HOUR,
    reference=HOUR,
    threshold=0.1,
    contrast=True,
)


def make_manifest(
    rows: list[tuple[str, str, str, str, str, str]],
) -> Manifest:
    """Build a synthetic Manifest from (event_id, category, class, channel, start, end) rows."""
    intervals = pd.DataFrame(
        [
            {
                "event_id": eid,
                "channel": ch,
                "start": pd.Timestamp(start),
                "end": pd.Timestamp(end),
            }
            for eid, _, _, ch, start, end in rows
        ]
    )
    meta = (
        pd.DataFrame(
            [
                {"event_id": eid, "category": cat, "event_class": cls, "subclass": ""}
                for eid, cat, cls, _, _, _ in rows
            ]
        )
        .drop_duplicates("event_id")
        .reset_index(drop=True)
    )
    spans = intervals.groupby("event_id", sort=False, as_index=False).agg(
        start=("start", "min"),
        end=("end", "max"),
    )
    events = spans.merge(meta, on="event_id", how="left")
    events["split"] = "train"
    return Manifest(events=events, intervals=intervals)


class RecordingPolicy:
    """Policy that emits everything and records all operator feedback arrivals."""

    def __init__(self) -> None:
        self.learned: list[tuple[int, FeedbackLabel, pd.Timestamp]] = []

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        return Decision(emit=True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        self.learned.append((notification_id, label, time))


# ---------------------------------------------------------------------------
# Analysis A: one-step matching margin
# ---------------------------------------------------------------------------


def test_widen_intervals_extends_only_end_and_validates():
    intervals = pd.DataFrame(
        {
            "event_id": ["e1", "e2"],
            "channel": ["c1", "c2"],
            "start": pd.to_datetime(["2000-01-01 10:00:10", "2000-01-01 11:00:00"]),
            "end": pd.to_datetime(["2000-01-01 10:00:20", "2000-01-01 11:00:00"]),
        }
    )
    original = intervals.copy()

    widened_m1 = widen_intervals(intervals, STEP_M1)
    pd.testing.assert_frame_equal(intervals, original)  # Input not mutated.
    assert widened_m1["start"].tolist() == intervals["start"].tolist()
    assert widened_m1["end"].tolist() == list(
        pd.to_datetime(["2000-01-01 10:00:50", "2000-01-01 11:00:30"])
    )

    widened_m2 = widen_intervals(intervals, STEP_M2)
    assert widened_m2["end"].tolist() == list(
        pd.to_datetime(["2000-01-01 10:00:38", "2000-01-01 11:00:18"])
    )

    empty = intervals.iloc[0:0]
    assert widen_intervals(empty, STEP_M1).empty

    with pytest.raises(ValueError, match="margin"):
        widen_intervals(intervals, -STEP_M1)

    inverted = pd.DataFrame(
        {
            "event_id": ["bad"],
            "channel": ["c1"],
            "start": pd.to_datetime(["2000-01-01 10:00:20"]),
            "end": pd.to_datetime(["2000-01-01 10:00:10"]),
        }
    )
    with pytest.raises(ValueError, match="start > end"):
        widen_intervals(inverted, STEP_M1)

    with_nat = pd.DataFrame(
        {
            "event_id": ["nat"],
            "channel": ["c1"],
            "start": pd.to_datetime([pd.NaT]),
            "end": pd.to_datetime(["2000-01-01 10:00:10"]),
        }
    )
    with pytest.raises(ValueError, match="NaT"):
        widen_intervals(with_nat, STEP_M1)


@pytest.mark.parametrize(
    ("step", "between_t", "tick_after", "beyond_alarm", "edge_alarm"),
    [
        (
            STEP_M1,
            "2000-01-01 10:00:10",
            "2000-01-01 10:00:30",
            "2000-01-01 12:00:31",
            "2000-01-01 14:00:30",
        ),
        (
            STEP_M2,
            "2000-01-01 10:00:05",
            "2000-01-01 10:00:18",
            "2000-01-01 12:00:19",
            "2000-01-01 14:00:18",
        ),
    ],
)
def test_one_step_margin_recovers_between_tick_and_exact_edge_not_beyond(
    step, between_t, tick_after, beyond_alarm, edge_alarm
):
    # Space events 2 h apart so 1 h decision windows never overlap one another.
    truth = make_manifest(
        [
            ("p1", "anomaly", "c1", "ch1", between_t, between_t),
            ("far", "anomaly", "c1", "ch1", "2000-01-01 12:00:00", "2000-01-01 12:00:00"),
            ("edge", "anomaly", "c1", "ch1", "2000-01-01 14:00:00", "2000-01-01 14:00:00"),
        ]
    )
    starts = pd.to_datetime([tick_after, beyond_alarm, edge_alarm])
    active = pd.DataFrame({"start": starts, "end": starts + step - TICK})
    win_start = pd.Timestamp("2000-01-01 09:00:00")
    win_end = pd.Timestamp("2000-01-01 16:00:00")

    exact = prepare_window_with_margin(
        active,
        truth,
        BASE_CONFIG,
        start=win_start,
        end=win_end,
        test_start=win_end,
        margin=pd.Timedelta(0),
    )
    widened = prepare_window_with_margin(
        active,
        truth,
        BASE_CONFIG,
        start=win_start,
        end=win_end,
        test_start=win_end,
        margin=step,
    )

    assert exact.baseline.anomaly_recall == Rate(0, 3)
    assert exact.baseline.unannotated_notifications == 3
    assert widened.baseline.anomaly_recall == Rate(2, 3)
    assert widened.baseline.alerted_anomaly_ids == frozenset({"p1", "edge"})
    assert widened.baseline.unannotated_notifications == 1
    assert match_diagnostics(exact, widened) == {
        "extra_matches": 2,
        "new_rare_anomaly_overlaps": 0,
        "gained_feedback_notifications": 2,
        "delayed_feedback_notifications": 0,
    }


def test_margin_overlap_rare_before_anomaly_keeps_denominator_and_anomaly_feedback():
    # Rare r1 ends 10 s before anomaly a1 starts: disjoint in truth, overlapping with 30 s margin.
    truth = make_manifest(
        [
            ("old_r", "rare", "class_1", "ch1", "2000-01-01 01:00:00", "2000-01-01 01:05:00"),
            ("r1", "rare", "class_1", "ch1", "2000-01-01 10:00:00", "2000-01-01 10:05:00"),
            ("a1", "anomaly", "class_2", "ch2", "2000-01-01 10:05:10", "2000-01-01 10:10:00"),
        ]
    )
    active = pd.DataFrame(
        {
            "start": pd.to_datetime(["2000-01-01 10:05:30"]),
            "end": pd.to_datetime(["2000-01-01 10:05:59.999999"]),
        }
    )
    win_start = pd.Timestamp("2000-01-01 05:00:00")
    win_end = pd.Timestamp("2000-01-01 15:00:00")

    exact = prepare_window(
        active, truth, BASE_CONFIG, start=win_start, end=win_end, test_start=win_end
    )
    widened = apply_margin(exact, active, truth.intervals, end=win_end, margin=STEP_M1)

    # Denominators stay invariant: r1 is NOT moved into overlapping_rare.
    assert exact.overlapping_rare == widened.overlapping_rare == set()
    assert exact.known_rare == widened.known_rare == {"r1"}
    assert exact.baseline.repetition == Rate(0, 1)
    assert widened.baseline.repetition == Rate(1, 1)
    assert exact.baseline.anomaly_recall == widened.baseline.anomaly_recall == Rate(1, 1)

    # Operator feedback remains conservatively "anomaly", never "normal".
    rec_exact, rec_wide = RecordingPolicy(), RecordingPolicy()
    exact.score(rec_exact)
    widened.score(rec_wide)
    expected_fb = [(0, "anomaly", pd.Timestamp("2000-01-01 11:05:30"))]
    assert rec_exact.learned == expected_fb
    assert rec_wide.learned == expected_fb
    assert match_diagnostics(exact, widened) == {
        "extra_matches": 1,
        "new_rare_anomaly_overlaps": 1,
        "gained_feedback_notifications": 0,
        "delayed_feedback_notifications": 0,
    }


def test_margin_overlap_anomaly_before_rare_switches_feedback_conservatively_to_anomaly():
    # Anomaly a1 ends 10 s before rare r1 starts; alarm at 10:05:30 matches only r1 exactly,
    # but matches both {a1, r1} with the 30 s margin. Feedback becomes "anomaly", so an identical
    # later rare r2 is NOT silenced under the margin.
    truth = make_manifest(
        [
            ("old_r", "rare", "class_1", "ch1", "2000-01-01 01:00:00", "2000-01-01 01:05:00"),
            ("a1", "anomaly", "class_2", "ch1", "2000-01-01 10:00:00", "2000-01-01 10:05:00"),
            ("r1", "rare", "class_1", "ch2", "2000-01-01 10:05:10", "2000-01-01 10:10:00"),
            ("r2", "rare", "class_1", "ch2", "2000-01-01 12:00:00", "2000-01-01 12:10:00"),
        ]
    )
    active = pd.DataFrame(
        {
            "start": pd.to_datetime(["2000-01-01 10:05:30", "2000-01-01 12:00:00"]),
            "end": pd.to_datetime(["2000-01-01 10:05:59.999999", "2000-01-01 12:00:29.999999"]),
        }
    )
    win_start = pd.Timestamp("2000-01-01 05:00:00")
    win_end = pd.Timestamp("2000-01-01 15:00:00")

    exact = prepare_window(
        active, truth, BASE_CONFIG, start=win_start, end=win_end, test_start=win_end
    )
    widened = apply_margin(exact, active, truth.intervals, end=win_end, margin=STEP_M1)

    assert exact.overlapping_rare == widened.overlapping_rare == set()
    assert exact.baseline.anomaly_recall == Rate(0, 1)
    assert widened.baseline.anomaly_recall == Rate(1, 1)

    # Identical vectors for both notifications, starting with empty memory.
    vectors = {0: np.array([1.0, 1.0, 1.0]), 1: np.array([1.0, 1.0, 1.0])}
    mem_exact = NearestMemory(vectors, threshold=0.1, contrast=True)
    mem_wide = NearestMemory(vectors, threshold=0.1, contrast=True)

    rep_exact, dec_exact = exact.score(mem_exact)
    rep_wide, dec_wide = widened.score(mem_wide)

    # Exact: notification 0 teaches "normal" -> notification 1 is silenced.
    assert dec_exact["emitted"].tolist() == [True, False]
    assert rep_exact.repetition == Rate(1, 2)
    # Margin: notification 0 conservatively teaches "anomaly" -> notification 1 stays emitted.
    assert dec_wide["emitted"].tolist() == [True, True]
    assert rep_wide.repetition == Rate(2, 2)
    assert match_diagnostics(exact, widened)["new_rare_anomaly_overlaps"] == 1


def test_margin_does_not_artificially_delay_operator_feedback_by_one_step():
    # r1 truly ends at 12:00:00. Notification 1 is decided at 12:00:15 (within 30 s of 12:00:00).
    # Because events["end"] is NOT widened, feedback still arrives at 12:00:00 < 12:00:15.
    truth = make_manifest(
        [
            ("old_r", "rare", "class_1", "ch1", "2000-01-01 01:00:00", "2000-01-01 01:05:00"),
            ("r1", "rare", "class_1", "ch1", "2000-01-01 10:00:00", "2000-01-01 12:00:00"),
            ("r2", "rare", "class_1", "ch1", "2000-01-01 11:00:15", "2000-01-01 11:05:00"),
        ]
    )
    active = pd.DataFrame(
        {
            "start": pd.to_datetime(["2000-01-01 10:00:00", "2000-01-01 11:00:15"]),
            "end": pd.to_datetime(["2000-01-01 10:00:29.999999", "2000-01-01 11:00:44.999999"]),
        }
    )
    win_start = pd.Timestamp("2000-01-01 05:00:00")
    win_end = pd.Timestamp("2000-01-01 15:00:00")

    exact = prepare_window(
        active, truth, BASE_CONFIG, start=win_start, end=win_end, test_start=win_end
    )
    widened = apply_margin(exact, active, truth.intervals, end=win_end, margin=STEP_M1)

    rec = RecordingPolicy()
    widened.score(rec)
    assert rec.learned[0] == (0, "normal", pd.Timestamp("2000-01-01 12:00:00"))

    vectors = {0: np.array([1.0, 1.0, 1.0]), 1: np.array([1.0, 1.0, 1.0])}
    _, dec_exact = exact.score(NearestMemory(vectors, threshold=0.1, contrast=True))
    _, dec_wide = widened.score(NearestMemory(vectors, threshold=0.1, contrast=True))
    assert dec_exact["emitted"].tolist() == [True, False]
    assert dec_wide["emitted"].tolist() == [True, False]
    assert match_diagnostics(exact, widened)["delayed_feedback_notifications"] == 0


def test_margin_multi_interval_event_delays_feedback_causally_until_true_end():
    # r_long has a short interval on ch1 ending 10 s before notification 0, plus a later interval
    # on ch2 ending at 14:00:00. With the margin, notification 0 matches r_long too, so causal
    # operator feedback must wait until 14:00:00 (after notification 1's decision at 12:30:00).
    truth = make_manifest(
        [
            ("r1", "rare", "class_1", "ch1", "2000-01-01 10:00:00", "2000-01-01 10:30:00"),
            ("r_long", "rare", "class_2", "ch1", "2000-01-01 09:59:40", "2000-01-01 09:59:50"),
            ("r_long", "rare", "class_2", "ch2", "2000-01-01 13:00:00", "2000-01-01 14:00:00"),
            ("r2", "rare", "class_1", "ch1", "2000-01-01 11:30:00", "2000-01-01 11:40:00"),
        ]
    )
    active = pd.DataFrame(
        {
            "start": pd.to_datetime(["2000-01-01 10:00:00", "2000-01-01 11:30:00"]),
            "end": pd.to_datetime(["2000-01-01 10:00:29.999999", "2000-01-01 11:30:29.999999"]),
        }
    )
    win_start = pd.Timestamp("2000-01-01 05:00:00")
    win_end = pd.Timestamp("2000-01-01 16:00:00")

    exact = prepare_window(
        active, truth, BASE_CONFIG, start=win_start, end=win_end, test_start=win_end
    )
    widened = apply_margin(exact, active, truth.intervals, end=win_end, margin=STEP_M1)

    vectors = {0: np.array([1.0, 1.0, 1.0]), 1: np.array([1.0, 1.0, 1.0])}
    _, dec_exact = exact.score(NearestMemory(vectors, threshold=0.1, contrast=True))
    _, dec_wide = widened.score(NearestMemory(vectors, threshold=0.1, contrast=True))

    # Exact: feedback arrives at 11:00:00 < 12:30:00 -> notification 1 silenced.
    assert dec_exact["emitted"].tolist() == [True, False]
    # Margin: feedback arrives at 14:00:00 > 12:30:00 -> notification 1 still emitted.
    assert dec_wide["emitted"].tolist() == [True, True]
    assert match_diagnostics(exact, widened) == {
        "extra_matches": 1,
        "new_rare_anomaly_overlaps": 0,
        "gained_feedback_notifications": 0,
        "delayed_feedback_notifications": 1,
    }


def test_margin_preserves_valid_hours_alarm_hours_and_strict_causality():
    base_rows = [
        ("g1", "gap", "", "ch1", "2000-01-01 10:00:00", "2000-01-01 10:59:59.999999"),
        ("r1", "rare", "class_1", "ch1", "2000-01-01 11:00:10", "2000-01-01 11:00:10"),
    ]
    truth = make_manifest(base_rows)
    active = pd.DataFrame(
        {
            "start": pd.to_datetime(["2000-01-01 11:00:30"]),
            "end": pd.to_datetime(["2000-01-01 11:00:59.999999"]),
        }
    )
    win_start = pd.Timestamp("2000-01-01 10:00:00")
    win_end = pd.Timestamp("2000-01-01 14:00:00")

    exact = prepare_window(
        active, truth, BASE_CONFIG, start=win_start, end=win_end, test_start=win_end
    )
    widened = apply_margin(exact, active, truth.intervals, end=win_end, margin=STEP_M1)
    assert widened.valid_hours == exact.valid_hours == pytest.approx(3.0)
    assert widened.alarm_hours == exact.alarm_hours

    # Adding a future anomaly after notification 0's decision_time (12:00:30) must not change it.
    future_truth = make_manifest(
        base_rows
        + [("later", "anomaly", "class_2", "ch1", "2000-01-01 12:30:00", "2000-01-01 13:00:00")]
    )
    future_active = pd.concat(
        [
            active,
            pd.DataFrame(
                {
                    "start": pd.to_datetime(["2000-01-01 12:30:00"]),
                    "end": pd.to_datetime(["2000-01-01 12:30:29.999999"]),
                }
            ),
        ],
        ignore_index=True,
    )
    widened_future = prepare_window_with_margin(
        future_active,
        future_truth,
        BASE_CONFIG,
        start=win_start,
        end=win_end,
        test_start=win_end,
        margin=STEP_M1,
    )
    vectors_now = {0: np.array([1.0, 0.0, 0.0])}
    vectors_future = {0: np.array([1.0, 0.0, 0.0]), 1: np.array([1.0, 0.0, 0.0])}
    _, d0 = widened.score(NearestMemory(vectors_now, threshold=0.1, contrast=True))
    _, d1 = widened_future.score(NearestMemory(vectors_future, threshold=0.1, contrast=True))
    pd.testing.assert_frame_equal(d0, d1.iloc[:1])


# ---------------------------------------------------------------------------
# Analysis B: extended mask for channel scales
# ---------------------------------------------------------------------------


def test_extended_mask_covers_next_tick_only_when_annotation_ends_between_ticks():
    index = pd.date_range("2000-01-01 00:00:00", periods=6, freq=STEP_M1)
    # Ticks: 00:00:00 (0), 00:00:30 (1), 00:01:00 (2), 00:01:30 (3), 00:02:00 (4), 00:02:30 (5).
    intervals = pd.DataFrame(
        [
            ("e1", "ch_between", "2000-01-01 00:00:10", "2000-01-01 00:00:20"),
            ("e2", "ch_span_between", "2000-01-01 00:00:30", "2000-01-01 00:00:45"),
            ("e3", "ch_on_tick", "2000-01-01 00:00:30", "2000-01-01 00:01:00"),
            ("e4", "ch_point_on_tick", "2000-01-01 00:01:00", "2000-01-01 00:01:00"),
            ("e5", "ch_before_start", "1999-12-31 23:59:40", "1999-12-31 23:59:50"),
            ("e6", "ch_after_last", "2000-01-01 00:02:35", "2000-01-01 00:02:40"),
        ],
        columns=["event_id", "channel", "start", "end"],
    )
    intervals["start"] = pd.to_datetime(intervals["start"])
    intervals["end"] = pd.to_datetime(intervals["end"])
    channels = intervals["channel"].tolist()

    exact = annotated_mask(intervals, index, channels)
    extended = extended_mask(intervals, index, channels, step=STEP_M1)

    assert exact["ch_between"].tolist() == [False, False, False, False, False, False]
    assert extended["ch_between"].tolist() == [False, True, False, False, False, False]

    assert exact["ch_span_between"].tolist() == [False, True, False, False, False, False]
    assert extended["ch_span_between"].tolist() == [False, True, True, False, False, False]

    # Ends right on 00:01:00: does NOT spill onto 00:01:30.
    assert exact["ch_on_tick"].tolist() == [False, True, True, False, False, False]
    assert extended["ch_on_tick"].tolist() == [False, True, True, False, False, False]

    assert exact["ch_point_on_tick"].tolist() == [False, False, True, False, False, False]
    assert extended["ch_point_on_tick"].tolist() == [False, False, True, False, False, False]

    # Sample strictly within one step before index[0] reaches index[0] by ffill.
    assert exact["ch_before_start"].tolist() == [False, False, False, False, False, False]
    assert extended["ch_before_start"].tolist() == [True, False, False, False, False, False]

    # Annotation after the last cell of `past` does not mask anything inside `past`.
    assert extended["ch_after_last"].tolist() == [False, False, False, False, False, False]

    # Mission2 (18 s step): annotation [00:00:05, 00:00:12] masks 00:00:18 only.
    idx_m2 = pd.date_range("2000-01-01 00:00:00", periods=4, freq=STEP_M2)
    iv_m2 = pd.DataFrame(
        {
            "event_id": ["m2"],
            "channel": ["c1"],
            "start": pd.to_datetime(["2000-01-01 00:00:05"]),
            "end": pd.to_datetime(["2000-01-01 00:00:12"]),
        }
    )
    assert extended_mask(iv_m2, idx_m2, ["c1"], step=STEP_M2)["c1"].tolist() == [
        False,
        True,
        False,
        False,
    ]

    with pytest.raises(ValueError, match="step"):
        extended_mask(intervals, index, channels, step=pd.Timedelta(0))

    bad = iv_m2.assign(start=pd.to_datetime(["2000-01-01 00:00:20"]))
    with pytest.raises(ValueError, match="start > end"):
        extended_mask(bad, idx_m2, ["c1"], step=STEP_M2)


def test_compare_mask_scales_matches_hand_calculated_std_and_causality():
    # 6 cells before window start (00:00:00 .. 00:02:30) and 4 cells inside window [00:03:00, 00:05:00).
    index = pd.date_range("2000-01-01 00:00:00", periods=10, freq=STEP_M1)
    # ch_spike in past: [0, 2, 0, 2, -4, 6]
    #   All 6 cells -> mean = 1.0, var = (1+1+1+1+25+25)/6 = 9.0 -> scale_exact = 3.0.
    #   Masking indices 4 and 5 -> [0, 2, 0, 2] -> mean = 1.0, var = 1.0 -> scale_extended = 1.0.
    #   scale_diff = -2.0, relative_change = -2/3, abs_relative_change = 2/3.
    # ch_clean in past: [0, 2, 0, 2, 0, 2], with an annotation ending ON tick 00:00:30 (indices 0,1)
    #   plus an event still OPEN at 00:03:00 (must be ignored by confirmed_before in both masks).
    #   Both masks leave indices 2..5 = [0, 2, 0, 2] -> scale_exact = scale_extended = 1.0.
    grid = pd.DataFrame(
        {
            "ch_spike": np.array([0, 2, 0, 2, -4, 6, 0, 0, 0, 0], dtype="float32"),
            "ch_clean": np.array([0, 2, 0, 2, 0, 2, 0, 0, 0, 0], dtype="float32"),
        },
        index=index,
    )
    intervals = pd.DataFrame(
        [
            # Two between-tick intervals whose next grid ticks are 00:02:00 (idx 4) and 00:02:30 (idx 5).
            ("s1", "ch_spike", "2000-01-01 00:01:40", "2000-01-01 00:01:50"),
            ("s2", "ch_spike", "2000-01-01 00:02:10", "2000-01-01 00:02:20"),
            # On-tick interval covering indices 0 and 1.
            ("c1", "ch_clean", "2000-01-01 00:00:00", "2000-01-01 00:00:30"),
            # Open event crossing 00:03:00: unconfirmed before window start, must not mask anything.
            ("open", "ch_clean", "2000-01-01 00:01:40", "2000-01-01 00:03:30"),
        ],
        columns=["event_id", "channel", "start", "end"],
    )
    intervals["start"] = pd.to_datetime(intervals["start"])
    intervals["end"] = pd.to_datetime(intervals["end"])

    win_start = pd.Timestamp("2000-01-01 00:03:00")
    win_end = pd.Timestamp("2000-01-01 00:05:00")
    result = compare_mask_scales(
        grid,
        intervals,
        [(win_start, win_end)],
        mission="mission1",
        step=STEP_M1,
        test_start=win_end,
    ).set_index("channel")

    spike = result.loc["ch_spike"]
    assert spike["window"] == window_name(win_start, win_end)
    assert spike["confirmed_intervals"] == 2
    assert spike["zero_cell_intervals"] == 2
    assert spike["valid_cells"] == 6
    assert spike["unannotated_exact"] == 6
    assert spike["unannotated_extended"] == 4
    assert spike["extra_masked_cells"] == 2
    assert spike["scale_exact"] == pytest.approx(3.0)
    assert spike["scale_extended"] == pytest.approx(1.0)
    assert spike["scale_diff"] == pytest.approx(-2.0)
    assert spike["relative_change"] == pytest.approx(-2.0 / 3.0)
    assert spike["abs_relative_change"] == pytest.approx(2.0 / 3.0)
    assert spike["mean_exact"] == pytest.approx(1.0)
    assert spike["mean_extended"] == pytest.approx(1.0)
    assert spike["mean_shift_in_scales"] == pytest.approx(0.0)

    clean = result.loc["ch_clean"]
    assert clean["confirmed_intervals"] == 1
    assert clean["zero_cell_intervals"] == 0
    assert clean["unannotated_exact"] == 4
    assert clean["unannotated_extended"] == 4
    assert clean["extra_masked_cells"] == 0
    assert clean["scale_exact"] == pytest.approx(1.0)
    assert clean["scale_extended"] == pytest.approx(1.0)
    assert clean["relative_change"] == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# End-to-end CLI and test-period guardrails
# ---------------------------------------------------------------------------


def write_synthetic_mission(
    directory,
    *,
    mission: str,
    step: pd.Timedelta,
    history_start: pd.Timestamp,
    boundaries: list[pd.Timestamp],
    poison_test: bool = False,
):
    """Build a small synthetic mission with one between-tick anomaly and one between-tick spike."""
    (directory / "channels").mkdir(parents=True)
    (directory / "smed").mkdir()
    limit = boundaries[-1]
    # Sample on grid ticks, plus inject between-tick samples for our two sensitivity phenomena.
    base_times = pd.date_range(history_start, limit + pd.Timedelta("2D"), freq=step)
    rng = np.random.default_rng(7)
    base_ch1 = rng.normal(0.0, 1.0, len(base_times)).astype("float32")
    base_ch2 = rng.normal(0.0, 1.0, len(base_times)).astype("float32")

    # History events before boundaries[0]:
    # 1) rare_hist: 3-hour normal rare pushing both channels up.
    rare_h_start = history_start + pd.Timedelta("4D")
    rare_h_end = rare_h_start + 3 * HOUR
    # 2) fault_hist: 3-hour anomaly pushing ch2 down.
    fault_h_start = history_start + pd.Timedelta("6D")
    fault_h_end = fault_h_start + 3 * HOUR
    # 3) spike_hist: single annotated sample strictly between two ticks in history -> reaches next tick!
    spike_tick = history_start + pd.Timedelta("8D")
    spike_sample_t = spike_tick - step / 2

    # Window 1 events ([boundaries[0], boundaries[1])):
    # 4) rare_w1: known repeat of class_1 pushing both channels up.
    rare_w1_start = boundaries[0] + pd.Timedelta("12h")
    rare_w1_end = rare_w1_start + 3 * HOUR
    # 5) point_w1: point anomaly strictly between two ticks -> reaches next tick only!
    point_tick = boundaries[0] + pd.Timedelta("36h")
    point_sample_t = point_tick - step / 2

    # Window 2 events ([boundaries[1], boundaries[2])):
    # 6) fault_w2: normal multi-hour anomaly on tick.
    fault_w2_start = boundaries[1] + pd.Timedelta("12h")
    fault_w2_end = fault_w2_start + 3 * HOUR

    # Apply multi-hour events to base series.
    for start, end, delta in [
        (rare_h_start, rare_h_end, (30.0, 30.0)),
        (fault_h_start, fault_h_end, (0.0, -30.0)),
        (rare_w1_start, rare_w1_end, (30.0, 30.0)),
        (fault_w2_start, fault_w2_end, (0.0, -30.0)),
    ]:
        inside = (base_times >= start) & (base_times <= end)
        base_ch1[inside] += delta[0]
        base_ch2[inside] += delta[1]

    if poison_test:
        base_ch1[base_times >= limit] = 1e9
        base_ch2[base_times >= limit] = -1e9

    # Insert the two between-tick samples on channel_1 so ffill carries them onto spike_tick / point_tick.
    # Ensure no sample exists right at spike_tick or point_tick (drop those two grid ticks from raw ch1).
    keep_ch1 = (base_times != spike_tick) & (base_times != point_tick)
    ch1_df = (
        pd.concat(
            [
                pd.DataFrame({"timestamp": base_times[keep_ch1], "value": base_ch1[keep_ch1]}),
                pd.DataFrame(
                    {
                        "timestamp": [spike_sample_t, point_sample_t],
                        "value": np.array([200.0, 200.0], dtype="float32"),
                    }
                ),
            ],
            ignore_index=True,
        )
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    ch2_df = pd.DataFrame({"timestamp": base_times, "value": base_ch2})

    ch1_df.to_parquet(directory / "channels" / "channel_1.parquet")
    ch2_df.to_parquet(directory / "channels" / "channel_2.parquet")

    labels = [
        ("rare_hist", "channel_1", rare_h_start, rare_h_end),
        ("rare_hist", "channel_2", rare_h_start, rare_h_end),
        ("fault_hist", "channel_2", fault_h_start, fault_h_end),
        ("spike_hist", "channel_1", spike_sample_t, spike_sample_t),
        ("rare_w1", "channel_1", rare_w1_start, rare_w1_end),
        ("rare_w1", "channel_2", rare_w1_start, rare_w1_end),
        ("point_w1", "channel_1", point_sample_t, point_sample_t),
        ("fault_w2", "channel_2", fault_w2_start, fault_w2_end),
    ]
    types = [
        ("rare_hist", "class_1", "sub_1", "Rare Event"),
        ("fault_hist", "class_2", "sub_1", "Anomaly"),
        ("spike_hist", "class_3", "sub_1", "Anomaly"),
        ("rare_w1", "class_1", "sub_1", "Rare Event"),
        ("point_w1", "class_3", "sub_1", "Anomaly"),
        ("fault_w2", "class_2", "sub_1", "Anomaly"),
    ]
    if not poison_test:
        test_t = limit + pd.Timedelta("6h")
        labels.append(("test_fault", "channel_1", test_t, test_t + HOUR))
        types.append(("test_fault", "class_2", "sub_1", "Anomaly"))

    pd.DataFrame(
        [(e, c, f"{s.isoformat()}Z", f"{t.isoformat()}Z") for e, c, s, t in labels],
        columns=["ID", "Channel", "StartTime", "EndTime"],
    ).to_csv(directory / "labels.csv", index=False)
    pd.DataFrame(types, columns=["ID", "Class", "Subclass", "Category"]).to_csv(
        directory / "anomaly_types.csv", index=False
    )
    pd.DataFrame({"Channel": ["channel_1", "channel_2"], "Target": "YES"}).to_csv(
        directory / "channels.csv", index=False
    )

    # SMED alarms: fires at rare_w1 and at point_tick (the tick AFTER point_w1 ended!) in window 1,
    # and at fault_w2 in window 2.
    w1_name = window_name(boundaries[0], boundaries[1])
    w2_name = window_name(boundaries[1], boundaries[2])
    pd.DataFrame(
        {
            "start": [rare_w1_start, point_tick],
            "end": [rare_w1_start + HOUR, point_tick + step - TICK],
        }
    ).to_parquet(directory / "smed" / f"{w1_name}.parquet")
    pd.DataFrame({"start": [fault_w2_start], "end": [fault_w2_start + HOUR]}).to_parquet(
        directory / "smed" / f"{w2_name}.parquet"
    )
    return directory


@pytest.mark.parametrize(
    ("mission", "step", "history_start", "boundaries"),
    [
        (
            "mission1",
            STEP_M1,
            pd.Timestamp("2006-12-15"),
            list(pd.to_datetime(["2006-12-25", "2006-12-28", "2007-01-01"])),
        ),
        (
            "mission2",
            STEP_M2,
            pd.Timestamp("2001-09-15"),
            list(pd.to_datetime(["2001-09-25", "2001-09-28", "2001-10-01"])),
        ),
    ],
)
def test_cli_end_to_end_writes_two_csvs_and_ignores_test_split(
    tmp_path, mission, step, history_start, boundaries
):
    config_id = "gap1h-wait1h-ref24h-t0.5-contrast"
    outputs = {}
    for poison in (False, True):
        root = tmp_path / str(poison)
        data = write_synthetic_mission(
            root / mission,
            mission=mission,
            step=step,
            history_start=history_start,
            boundaries=boundaries,
            poison_test=poison,
        )
        out = root / "out"
        main(
            [
                "--mission",
                mission,
                "--data",
                str(data),
                "--out",
                str(out),
                "--history-start",
                str(history_start),
                "--boundaries",
                *(str(b.date()) for b in boundaries),
                "--configs",
                config_id,
                "--repeats",
                "20",
                "--seed",
                "0",
            ]
        )
        # Only the two CSVs remain in the output folder (no leftover temporary grid file).
        assert sorted(p.name for p in out.iterdir()) == ["margin.csv", "mask.csv"]
        outputs[poison] = {
            "margin": pd.read_csv(out / "margin.csv"),
            "mask": pd.read_csv(out / "mask.csv"),
        }

    # Poisoning the test split leaves both CSVs bit-for-bit identical.
    for key in ("margin", "mask"):
        pd.testing.assert_frame_equal(outputs[False][key], outputs[True][key])

    margin = outputs[False]["margin"]
    totals = margin[margin["window"] == "total"].set_index(["detector", "matching"])
    for detector in ("global_std", "smed"):
        ex = totals.loc[(detector, "exact")]
        ws = totals.loc[(detector, "one_step")]
        assert ex["margin_seconds"] == 0
        assert ws["margin_seconds"] == int(step.total_seconds())
        assert ex["anomalies"] == ws["anomalies"] == 2
        assert ex["known_rares"] == ws["known_rares"] == 1
        # Both detectors fire on point_tick, which exact misses and one_step recovers!
        assert ex["alerted_anomalies"] == 1
        assert ws["alerted_anomalies"] == 2
        assert ws["gained_anomaly_ids"] == "point_w1"
        assert ex["verdict"] == "not_evaluable"
        assert ws["verdict"] == "not_evaluable"

    mask = outputs[False]["mask"].set_index(["window", "channel"])
    w1 = window_name(boundaries[0], boundaries[1])
    ch1 = mask.loc[(w1, "channel_1")]
    ch2 = mask.loc[(w1, "channel_2")]
    # spike_hist was strictly between two ticks on channel_1 -> 1 extra cell masked, lowering std!
    assert ch1["extra_masked_cells"] == 1
    assert ch1["zero_cell_intervals"] == 1
    assert ch1["scale_extended"] < ch1["scale_exact"]
    assert ch1["abs_relative_change"] > 0.05
    assert ch2["extra_masked_cells"] == 0
    assert ch2["scale_extended"] == pytest.approx(ch2["scale_exact"])


def test_cli_focus_mode_runs_memory_f(tmp_path):
    history_start = pd.Timestamp("2006-12-15")
    boundaries = list(pd.to_datetime(["2006-12-25", "2006-12-28", "2007-01-01"]))
    data = write_synthetic_mission(
        tmp_path / "mission1",
        mission="mission1",
        step=STEP_M1,
        history_start=history_start,
        boundaries=boundaries,
    )
    out = tmp_path / "out_f"
    main(
        [
            "--mission",
            "mission1",
            "--data",
            str(data),
            "--out",
            str(out),
            "--history-start",
            str(history_start),
            "--boundaries",
            *(str(b.date()) for b in boundaries),
            "--focus",
            "--configs",
            "gap1h-wait1h-ref24h-t1-contrast",
            "--repeats",
            "10",
        ]
    )
    margin = pd.read_csv(out / "margin.csv")
    assert set(margin["memory"]) == {"F"}
    assert set(margin["matching"]) == {"exact", "one_step"}


def test_refuses_test_period_in_cli_and_library_functions(tmp_path, capsys):
    # CLI refuses boundaries past test_start BEFORE reading data.
    for mission, bad_end in [("mission1", "2007-01-02"), ("mission2", "2001-10-02")]:
        with pytest.raises(ValueError, match="test start"):
            main(
                [
                    "--mission",
                    mission,
                    "--data",
                    str(tmp_path / mission),
                    "--out",
                    str(tmp_path / f"out-{mission}"),
                    "--boundaries",
                    "2000-06-01",
                    bad_end,
                ]
            )

    # CLI refuses a folder named after the wrong mission.
    with pytest.raises(SystemExit):
        main(
            [
                "--mission",
                "mission1",
                "--data",
                str(tmp_path / "mission2"),
                "--out",
                str(tmp_path / "out-wrong"),
            ]
        )
    assert "mission1" in capsys.readouterr().err

    # CLI refuses to write into a non-empty output directory.
    non_empty = tmp_path / "used"
    non_empty.mkdir()
    (non_empty / "earlier.csv").write_text("x\n", encoding="utf8")
    with pytest.raises(SystemExit):
        main(
            [
                "--mission",
                "mission1",
                "--data",
                str(tmp_path / "mission1"),
                "--out",
                str(non_empty),
            ]
        )
    assert "empty" in capsys.readouterr().err

    # Library functions refuse test_start directly.
    test_start = pd.Timestamp("2007-01-01")
    empty_active = pd.DataFrame(
        {"start": pd.Series(dtype="datetime64[us]"), "end": pd.Series(dtype="datetime64[us]")}
    )
    with pytest.raises(ValueError, match="test_start"):
        prepare_window_with_margin(
            empty_active,
            make_manifest([("e", "anomaly", "c", "ch1", "2006-12-01", "2006-12-02")]),
            BASE_CONFIG,
            start=pd.Timestamp("2006-12-01"),
            end=pd.Timestamp("2007-01-02"),
            test_start=test_start,
            margin=STEP_M1,
        )

    grid_into_test = pd.DataFrame(
        {"ch1": np.zeros(3, dtype="float32")},
        index=pd.to_datetime(["2006-12-31 23:59:30", "2007-01-01 00:00:00", "2007-01-01 00:00:30"]),
    )
    empty_iv = pd.DataFrame(
        {
            "event_id": pd.Series(dtype="object"),
            "channel": pd.Series(dtype="object"),
            "start": pd.Series(dtype="datetime64[us]"),
            "end": pd.Series(dtype="datetime64[us]"),
        }
    )
    with pytest.raises(ValueError, match="test"):
        compare_mask_scales(
            grid_into_test,
            empty_iv,
            [(pd.Timestamp("2006-12-31 23:59:30"), pd.Timestamp("2007-01-02 00:00:00"))],
            mission="mission1",
            step=STEP_M1,
            test_start=test_start,
        )
    with pytest.raises(ValueError, match="test"):
        compare_mask_scales(
            grid_into_test,
            empty_iv,
            [(pd.Timestamp("2006-12-31 23:59:30"), pd.Timestamp("2007-01-01 00:00:00"))],
            mission="mission1",
            step=STEP_M1,
            test_start=test_start,
        )


def test_exact_sensitivity_matches_training_pipeline_identically(tmp_path):
    history_start = pd.Timestamp("2006-12-15")
    boundaries = list(pd.to_datetime(["2006-12-25", "2006-12-28", "2007-01-01"]))
    config_id = "gap1h-wait1h-ref24h-t0.5-contrast"
    data = write_synthetic_mission(
        tmp_path / "mission1",
        mission="mission1",
        step=STEP_M1,
        history_start=history_start,
        boundaries=boundaries,
    )
    common = [
        "--mission",
        "mission1",
        "--data",
        str(data),
        "--history-start",
        str(history_start),
        "--boundaries",
        *(str(b.date()) for b in boundaries),
        "--configs",
        config_id,
        "--repeats",
        "20",
        "--seed",
        "0",
    ]
    training.main(["--out", str(tmp_path / "train_out"), *common])
    main(["--out", str(tmp_path / "sens_out"), *common])

    train_sum = pd.read_csv(tmp_path / "train_out" / "summary.csv")
    train_main = train_sum[train_sum["policy"] == "history+learning+contrast"].set_index("detector")
    sens = pd.read_csv(tmp_path / "sens_out" / "margin.csv")
    sens_exact = sens[(sens["window"] == "total") & (sens["matching"] == "exact")].set_index(
        "detector"
    )

    cols = [
        "anomalies",
        "alerted_anomalies",
        "lost_anomalies",
        "known_rares",
        "baseline_known_rares",
        "alerted_known_rares",
        "notifications",
        "silenced_notifications",
        "baseline_unannotated",
        "unannotated",
        "random_as_good",
        "random_repeats",
        "passes_a",
        "passes_b",
        "passes_c",
        "verdict",
    ]
    for detector in ("global_std", "smed"):
        for col in cols:
            assert sens_exact.loc[detector, col] == train_main.loc[detector, col]


def test_compare_mask_scales_handles_empty_intervals():
    index = pd.date_range("2000-01-01 00:00:00", periods=6, freq=STEP_M1)
    grid = pd.DataFrame({"ch1": np.array([0, 2, 0, 2, 0, 2], dtype="float32")}, index=index)
    empty_iv = pd.DataFrame(
        {
            "event_id": pd.Series(dtype="object"),
            "channel": pd.Series(dtype="object"),
            "start": pd.Series(dtype="datetime64[us]"),
            "end": pd.Series(dtype="datetime64[us]"),
        }
    )
    out = compare_mask_scales(
        grid,
        empty_iv,
        [(pd.Timestamp("2000-01-01 00:02:00"), pd.Timestamp("2000-01-01 00:03:00"))],
        mission="mission1",
        step=STEP_M1,
        test_start=pd.Timestamp("2000-01-01 00:03:00"),
    )
    row = out.iloc[0]
    assert row["confirmed_intervals"] == 0
    assert row["zero_cell_intervals"] == 0
    assert row["extra_masked_cells"] == 0
    assert row["scale_exact"] == pytest.approx(1.0)
    assert row["scale_extended"] == pytest.approx(1.0)


def test_the_shift_of_the_mean_is_measured_in_exact_scales() -> None:
    times = pd.date_range("2000", periods=5, freq=STEP_M1)
    grid = pd.DataFrame({"x": [0.0, 2.0, 4.0, 0.0, 0.0]}, index=times)
    point = times[2] - pd.Timedelta("1s")  # Only the margin takes the 4 out.
    intervals = pd.DataFrame({"event_id": ["a"], "channel": "x", "start": point, "end": point})
    result = compare_mask_scales(
        grid,
        intervals,
        [(times[3], times[4])],
        mission="mission1",
        step=STEP_M1,
        test_start=times[4] + STEP_M1,
    )
    assert result.mean_shift_in_scales.iloc[0] == pytest.approx(-1 / np.std([0, 2, 4]))


def test_equal_decisions_and_rares_without_alert_change_nothing() -> None:
    manifest = make_manifest(
        [
            ("old", "rare", "a", "x", "2000-01-01 01:00", "2000-01-01 02:00"),
            ("missed", "rare", "a", "x", "2000-01-01 09:00", "2000-01-01 09:01"),
        ]
    )
    start, end = pd.Timestamp("2000-01-01 08:00"), pd.Timestamp("2000-01-01 16:00")
    alarm = start + 3 * HOUR
    active = pd.DataFrame({"start": [alarm], "end": [alarm + STEP_M1]})
    period = training.Period(start, end, {"smed": active}, pd.Series({"x": 1.0}))
    window = prepare_window(active, manifest, BASE_CONFIG, start=start, end=end, test_start=end)
    rows = evaluate_margin_sensitivity(
        [training.Case("smed", period.name, window, {0: np.zeros(3)}, [])],
        {period.name: period},
        manifest.intervals,
        BASE_CONFIG,
        mission="mission1",
        memory_name="A",
        config_id="synthetic",
        step=STEP_M1,
        repeats=2,
        seed=0,
    )
    assert (rows.notifications == 1).all() and (rows.changed_decisions == 0).all()
    # The detector never saw the rare, so the memory did not avoid it.
    assert (rows.known_rares == 1).all() and (rows.baseline_known_rares == 0).all()
    assert (rows.avoided_known_rares == 0).all()
