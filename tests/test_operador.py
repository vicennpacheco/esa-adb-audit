"""Synthetic tests for the exploratory operator report."""

import runpy
from pathlib import Path

import pandas as pd
import pytest

from esa_audit.experiment import Config, prepare_window
from esa_audit.manifest import Manifest

OPERADOR = runpy.run_path(str(Path(__file__).parents[1] / "docs" / "resultados" / "operador.py"))
break_even_metrics = OPERADOR["break_even_metrics"]
count_alerted_streaks = OPERADOR["count_alerted_streaks"]
notification_volume = OPERADOR["notification_volume"]
strict_class_policy = OPERADOR["strict_class_policy"]


def test_notification_volume_uses_valid_weeks_and_reports_unannotated_alerts():
    result = notification_volume(
        {
            "notifications": 12,
            "silenced_notifications": 3,
            "valid_hours": 336,
            "baseline_unannotated": 8,
            "unannotated": 5,
        }
    )

    assert result == {
        "weeks": 2,
        "before_per_week": 6,
        "after_per_week": 4.5,
        "unannotated_before": 8,
        "unannotated_after": 5,
        "unannotated_before_per_week": 4,
        "unannotated_after_per_week": 2.5,
    }


def test_break_even_ratio_and_exact_zero_loss_limit():
    ratio = break_even_metrics(
        avoided_repetitions=8,
        lost_anomalies=2,
        alerted_anomalies=13,
        random_avoided=4,
        random_lost=2,
    )
    assert ratio["repetitions_per_lost_anomaly"] == 4
    assert ratio["random_repetitions_per_lost_anomaly"] == 2
    assert ratio["upper_95_lost_fraction"] is None

    zero_loss = break_even_metrics(
        avoided_repetitions=10,
        lost_anomalies=0,
        alerted_anomalies=13,
        random_avoided=4,
        random_lost=2,
    )
    assert zero_loss["repetitions_per_lost_anomaly"] is None
    assert zero_loss["upper_95_lost_fraction"] == pytest.approx(1 - 0.05 ** (1 / 13))


def test_alerted_events_are_counted_by_class_streak_not_individually():
    start = pd.Timestamp("2000-01-01")
    events = pd.DataFrame(
        [
            ("r0", "rare", "X", start),
            ("r1", "rare", "X", start + pd.Timedelta("12h")),
            ("r2", "rare", "X", start + pd.Timedelta("1D")),
            ("r3", "rare", "X", start + pd.Timedelta("2D 2h")),
            ("f0", "anomaly", "X", start + pd.Timedelta("2D 5h")),
            ("y0", "rare", "Y", start + pd.Timedelta("5h")),
        ],
        columns=["event_id", "category", "event_class", "start"],
    )

    assert count_alerted_streaks(
        events,
        {"r1", "r2", "r3", "y0"},
        {"f0"},
        days=1,
    ) == (3, 1)


def test_anomaly_event_does_not_bridge_two_rare_streaks():
    start = pd.Timestamp("2000-01-01")
    events = pd.DataFrame(
        [
            ("r0", "rare", "X", start),
            ("a0", "anomaly", "X", start + pd.Timedelta("12h")),
            ("r1", "rare", "X", start + pd.Timedelta("36h")),
        ],
        columns=["event_id", "category", "event_class", "start"],
    )

    assert count_alerted_streaks(events, {"r0", "r1"}, {"a0"}, days=1) == (2, 1)


def test_strict_class_ceiling_waits_for_feedback_and_respects_archive():
    origin = pd.Timestamp("2001-01-01")
    rows = [
        ("prior", "rare", "A", -2, -1),
        ("first", "rare", "B", 1, 2),
        ("overlap", "rare", "B", 1.5, 3),
        ("repeat", "rare", "B", 4, 5),
        ("fault", "anomaly", "A", 6, 7),
        ("fault_again", "anomaly", "A", 8, 8.5),
    ]
    events = pd.DataFrame(rows, columns=["event_id", "category", "event_class", "start", "end"])
    events["start"] = origin + pd.to_timedelta(events["start"], unit="h")
    events["end"] = origin + pd.to_timedelta(events["end"], unit="h")
    events["subclass"] = None
    events["split"] = "train"
    intervals = events[["event_id", "start", "end"]].assign(channel="x")
    manifest = Manifest(events, intervals)
    config = Config(
        gap=pd.Timedelta(0),
        wait=pd.Timedelta("30min"),
        max_duration=pd.Timedelta("1D"),
        window=pd.Timedelta("1h"),
        reference=pd.Timedelta("1h"),
        threshold=0.5,
        contrast=True,
    )
    active = pd.DataFrame(
        {
            "start": origin + pd.to_timedelta([1, 1.5, 4, 6, 8], unit="h"),
            "end": origin + pd.to_timedelta([1, 1.5, 4, 6, 8], unit="h"),
        }
    )
    window = prepare_window(
        active,
        manifest,
        config,
        start=origin,
        end=origin + pd.Timedelta("9h"),
        test_start=origin + pd.Timedelta("10h"),
    )

    archived = strict_class_policy(window, {"A"})
    _, with_archive = window.score(archived)
    assert with_archive.emitted.tolist() == [True, True, False, False, False]

    empty = strict_class_policy(window, set())
    _, without_archive = window.score(empty)
    assert without_archive.emitted.tolist() == [True, True, False, True, True]
