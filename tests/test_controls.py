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


def test_known_class_silences_with_alphabetical_first_reason():
    policy = PerfectClassMemory(
        {1: {"beta", "alpha"}},
        {
            "alpha": pd.Timestamp("2007-01-01 00:00"),
            "beta": pd.Timestamp("2007-01-01 00:00"),
        },
    )

    decision = policy.decide(1, pd.Timestamp("2007-01-01 01:00"))

    assert decision == Decision(emit=False, reason="class:alpha")


def test_class_known_at_same_exact_time_emits():
    time = pd.Timestamp("2007-01-01 01:00")
    policy = PerfectClassMemory({1: {"alpha"}}, {"alpha": time})

    assert policy.decide(1, time) == Decision(emit=True)


def test_unknown_class_emits():
    policy = PerfectClassMemory({1: {"alpha"}}, {})

    decision = policy.decide(1, pd.Timestamp("2007-01-01 01:00"))

    assert decision == Decision(emit=True)


def test_two_classes_with_one_unknown_emits():
    policy = PerfectClassMemory(
        {1: {"alpha", "beta"}},
        {"alpha": pd.Timestamp("2007-01-01 00:00")},
    )

    decision = policy.decide(1, pd.Timestamp("2007-01-01 01:00"))

    assert decision == Decision(emit=True)


@pytest.mark.parametrize("notification_id", [1, 99])
def test_notification_without_classes_emits(notification_id):
    policy = PerfectClassMemory(
        {1: set(), 2: {"alpha"}},
        {"alpha": pd.Timestamp("2007-01-01 00:00")},
    )

    decision = policy.decide(notification_id, pd.Timestamp("2007-01-01 01:00"))

    assert decision == Decision(emit=True)


def test_known_class_fault_is_silenced():
    events = pd.DataFrame(
        [
            {"event_id": "e_routine", "category": "rare", "end": pd.Timestamp("2007-01-01 00:30")},
            {"event_id": "e_fault", "category": "anomaly", "end": pd.Timestamp("2007-01-01 02:30")},
        ]
    )
    notifications = pd.DataFrame(
        [
            {
                "notification_id": 0,
                "window_start": pd.Timestamp("2007-01-01 00:00"),
                "decision_time": pd.Timestamp("2007-01-01 01:00"),
            },
            {
                "notification_id": 1,
                "window_start": pd.Timestamp("2007-01-01 01:30"),
                "decision_time": pd.Timestamp("2007-01-01 02:00"),
            },
        ]
    )
    matches = pd.DataFrame(
        [
            {"notification_id": 0, "event_id": "e_routine"},
            {"notification_id": 1, "event_id": "e_fault"},
        ]
    )
    policy = PerfectClassMemory(
        {0: {"routine"}, 1: {"routine"}},
        {"routine": pd.Timestamp("2007-01-01 00:30")},
    )

    result = replay(notifications, matches, events, policy)

    assert result["emitted"].tolist() == [False, False]
    assert result["reason"].tolist() == ["class:routine", "class:routine"]


def test_end_to_end_with_replay():
    events = pd.DataFrame(
        [
            {"event_id": "e_known", "category": "rare", "end": pd.Timestamp("2007-01-01 00:30")},
            {"event_id": "e_new", "category": "rare", "end": pd.Timestamp("2007-01-01 01:45")},
        ]
    )
    notifications = pd.DataFrame(
        [
            {
                "notification_id": 0,
                "window_start": pd.Timestamp("2007-01-01 00:00"),
                "decision_time": pd.Timestamp("2007-01-01 01:00"),
            },
            {
                "notification_id": 1,
                "window_start": pd.Timestamp("2007-01-01 01:20"),
                "decision_time": pd.Timestamp("2007-01-01 01:40"),
            },
            {
                "notification_id": 2,
                "window_start": pd.Timestamp("2007-01-01 02:00"),
                "decision_time": pd.Timestamp("2007-01-01 02:10"),
            },
        ]
    )
    matches = pd.DataFrame(
        [
            {"notification_id": 0, "event_id": "e_known"},
            {"notification_id": 1, "event_id": "e_new"},
        ]
    )
    policy = PerfectClassMemory(
        {0: {"routine"}, 1: {"new_class"}},
        {"routine": pd.Timestamp("2007-01-01 00:30")},
    )

    result = replay(notifications, matches, events, policy)

    assert result["notification_id"].tolist() == [0, 1, 2]
    assert result["emitted"].tolist() == [False, True, True]
    assert result["reason"].tolist() == ["class:routine", None, None]
