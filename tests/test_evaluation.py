import pandas as pd
import pytest

from esa_audit.evaluation import Comparison, Rate, Report, compare, evaluate


def _make_events(rows: list[dict]) -> pd.DataFrame:
    columns = ["event_id", "category", "event_class", "subclass", "start", "end", "split"]
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns)


def _make_notifications(rows: list[dict]) -> pd.DataFrame:
    columns = ["notification_id", "episode_id", "window_start", "decision_time"]
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns)


def _make_matches(rows: list[tuple[int, str]]) -> pd.DataFrame:
    columns = ["notification_id", "event_id"]
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns)


def _event(
    event_id: str,
    category: str,
    *,
    split: str = "test",
    event_class: str = "C1",
    subclass: str = "S1",
    start: str = "2007-02-01 00:00:00",
    end: str = "2007-02-01 01:00:00",
) -> dict:
    return {
        "event_id": event_id,
        "category": category,
        "event_class": event_class,
        "subclass": subclass,
        "start": pd.Timestamp(start),
        "end": pd.Timestamp(end),
        "split": split,
    }


def _notification(notification_id: int, *, episode_id: int | None = None) -> dict:
    t = pd.Timestamp("2007-02-01 00:00:00") + pd.Timedelta(hours=notification_id)
    return {
        "notification_id": notification_id,
        "episode_id": notification_id if episode_id is None else episode_id,
        "window_start": t,
        "decision_time": t + pd.Timedelta(minutes=10),
    }


def test_rate_value():
    assert Rate(hits=3, total=4).value == pytest.approx(0.75)
    assert Rate(hits=0, total=5).value == 0.0
    assert Rate(hits=0, total=0).value is None


def test_always_alerting_detector():
    events = _make_events(
        [
            _event("A1", "anomaly"),
            _event("R1", "rare"),
            _event("R2", "rare"),
            _event("R3", "rare"),
            _event("G1", "gap"),
        ]
    )
    notifications = _make_notifications([_notification(0)])
    matches = _make_matches([(0, "A1"), (0, "R1"), (0, "R2"), (0, "R3"), (0, "G1")])

    report = evaluate(
        events,
        notifications,
        matches,
        {0},
        known_rare={"R1", "R3"},
        overlapping_rare={"R3"},
        valid_hours=100.0,
        alarm_hours=100.0,
    )

    assert report == Report(
        anomaly_recall=Rate(1, 1),
        repetition=Rate(1, 1),
        novel_rare_alerted=Rate(1, 1),
        overlapping_rare_alerted=Rate(1, 1),
        unannotated_notifications=0,
        unannotated_per_1000h=0.0,
        alarm_hours=100.0,
        alarm_fraction=1.0,
        alerted_anomaly_ids=frozenset({"A1"}),
        alerted_known_rare_ids=frozenset({"R1"}),
    )


def test_never_alerting_detector():
    events = _make_events(
        [
            _event("A1", "anomaly"),
            _event("R1", "rare"),
            _event("R2", "rare"),
        ]
    )
    notifications = _make_notifications([])
    matches = _make_matches([])

    report = evaluate(
        events,
        notifications,
        matches,
        set(),
        known_rare={"R1"},
        overlapping_rare=set(),
        valid_hours=200.0,
        alarm_hours=0.0,
    )

    assert report.anomaly_recall == Rate(0, 1)
    assert report.anomaly_recall.value == 0.0
    assert report.repetition == Rate(0, 1)
    assert report.repetition.value == 0.0
    assert report.novel_rare_alerted == Rate(0, 1)
    assert report.overlapping_rare_alerted == Rate(0, 0)
    assert report.overlapping_rare_alerted.value is None
    assert report.unannotated_notifications == 0
    assert report.unannotated_per_1000h == 0.0
    assert report.alarm_hours == 0.0
    assert report.alarm_fraction == 0.0
    assert report.alerted_anomaly_ids == frozenset()
    assert report.alerted_known_rare_ids == frozenset()


def test_two_notifications_same_anomaly_counted_once():
    events = _make_events([_event("A1", "anomaly"), _event("A2", "anomaly")])
    notifications = _make_notifications([_notification(0), _notification(1)])
    matches = _make_matches([(0, "A1"), (1, "A1")])

    report = evaluate(
        events,
        notifications,
        matches,
        {0, 1},
        known_rare=set(),
        overlapping_rare=set(),
        valid_hours=500.0,
        alarm_hours=10.0,
    )

    assert report.anomaly_recall == Rate(1, 2)
    assert report.anomaly_recall.value == pytest.approx(0.5)
    assert report.alerted_anomaly_ids == frozenset({"A1"})
    assert report.unannotated_notifications == 0
    assert report.alarm_fraction == pytest.approx(0.02)


def test_single_notification_matches_anomaly_and_rare():
    events = _make_events(
        [
            _event("A1", "anomaly"),
            _event("R1", "rare"),
            _event("R2", "rare"),
        ]
    )
    notifications = _make_notifications([_notification(0)])
    matches = _make_matches([(0, "A1"), (0, "R1")])

    report = evaluate(
        events,
        notifications,
        matches,
        {0},
        known_rare={"R1", "R2"},
        overlapping_rare={"R1"},
        valid_hours=250.0,
        alarm_hours=5.0,
    )

    assert report.anomaly_recall == Rate(1, 1)
    assert report.repetition == Rate(0, 1)
    assert report.novel_rare_alerted == Rate(0, 0)
    assert report.overlapping_rare_alerted == Rate(1, 1)
    assert report.alerted_anomaly_ids == frozenset({"A1"})
    assert report.alerted_known_rare_ids == frozenset()
    assert report.unannotated_notifications == 0


def test_train_event_alerted_not_counted():
    events = _make_events(
        [
            _event("A_train", "anomaly", split="train", start="2006-05-01", end="2006-05-01 01:00"),
            _event("R_train", "rare", split="train", start="2006-06-01", end="2006-06-01 01:00"),
            _event("A_test", "anomaly", split="test"),
            _event("R_test", "rare", split="test"),
        ]
    )
    notifications = _make_notifications([_notification(0), _notification(1)])
    matches = _make_matches([(0, "A_train"), (1, "R_train")])

    report = evaluate(
        events,
        notifications,
        matches,
        {0, 1},
        known_rare={"R_train", "R_test"},
        overlapping_rare={"R_train"},
        valid_hours=100.0,
        alarm_hours=2.0,
    )

    assert report.anomaly_recall == Rate(0, 1)
    assert report.repetition == Rate(0, 1)
    assert report.novel_rare_alerted == Rate(0, 0)
    assert report.overlapping_rare_alerted == Rate(0, 0)
    assert report.alerted_anomaly_ids == frozenset()
    assert report.alerted_known_rare_ids == frozenset()
    assert report.unannotated_notifications == 0


def test_zero_denominators_return_none():
    events = _make_events([])
    notifications = _make_notifications([])
    matches = _make_matches([])

    report = evaluate(
        events,
        notifications,
        matches,
        set(),
        known_rare=set(),
        overlapping_rare=set(),
        valid_hours=0.0,
        alarm_hours=0.0,
    )

    assert report.anomaly_recall == Rate(0, 0)
    assert report.anomaly_recall.value is None
    assert report.repetition == Rate(0, 0)
    assert report.repetition.value is None
    assert report.novel_rare_alerted == Rate(0, 0)
    assert report.novel_rare_alerted.value is None
    assert report.overlapping_rare_alerted == Rate(0, 0)
    assert report.overlapping_rare_alerted.value is None
    assert report.unannotated_notifications == 0
    assert report.unannotated_per_1000h is None
    assert report.alarm_hours == 0.0
    assert report.alarm_fraction is None


def test_compare_memory_silences_only_anomaly():
    events = _make_events(
        [
            _event("A1", "anomaly"),
            _event("R1", "rare"),
            _event("R2", "rare"),
            _event("R3", "rare"),  # Unalerted, so relative reduction differs from the rate drop.
        ]
    )
    notifications = _make_notifications([_notification(0), _notification(1), _notification(2)])
    matches = _make_matches([(0, "A1"), (1, "R1"), (2, "R2")])

    baseline = evaluate(
        events,
        notifications,
        matches,
        {0, 1, 2},
        known_rare={"R1", "R2", "R3"},
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=6.0,
    )
    policy = evaluate(
        events,
        notifications,
        matches,
        {2},
        known_rare={"R1", "R2", "R3"},
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=2.0,
    )

    result = compare(baseline, policy)

    assert result == Comparison(
        lost_anomaly_ids=frozenset({"A1"}),
        baseline_repetition=Rate(2, 3),
        policy_repetition=Rate(1, 3),
        repetition_reduction=pytest.approx(0.5),
    )


def test_compare_zero_baseline_repetition_gives_none_reduction():
    events = _make_events([_event("A1", "anomaly"), _event("R1", "rare")])
    notifications = _make_notifications([_notification(0)])
    matches = _make_matches([(0, "A1")])

    baseline = evaluate(
        events,
        notifications,
        matches,
        {0},
        known_rare={"R1"},
        overlapping_rare=set(),
        valid_hours=100.0,
        alarm_hours=1.0,
    )
    policy = evaluate(
        events,
        notifications,
        matches,
        {0},
        known_rare={"R1"},
        overlapping_rare=set(),
        valid_hours=100.0,
        alarm_hours=1.0,
    )

    result = compare(baseline, policy)
    assert result.lost_anomaly_ids == frozenset()
    assert result.baseline_repetition == Rate(0, 1)
    assert result.policy_repetition == Rate(0, 1)
    assert result.repetition_reduction is None


def test_unannotated_notifications_excludes_gap_invalid_and_suppressed():
    events = _make_events([_event("G1", "gap"), _event("I1", "invalid")])
    notifications = _make_notifications(
        [_notification(0), _notification(1), _notification(2), _notification(3)]
    )
    matches = _make_matches([(0, "G1"), (1, "I1")])

    report = evaluate(
        events,
        notifications,
        matches,
        {0, 1, 2},
        known_rare=set(),
        overlapping_rare=set(),
        valid_hours=500.0,
        alarm_hours=5.0,
    )

    assert report.unannotated_notifications == 1
    assert report.unannotated_per_1000h == pytest.approx(2.0)


def test_instant_event_counted():
    events = _make_events(
        [_event("A1", "anomaly", start="2007-02-01 00:00:00", end="2007-02-01 00:00:00")]
    )
    notifications = _make_notifications([_notification(0)])
    matches = _make_matches([(0, "A1")])

    report = evaluate(
        events,
        notifications,
        matches,
        {0},
        known_rare=set(),
        overlapping_rare=set(),
        valid_hours=10.0,
        alarm_hours=1.0,
    )

    assert report.anomaly_recall == Rate(1, 1)
    assert report.alerted_anomaly_ids == frozenset({"A1"})


def test_unknown_emitted_id_raises_value_error():
    events = _make_events([_event("A1", "anomaly")])
    notifications = _make_notifications([_notification(0)])
    matches = _make_matches([(0, "A1")])

    with pytest.raises(ValueError, match="99"):
        evaluate(
            events,
            notifications,
            matches,
            {0, 99},
            known_rare=set(),
            overlapping_rare=set(),
            valid_hours=100.0,
            alarm_hours=1.0,
        )


def test_unknown_category_raises_value_error():
    events = _make_events([_event("X1", "mystery_type")])
    notifications = _make_notifications([])
    matches = _make_matches([])

    with pytest.raises(ValueError, match="mystery_type"):
        evaluate(
            events,
            notifications,
            matches,
            set(),
            known_rare=set(),
            overlapping_rare=set(),
            valid_hours=100.0,
            alarm_hours=0.0,
        )


def test_unknown_event_id_in_matches_raises_value_error():
    events = _make_events([_event("A1", "anomaly")])
    notifications = _make_notifications([_notification(0)])
    matches = _make_matches([(0, "MISSING_EVENT")])

    with pytest.raises(ValueError, match="MISSING_EVENT"):
        evaluate(
            events,
            notifications,
            matches,
            {0},
            known_rare=set(),
            overlapping_rare=set(),
            valid_hours=100.0,
            alarm_hours=1.0,
        )


def test_negative_hours_raise_value_error():
    events = _make_events([])
    notifications = _make_notifications([])
    matches = _make_matches([])

    with pytest.raises(ValueError, match="valid_hours"):
        evaluate(
            events,
            notifications,
            matches,
            set(),
            known_rare=set(),
            overlapping_rare=set(),
            valid_hours=-1.0,
            alarm_hours=0.0,
        )

    with pytest.raises(ValueError, match="alarm_hours"):
        evaluate(
            events,
            notifications,
            matches,
            set(),
            known_rare=set(),
            overlapping_rare=set(),
            valid_hours=10.0,
            alarm_hours=-0.5,
        )


def test_inputs_not_mutated():
    events = _make_events([_event("A1", "anomaly"), _event("R1", "rare")])
    notifications = _make_notifications([_notification(0)])
    matches = _make_matches([(0, "A1")])
    emitted_ids = {0}
    known_rare = {"R1"}
    overlapping_rare: set[str] = set()

    events_copy = events.copy(deep=True)
    notifications_copy = notifications.copy(deep=True)
    matches_copy = matches.copy(deep=True)

    evaluate(
        events,
        notifications,
        matches,
        emitted_ids,
        known_rare=known_rare,
        overlapping_rare=overlapping_rare,
        valid_hours=100.0,
        alarm_hours=1.0,
    )

    pd.testing.assert_frame_equal(events, events_copy)
    pd.testing.assert_frame_equal(notifications, notifications_copy)
    pd.testing.assert_frame_equal(matches, matches_copy)
    assert emitted_ids == {0}
    assert known_rare == {"R1"}
    assert overlapping_rare == set()
