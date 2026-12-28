"""Synthetic training faults and SMED timestamps."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "docs" / "resultados"))
from latencia import first_scores, latency, unscored_ids

sys.path.pop(0)

START = pd.Timestamp("2000-01-01")
HOUR = pd.Timedelta("1h")


def test_latency_counts_each_fault_once_and_respects_closed_end():
    faults = pd.DataFrame({"start": START, "end": START + 6 * HOUR}, index=list("abcd"))
    notes = pd.DataFrame(
        {
            "event_id": list("aabcd"),
            "baseline": START + pd.to_timedelta([2, 2, 6, 24, 25], unit="h"),
        }
    )
    result = latency(notes, faults)
    assert result == {
        "alerted": 4,
        "median_h": 15,
        "max_h": 25,
        "under_6h": 1,
        "over_24h": 1,
        "after_end": 2,
    }
    notes.loc[0, "baseline"] = START
    with pytest.raises(ValueError):
        latency(notes, faults)


def test_first_score_is_sample_850_in_each_window():
    times = pd.date_range(START, periods=1800, freq="15min")
    edges = pd.DatetimeIndex([START, times[900], times[-1] + HOUR])
    assert list(first_scores(times, edges)) == [times[849], times[1749]]
    with pytest.raises(ValueError):
        first_scores(times[:1750], edges)


def test_all_intervals_must_end_strictly_before_their_channels_first_score():
    scores = pd.DataFrame({"x": [START + 3 * HOUR], "y": [START + HOUR]}, index=[START])
    intervals = pd.DataFrame(
        {
            "event_id": list("aabbc"),
            "channel": list("xyxyx"),
            "start": START,
            "end": START + pd.to_timedelta([2, 0, 2, 1, 3], unit="h"),
        }
    )
    assert unscored_ids(intervals, scores) == ["a"]
