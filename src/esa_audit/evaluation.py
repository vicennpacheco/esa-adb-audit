"""Event-level evaluation metrics for anomaly detection and operator memory."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

_VALID_CATEGORIES = frozenset({"anomaly", "rare", "gap", "invalid"})
_VALID_SPLITS = frozenset({"train", "test"})


@dataclass(frozen=True)
class Rate:
    """Ratio represented explicitly by its numerator and denominator."""

    hits: int
    total: int

    @property
    def value(self) -> float | None:
        """Return hits / total, or None when total is zero."""
        if self.total == 0:
            return None
        return self.hits / self.total


@dataclass(frozen=True)
class Report:
    """Event-level evaluation summary for a set of emitted notifications."""

    anomaly_recall: Rate
    repetition: Rate
    novel_rare_alerted: Rate
    overlapping_rare_alerted: Rate
    unannotated_notifications: int
    unannotated_per_1000h: float | None
    alarm_hours: float
    alarm_fraction: float | None
    alerted_anomaly_ids: frozenset[str]
    alerted_known_rare_ids: frozenset[str]


@dataclass(frozen=True)
class Comparison:
    """Comparison between a baseline detector report and a policy report."""

    lost_anomaly_ids: frozenset[str]
    baseline_repetition: Rate
    policy_repetition: Rate
    repetition_reduction: float | None


def _validate_inputs(
    events: pd.DataFrame,
    notifications: pd.DataFrame,
    matches: pd.DataFrame,
    emitted_set: frozenset[int],
    valid_hours: float,
    alarm_hours: float,
) -> None:
    if valid_hours < 0:
        raise ValueError(f"valid_hours must be non-negative, got {valid_hours}")
    if alarm_hours < 0:
        raise ValueError(f"alarm_hours must be non-negative, got {alarm_hours}")

    if events["event_id"].isna().any():
        raise ValueError("Missing event_id value in events")
    if events["category"].isna().any():
        raise ValueError("Missing category value in events")
    if events["split"].isna().any():
        raise ValueError("Missing split value in events")

    unknown_categories = set(events["category"].tolist()) - _VALID_CATEGORIES
    if unknown_categories:
        raise ValueError(f"Unknown event categories: {sorted(unknown_categories)}")

    unknown_splits = set(events["split"].tolist()) - _VALID_SPLITS
    if unknown_splits:
        raise ValueError(f"Unknown event splits: {sorted(unknown_splits)}")

    all_notification_ids = set(notifications["notification_id"].tolist())
    unknown_emitted = emitted_set - all_notification_ids
    if unknown_emitted:
        raise ValueError(f"Unknown notification_ids in emitted_ids: {sorted(unknown_emitted)}")

    if matches["event_id"].isna().any():
        raise ValueError("Missing event_id value in matches")
    if matches["notification_id"].isna().any():
        raise ValueError("Missing notification_id value in matches")

    all_event_ids = set(events["event_id"].tolist())
    unknown_match_events = set(matches["event_id"].tolist()) - all_event_ids
    if unknown_match_events:
        raise ValueError(f"Unknown event_ids in matches: {sorted(unknown_match_events)}")


def evaluate(
    events: pd.DataFrame,
    notifications: pd.DataFrame,
    matches: pd.DataFrame,
    emitted_ids: set[int],
    *,
    known_rare: set[str],
    overlapping_rare: set[str],
    valid_hours: float,
    alarm_hours: float,
) -> Report:
    """Compute event-level metrics on test events for the emitted notifications."""
    emitted_set = frozenset(emitted_ids)
    _validate_inputs(events, notifications, matches, emitted_set, valid_hours, alarm_hours)

    test_events = events[events["split"] == "test"]
    test_anomaly_ids = {
        str(eid) for eid in test_events.loc[test_events["category"] == "anomaly", "event_id"]
    }
    test_rare_ids = {
        str(eid) for eid in test_events.loc[test_events["category"] == "rare", "event_id"]
    }

    overlapping_rare_test = test_rare_ids & set(overlapping_rare)
    non_overlapping_rare_test = test_rare_ids - overlapping_rare_test
    known_rare_test = non_overlapping_rare_test & set(known_rare)
    novel_rare_test = non_overlapping_rare_test - known_rare_test

    emitted_matches = matches[matches["notification_id"].isin(emitted_set)]
    alerted_event_ids = {str(eid) for eid in emitted_matches["event_id"]}

    alerted_anomaly_ids = frozenset(test_anomaly_ids & alerted_event_ids)
    alerted_known_rare_ids = frozenset(known_rare_test & alerted_event_ids)
    alerted_novel_rare_ids = novel_rare_test & alerted_event_ids
    alerted_overlapping_rare_ids = overlapping_rare_test & alerted_event_ids

    annotated_notification_ids = set(emitted_matches["notification_id"].tolist())
    unannotated_notifications = len(emitted_set - annotated_notification_ids)

    if valid_hours == 0:
        unannotated_per_1000h = None
        alarm_fraction = None
    else:
        unannotated_per_1000h = unannotated_notifications * 1000.0 / valid_hours
        alarm_fraction = alarm_hours / valid_hours

    return Report(
        anomaly_recall=Rate(hits=len(alerted_anomaly_ids), total=len(test_anomaly_ids)),
        repetition=Rate(hits=len(alerted_known_rare_ids), total=len(known_rare_test)),
        novel_rare_alerted=Rate(hits=len(alerted_novel_rare_ids), total=len(novel_rare_test)),
        overlapping_rare_alerted=Rate(
            hits=len(alerted_overlapping_rare_ids), total=len(overlapping_rare_test)
        ),
        unannotated_notifications=unannotated_notifications,
        unannotated_per_1000h=unannotated_per_1000h,
        alarm_hours=float(alarm_hours),
        alarm_fraction=alarm_fraction,
        alerted_anomaly_ids=alerted_anomaly_ids,
        alerted_known_rare_ids=alerted_known_rare_ids,
    )


def compare(baseline: Report, policy: Report) -> Comparison:
    """Compare a policy report against a baseline report."""
    lost_anomaly_ids = baseline.alerted_anomaly_ids - policy.alerted_anomaly_ids

    baseline_value = baseline.repetition.value
    policy_value = policy.repetition.value
    if baseline_value is None or policy_value is None or baseline_value == 0.0:
        repetition_reduction = None
    else:
        repetition_reduction = (baseline_value - policy_value) / baseline_value

    return Comparison(
        lost_anomaly_ids=lost_anomaly_ids,
        baseline_repetition=baseline.repetition,
        policy_repetition=policy.repetition,
        repetition_reduction=repetition_reduction,
    )
