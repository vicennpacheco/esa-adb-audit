"""Hand-counted synthetic notifications for the first visible alert."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "docs" / "resultados"))
from first_alert import REPEATS, draws, first_times, summarize

sys.path.pop(0)


def test_first_decision_per_event_and_window():
    # IDs restart in window two. The first alert covers both a and b.
    notes = pd.DataFrame(
        {
            "window": ["w1", "w1", "w1", "w2"],
            "notification_id": [2, 1, 3, 1],
            "decision_time": pd.to_datetime(
                ["2000-01-01 10:00", "2000-01-01 07:00", "2000-01-01 11:00", "2000-02-01 07:00"]
            ),
            "emitted": [True, False, False, True],
        }
    )
    matches = pd.DataFrame(
        {
            "window": ["w1", "w1", "w1", "w1", "w2"],
            "notification_id": [1, 2, 1, 3, 1],
            "event_id": ["a", "a", "b", "b", "c"],
        }
    )
    events = first_times(notes, matches).set_index("event_id")
    assert events.loc["a", "baseline"] == pd.Timestamp("2000-01-01 07:00")
    assert events.loc["a", "visible"] == pd.Timestamp("2000-01-01 10:00")
    assert pd.isna(events.loc["b", "visible"])
    assert events.loc["c", "delay"] == pd.Timedelta(0)
    assert summarize(events.delay) == (1, 1, 1, pd.Timedelta("3h"), pd.Timedelta("3h"))
    with pytest.raises(ValueError):
        first_times(notes, pd.concat([matches, matches.iloc[[4]].assign(event_id="a")]))


def test_pool_delayed_events_before_taking_median():
    delays = pd.to_timedelta([0, 1, 2, 9, 0, None], unit="h")
    assert summarize(pd.Series(delays)) == (2, 3, 1, pd.Timedelta("2h"), pd.Timedelta("9h"))


def test_random_keeps_window_silence_counts_and_local_ids():
    # Window one suppresses one of two decisions for a. Window two suppresses all for b.
    notes = pd.DataFrame(
        {
            "window": ["2000-04-01_2000-10-01"] * 2 + ["2000-10-01_2001-04-01"],
            "notification_id": [0, 1, 0],
            "decision_time": pd.to_datetime(["2000-04-02", "2000-04-03", "2000-10-02"]),
            "emitted": [False, True, False],
        }
    )
    matches = notes[["window", "notification_id"]].assign(event_id=["a", "a", "b"])
    result = draws(notes, matches, "mission2")
    assert result.groupby("draw").size().tolist() == [2] * REPEATS
    assert result[result.event_id == "b"].visible.isna().all()
    assert set(result[result.event_id == "a"].delay) == {pd.Timedelta(0), pd.Timedelta("1D")}
