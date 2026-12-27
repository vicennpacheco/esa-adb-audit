"""Independent review tests for operator memory, episodes, replay, and evaluation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from esa_audit.episodes import build_notifications
from esa_audit.experiment import Config, event_examples, run_window
from esa_audit.manifest import Manifest
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import replay
from esa_audit.selection import choose, temporal_windows

HOUR = pd.Timedelta("1h")
MIN = pd.Timedelta("1min")
TICK = pd.Timedelta("1us")

EVENT_COLUMNS = ["event_id", "category", "event_class", "subclass", "start", "end", "split"]
SELECTION_COLUMNS = [
    "config_id",
    "detector",
    "window",
    "alerted_anomalies",
    "lost_anomalies",
    "alerted_known_rares",
    "known_rares",
    "silenced_notifications",
]
BASE_CONFIG = Config(
    gap=0 * HOUR,
    wait=HOUR,
    max_duration=5 * HOUR,
    window=HOUR,
    reference=HOUR,
    threshold=0.1,
    contrast=True,
)


def _manifest(rows: list[tuple[object, ...]]) -> Manifest:
    events = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    return Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))


def _decided_prefix(
    active: pd.DataFrame,
    grid: pd.DataFrame,
    manifest: Manifest,
    config: Config,
    *,
    win_start: pd.Timestamp,
    win_end: pd.Timestamp,
    t_cut: pd.Timestamp,
    examples: list[Example],
    scale: pd.Series,
) -> pd.DataFrame:
    res = run_window(
        active,
        grid,
        manifest,
        config,
        start=win_start,
        end=win_end,
        examples=examples,
        scale=scale,
        test_start=win_end,
    )
    clipped = active[active.start < win_end].copy()
    clipped["end"] = clipped.end.clip(upper=win_end - TICK)
    notes = build_notifications(
        clipped, gap=config.gap, wait=config.wait, max_duration=config.max_duration
    )
    notes = notes[notes.decision_time.between(win_start, win_end, inclusive="left")]
    merged = notes[["notification_id", "window_start", "decision_time"]].merge(
        res.decisions, on="notification_id"
    )
    return merged[merged.decision_time <= t_cut][
        ["window_start", "decision_time", "emitted", "reason"]
    ].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Fixed findings (passing regression tests)
# ---------------------------------------------------------------------------


def test_event_examples_ignores_unconfirmed_ongoing_anomaly() -> None:
    times = pd.date_range("2000-01-01", periods=14, freq=HOUR)
    grid = pd.DataFrame({"x": 0.0}, index=times, dtype="float32")
    grid.loc[times[[2, 7]], "x"] = 1.0
    scale = pd.Series({"x": 1.0})
    active = pd.DataFrame({"start": [times[6]], "end": [times[7] - TICK]})

    def run_with_ongoing(category: str) -> tuple[list[str], list[bool]]:
        manifest = _manifest(
            [
                ("r_done", "rare", "A", "s", times[2], times[4], "train"),
                ("u_ongoing", category, "B", "s", times[3], times[10], "train"),
                ("r_repeat", "rare", "A", "s", times[6], times[7], "train"),
            ]
        )
        examples = event_examples(
            manifest,
            grid,
            before=times[6],
            offsets=[0 * HOUR],
            window=HOUR,
            reference=HOUR,
            scale=scale,
        )
        result = run_window(
            active,
            grid,
            manifest,
            BASE_CONFIG,
            start=times[6],
            end=times[12],
            examples=examples,
            scale=scale,
            test_start=times[12],
        )
        return [e.key for e in examples], result.decisions["emitted"].tolist()

    ex_rare, dec_rare = run_with_ongoing("rare")
    ex_anom, dec_anom = run_with_ongoing("anomaly")
    assert ex_rare == ex_anom == ["r_done@0h"]
    assert dec_rare == dec_anom == [False]


def test_nearest_memory_rejects_unknown_feedback_label() -> None:
    vec = np.array([1.0, 2.0])
    with pytest.raises(ValueError, match="rare"):
        NearestMemory(
            {0: vec},
            threshold=0.5,
            contrast=True,
            examples=[Example("r1", vec, "rare")],  # type: ignore[arg-type]
        )
    policy = NearestMemory({0: vec}, threshold=0.5, contrast=True)
    with pytest.raises(ValueError, match="rare"):
        policy.learn(0, "rare", pd.Timestamp("2000-01-01"))  # type: ignore[arg-type]


def test_choose_rejects_mismatched_alerted_anomalies() -> None:
    results = pd.DataFrame(
        [("working", "std", 1, 20, 2, 6, 20, 16), ("blind", "std", 1, 1, 0, 1, 20, 0)],
        columns=SELECTION_COLUMNS,
    )
    with pytest.raises(ValueError, match="gap, wait, and max_duration"):
        choose(results, max_lost_fraction=0.1)


@pytest.mark.parametrize("limit", [-0.1, 10.0, float("nan")])
def test_choose_rejects_out_of_range_max_lost_fraction(limit: float) -> None:
    results = pd.DataFrame(
        [("safe", "std", 1, 20, 0, 10, 20, 10), ("silences_all", "std", 1, 20, 20, 0, 20, 40)],
        columns=SELECTION_COLUMNS,
    )
    with pytest.raises(ValueError, match="max_lost_fraction"):
        choose(results, max_lost_fraction=limit)


def test_temporal_windows_rejects_nat_test_start() -> None:
    with pytest.raises(ValueError, match="Boundar"):
        temporal_windows(
            [pd.Timestamp("2025-01-01"), pd.Timestamp("2030-01-01")],
            test_start=pd.NaT,
        )


# ---------------------------------------------------------------------------
# Remaining findings kept as strict xfail (protected files or known limitation)
# ---------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason=(
        "episodes.build_notifications uses bisect_left on span ends: a future span "
        "within `gap` retroactively creates a past notification at w_start + max_duration"
    ),
)
def test_future_alarm_retroactively_creates_past_notification_in_run_window() -> None:
    times = pd.date_range("2000-01-01", periods=12, freq=HOUR)
    grid = pd.DataFrame({"x": 0.0}, index=times, dtype="float32")
    grid.loc[times[[4, 6]], "x"] = 1.0
    scale = pd.Series({"x": 1.0})
    manifest = _manifest(
        [
            ("r_touch", "rare", "A", "s", times[3], times[3], "train"),
            ("r_future", "rare", "A", "s", times[5], times[6], "train"),
        ]
    )
    config = Config(
        gap=3 * HOUR,
        wait=HOUR,
        max_duration=2 * HOUR,
        window=HOUR,
        reference=HOUR,
        threshold=0.1,
        contrast=True,
    )
    past_only = pd.DataFrame({"start": [times[1]], "end": [times[3]]})
    with_future = pd.DataFrame({"start": [times[1], times[5]], "end": [times[3], times[6]]})

    orig = _decided_prefix(
        past_only,
        grid,
        manifest,
        config,
        win_start=times[0],
        win_end=times[10],
        t_cut=times[4],
        examples=[],
        scale=scale,
    )
    pert = _decided_prefix(
        with_future,
        grid,
        manifest,
        config,
        win_start=times[0],
        win_end=times[10],
        t_cut=times[4],
        examples=[],
        scale=scale,
    )
    pd.testing.assert_frame_equal(orig, pert)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "episodes.build_notifications with wait=0 decides at w_start + max_duration "
        "by peeking whether the active span continues strictly past that instant"
    ),
)
def test_zero_wait_peeks_past_max_duration_at_exact_boundary() -> None:
    t0, t1 = pd.Timestamp("2000-01-01 01:00:00"), pd.Timestamp("2000-01-01 03:00:00")
    n_exact = build_notifications(
        pd.DataFrame({"start": [t0], "end": [t1]}),
        gap=HOUR,
        wait=pd.Timedelta(0),
        max_duration=2 * HOUR,
    )
    n_ext = build_notifications(
        pd.DataFrame({"start": [t0], "end": [t1 + pd.Timedelta("1s")]}),
        gap=HOUR,
        wait=pd.Timedelta(0),
        max_duration=2 * HOUR,
    )
    pd.testing.assert_frame_equal(
        n_exact[n_exact.decision_time <= t1].reset_index(drop=True),
        n_ext[n_ext.decision_time <= t1].reset_index(drop=True),
    )


@pytest.mark.xfail(
    strict=True,
    reason=(
        "replay.replay accepts NaT in events['end'] and silently falls back to "
        "delivering operator feedback immediately at decision_time"
    ),
)
def test_replay_rejects_nat_event_end() -> None:
    events = pd.DataFrame({"event_id": ["e1"], "category": ["rare"], "end": [pd.NaT]})
    notifications = pd.DataFrame(
        {
            "notification_id": [0, 1],
            "decision_time": [pd.Timestamp("2005-01-01 01:00"), pd.Timestamp("2005-01-01 02:00")],
        }
    )
    matches = pd.DataFrame({"notification_id": [0], "event_id": ["e1"]})
    policy = NearestMemory({0: np.array([1.0]), 1: np.array([1.0])}, threshold=0.1, contrast=True)
    with pytest.raises(ValueError, match="NaT"):
        replay(notifications, matches, events, policy)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Known limitation to measure in training: silencing a boundary anomaly in "
        "[end - wait, end) yields 0 lost_anomalies in both consecutive windows"
    ),
)
def test_silenced_boundary_anomaly_is_counted_across_consecutive_windows() -> None:
    times = pd.date_range("2000-01-01", periods=24, freq=HOUR)
    grid = pd.DataFrame({"x": 0.0}, index=times, dtype="float32")
    grid.loc[times[[2, 12]], "x"] = 1.0
    scale = pd.Series({"x": 1.0})
    manifest = _manifest(
        [
            ("r_hist", "rare", "A", "s", times[2], times[2], "train"),
            ("a_edge", "anomaly", "A", "s", times[11] + 30 * MIN, times[12] + 30 * MIN, "train"),
        ]
    )
    active = pd.DataFrame({"start": [times[11] + 30 * MIN], "end": [times[12] + 30 * MIN - TICK]})
    w1 = run_window(
        active,
        grid,
        manifest,
        BASE_CONFIG,
        start=times[4],
        end=times[12],
        examples=event_examples(
            manifest,
            grid,
            before=times[4],
            offsets=[0 * HOUR],
            window=HOUR,
            reference=HOUR,
            scale=scale,
        ),
        scale=scale,
        test_start=times[20],
    )
    w2 = run_window(
        active,
        grid,
        manifest,
        BASE_CONFIG,
        start=times[12],
        end=times[20],
        examples=event_examples(
            manifest,
            grid,
            before=times[12],
            offsets=[0 * HOUR],
            window=HOUR,
            reference=HOUR,
            scale=scale,
        ),
        scale=scale,
        test_start=times[20],
    )
    assert w2.decisions["emitted"].tolist() == [False]
    assert (w1.comparison.lost_anomaly_ids | w2.comparison.lost_anomaly_ids) == {"a_edge"}


# ---------------------------------------------------------------------------
# End-to-end randomized causality test
# ---------------------------------------------------------------------------


def test_run_window_end_to_end_causality_randomized() -> None:
    """Changing future telemetry, activity, and labels after t must not alter past decisions.

    Uses flags_to_active-style spans (ending at -1us) so the pending episodes.bisect_left
    bug is not triggered; event_examples receives the full manifest directly.
    """
    rng = np.random.default_rng(20261227)
    base = pd.Timestamp("2005-01-01")
    times = pd.date_range(base, periods=90, freq=MIN)
    scale = pd.Series({"c1": 1.0, "c2": 2.0})
    win_start, win_end = base + 25 * MIN, base + 75 * MIN

    for case in range(40):
        grid = pd.DataFrame(
            {
                "c1": rng.normal(0.0, 1.0, size=len(times)).astype("float32"),
                "c2": rng.normal(0.0, 2.0, size=len(times)).astype("float32"),
            },
            index=times,
        )
        act_rows = [
            (base + s * MIN, base + min(89, s + d) * MIN - TICK)
            for s, d in zip(
                rng.integers(0, 80, size=int(rng.integers(1, 10))),
                rng.choice([1, 2, 5, 10, 15], size=10),
                strict=False,
            )
        ]
        active = pd.DataFrame(act_rows, columns=["start", "end"])

        ev_rows, iv_rows = [], []
        for i in range(int(rng.integers(2, 10))):
            cat = str(rng.choice(["anomaly", "rare", "gap", "invalid"], p=[0.35, 0.4, 0.15, 0.1]))
            cls = str(rng.choice(["C1", "C2"]))
            starts, ends = [], []
            for _ in range(int(rng.integers(1, 3))):
                s_t = base + int(rng.integers(0, 80)) * MIN
                e_t = min(times[-1], s_t + int(rng.choice([0, 2, 8, 20])) * MIN)
                iv_rows.append((f"e{i}", str(rng.choice(["c1", "c2"])), s_t, e_t))
                starts.append(s_t)
                ends.append(e_t)
            ev_rows.append((f"e{i}", cat, cls, "sub", min(starts), max(ends), "train"))
        events = pd.DataFrame(ev_rows, columns=EVENT_COLUMNS)
        intervals = pd.DataFrame(iv_rows, columns=["event_id", "channel", "start", "end"])
        manifest = Manifest(events, intervals)

        wait = int(rng.choice([1, 3, 5])) * MIN
        config = Config(
            gap=int(rng.choice([0, 2, 10])) * MIN,
            wait=wait,
            max_duration=wait + int(rng.choice([3, 7, 12])) * MIN,
            window=5 * MIN,
            reference=5 * MIN,
            threshold=float(rng.choice([0.5, 2.0, 5.0])),
            contrast=bool(rng.integers(0, 2)),
        )
        t_cut = base + int(rng.integers(30, 70)) * MIN

        ex1 = event_examples(
            manifest,
            grid,
            before=win_start,
            offsets=[0 * MIN, 2 * MIN],
            window=config.window,
            reference=config.reference,
            scale=scale,
        )
        orig = _decided_prefix(
            active,
            grid,
            manifest,
            config,
            win_start=win_start,
            win_end=win_end,
            t_cut=t_cut,
            examples=ex1,
            scale=scale,
        )

        grid_fut = grid.copy()
        grid_fut.loc[grid_fut.index > t_cut, :] = -500.0
        act_fut = active[active.start <= t_cut].copy()
        act_fut.loc[act_fut.end > t_cut, "end"] += 10 * MIN
        act_fut = pd.concat(
            [
                act_fut,
                pd.DataFrame(
                    {
                        "start": [t_cut + 2 * MIN, t_cut + 5 * MIN],
                        "end": [t_cut + 4 * MIN - TICK, t_cut + 12 * MIN - TICK],
                    }
                ),
            ],
            ignore_index=True,
        )
        ev_fut = events[events.start <= t_cut].copy()
        iv_fut = intervals[
            intervals.event_id.isin(ev_fut.event_id) & (intervals.start <= t_cut)
        ].copy()
        for idx in ev_fut.index:
            if ev_fut.at[idx, "end"] >= t_cut:
                ev_fut.at[idx, "category"] = (
                    "anomaly" if ev_fut.at[idx, "category"] != "anomaly" else "rare"
                )
                ev_fut.at[idx, "end"] += 10 * MIN
                eid = ev_fut.at[idx, "event_id"]
                iv_fut.loc[(iv_fut.event_id == eid) & (iv_fut.end >= t_cut), "end"] += 10 * MIN
        man_fut = Manifest(
            pd.concat(
                [
                    ev_fut,
                    pd.DataFrame(
                        [("e_fut", "anomaly", "C1", "sub", t_cut + MIN, t_cut + 5 * MIN, "train")],
                        columns=EVENT_COLUMNS,
                    ),
                ],
                ignore_index=True,
            ),
            pd.concat(
                [
                    iv_fut,
                    pd.DataFrame(
                        [("e_fut", "c1", t_cut + MIN, t_cut + 5 * MIN)],
                        columns=intervals.columns,
                    ),
                ],
                ignore_index=True,
            ),
        )
        ex2 = event_examples(
            man_fut,
            grid_fut,
            before=win_start,
            offsets=[0 * MIN, 2 * MIN],
            window=config.window,
            reference=config.reference,
            scale=scale,
        )
        pert = _decided_prefix(
            act_fut,
            grid_fut,
            man_fut,
            config,
            win_start=win_start,
            win_end=win_end,
            t_cut=t_cut,
            examples=ex2,
            scale=scale,
        )
        pd.testing.assert_frame_equal(orig, pert, obj=f"Causality failure in case {case}")
