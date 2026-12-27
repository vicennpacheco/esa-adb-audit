"""Causal simulated-operator replay for notification policies."""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Literal, Protocol

import pandas as pd

FeedbackLabel = Literal["normal", "anomaly"]
_VALID_CATEGORIES = frozenset({"anomaly", "rare", "gap", "invalid"})


@dataclass(frozen=True)
class Decision:
    """Policy decision for a single notification."""

    emit: bool
    reason: str | None = None


class Policy(Protocol):
    """Protocol implemented by notification filtering policies."""

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Return whether to emit the notification at `time`."""
        ...

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Incorporate operator feedback arriving at `time` for an earlier notification."""
        ...


class AlwaysEmit:
    """Baseline policy that emits every notification and ignores feedback."""

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Always emit the notification."""
        return Decision(emit=True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Ignore operator feedback."""
        return


class Cooldown:
    """Control policy that suppresses notifications for `duration` after the last emitted one."""

    def __init__(self, duration: pd.Timedelta) -> None:
        """Initialize with a non-negative cooldown duration."""
        delta = pd.Timedelta(duration)
        if delta < pd.Timedelta(0):
            raise ValueError(f"Cooldown duration must be non-negative, got {duration!r}")
        self._duration: pd.Timedelta = delta
        self._last_emitted_time: pd.Timestamp | None = None

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Emit if no prior emission occurred or at least `duration` has elapsed since it."""
        if self._last_emitted_time is None or (time - self._last_emitted_time) >= self._duration:
            self._last_emitted_time = time
            return Decision(emit=True)
        return Decision(emit=False, reason="cooldown")

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Ignore operator feedback."""
        return


def _build_event_lookup(events: pd.DataFrame) -> dict[str, tuple[str, pd.Timestamp]]:
    """Validate event categories and IDs and return `{event_id: (category, end)}`."""
    lookup: dict[str, tuple[str, pd.Timestamp]] = {}
    for eid, category, end in zip(
        events["event_id"].tolist(),
        events["category"].tolist(),
        events["end"].tolist(),
        strict=True,
    ):
        if pd.isna(category) or category not in _VALID_CATEGORIES:
            raise ValueError(f"Unknown event category: {category!r}")
        if eid in lookup:
            raise ValueError(f"Duplicate event_id in events: {eid!r}")
        if pd.isna(end):
            raise ValueError(f"Event {eid!r} has no end time (NaT)")
        lookup[eid] = (str(category), pd.Timestamp(end))
    return lookup


def _resolve_feedback(
    event_ids: list[str],
    decision_time: pd.Timestamp,
    event_lookup: dict[str, tuple[str, pd.Timestamp]],
    *,
    unannotated_is_normal: bool,
) -> tuple[FeedbackLabel, pd.Timestamp] | None:
    """Determine `(label, arrival_time)` for an emitted notification, or `None` if no feedback."""
    if not event_ids:
        if unannotated_is_normal:
            return ("normal", decision_time)
        return None

    has_anomaly = False
    has_rare = False
    latest_end = decision_time
    for eid in event_ids:
        if eid not in event_lookup:
            raise ValueError(f"Unknown event_id in matches: {eid!r}")
        category, end = event_lookup[eid]
        if category == "anomaly":
            has_anomaly = True
        elif category == "rare":
            has_rare = True
        latest_end = max(latest_end, end)

    if has_anomaly:
        return ("anomaly", latest_end)
    if has_rare:
        return ("normal", latest_end)
    return None


def replay(
    notifications: pd.DataFrame,
    matches: pd.DataFrame,
    events: pd.DataFrame,
    policy: Policy,
    *,
    unannotated_is_normal: bool = False,
) -> pd.DataFrame:
    """Replay notifications and operator feedback in strict causal chronological order.

    Returns a DataFrame with columns `notification_id`, `emitted`, and `reason`
    preserving the row order of `notifications`.
    """
    event_lookup = _build_event_lookup(events)

    if len(notifications) == 0:
        return pd.DataFrame(
            {
                "notification_id": pd.Series(dtype="int64"),
                "emitted": pd.Series(dtype="bool"),
                "reason": pd.Series(dtype="object"),
            }
        )

    raw_nids = [int(nid) for nid in notifications["notification_id"].tolist()]
    if len(set(raw_nids)) != len(raw_nids):
        raise ValueError("Duplicate notification_id in notifications")

    nid_set = set(raw_nids)
    matched_events: dict[int, list[str]] = {}
    if len(matches) > 0:
        for raw_nid, eid in zip(
            matches["notification_id"].tolist(),
            matches["event_id"].tolist(),
            strict=True,
        ):
            nid = int(raw_nid)
            if nid not in nid_set:
                continue
            if eid not in event_lookup:
                raise ValueError(f"Unknown event_id in matches: {eid!r}")
            bucket = matched_events.setdefault(nid, [])
            if eid not in bucket:
                bucket.append(eid)

    ordered = sorted(
        zip(
            (pd.Timestamp(dt) for dt in notifications["decision_time"].tolist()),
            raw_nids,
            strict=True,
        )
    )

    pending_feedback: list[tuple[pd.Timestamp, int, FeedbackLabel]] = []
    decisions: dict[int, tuple[bool, str | None]] = {}

    for decision_time, nid in ordered:
        while pending_feedback and pending_feedback[0][0] < decision_time:
            fb_time, fb_nid, fb_label = heapq.heappop(pending_feedback)
            policy.learn(fb_nid, fb_label, fb_time)

        decision = policy.decide(nid, decision_time)
        emitted = bool(decision.emit)
        decisions[nid] = (emitted, decision.reason)

        if emitted:
            feedback = _resolve_feedback(
                matched_events.get(nid, []),
                decision_time,
                event_lookup,
                unannotated_is_normal=unannotated_is_normal,
            )
            if feedback is not None:
                fb_label, fb_time = feedback
                heapq.heappush(pending_feedback, (fb_time, nid, fb_label))

    while pending_feedback:
        fb_time, fb_nid, fb_label = heapq.heappop(pending_feedback)
        policy.learn(fb_nid, fb_label, fb_time)

    return pd.DataFrame(
        {
            "notification_id": pd.Series(raw_nids, dtype="int64"),
            "emitted": pd.Series([decisions[nid][0] for nid in raw_nids], dtype="bool"),
            "reason": pd.Series([decisions[nid][1] for nid in raw_nids], dtype="object"),
        }
    )
