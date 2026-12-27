import pandas as pd
import pytest

from esa_audit.controls import PerfectClassMemory, random_silence
from esa_audit.replay import Decision, replay


@pytest.mark.parametrize("count", [0, 4, 10])
def test_emitted_ids_are_reproducible_in_any_order(count):
    ids = list(range(10))
    emitted = random_silence(ids, silenced=count, seed=13)
    assert emitted <= set(ids)
    assert len(emitted) == len(ids) - count
    assert emitted == random_silence(ids[::-1], silenced=count, seed=13)


@pytest.mark.parametrize("ids,count", [([1], -1), ([1], 2), ([1, 1], 1)])
def test_invalid_sample(ids, count):
    with pytest.raises(ValueError):
        random_silence(ids, silenced=count, seed=5)


KNOWN = {"alpha": pd.Timestamp("2005-01-01 01:00"), "beta": pd.Timestamp("2005-01-01 01:00")}
LATER = pd.Timestamp("2005-01-02")


@pytest.mark.parametrize(
    ("events", "reason"),
    [
        ([("alpha", LATER)], "class:alpha"),
        ([("beta", LATER), ("alpha", LATER)], "class:alpha"),
        ([("alpha", KNOWN["alpha"])], None),
        ([("new", LATER)], None),
        ([("alpha", LATER), ("new", LATER)], None),
        ([], None),
    ],
)
def test_perfect_class_memory_needs_every_class_known(events, reason):
    decision = PerfectClassMemory({1: events}, KNOWN).decide(1, LATER)

    assert decision == Decision(emit=reason is None, reason=reason)


def test_perfect_class_memory_replay():
    """A first short event alerts, its repeat is silenced, and so is a fault of that class."""
    day = pd.Timedelta("1D")
    start = pd.Timestamp("2005-01-01")
    events = pd.DataFrame(
        {
            "event_id": ["first", "repeat", "fault"],
            "category": ["rare", "rare", "anomaly"],
            "start": [start, start + day, start + 2 * day],
        }
    )
    events["end"] = events["start"] + pd.Timedelta("5min")
    notifications = pd.DataFrame(
        {"notification_id": [0, 1, 2], "decision_time": events["start"] + pd.Timedelta("1h")}
    )
    matches = pd.DataFrame({"notification_id": [0, 1, 2], "event_id": events["event_id"]})
    policy = PerfectClassMemory(
        {i: [("routine", begin)] for i, begin in enumerate(events["start"])},
        {"routine": events["end"][0]},
    )

    result = replay(notifications, matches, events, policy)

    assert result["emitted"].tolist() == [True, False, False]
