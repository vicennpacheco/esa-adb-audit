import numpy as np
import pandas as pd
import pytest

from esa_audit.episodes import build_notifications, match_notifications, merge_intervals


def _dt_col(values: list[str], unit: str = "us") -> pd.Series:
    return pd.Series(pd.to_datetime(values, format="ISO8601").astype(f"datetime64[{unit}]"))


def _active(spans: list[tuple[str, str]], unit: str = "us") -> pd.DataFrame:
    if not spans:
        return pd.DataFrame(
            {
                "start": pd.Series(dtype=f"datetime64[{unit}]"),
                "end": pd.Series(dtype=f"datetime64[{unit}]"),
            }
        )
    return pd.DataFrame(
        {
            "start": _dt_col([s for s, _ in spans], unit),
            "end": _dt_col([e for _, e in spans], unit),
        }
    )


def _intervals(rows: list[tuple[str, str, str, str]], unit: str = "us") -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(
            {
                "event_id": pd.Series(dtype="str"),
                "channel": pd.Series(dtype="str"),
                "start": pd.Series(dtype=f"datetime64[{unit}]"),
                "end": pd.Series(dtype=f"datetime64[{unit}]"),
            }
        )
    return pd.DataFrame(
        {
            "event_id": [r[0] for r in rows],
            "channel": [r[1] for r in rows],
            "start": _dt_col([r[2] for r in rows], unit),
            "end": _dt_col([r[3] for r in rows], unit),
        }
    )


class TestMergeIntervals:
    def test_empty_input(self) -> None:
        empty = _active([])
        result = merge_intervals(empty)
        assert list(result.columns) == ["start", "end"]
        assert result.empty

    def test_unsorted_overlapping_and_touching(self) -> None:
        df = _active(
            [
                ("2007-01-01 03:00", "2007-01-01 04:00"),
                ("2007-01-01 00:00", "2007-01-01 01:00"),
                ("2007-01-01 01:00", "2007-01-01 02:00"),  # touches previous
                ("2007-01-01 00:30", "2007-01-01 00:45"),  # contained
                ("2007-01-01 03:30", "2007-01-01 05:00"),  # overlaps 03:00-04:00
            ]
        )
        original = df.copy(deep=True)

        result = merge_intervals(df)

        expected = _active(
            [
                ("2007-01-01 00:00", "2007-01-01 02:00"),
                ("2007-01-01 03:00", "2007-01-01 05:00"),
            ]
        )
        pd.testing.assert_frame_equal(result, expected)
        pd.testing.assert_frame_equal(df, original)

    def test_single_instant_intervals(self) -> None:
        df = _active(
            [
                ("2007-01-01 02:00", "2007-01-01 02:00"),
                ("2007-01-01 01:00", "2007-01-01 01:00"),
                ("2007-01-01 01:00", "2007-01-01 01:00"),
                ("2007-01-01 00:00", "2007-01-01 01:00"),
            ]
        )
        result = merge_intervals(df)
        expected = _active(
            [
                ("2007-01-01 00:00", "2007-01-01 01:00"),
                ("2007-01-01 02:00", "2007-01-01 02:00"),
            ]
        )
        pd.testing.assert_frame_equal(result, expected)

    @pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
    def test_non_nanosecond_resolutions(self, unit: str) -> None:
        df = _active(
            [
                ("2007-01-01 00:10", "2007-01-01 00:20"),
                ("2007-01-01 00:00", "2007-01-01 00:10"),
            ],
            unit=unit,
        )
        result = merge_intervals(df)
        expected = _active([("2007-01-01 00:00", "2007-01-01 00:20")], unit=unit)
        pd.testing.assert_frame_equal(result, expected)

    def test_invalid_interval_raises(self) -> None:
        df = _active([("2007-01-01 02:00", "2007-01-01 01:00")])
        with pytest.raises(ValueError, match="start"):
            merge_intervals(df)


class TestBuildNotifications:
    @pytest.mark.parametrize(
        ("gap", "wait", "max_duration"),
        [
            (pd.Timedelta("-1s"), pd.Timedelta("0s"), pd.Timedelta("1h")),
            (pd.Timedelta("0s"), pd.Timedelta("-1s"), pd.Timedelta("1h")),
            (pd.Timedelta("0s"), pd.Timedelta("1h"), pd.Timedelta("1h")),
            (pd.Timedelta("0s"), pd.Timedelta("2h"), pd.Timedelta("1h")),
        ],
    )
    def test_invalid_parameters_raise(
        self, gap: pd.Timedelta, wait: pd.Timedelta, max_duration: pd.Timedelta
    ) -> None:
        with pytest.raises(ValueError):
            build_notifications(_active([]), gap=gap, wait=wait, max_duration=max_duration)

    def test_empty_input(self) -> None:
        result = build_notifications(
            _active([]),
            gap=pd.Timedelta("10min"),
            wait=pd.Timedelta("5min"),
            max_duration=pd.Timedelta("1h"),
        )
        assert list(result.columns) == [
            "notification_id",
            "episode_id",
            "window_start",
            "decision_time",
        ]
        assert result.empty

    def test_gap_exact_boundary(self) -> None:
        df = _active(
            [
                ("2007-01-01 00:00", "2007-01-01 00:10"),
                ("2007-01-01 00:20", "2007-01-01 00:30"),  # gap == 10min -> same episode
                ("2007-01-01 00:40:01", "2007-01-01 00:50"),  # gap == 10min 1s -> new episode
            ]
        )
        result = build_notifications(
            df,
            gap=pd.Timedelta("10min"),
            wait=pd.Timedelta("5min"),
            max_duration=pd.Timedelta("2h"),
        )
        expected = pd.DataFrame(
            {
                "notification_id": [0, 1],
                "episode_id": [0, 1],
                "window_start": _dt_col(["2007-01-01 00:00", "2007-01-01 00:40:01"]),
                "decision_time": _dt_col(["2007-01-01 00:05", "2007-01-01 00:45:01"]),
            }
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_episode_exact_max_duration_produces_single_notification(self) -> None:
        df = _active([("2007-01-01 00:00", "2007-01-01 02:00")])
        result = build_notifications(
            df,
            gap=pd.Timedelta("10min"),
            wait=pd.Timedelta("15min"),
            max_duration=pd.Timedelta("2h"),
        )
        expected = pd.DataFrame(
            {
                "notification_id": [0],
                "episode_id": [0],
                "window_start": pd.to_datetime(["2007-01-01 00:00"]).astype("datetime64[us]"),
                "decision_time": pd.to_datetime(["2007-01-01 00:15"]).astype("datetime64[us]"),
            }
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_episode_exceeding_max_duration_splits_in_active_and_gap(self) -> None:
        # Continuous span exceeding max_duration by 1 second -> second notification at 02:00
        # Followed by a merged gap where 04:00 falls inside the gap (02:00:01, 04:30)
        # -> third notification opens at 04:30 (next active instant)
        df = _active(
            [
                ("2007-01-01 00:00", "2007-01-01 02:00:01"),
                ("2007-01-01 04:30", "2007-01-01 05:00"),
            ]
        )
        result = build_notifications(
            df,
            gap=pd.Timedelta("3h"),
            wait=pd.Timedelta("10min"),
            max_duration=pd.Timedelta("2h"),
        )
        expected = pd.DataFrame(
            {
                "notification_id": [0, 1, 2],
                "episode_id": [0, 0, 0],
                "window_start": pd.to_datetime(
                    ["2007-01-01 00:00", "2007-01-01 02:00", "2007-01-01 04:30"]
                ).astype("datetime64[us]"),
                "decision_time": pd.to_datetime(
                    ["2007-01-01 00:10", "2007-01-01 02:10", "2007-01-01 04:40"]
                ).astype("datetime64[us]"),
            }
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_single_instant_alert_keeps_full_wait(self) -> None:
        df = _active([("2007-01-01 00:00", "2007-01-01 00:00")])
        result = build_notifications(
            df,
            gap=pd.Timedelta("10min"),
            wait=pd.Timedelta("5min"),
            max_duration=pd.Timedelta("1h"),
        )
        expected = pd.DataFrame(
            {
                "notification_id": [0],
                "episode_id": [0],
                "window_start": pd.to_datetime(["2007-01-01 00:00"]).astype("datetime64[us]"),
                "decision_time": pd.to_datetime(["2007-01-01 00:05"]).astype("datetime64[us]"),
            }
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_unsorted_input_does_not_mutate(self) -> None:
        df = _active(
            [
                ("2007-01-02 00:00", "2007-01-02 00:30"),
                ("2007-01-01 00:05", "2007-01-01 00:20"),
                ("2007-01-01 00:00", "2007-01-01 00:10"),
            ]
        )
        original = df.copy(deep=True)
        result = build_notifications(
            df,
            gap=pd.Timedelta("10min"),
            wait=pd.Timedelta("5min"),
            max_duration=pd.Timedelta("1h"),
        )
        expected = pd.DataFrame(
            {
                "notification_id": [0, 1],
                "episode_id": [0, 1],
                "window_start": _dt_col(["2007-01-01 00:00", "2007-01-02 00:00"]),
                "decision_time": _dt_col(["2007-01-01 00:05", "2007-01-02 00:05"]),
            }
        )
        pd.testing.assert_frame_equal(result, expected)
        pd.testing.assert_frame_equal(df, original)


class TestMatchNotifications:
    def test_two_day_alarm_does_not_match_next_day_anomaly_to_first_notification(self) -> None:
        active = _active([("2007-01-01 00:00", "2007-01-03 00:00")])
        notifications = build_notifications(
            active,
            gap=pd.Timedelta("1h"),
            wait=pd.Timedelta("30min"),
            max_duration=pd.Timedelta("24h"),
        )
        intervals = _intervals(
            [
                ("rare_1", "channel_41", "2007-01-01 00:00", "2007-01-01 02:00"),
                ("anom_1", "channel_42", "2007-01-02 00:10", "2007-01-02 01:00"),
            ]
        )

        matches = match_notifications(notifications, active, intervals)
        expected = pd.DataFrame({"notification_id": [0, 1], "event_id": ["rare_1", "anom_1"]})
        pd.testing.assert_frame_equal(matches, expected)

    def test_event_inside_merged_gap_never_matches(self) -> None:
        active = _active(
            [
                ("2007-01-01 00:00", "2007-01-01 00:05"),
                ("2007-01-01 00:25", "2007-01-01 00:35"),
            ]
        )
        notifications = build_notifications(
            active,
            gap=pd.Timedelta("30min"),
            wait=pd.Timedelta("30min"),
            max_duration=pd.Timedelta("2h"),
        )
        intervals = _intervals(
            [
                ("gap_event", "channel_41", "2007-01-01 00:10", "2007-01-01 00:20"),
            ]
        )

        matches = match_notifications(notifications, active, intervals)
        assert list(matches.columns) == ["notification_id", "event_id"]
        assert matches.empty

    def test_single_instant_event_and_single_instant_alert(self) -> None:
        active = _active(
            [
                ("2007-01-01 00:00", "2007-01-01 00:00"),
                ("2007-01-01 01:00", "2007-01-01 01:05"),
            ]
        )
        notifications = build_notifications(
            active,
            gap=pd.Timedelta("10min"),
            wait=pd.Timedelta("10min"),
            max_duration=pd.Timedelta("1h"),
        )
        intervals = _intervals(
            [
                ("hit_instant_alert", "ch1", "2007-01-01 00:00", "2007-01-01 00:05"),
                ("miss_after_instant", "ch1", "2007-01-01 00:01", "2007-01-01 00:05"),
                ("hit_instant_event", "ch1", "2007-01-01 01:05", "2007-01-01 01:05"),
                ("miss_instant_event", "ch1", "2007-01-01 01:06", "2007-01-01 01:06"),
            ]
        )

        matches = match_notifications(notifications, active, intervals)
        expected = pd.DataFrame(
            {
                "notification_id": [0, 1],
                "event_id": ["hit_instant_alert", "hit_instant_event"],
            }
        )
        pd.testing.assert_frame_equal(matches, expected)

    def test_deduplicates_multi_channel_event(self) -> None:
        active = _active([("2007-01-01 00:00", "2007-01-01 00:20")])
        notifications = build_notifications(
            active,
            gap=pd.Timedelta("10min"),
            wait=pd.Timedelta("10min"),
            max_duration=pd.Timedelta("1h"),
        )
        intervals = _intervals(
            [
                ("ev_1", "channel_41", "2007-01-01 00:00", "2007-01-01 00:05"),
                ("ev_1", "channel_42", "2007-01-01 00:03", "2007-01-01 00:08"),
                ("ev_1", "channel_43", "2007-01-01 00:05", "2007-01-01 00:10"),
            ]
        )

        matches = match_notifications(notifications, active, intervals)
        expected = pd.DataFrame({"notification_id": [0], "event_id": ["ev_1"]})
        pd.testing.assert_frame_equal(matches, expected)

    def test_empty_inputs_and_no_mutation(self) -> None:
        active = _active([("2007-01-01 00:00", "2007-01-01 00:10")])
        notifs = build_notifications(
            active,
            gap=pd.Timedelta("5min"),
            wait=pd.Timedelta("5min"),
            max_duration=pd.Timedelta("1h"),
        )
        intervals = _intervals([("ev_1", "ch1", "2007-01-01 00:00", "2007-01-01 00:05")])

        for n_df, a_df, i_df in [
            (notifs.iloc[0:0], active, intervals),
            (notifs, _active([]), intervals),
            (notifs, active, _intervals([])),
        ]:
            res = match_notifications(n_df, a_df, i_df)
            assert list(res.columns) == ["notification_id", "event_id"]
            assert res.empty

        n_orig, a_orig, i_orig = (
            notifs.copy(deep=True),
            active.copy(deep=True),
            intervals.copy(deep=True),
        )
        match_notifications(notifs, active, intervals)
        pd.testing.assert_frame_equal(notifs, n_orig)
        pd.testing.assert_frame_equal(active, a_orig)
        pd.testing.assert_frame_equal(intervals, i_orig)

    def test_mixed_datetime_resolutions(self) -> None:
        active = _active([("2007-01-01 00:00", "2007-01-01 00:10")], unit="s")
        notifications = build_notifications(
            active,
            gap=pd.Timedelta("5min"),
            wait=pd.Timedelta("5min"),
            max_duration=pd.Timedelta("1h"),
        )
        intervals = _intervals(
            [("ev_1", "ch1", "2007-01-01 00:04", "2007-01-01 00:06")],
            unit="ms",
        )
        matches = match_notifications(notifications, active, intervals)
        expected = pd.DataFrame({"notification_id": [0], "event_id": ["ev_1"]})
        pd.testing.assert_frame_equal(matches, expected)


def _brute_force_match(
    notifications: pd.DataFrame,
    active: pd.DataFrame,
    intervals: pd.DataFrame,
) -> set[tuple[int, str]]:
    """Simple triple-loop reference implementation for closed intervals."""
    pairs: set[tuple[int, str]] = set()
    active_rows = list(zip(active["start"], active["end"], strict=True))
    interval_rows = list(
        zip(intervals["event_id"], intervals["start"], intervals["end"], strict=True)
    )

    for nid, ws, dt in zip(
        notifications["notification_id"],
        notifications["window_start"],
        notifications["decision_time"],
        strict=True,
    ):
        for eid, istart, iend in interval_rows:
            if iend < ws or istart > dt:
                continue
            ov_s = max(ws, istart)
            ov_e = min(dt, iend)
            for astart, aend in active_rows:
                if astart <= ov_e and aend >= ov_s:
                    pairs.add((int(nid), str(eid)))
                    break
    return pairs


def test_match_notifications_property_against_brute_force() -> None:
    rng = np.random.default_rng(20261226)
    base = pd.Timestamp("2007-01-01").as_unit("s")

    for _ in range(100):
        n_active = int(rng.integers(0, 25))
        n_intervals = int(rng.integers(0, 20))
        n_events = max(1, int(rng.integers(1, 10)))

        a_starts = rng.integers(0, 200, size=n_active)
        a_lens = rng.integers(0, 30, size=n_active)  # includes 0 (single-instant)
        active = pd.DataFrame(
            {
                "start": base + pd.to_timedelta(a_starts, unit="s"),
                "end": base + pd.to_timedelta(a_starts + a_lens, unit="s"),
            }
        )

        i_starts = rng.integers(0, 220, size=n_intervals)
        i_lens = rng.integers(0, 40, size=n_intervals)  # includes 0 (single-instant)
        i_eids = [f"e_{int(x)}" for x in rng.integers(0, n_events, size=n_intervals)]
        i_chs = [f"ch_{int(x)}" for x in rng.integers(0, 4, size=n_intervals)]
        intervals = pd.DataFrame(
            {
                "event_id": pd.Series(i_eids, dtype="str"),
                "channel": pd.Series(i_chs, dtype="str"),
                "start": base + pd.to_timedelta(i_starts, unit="s"),
                "end": base + pd.to_timedelta(i_starts + i_lens, unit="s"),
            }
        )

        gap = pd.Timedelta(seconds=int(rng.integers(0, 25)))
        wait = pd.Timedelta(seconds=int(rng.integers(1, 25)))
        max_duration = wait + pd.Timedelta(seconds=int(rng.integers(1, 50)))

        notifications = build_notifications(
            active,
            gap=gap,
            wait=wait,
            max_duration=max_duration,
        )

        actual = match_notifications(notifications, active, intervals)
        expected_pairs = _brute_force_match(notifications, active, intervals)

        assert list(actual.columns) == ["notification_id", "event_id"]
        actual_pairs = list(
            zip(actual["notification_id"].tolist(), actual["event_id"].tolist(), strict=True)
        )
        assert len(actual_pairs) == len(set(actual_pairs)), "duplicate (notification_id, event_id)"
        assert set(actual_pairs) == expected_pairs
