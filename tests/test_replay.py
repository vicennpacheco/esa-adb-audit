from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest

from esa_audit.replay import AlwaysEmit, Cooldown, Decision, replay


def _ts(value: str) -> pd.Timestamp:
    return pd.Timestamp(value)


def _make_events(rows: list[tuple[str, str, str, str]]) -> pd.DataFrame:
    """Build an events DataFrame from (event_id, category, start, end) tuples."""
    if not rows:
        return pd.DataFrame(
            {
                "event_id": pd.Series(dtype="object"),
                "category": pd.Series(dtype="object"),
                "event_class": pd.Series(dtype="object"),
                "subclass": pd.Series(dtype="object"),
                "start": pd.Series(dtype="datetime64[us]"),
                "end": pd.Series(dtype="datetime64[us]"),
                "split": pd.Series(dtype="object"),
            }
        )
    return pd.DataFrame(
        [
            {
                "event_id": eid,
                "category": cat,
                "event_class": "cls_0",
                "subclass": "sub_0",
                "start": _ts(start),
                "end": _ts(end),
                "split": "test",
            }
            for eid, cat, start, end in rows
        ]
    )


def _make_notifications(rows: list[tuple[int, int, str, str]]) -> pd.DataFrame:
    """Build a notifications DataFrame from (nid, episode_id, window_start, decision_time)."""
    if not rows:
        return pd.DataFrame(
            {
                "notification_id": pd.Series(dtype="int64"),
                "episode_id": pd.Series(dtype="int64"),
                "window_start": pd.Series(dtype="datetime64[us]"),
                "decision_time": pd.Series(dtype="datetime64[us]"),
            }
        )
    return pd.DataFrame(
        [
            {
                "notification_id": nid,
                "episode_id": eid,
                "window_start": _ts(ws),
                "decision_time": _ts(dt),
            }
            for nid, eid, ws, dt in rows
        ]
    )


def _make_matches(rows: list[tuple[int, str]]) -> pd.DataFrame:
    """Build a matches DataFrame from (notification_id, event_id) tuples."""
    if not rows:
        return pd.DataFrame(
            {
                "notification_id": pd.Series(dtype="int64"),
                "event_id": pd.Series(dtype="object"),
            }
        )
    return pd.DataFrame([{"notification_id": nid, "event_id": eid} for nid, eid in rows])


@dataclass
class RecordingPolicy:
    """Policy that records all decide and learn calls in order."""

    emit_map: dict[int, Decision] | None = None
    events_log: list[tuple[str, int, str | None, pd.Timestamp]] = None  # type: ignore[assignment]
    learned: list[tuple[int, str, pd.Timestamp]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        self.events_log = []
        self.learned = []

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        self.events_log.append(("decide", notification_id, None, time))
        if self.emit_map is not None and notification_id in self.emit_map:
            return self.emit_map[notification_id]
        return Decision(emit=True)

    def learn(self, notification_id: int, label: str, time: pd.Timestamp) -> None:
        self.events_log.append(("learn", notification_id, label, time))
        self.learned.append((notification_id, label, time))


class HistoryDependentPolicy:
    """Policy whose every decision depends on everything it has learned so far."""

    def __init__(self) -> None:
        self.history: list[tuple[int, str, str]] = []

    def _digest(self, notification_id: int, time: pd.Timestamp) -> bytes:
        h = hashlib.blake2b(digest_size=8)
        h.update(f"{notification_id}|{time.isoformat()}".encode())
        for nid, label, ts_iso in self.history:
            h.update(f";{nid}:{label}@{ts_iso}".encode())
        return h.digest()

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        digest = self._digest(notification_id, time)
        # Emit ~75% of the time so feedback is abundant, while still exercising suppression.
        emit = (digest[0] % 4) != 0
        reason = f"n={len(self.history)}:{digest.hex()}"
        return Decision(emit=emit, reason=reason)

    def learn(self, notification_id: int, label: str, time: pd.Timestamp) -> None:
        self.history.append((notification_id, label, time.isoformat()))


def test_empty_notifications() -> None:
    notifications = _make_notifications([])
    matches = _make_matches([])
    events = _make_events([])

    result = replay(notifications, matches, events, AlwaysEmit())

    assert list(result.columns) == ["notification_id", "emitted", "reason"]
    assert len(result) == 0


def test_feedback_never_influences_own_notification() -> None:
    # Event ends before decision_time, so feedback arrives at max(decision_time, end) = decision_time.
    # It must NOT be delivered before the notification's own decide() call.
    events = _make_events([("e1", "rare", "2007-01-01 00:00:00", "2007-01-01 00:30:00")])
    notifications = _make_notifications([(0, 0, "2007-01-01 00:00:00", "2007-01-01 01:00:00")])
    matches = _make_matches([(0, "e1")])

    policy = RecordingPolicy()
    result = replay(notifications, matches, events, policy)

    assert result["notification_id"].tolist() == [0]
    assert result["emitted"].tolist() == [True]
    assert policy.events_log == [
        ("decide", 0, None, _ts("2007-01-01 01:00:00")),
        ("learn", 0, "normal", _ts("2007-01-01 01:00:00")),
    ]


def test_exact_time_tie_ordering_and_strict_feedback_delivery() -> None:
    # Notification 0 at 01:00 ends at 01:00 (feedback at 01:00).
    # Notification 1 also at 01:00 must NOT see notification 0's feedback at 01:00.
    # Notification 2 at 02:00 MUST see both feedbacks in notification_id order (0 then 1).
    # Also test ties in input order: pass notification 1 before 0, output must preserve input order.
    events = _make_events(
        [
            ("e0", "rare", "2007-01-01 00:10:00", "2007-01-01 01:00:00"),
            ("e1", "anomaly", "2007-01-01 00:20:00", "2007-01-01 01:00:00"),
            ("e2", "rare", "2007-01-01 01:30:00", "2007-01-01 02:30:00"),
        ]
    )
    notifications = _make_notifications(
        [
            (1, 1, "2007-01-01 00:50:00", "2007-01-01 01:00:00"),
            (0, 0, "2007-01-01 00:50:00", "2007-01-01 01:00:00"),
            (2, 2, "2007-01-01 01:50:00", "2007-01-01 02:00:00"),
        ]
    )
    matches = _make_matches([(0, "e0"), (1, "e1"), (2, "e2")])

    policy = RecordingPolicy()
    result = replay(notifications, matches, events, policy)

    # Output order matches input `notifications` order: [1, 0, 2]
    assert result["notification_id"].tolist() == [1, 0, 2]
    assert result["emitted"].tolist() == [True, True, True]

    # Chronological processing:
    # 01:00: decide(0), decide(1) (neither sees the other's 01:00 feedback)
    # before 02:00: learn(0, normal, 01:00), learn(1, anomaly, 01:00)
    # 02:00: decide(2)
    # after 02:00: learn(2, normal, 02:30)
    assert policy.events_log == [
        ("decide", 0, None, _ts("2007-01-01 01:00:00")),
        ("decide", 1, None, _ts("2007-01-01 01:00:00")),
        ("learn", 0, "normal", _ts("2007-01-01 01:00:00")),
        ("learn", 1, "anomaly", _ts("2007-01-01 01:00:00")),
        ("decide", 2, None, _ts("2007-01-01 02:00:00")),
        ("learn", 2, "normal", _ts("2007-01-01 02:30:00")),
    ]


def test_suppressed_notification_receives_no_feedback() -> None:
    events = _make_events(
        [
            ("e0", "anomaly", "2007-01-01 00:00:00", "2007-01-01 00:30:00"),
            ("e1", "rare", "2007-01-01 02:00:00", "2007-01-01 02:30:00"),
        ]
    )
    notifications = _make_notifications(
        [
            (0, 0, "2007-01-01 00:00:00", "2007-01-01 01:00:00"),
            (1, 1, "2007-01-01 02:00:00", "2007-01-01 03:00:00"),
        ]
    )
    matches = _make_matches([(0, "e0"), (1, "e1")])

    policy = RecordingPolicy(emit_map={0: Decision(emit=False, reason="silenced")})
    result = replay(notifications, matches, events, policy)

    assert result["emitted"].tolist() == [False, True]
    assert result["reason"].tolist() == ["silenced", None]
    assert policy.learned == [(1, "normal", _ts("2007-01-01 03:00:00"))]


def test_anomaly_and_rare_together_gives_anomaly_at_max_end() -> None:
    # Anomaly ends at 02:00, rare ends at 04:00, decision_time is 01:00.
    # Label must be "anomaly", arrival time max(01:00, 02:00, 04:00) = 04:00.
    events = _make_events(
        [
            ("e_anom", "anomaly", "2007-01-01 00:00:00", "2007-01-01 02:00:00"),
            ("e_rare", "rare", "2007-01-01 00:30:00", "2007-01-01 04:00:00"),
        ]
    )
    notifications = _make_notifications(
        [
            (0, 0, "2007-01-01 00:00:00", "2007-01-01 01:00:00"),
            (1, 1, "2007-01-01 03:00:00", "2007-01-01 04:00:00"),
            (2, 2, "2007-01-01 04:00:00", "2007-01-01 04:00:01"),
        ]
    )
    matches = _make_matches([(0, "e_anom"), (0, "e_rare")])

    policy = RecordingPolicy()
    replay(notifications, matches, events, policy)

    assert policy.events_log == [
        ("decide", 0, None, _ts("2007-01-01 01:00:00")),
        ("decide", 1, None, _ts("2007-01-01 04:00:00")),
        ("learn", 0, "anomaly", _ts("2007-01-01 04:00:00")),
        ("decide", 2, None, _ts("2007-01-01 04:00:01")),
    ]


def test_gap_invalid_and_unannotated_feedback_rules() -> None:
    events = _make_events(
        [
            ("e_gap", "gap", "2007-01-01 00:00:00", "2007-01-01 00:30:00"),
            ("e_inv", "invalid", "2007-01-01 01:00:00", "2007-01-01 01:30:00"),
        ]
    )
    notifications = _make_notifications(
        [
            (0, 0, "2007-01-01 00:00:00", "2007-01-01 01:00:00"),  # gap only
            (1, 1, "2007-01-01 01:00:00", "2007-01-01 02:00:00"),  # invalid only
            (2, 2, "2007-01-01 02:00:00", "2007-01-01 03:00:00"),  # unannotated
        ]
    )
    matches = _make_matches([(0, "e_gap"), (1, "e_inv")])

    p_default = RecordingPolicy()
    replay(notifications, matches, events, p_default, unannotated_is_normal=False)
    assert p_default.learned == []

    p_unannotated = RecordingPolicy()
    replay(notifications, matches, events, p_unannotated, unannotated_is_normal=True)
    # Only notification 2 (unannotated) receives normal feedback at its decision_time;
    # gap and invalid still receive no feedback.
    assert p_unannotated.learned == [(2, "normal", _ts("2007-01-01 03:00:00"))]


def test_instantaneous_event_counts() -> None:
    events = _make_events([("e0", "anomaly", "2007-01-01 01:00:00", "2007-01-01 01:00:00")])
    notifications = _make_notifications([(0, 0, "2007-01-01 01:00:00", "2007-01-01 01:00:00")])
    matches = _make_matches([(0, "e0")])

    policy = RecordingPolicy()
    replay(notifications, matches, events, policy)
    assert policy.learned == [(0, "anomaly", _ts("2007-01-01 01:00:00"))]


def test_cooldown_measures_from_last_emitted_and_exact_boundary() -> None:
    # duration = 1h
    # n0 at 00:00 -> emit (last_emitted = 00:00)
    # n1 at 00:30 -> suppressed (00:30 - 00:00 = 30m < 1h; last_emitted stays 00:00)
    # n2 at 00:59:59 -> suppressed (< 1h; last_emitted stays 00:00)
    # n3 at 01:00:00 -> emit (01:00 - 00:00 == 1h -> emits! last_emitted = 01:00)
    # n4 at 01:30:00 -> suppressed (01:30 - 01:00 = 30m < 1h)
    # n5 at 02:00:00 -> emit (02:00 - 01:00 == 1h)
    notifications = _make_notifications(
        [
            (0, 0, "2007-01-01 00:00:00", "2007-01-01 00:00:00"),
            (1, 1, "2007-01-01 00:30:00", "2007-01-01 00:30:00"),
            (2, 2, "2007-01-01 00:59:59", "2007-01-01 00:59:59"),
            (3, 3, "2007-01-01 01:00:00", "2007-01-01 01:00:00"),
            (4, 4, "2007-01-01 01:30:00", "2007-01-01 01:30:00"),
            (5, 5, "2007-01-01 02:00:00", "2007-01-01 02:00:00"),
        ]
    )
    events = _make_events([])
    matches = _make_matches([])

    result = replay(notifications, matches, events, Cooldown(pd.Timedelta(hours=1)))
    assert result["emitted"].tolist() == [True, False, False, True, False, True]
    assert result["reason"].iloc[0] is None
    assert result["reason"].iloc[1] is not None
    assert result["reason"].iloc[3] is None


def test_cooldown_negative_duration_raises() -> None:
    with pytest.raises(ValueError, match="duration"):
        Cooldown(pd.Timedelta(seconds=-1))


def test_cooldown_zero_duration_always_emits() -> None:
    notifications = _make_notifications(
        [
            (0, 0, "2007-01-01 00:00:00", "2007-01-01 00:00:00"),
            (1, 1, "2007-01-01 00:00:00", "2007-01-01 00:00:00"),
        ]
    )
    result = replay(notifications, _make_matches([]), _make_events([]), Cooldown(pd.Timedelta(0)))
    assert result["emitted"].tolist() == [True, True]


@pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
def test_non_nanosecond_datetime_resolutions(unit: str) -> None:
    events = _make_events([("e0", "rare", "2007-01-01 00:00:00", "2007-01-01 01:00:00")])
    notifications = _make_notifications(
        [
            (0, 0, "2007-01-01 00:00:00", "2007-01-01 01:00:00"),
            (1, 1, "2007-01-01 01:00:00", "2007-01-01 02:00:00"),
        ]
    )
    events["start"] = events["start"].astype(f"datetime64[{unit}]")
    events["end"] = events["end"].astype(f"datetime64[{unit}]")
    notifications["window_start"] = notifications["window_start"].astype(f"datetime64[{unit}]")
    notifications["decision_time"] = notifications["decision_time"].astype(f"datetime64[{unit}]")
    matches = _make_matches([(0, "e0")])

    policy = RecordingPolicy()
    result = replay(notifications, matches, events, policy)
    assert result["emitted"].tolist() == [True, True]
    assert policy.events_log == [
        ("decide", 0, None, _ts("2007-01-01 01:00:00")),
        ("learn", 0, "normal", _ts("2007-01-01 01:00:00")),
        ("decide", 1, None, _ts("2007-01-01 02:00:00")),
    ]


def test_unknown_category_and_missing_event_id_raise() -> None:
    notifications = _make_notifications([(0, 0, "2007-01-01 00:00:00", "2007-01-01 01:00:00")])
    bad_events = _make_events([("e0", "mystery_cat", "2007-01-01 00:00:00", "2007-01-01 01:00:00")])
    matches = _make_matches([(0, "e0")])

    with pytest.raises(ValueError, match="mystery_cat"):
        replay(notifications, matches, bad_events, AlwaysEmit())

    good_events = _make_events([("e0", "rare", "2007-01-01 00:00:00", "2007-01-01 01:00:00")])
    bad_matches = _make_matches([(0, "missing_evt_99")])
    with pytest.raises(ValueError, match="missing_evt_99"):
        replay(notifications, bad_matches, good_events, AlwaysEmit())


def test_inputs_not_mutated() -> None:
    events = _make_events([("e0", "rare", "2007-01-01 00:00:00", "2007-01-01 01:00:00")])
    notifications = _make_notifications(
        [
            (1, 1, "2007-01-01 02:00:00", "2007-01-01 03:00:00"),
            (0, 0, "2007-01-01 00:00:00", "2007-01-01 01:00:00"),
        ]
    )
    matches = _make_matches([(0, "e0")])

    events_orig = events.copy(deep=True)
    notifications_orig = notifications.copy(deep=True)
    matches_orig = matches.copy(deep=True)

    replay(notifications, matches, events, AlwaysEmit())

    pd.testing.assert_frame_equal(events, events_orig)
    pd.testing.assert_frame_equal(notifications, notifications_orig)
    pd.testing.assert_frame_equal(matches, matches_orig)


def test_causality_property_250_random_cases() -> None:
    """Changing or adding events and notifications after t must not alter any decision at <= t."""
    rng = np.random.default_rng(20261226)
    base = pd.Timestamp("2007-01-01 00:00:00")
    categories = ["anomaly", "rare", "gap", "invalid"]

    for case in range(250):
        n_events = int(rng.integers(3, 15))
        n_notifs = int(rng.integers(4, 18))
        unannotated_is_normal = bool(rng.integers(0, 2))

        # Generate events (some instantaneous, some long)
        event_rows = []
        for i in range(n_events):
            start_min = int(rng.integers(0, 200))
            dur_min = int(rng.choice([0, 0, 5, 10, 20, 40, 80]))
            start_ts = base + pd.Timedelta(minutes=start_min)
            end_ts = start_ts + pd.Timedelta(minutes=dur_min)
            cat = str(rng.choice(categories, p=[0.35, 0.35, 0.15, 0.15]))
            event_rows.append(
                {
                    "event_id": f"e{i}",
                    "category": cat,
                    "event_class": "c0",
                    "subclass": "s0",
                    "start": start_ts,
                    "end": end_ts,
                    "split": "test",
                }
            )
        events = pd.DataFrame(event_rows)

        # Generate notifications (allow exact decision_time ties)
        notif_rows = []
        for i in range(n_notifs):
            # Sample from a coarser grid to guarantee frequent exact time ties
            dt_min = int(rng.integers(0, 40)) * 5
            ws_min = max(0, dt_min - int(rng.integers(0, 15)))
            notif_rows.append(
                {
                    "notification_id": i,
                    "episode_id": i,
                    "window_start": base + pd.Timedelta(minutes=ws_min),
                    "decision_time": base + pd.Timedelta(minutes=dt_min),
                }
            )
        notifications = pd.DataFrame(notif_rows)

        # Generate causal matches: only match notification to events starting <= decision_time
        match_rows = []
        for nr in notif_rows:
            eligible = [er["event_id"] for er in event_rows if er["start"] <= nr["decision_time"]]
            if eligible and rng.random() < 0.75:
                k = int(rng.integers(1, min(3, len(eligible)) + 1))
                chosen = rng.choice(eligible, size=k, replace=False)
                for eid in chosen:
                    match_rows.append(
                        {"notification_id": nr["notification_id"], "event_id": str(eid)}
                    )
        matches = pd.DataFrame(match_rows) if match_rows else _make_matches([])

        # Pick cutoff t from existing notification decision_times
        cutoff_t = pd.Timestamp(rng.choice(notifications["decision_time"].to_numpy()))

        res_orig = replay(
            notifications,
            matches,
            events,
            HistoryDependentPolicy(),
            unannotated_is_normal=unannotated_is_normal,
        )

        # Perturb everything strictly after t, AND perturb events whose end >= t
        # (their feedback arrives at >= t, so it must not leak to any decision at <= t).
        events_pert = events.copy()
        for idx in range(len(events_pert)):
            if events_pert.at[idx, "end"] >= cutoff_t:
                # Flip category and optionally extend end further into the future
                old_cat = events_pert.at[idx, "category"]
                events_pert.at[idx, "category"] = "anomaly" if old_cat != "anomaly" else "rare"
                extra = int(rng.choice([0, 0, 15, 60]))
                events_pert.at[idx, "end"] = events_pert.at[idx, "end"] + pd.Timedelta(
                    minutes=extra
                )

        # Add brand new future events starting after t
        extra_events = []
        for j in range(3):
            s = cutoff_t + pd.Timedelta(minutes=int(rng.integers(1, 50)))
            e = s + pd.Timedelta(minutes=int(rng.integers(0, 30)))
            extra_events.append(
                {
                    "event_id": f"future_e{j}",
                    "category": str(rng.choice(["anomaly", "rare"])),
                    "event_class": "c0",
                    "subclass": "s0",
                    "start": s,
                    "end": e,
                    "split": "test",
                }
            )
        events_pert = pd.concat([events_pert, pd.DataFrame(extra_events)], ignore_index=True)

        # Keep all notifications with decision_time <= t; drop/replace those > t
        notifs_le = notifications[notifications["decision_time"] <= cutoff_t].copy()
        next_nid = int(notifications["notification_id"].max()) + 1
        future_notifs = []
        future_matches = []
        for j in range(int(rng.integers(1, 6))):
            dt = cutoff_t + pd.Timedelta(minutes=int(rng.integers(1, 60)))
            nid = next_nid + j
            future_notifs.append(
                {
                    "notification_id": nid,
                    "episode_id": nid,
                    "window_start": dt,
                    "decision_time": dt,
                }
            )
            future_matches.append({"notification_id": nid, "event_id": f"future_e{j % 3}"})

        notifs_pert = pd.concat([notifs_le, pd.DataFrame(future_notifs)], ignore_index=True)
        kept_nids = set(notifs_le["notification_id"].tolist())
        matches_le = matches[matches["notification_id"].isin(kept_nids)].copy()
        matches_pert = pd.concat([matches_le, pd.DataFrame(future_matches)], ignore_index=True)

        res_pert = replay(
            notifs_pert,
            matches_pert,
            events_pert,
            HistoryDependentPolicy(),
            unannotated_is_normal=unannotated_is_normal,
        )

        # Compare all decisions at decision_time <= cutoff_t
        le_nids = notifications.loc[
            notifications["decision_time"] <= cutoff_t, "notification_id"
        ].tolist()
        orig_le = res_orig[res_orig["notification_id"].isin(le_nids)].reset_index(drop=True)
        pert_le = res_pert[res_pert["notification_id"].isin(le_nids)].reset_index(drop=True)

        pd.testing.assert_frame_equal(
            orig_le,
            pert_le,
            obj=f"Causality violation in case {case} at cutoff {cutoff_t}",
        )
