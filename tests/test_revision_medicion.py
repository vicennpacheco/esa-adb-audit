"""Hostile independent review tests for measurement guardrails, causality, and controls.

All data used in this module is synthetic. Tests marked ``xfail(strict=True)`` demonstrate
real unfixed defects that produce silent false results or bypass test-split guardrails.
Passing tests document attacked surfaces that resisted.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import types
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from esa_audit import dilution, recovery, training
from esa_audit.controls import PerfectClassMemory, random_silence
from esa_audit.evaluation import Rate, Report
from esa_audit.experiment import Config, Window, event_examples, prepare_window, run_window
from esa_audit.grid import STEP
from esa_audit.manifest import TEST_START, Manifest
from esa_audit.protocol import authorize_run, check_period
from esa_audit.robustness import random_errors, run_robustness
from esa_audit.selection import NoEligibleConfiguration, choose, temporal_windows
from esa_audit.training import (
    Case,
    confirmed_before,
    judge,
    load_manifest,
    open_telemetry,
    perfect_class,
    usual_sizes,
    window_name,
)
from esa_audit.verdict import evaluate_verdict, random_silence_reports

REPO_ROOT = Path(__file__).resolve().parent.parent
SMED_SCRIPT = REPO_ROOT / "tools" / "smed" / "run_smed.py"

HOUR = pd.Timedelta("1h")
DAY = pd.Timedelta("1D")
MIN = pd.Timedelta("1min")
SEC = pd.Timedelta("1s")
TICK = pd.Timedelta("1us")

EVENT_COLUMNS = ["event_id", "category", "event_class", "subclass", "start", "end", "split"]
VALID_PROTOCOL = {
    "runs": [
        {"mission": "mission1", "subset": "full", "detector": "global_std"},
        {"mission": "mission2", "subset": "full", "detector": "smed"},
    ],
    "gap": "1h",
    "wait": "15min",
    "max_duration": "6h",
    "window": "1h",
    "reference": "24h",
    "threshold": 0.35,
    "contrast": True,
    "descriptor": "simple",
    "seed": 42,
    "random_repeats": 100,
}


def _load_run_smed() -> types.ModuleType:
    """Import tools/smed/run_smed.py, using a faithful tsadbench stub if uninstalled."""
    module_name = "_review_run_smed"
    if module_name in sys.modules:
        return sys.modules[module_name]

    spec = importlib.util.spec_from_file_location(module_name, SMED_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)

    if importlib.util.find_spec("tsadbench") is not None:
        spec.loader.exec_module(module)
        sys.modules[module_name] = module
        return module

    def _best_match(query: np.ndarray, reference: np.ndarray) -> tuple[float, int]:
        if np.isnan(query).any() or np.isnan(reference).any():
            return float("nan"), -1
        qlen = len(query)
        windows = np.lib.stride_tricks.sliding_window_view(reference, qlen)
        dists = np.linalg.norm(windows - query, axis=1)
        idx = int(np.argmin(dists))
        return float(dists[idx]), idx

    def _run_algorithm(
        values: np.ndarray,
        slide_length: int = 5,
        query_length: int = 100,
        reference_length: int = 750,
        threshold: float = np.inf,
        dist_fn=_best_match,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        n = len(values)
        num_windows = (n - query_length - reference_length - 1) // slide_length + 1
        if num_windows <= 0:
            raise ValueError(f"channel too short: {n}")
        labels = np.zeros(num_windows, dtype=np.int8)
        starts = np.empty(num_windows, dtype=np.int32)
        distances = np.empty(num_windows, dtype=np.float32)
        for j in range(num_windows):
            i = reference_length + j * slide_length
            starts[j] = i
            dist, _ = dist_fn(values[i : i + query_length], values[i - reference_length : i])
            distances[j] = dist
            labels[j] = 1 if dist > threshold else 0
        return labels, starts, distances

    stub_names = [
        "tsadbench",
        "tsadbench.detectors",
        "tsadbench.detectors.smed",
        "tsadbench.detectors.smed.core",
        "tsadbench.detectors.smed.distance",
    ]
    saved = {name: sys.modules.get(name) for name in stub_names}
    try:
        for name in stub_names:
            sys.modules[name] = types.ModuleType(name)
        sys.modules["tsadbench.detectors.smed.core"].run_algorithm = _run_algorithm  # type: ignore[attr-defined]
        sys.modules["tsadbench.detectors.smed.distance"].best_match = _best_match  # type: ignore[attr-defined]
        spec.loader.exec_module(module)
        sys.modules[module_name] = module
        return module
    finally:
        for name, old in saved.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old


def _link_dir(link: Path, target: Path) -> None:
    """Create a directory symlink (POSIX) or NTFS junction (unprivileged Windows)."""
    if sys.platform == "win32":
        res = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            raise OSError(res.stderr or res.stdout)
    else:
        os.symlink(target, link, target_is_directory=True)


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return res.stdout.strip()


def _write_mini_training_mission(
    folder: Path,
    *,
    start: pd.Timestamp,
    boundaries: list[pd.Timestamp],
    channels: list[str],
    spike_day: int,
    spike_value: float = 30.0,
) -> None:
    """Write a minimal synthetic mission directory usable by training.main."""
    (folder / "channels").mkdir(parents=True, exist_ok=True)
    (folder / "smed").mkdir(parents=True, exist_ok=True)
    end = boundaries[-1]
    times = pd.date_range(start, end + DAY, freq="10min")
    rng = np.random.default_rng(7)
    base_vals = rng.normal(0.0, 1.0, (len(times), len(channels)))

    t_rare1 = start + 5 * DAY
    t_fault = boundaries[0] + 5 * DAY
    t_rare2 = boundaries[0] + spike_day * DAY
    for ts, delta in ((t_rare1, spike_value), (t_rare2, spike_value), (t_fault, -spike_value)):
        mask = (times >= ts) & (times <= ts + 3 * HOUR)
        base_vals[mask, :] += delta

    for i, name in enumerate(channels):
        pd.DataFrame({"timestamp": times, "value": base_vals[:, i]}).to_parquet(
            folder / "channels" / f"{name}.parquet", index=False
        )

    rows = [
        ("rare_1", "Rare Event", "c1", t_rare1),
        ("fault_1", "Anomaly", "c2", t_fault),
        ("rare_2", "Rare Event", "c1", t_rare2),
    ]
    labels = [
        (eid, ch, f"{ts.isoformat()}Z", f"{(ts + 3 * HOUR).isoformat()}Z")
        for eid, _, _, ts in rows
        for ch in channels
    ]
    types_rows = [(eid, cls, "s1", cat) for eid, cat, cls, _ in rows]
    pd.DataFrame(labels, columns=["ID", "Channel", "StartTime", "EndTime"]).to_csv(
        folder / "labels.csv", index=False
    )
    pd.DataFrame(types_rows, columns=["ID", "Class", "Subclass", "Category"]).to_csv(
        folder / "anomaly_types.csv", index=False
    )
    pd.DataFrame({"Channel": channels, "Target": "YES"}).to_csv(
        folder / "channels.csv", index=False
    )
    for b0, b1 in pairwise(boundaries):
        pd.DataFrame({"start": [t_rare2], "end": [t_rare2 + HOUR]}).to_parquet(
            folder / "smed" / f"{window_name(b0, b1)}.parquet", index=False
        )


def _write_mini_recovery_mission(
    folder: Path,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    events: list[tuple[str, str, str, str, str]],
    spikes: list[tuple[str, pd.Timestamp, pd.Timestamp, float]],
    freq: str = "10s",
) -> None:
    """Write a minimal synthetic mission directory usable by recovery.measure."""
    (folder / "channels").mkdir(parents=True, exist_ok=True)
    times = pd.Series(pd.date_range(start, end, freq=freq))
    rng = np.random.default_rng(0)
    channel_names = sorted({ch for _, ch, _, _, _ in events} | {ch for ch, _, _, _ in spikes})
    for ch in channel_names:
        vals = pd.Series(rng.normal(0.0, 1.0, len(times)), index=times, dtype="float32")
        for s_ch, s0, s1, delta in spikes:
            if s_ch == ch:
                vals.loc[s0:s1] = np.float32(delta)
        pd.DataFrame({"timestamp": times, "value": vals.to_numpy()}).to_parquet(
            folder / "channels" / f"{ch}.parquet", index=False
        )

    label_rows = [(eid, ch, s, e) for eid, ch, s, e, _ in events]
    pd.DataFrame(label_rows, columns=["ID", "Channel", "StartTime", "EndTime"]).to_csv(
        folder / "labels.csv", index=False
    )
    seen_ids: dict[str, str] = {}
    for eid, _, _, _, cat in events:
        seen_ids[eid] = cat
    type_rows = [(eid, cat, "class_1", "", "Subsequence") for eid, cat in seen_ids.items()]
    pd.DataFrame(type_rows, columns=["ID", "Category", "Class", "Subclass", "Length"]).to_csv(
        folder / "anomaly_types.csv", index=False
    )
    pd.DataFrame({"Channel": channel_names, "Target": "YES"}).to_csv(
        folder / "channels.csv", index=False
    )


# ---------------------------------------------------------------------------
# Confirmed unfixed defects (strict xfail)
# ---------------------------------------------------------------------------


def test_protocol_rejects_external_clean_repo_bypass(tmp_path: Path) -> None:
    """An unrelated clean Git repo with only frozen.json must not authorize a test run."""
    external = tmp_path / "external_repo"
    external.mkdir()
    _git(external, "init")
    _git(external, "config", "user.name", "Test")
    _git(external, "config", "user.email", "test@example.com")
    protocol_path = external / "protocol" / "frozen.json"
    protocol_path.parent.mkdir()
    protocol_path.write_text(json.dumps(VALID_PROTOCOL, indent=2) + "\n", encoding="utf-8")
    _git(external, "add", "protocol/frozen.json")
    _git(external, "commit", "-m", "Commit external protocol only")

    with pytest.raises(RuntimeError):
        authorize_run(
            start=pd.Timestamp("2007-01-01"),
            end=pd.Timestamp("2007-06-01"),
            mission="mission1",
            subset="full",
            detector="global_std",
            frozen_path=protocol_path,
            results_dir=tmp_path / "results",
        )


def test_training_rejects_channel_path_traversal_into_mission2_test(tmp_path: Path) -> None:
    """Path traversal in mission1/channels.csv must not read Mission2's post-2001-10-01 test."""
    start = pd.Timestamp("2006-10-01")
    boundaries = [pd.Timestamp("2006-11-01"), pd.Timestamp("2006-12-01")]
    m2 = tmp_path / "mission2"
    m1 = tmp_path / "mission1"
    _write_mini_training_mission(
        m2, start=start, boundaries=boundaries, channels=["channel_18"], spike_day=10
    )
    _write_mini_training_mission(
        m1, start=start, boundaries=boundaries, channels=["channel_1"], spike_day=10
    )
    # Point mission1/channels.csv at mission2's channel via '..' traversal.
    traversal = "../../mission2/channels/channel_18"
    pd.DataFrame({"Channel": [traversal], "Target": ["YES"]}).to_csv(
        m1 / "channels.csv", index=False
    )
    labels = pd.read_csv(m1 / "labels.csv")
    labels["Channel"] = traversal
    labels.to_csv(m1 / "labels.csv", index=False)

    with pytest.raises((SystemExit, ValueError)):
        training.main(
            [
                "--mission",
                "mission1",
                "--data",
                str(m1),
                "--out",
                str(tmp_path / "out"),
                "--history-start",
                str(start.date()),
                "--boundaries",
                *(str(d.date()) for d in boundaries),
                "--repeats",
                "10",
                "--configs",
                "gap1h-wait1h-ref24h-t0.5-contrast",
            ]
        )


def test_training_rejects_linked_channels_dir_into_mission2_test(tmp_path: Path) -> None:
    """A mission1/channels link targeting mission2/channels must be rejected before reading."""
    start = pd.Timestamp("2006-10-01")
    boundaries = [pd.Timestamp("2006-11-01"), pd.Timestamp("2006-12-01")]
    m2 = tmp_path / "mission2"
    m1 = tmp_path / "mission1"
    _write_mini_training_mission(
        m2, start=start, boundaries=boundaries, channels=["channel_18"], spike_day=10
    )
    _write_mini_training_mission(
        m1, start=start, boundaries=boundaries, channels=["channel_18"], spike_day=10
    )
    for item in (m1 / "channels").iterdir():
        item.unlink()
    (m1 / "channels").rmdir()
    _link_dir(m1 / "channels", m2 / "channels")
    assert m1.resolve().name == "mission1"
    assert (m1 / "channels").resolve().parent.name == "mission2"

    with pytest.raises((SystemExit, ValueError)):
        training.main(
            [
                "--mission",
                "mission1",
                "--data",
                str(m1),
                "--out",
                str(tmp_path / "out"),
                "--history-start",
                str(start.date()),
                "--boundaries",
                *(str(d.date()) for d in boundaries),
                "--repeats",
                "10",
                "--configs",
                "gap1h-wait1h-ref24h-t0.5-contrast",
            ]
        )


def test_recovery_rejects_mission2_folder_reading_test_split(tmp_path: Path) -> None:
    """Passing a mission2 directory to recovery.measure must not score dates >= 2001-10-01."""
    m2 = tmp_path / "mission2"
    _write_mini_recovery_mission(
        m2,
        start=pd.Timestamp("2000-01-01"),
        end=pd.Timestamp("2002-01-03"),
        events=[
            (
                "m2_test_fault",
                "channel_41",
                "2002-01-02 06:00:00",
                "2002-01-02 06:05:00",
                "Anomaly",
            )
        ],
        spikes=[
            (
                "channel_41",
                pd.Timestamp("2002-01-02 06:00:00"),
                pd.Timestamp("2002-01-02 06:05:00"),
                50.0,
            )
        ],
        freq="10min",
    )
    # 2002-01-01..2002-01-03 is inside Mission2's held-out test split (>= 2001-10-01).
    with pytest.raises(ValueError, match="mission1"):
        recovery.measure(m2, pd.to_datetime(["2002-01-01", "2002-01-03"]))


def test_dilution_rejects_mission2_folder_reading_test_split(tmp_path: Path) -> None:
    """dilution.main must refuse a mission2 folder with post-2001-10-01 boundaries."""
    start = pd.Timestamp("2002-01-01")
    boundaries = [pd.Timestamp("2002-02-01"), pd.Timestamp("2002-03-01")]
    m2 = tmp_path / "mission2"
    _write_mini_training_mission(
        m2, start=start, boundaries=boundaries, channels=["channel_18"], spike_day=10
    )
    run_a = tmp_path / "run_a"
    run_f = tmp_path / "run_f"
    run_a.mkdir()
    run_f.mkdir()
    open_telemetry(
        m2 / "channels",
        ["channel_18"],
        run_a / "grid.npy",
        start=start,
        end=boundaries[-1],
        step=STEP,
    )
    meta_a = {
        "parameters": {
            "mission": "mission2",
            "focus": False,
            "history_start": str(start),
            "boundaries": [str(d.date()) for d in boundaries],
            "channels": ["channel_18"],
        },
        "chosen": {"gap1h-wait6h": "gap1h-wait6h-ref24h-t1-contrast"},
    }
    (run_a / "run.json").write_text(json.dumps(meta_a), encoding="utf-8")
    (run_f / "run.json").write_text(json.dumps({"parameters": {"focus": True}}), encoding="utf-8")

    with pytest.raises((SystemExit, ValueError)):
        dilution.main(
            [
                "--data",
                str(m2),
                "--run",
                str(run_a),
                "--focus-run",
                str(run_f),
                "--out",
                str(tmp_path / "out.csv"),
                "--targets",
                "smed:rare_2",
            ]
        )


def test_dilution_rejects_post_test_boundaries_before_reading_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Boundaries past Mission1's 2007-01-01 test cutoff must fail before reading any labels."""
    run_a = tmp_path / "run_a"
    run_f = tmp_path / "run_f"
    run_a.mkdir()
    run_f.mkdir()
    meta_a = {
        "parameters": {
            "mission": "mission1",
            "focus": False,
            "history_start": "2006-10-01 00:00:00",
            "boundaries": ["2006-11-01", "2007-06-01"],
            "channels": ["channel_1"],
        },
        "chosen": {"gap1h-wait6h": "gap1h-wait6h-ref24h-t1-contrast"},
    }
    (run_a / "run.json").write_text(json.dumps(meta_a), encoding="utf-8")
    (run_f / "run.json").write_text(json.dumps({"parameters": {"focus": True}}), encoding="utf-8")

    def _forbid_read(*args: object, **kwargs: object) -> object:
        pytest.fail("dilution.main read labels before validating boundaries against TEST_START")

    monkeypatch.setattr(dilution, "load_manifest", _forbid_read)
    with pytest.raises((SystemExit, ValueError)):
        dilution.main(
            [
                "--data",
                str(tmp_path / "mission1"),
                "--run",
                str(run_a),
                "--focus-run",
                str(run_f),
                "--out",
                str(tmp_path / "out.csv"),
            ]
        )


def test_usual_sizes_rejects_first_at_or_after_start_future_leakage() -> None:
    """usual_sizes must never sample instants at or after start when history is shorter."""
    start = pd.Timestamp("2006-10-05")
    first_future = start + 3 * DAY + 9 * HOUR  # e.g. 4-day history with 7d reference + 9h window
    empty = pd.DataFrame(columns=["event_id", "channel", "start", "end"])

    seen: list[pd.Timestamp] = []

    def _probe(ts: pd.Timestamp) -> np.ndarray:
        seen.append(ts)
        return np.array([100.0, 100.0, 100.0]) if ts >= start else np.zeros(3)

    with pytest.raises(ValueError):
        usual_sizes(_probe, empty, first=first_future, start=start, window=HOUR)
    with pytest.raises(ValueError):
        usual_sizes(_probe, empty, first=start, start=start, window=HOUR)


def test_smed_windows_to_spans_is_causal_at_decision_time() -> None:
    """Telemetry arriving strictly after decision_time must not change past matches or decisions."""
    run_smed = _load_run_smed()
    t0 = pd.Timestamp("2006-03-01 01:00:00")
    decision_time = t0 + HOUR  # wait = 1h -> 02:00:00

    def _run_with_reconnect(reconnect_at: pd.Timestamp) -> tuple[pd.DataFrame, list[bool]]:
        # Window 0 finishes at t0 (index 99); sample 100 is at t0 + 10s; then silence until
        # reconnect_at (> decision_time = 02:00:00 in both branches!).
        pre = pd.date_range(t0 - 99 * 10 * SEC, periods=101, freq="10s")
        post = pd.date_range(reconnect_at, periods=20, freq="10s")
        times = pd.Series(pre.append(post))
        first = np.array([0, 5], dtype=np.int32)
        labels = np.array([1, 0], dtype=np.int8)
        smed_spans = run_smed.windows_to_spans(times, first, labels, max_gap=HOUR)
        # Add a second alarm at 04:00:00 (> gap=1h after 02:00:35) for a repeat of class A.
        active = pd.concat(
            [smed_spans, pd.DataFrame({"start": [t0 + 3 * HOUR], "end": [t0 + 3 * HOUR + MIN]})],
            ignore_index=True,
        )
        events = pd.DataFrame(
            [
                ("r1", "rare", "A", "s", t0 + 10 * MIN, t0 + 20 * MIN, "train"),
                ("r2", "rare", "A", "s", t0 + 3 * HOUR, t0 + 3 * HOUR + 10 * MIN, "train"),
            ],
            columns=EVENT_COLUMNS,
        )
        manifest = Manifest(events, events[["event_id", "start", "end"]].assign(channel="ch_other"))
        cfg = Config(
            gap=HOUR,
            wait=HOUR,
            max_duration=DAY,
            window=HOUR,
            reference=HOUR,
            threshold=0.1,
            contrast=True,
        )
        res = run_window(
            active,
            manifest,
            cfg,
            start=t0 - HOUR,
            end=t0 + 6 * HOUR,
            examples=(),
            descriptor=lambda _: np.array([2.0, 2.0, 0.0]),
            test_start=t0 + 6 * HOUR,
        )
        clipped = smed_spans.assign(end=smed_spans["end"].clip(upper=decision_time))
        return clipped, res.decisions["emitted"].tolist()

    # Identical telemetry up to decision_time (02:00:00): reconnect at 02:00:05 vs 02:00:15.
    spans_a, emitted_a = _run_with_reconnect(decision_time + 5 * SEC)  # gap 59m55s <= 1h
    spans_b, emitted_b = _run_with_reconnect(decision_time + 15 * SEC)  # gap 60m05s > 1h

    pd.testing.assert_frame_equal(spans_a, spans_b)
    assert emitted_a == emitted_b


def test_smed_windows_to_spans_truncation_property_and_score_end_clip() -> None:
    """Truncating telemetry at any T must not alter spans clipped to (-inf, T], nor pass score_end."""
    run_smed = _load_run_smed()
    max_gap = pd.Timedelta("10min")
    t0 = pd.Timestamp("2006-03-01 00:00:00")
    # 130 samples: gap <= max_gap after 105, gap == max_gap after 111, gap > max_gap after 117.
    times = pd.Series(pd.date_range(t0, periods=130, freq="1min"))
    times.iloc[106:] += pd.Timedelta("4min")  # step = 5min <= 10min
    times.iloc[112:] += pd.Timedelta("9min")  # step = 10min == max_gap
    times.iloc[118:] += pd.Timedelta("30min")  # step = 31min > max_gap
    score_end = times.iloc[-1] + pd.Timedelta("2min")  # shorter than max_gap after last sample

    first = np.arange(0, 30, 5, dtype=np.int32)  # last = 99, 104, 109, 114, 119, 124
    labels = np.array([0, 1, 1, 1, 0, 1], dtype=np.int8)
    full = run_smed.merge_spans(
        run_smed.windows_to_spans(times, first, labels, max_gap=max_gap, score_end=score_end)
    )
    assert (full["end"] < score_end).all()
    assert full["end"].iloc[-1] == score_end - TICK

    def _clip(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
        out = df[df["start"] <= cutoff].copy()
        out["end"] = out["end"].clip(upper=cutoff)
        return out.reset_index(drop=True)

    probes = [score_end - TICK, times.iloc[-1], times.iloc[-1] + pd.Timedelta("1min")]
    for idx in (105, 111, 117):
        tb, ta = times.iloc[idx], times.iloc[idx + 1]
        probes.extend(
            [tb, tb + TICK, tb + max_gap - TICK, tb + max_gap, tb + max_gap + TICK, ta - TICK, ta]
        )
    for cutoff in probes:
        if cutoff >= score_end:
            continue
        t_sub = times[times <= cutoff].reset_index(drop=True)
        valid = first + run_smed.QUERY_LENGTH - 1 < len(t_sub)
        sub = run_smed.merge_spans(
            run_smed.windows_to_spans(
                t_sub, first[valid], labels[valid], max_gap=max_gap, score_end=score_end
            )
        )
        pd.testing.assert_frame_equal(_clip(full, cutoff), _clip(sub, cutoff))


def test_load_manifest_does_not_truncate_multichannel_event_end(tmp_path: Path) -> None:
    """Dropping channel intervals with StartTime >= before must not fake an earlier event end."""
    data = tmp_path / "mission1"
    data.mkdir()
    cutoff = pd.Timestamp("2007-01-01")
    pd.DataFrame(
        [
            # Event r_open starts on ch1 in Nov, but continues on ch2 on 2007-01-01 (test).
            ("r_open", "channel_1", "2006-11-05T00:00:00Z", "2006-11-05T01:00:00Z"),
            ("r_open", "channel_2", "2007-01-01T01:00:00Z", "2007-01-01T05:00:00Z"),
            # Second rare of the same class in Dec: NOT known yet because r_open is still open!
            ("r_dec", "channel_1", "2006-12-05T00:00:00Z", "2006-12-05T01:00:00Z"),
        ],
        columns=["ID", "Channel", "StartTime", "EndTime"],
    ).to_csv(data / "labels.csv", index=False)
    pd.DataFrame(
        [
            ("r_open", "Rare Event", "class_1", "", "Subsequence"),
            ("r_dec", "Rare Event", "class_1", "", "Subsequence"),
        ],
        columns=["ID", "Category", "Class", "Subclass", "Length"],
    ).to_csv(data / "anomaly_types.csv", index=False)
    pd.DataFrame({"Channel": ["channel_1", "channel_2"], "Target": ["YES", "YES"]}).to_csv(
        data / "channels.csv", index=False
    )

    manifest = load_manifest(data, "mission1", before=cutoff)
    r_open_end = manifest.events.set_index("event_id").loc["r_open", "end"]
    assert r_open_end >= cutoff

    # Downstream consequences in training.py:
    win_start = pd.Timestamp("2006-12-01")
    assert "r_open" not in set(confirmed_before(manifest.intervals, win_start)["event_id"])
    examples = event_examples(
        manifest,
        lambda _: np.array([1.0, 1.0, 0.0]),
        before=win_start,
        offsets=[0 * HOUR],
        window=HOUR,
    )
    assert [e.key for e in examples] == []
    cfg = Config(HOUR, HOUR, DAY, 4 * HOUR, DAY, 0.5, True)
    empty_active = pd.DataFrame(
        {"start": pd.Series(dtype="datetime64[us]"), "end": pd.Series(dtype="datetime64[us]")}
    )
    window = prepare_window(
        empty_active, manifest, cfg, start=win_start, end=cutoff, test_start=cutoff
    )
    assert "r_dec" not in window.known_rare

    # Same truncation in recovery.read_labels:
    rec_events, _ = recovery.read_labels(data, cutoff)
    assert rec_events.set_index("event_id").loc["r_open", "end"] >= cutoff


@pytest.mark.xfail(
    strict=True,
    reason=(
        "tools/smed/run_smed.py:learn_threshold uses np.percentile without NaN handling; a "
        "single NaN in warm-up produces threshold=nan and silently silences 100% of alarms"
    ),
)
def test_smed_learn_threshold_rejects_nan_instead_of_silently_disabling_alarms(
    tmp_path: Path,
) -> None:
    """A single NaN in warm-up must not silently turn SMED's threshold into NaN (0 alarms)."""
    run_smed = _load_run_smed()
    folder = tmp_path / "mission1"
    (folder / "channels").mkdir(parents=True)
    times = pd.date_range("2006-01-01", periods=2_600, freq="10s")
    values = np.sin(np.arange(2_600) * 2 * np.pi / 50).astype(np.float32)
    values[2_000:2_060] += np.float32(50.0)  # Large anomaly in scored stretch.
    values[900] = np.nan  # Single NaN during warm-up.
    pd.DataFrame({"timestamp": times, "value": values}).to_parquet(
        folder / "channels" / "channel_41.parquet", index=False
    )
    pd.DataFrame(columns=["ID", "Channel", "StartTime", "EndTime"]).to_csv(
        folder / "labels.csv", index=False
    )

    active = run_smed.run_smed_channels(
        channels_dir=folder / "channels",
        channels=["channel_41"],
        mission="mission1",
        max_gap=HOUR,
        warmup_start=times[0],
        score_start=times[1_300],
        score_end=times[-1],
        labels_path=folder / "labels.csv",
        out_path=folder / "active.parquet",
    )
    assert not active.empty


@pytest.mark.parametrize("bad_value", [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize("bad_index", [900, 2_000])
def test_smed_rejects_nonfinite_values_with_channel_name(
    tmp_path: Path, bad_value: float, bad_index: int
) -> None:
    """SMED must fail loudly with ValueError naming the channel on non-finite input."""
    run_smed = _load_run_smed()
    folder = tmp_path / "mission1"
    (folder / "channels").mkdir(parents=True)
    times = pd.date_range("2006-01-01", periods=2_600, freq="10s")
    values = np.sin(np.arange(2_600) * 2 * np.pi / 50).astype(np.float32)
    values[bad_index] = np.float32(bad_value)
    pd.DataFrame({"timestamp": times, "value": values}).to_parquet(
        folder / "channels" / "channel_41.parquet", index=False
    )
    pd.DataFrame(columns=["ID", "Channel", "StartTime", "EndTime"]).to_csv(
        folder / "labels.csv", index=False
    )

    with pytest.raises(ValueError, match="channel_41"):
        run_smed.run_smed_channels(
            channels_dir=folder / "channels",
            channels=["channel_41"],
            mission="mission1",
            max_gap=HOUR,
            warmup_start=times[0],
            score_start=times[1_300],
            score_end=times[-1],
            labels_path=folder / "labels.csv",
            out_path=folder / "active.parquet",
        )


def test_recovery_fit_ignores_unconfirmed_open_event_crossing_window_start(
    tmp_path: Path,
) -> None:
    """An event still open at window start must not alter GlobalSTD's fit or detections."""
    start, boundary, end = pd.to_datetime(["2000-01-01", "2000-01-02", "2000-01-03"])
    spikes = [
        # Large excursion crossing boundary (not finished at 2000-01-02 00:00!).
        (
            "channel_41",
            pd.Timestamp("2000-01-01 21:00:00"),
            pd.Timestamp("2000-01-02 01:00:00"),
            40.0,
        ),
        # Moderate anomaly inside [boundary, end): detected at 5*std only if open spike is masked.
        (
            "channel_41",
            pd.Timestamp("2000-01-02 12:00:00"),
            pd.Timestamp("2000-01-02 12:05:00"),
            15.0,
        ),
    ]
    base_events = [
        ("target", "channel_41", "2000-01-02 12:00:00", "2000-01-02 12:05:00", "Anomaly"),
    ]
    open_event = [
        ("open_cross", "channel_41", "2000-01-01 21:00:00", "2000-01-02 01:00:00", "Anomaly"),
    ]

    dir_unlabeled = tmp_path / "unlabeled" / "mission1"
    dir_labeled = tmp_path / "labeled" / "mission1"
    _write_mini_recovery_mission(
        dir_unlabeled, start=start, end=end, events=base_events, spikes=spikes
    )
    _write_mini_recovery_mission(
        dir_labeled, start=start, end=end, events=base_events + open_event, spikes=spikes
    )

    res_unlabeled = recovery.measure(dir_unlabeled, pd.to_datetime([boundary, end]))
    res_labeled = recovery.measure(dir_labeled, pd.to_datetime([boundary, end]))

    det_unlabeled = res_unlabeled.events.query(
        "channels == 'full' and variant == 'none'"
    ).set_index("event_id")["official"]["target"]
    det_labeled = res_labeled.events.query("channels == 'full' and variant == 'none'").set_index(
        "event_id"
    )["official"]["target"]
    assert det_unlabeled == det_labeled


@pytest.mark.xfail(
    strict=True,
    reason=(
        "tools/smed/run_smed.py:learn_threshold checks times[first + QUERY_LENGTH] instead of "
        "times[first + QUERY_LENGTH - 1], falsely excluding clean windows right before a label"
    ),
)
def test_smed_learn_threshold_query_window_end_not_off_by_one() -> None:
    """A label starting strictly after query window [750..849] must not exclude that window."""
    run_smed = _load_run_smed()
    times = pd.date_range("2006-01-01", periods=1_200, freq="10s")
    values = np.sin(np.arange(1_200) * 0.1).astype(np.float32)
    # Spike inside indices 750..754: belongs ONLY to query window first=750 (samples 750..849).
    values[750:755] += np.float32(50.0)
    warmup = pd.DataFrame({"timestamp": times, "value": values})

    empty_labels = pd.DataFrame(columns=["ID", "Channel", "StartTime", "EndTime"])
    # Label starts at times[850], strictly after window 750..849 ended at times[849].
    after_label = pd.DataFrame(
        [{"ID": "e1", "Channel": "c", "StartTime": times[850], "EndTime": times[850]}]
    )
    th_empty = run_smed.learn_threshold(warmup, empty_labels)
    th_after = run_smed.learn_threshold(warmup, after_label)
    assert th_after == pytest.approx(th_empty)


def test_smed_learn_threshold_query_window_end_boundary() -> None:
    """Window [first, first + QUERY_LENGTH - 1] excludes a label at its last sample, not after."""
    run_smed = _load_run_smed()
    times = pd.date_range("2006-01-01", periods=1_200, freq="10s")
    values = np.sin(np.arange(1_200) * 0.1).astype(np.float32)
    # Last window is first=1095 (samples 1095..1194); spike in 1190..1194 belongs only to it.
    values[1_190:1_195] += np.float32(50.0)
    warmup = pd.DataFrame({"timestamp": times, "value": values})
    empty_labels = pd.DataFrame(columns=["ID", "Channel", "StartTime", "EndTime"])
    just_after = pd.DataFrame(
        [{"ID": "e1", "Channel": "c", "StartTime": times[1_195], "EndTime": times[1_195]}]
    )
    at_end = pd.DataFrame(
        [{"ID": "e1", "Channel": "c", "StartTime": times[1_194], "EndTime": times[1_194]}]
    )
    th_empty = run_smed.learn_threshold(warmup, empty_labels)
    assert run_smed.learn_threshold(warmup, just_after) == pytest.approx(th_empty)
    assert run_smed.learn_threshold(warmup, at_end) < th_empty / 10.0


def test_smed_validate_test_guard_rejects_nat() -> None:
    """validate_test_guard must reject pd.NaT instead of returning silently."""
    run_smed = _load_run_smed()
    with pytest.raises(ValueError):
        run_smed.validate_test_guard("mission1", pd.NaT)


def test_recovery_rejects_nonmonotonic_boundaries(tmp_path: Path) -> None:
    """Non-monotonic boundaries in recovery.measure must raise ValueError."""
    m1 = tmp_path / "mission1"
    _write_mini_recovery_mission(
        m1,
        start=pd.Timestamp("2000-01-01"),
        end=pd.Timestamp("2000-01-05"),
        events=[
            ("e1", "channel_41", "2000-01-02 06:00:00", "2000-01-02 06:05:00", "Anomaly"),
        ],
        spikes=[
            (
                "channel_41",
                pd.Timestamp("2000-01-02 06:00:00"),
                pd.Timestamp("2000-01-02 06:05:00"),
                40.0,
            )
        ],
    )
    with pytest.raises(ValueError):
        recovery.measure(m1, pd.to_datetime(["2000-01-02", "2000-01-04", "2000-01-03"]))


# ---------------------------------------------------------------------------
# Attacked surfaces that resisted (passing verification tests)
# ---------------------------------------------------------------------------


def test_resisted_timezone_and_exact_cutoff_guards(tmp_path: Path) -> None:
    """Timezone-aware dates and exact TEST_START cutoffs are properly blocked where guarded."""
    m1_cut = TEST_START["mission1"]
    m2_cut = TEST_START["mission2"]

    # protocol.check_period: rejects tz-aware (UTC and offsets), NaT, and exact TEST_START.
    for bad_end in (
        pd.Timestamp("2006-12-31 23:00:00+00:00"),
        pd.Timestamp("2007-01-01 01:00:00+02:00"),
        pd.Timestamp("2006-12-31 22:00:00-05:00"),
        pd.NaT,
    ):
        with pytest.raises(ValueError):
            check_period(pd.Timestamp("2006-01-01"), bad_end, "mission1", None)
    with pytest.raises(ValueError, match="touches"):
        check_period(pd.Timestamp("2006-01-01"), m1_cut, "mission1", None)
    with pytest.raises(ValueError, match="touches"):
        check_period(pd.Timestamp("2001-01-01"), m2_cut, "mission2", None)

    # selection.temporal_windows: rejects tz mismatch, NaT, and past cutoff.
    with pytest.raises(TypeError):
        temporal_windows(
            [
                pd.Timestamp("2006-01-01T00:00:00+00:00"),
                pd.Timestamp("2006-12-31T00:00:00+00:00"),
            ],
            test_start=m1_cut,
        )
    assert temporal_windows([pd.Timestamp("2006-01-01"), m1_cut], test_start=m1_cut) == [
        (pd.Timestamp("2006-01-01"), m1_cut)
    ]

    # experiment.prepare_window: rejects tz mismatch, NaT, and end > test_start before reading.
    cfg = Config(HOUR, HOUR, DAY, 4 * HOUR, DAY, 0.5, True)
    with pytest.raises(TypeError):
        prepare_window(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            cfg,
            start=pd.Timestamp("2006-01-01T00:00:00+00:00"),
            end=pd.Timestamp("2006-12-31T00:00:00+00:00"),
            test_start=m1_cut,
        )
    with pytest.raises(ValueError):
        prepare_window(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            cfg,
            start=pd.Timestamp("2006-01-01"),
            end=m1_cut + TICK,
            test_start=m1_cut,
        )

    # training.open_telemetry & load_manifest exclude exact cutoff timestamp (>= cutoff).
    m1 = tmp_path / "mission1"
    (m1 / "channels").mkdir(parents=True)
    ts = pd.to_datetime(["2006-12-31 23:59:30", "2007-01-01 00:00:00", "2007-01-01 00:00:30"])
    pd.DataFrame({"timestamp": ts, "value": [1.0, 1e9, 1e9]}).to_parquet(
        m1 / "channels" / "ch1.parquet", index=False
    )
    grid = open_telemetry(
        m1 / "channels",
        ["ch1"],
        tmp_path / "g.npy",
        start=ts[0],
        end=m1_cut,
        step=STEP,
    )
    assert list(grid.index) == [ts[0]]
    assert float(grid["ch1"].iloc[0]) == 1.0

    # Timezone-offset StartTime resolving to >= 2007-01-01 UTC is excluded; < 2007-01-01 UTC kept.
    pd.DataFrame(
        [
            ("before_utc", "ch1", "2007-01-01T01:00:00+02:00", "2007-01-01T01:30:00+02:00"),
            ("exact_utc", "ch1", "2007-01-01T00:00:00Z", "2007-01-01T01:00:00Z"),
            ("after_utc", "ch1", "2006-12-31T23:30:00-02:00", "2006-12-31T23:50:00-02:00"),
        ],
        columns=["ID", "Channel", "StartTime", "EndTime"],
    ).to_csv(m1 / "labels.csv", index=False)
    pd.DataFrame(
        [
            ("before_utc", "Anomaly", "c1", ""),
            ("exact_utc", "Anomaly", "c1", ""),
            ("after_utc", "Anomaly", "c1", ""),
        ],
        columns=["ID", "Category", "Class", "Subclass"],
    ).to_csv(m1 / "anomaly_types.csv", index=False)
    pd.DataFrame({"Channel": ["ch1"], "Target": ["YES"]}).to_csv(m1 / "channels.csv", index=False)
    manifest = load_manifest(m1, "mission1", before=m1_cut)
    assert set(manifest.events["event_id"]) == {"before_utc"}

    # robustness.run_robustness rejects exact test_start, NaT, and tz-aware timestamps.
    notes = pd.DataFrame({"notification_id": [0], "decision_time": [m1_cut]})
    events = pd.DataFrame(
        [("a1", "anomaly", "c1", "s1", m1_cut - HOUR, m1_cut - MIN, "test")], columns=EVENT_COLUMNS
    )
    matches = pd.DataFrame({"notification_id": [0], "event_id": ["a1"]})
    with pytest.raises(ValueError, match="test"):
        run_robustness(
            notes,
            matches,
            events,
            {0: np.array([1.0])},
            examples=(),
            threshold=0.5,
            overlapping_rare=set(),
            test_start=m1_cut,
            probabilities=[0.1],
            seeds=[0],
        )
    notes_ok = pd.DataFrame({"notification_id": [0], "decision_time": [m1_cut - MIN]})
    with pytest.raises(ValueError, match="test"):
        run_robustness(
            notes_ok,
            matches,
            events,
            {0: np.array([1.0])},
            examples=(),
            threshold=0.5,
            overlapping_rare=set(),
            test_start=pd.NaT,
            probabilities=[0.1],
            seeds=[0],
        )


def test_resisted_smed_mission_folder_blocks_links_and_traversal(tmp_path: Path) -> None:
    """tools/smed/run_smed.py:validate_mission_folder resists directory links and '..'."""
    run_smed = _load_run_smed()
    m2 = tmp_path / "mission2"
    (m2 / "channels").mkdir(parents=True)
    (m2 / "labels.csv").write_text("ID,Channel,StartTime,EndTime\n", encoding="utf-8")
    (m2 / "channels" / "channel_18.parquet").write_bytes(b"")

    m1 = tmp_path / "mission1"
    m1.mkdir()
    (m1 / "labels.csv").write_text("ID,Channel,StartTime,EndTime\n", encoding="utf-8")
    _link_dir(m1 / "channels", m2 / "channels")

    with pytest.raises(ValueError, match="mission1"):
        run_smed.validate_mission_folder(
            "mission1", m1 / "channels", m1 / "labels.csv", ["channel_18"]
        )

    # Plain directory with '..' channel name also fails.
    m1_plain = tmp_path / "plain" / "mission1"
    (m1_plain / "channels").mkdir(parents=True)
    (m1_plain / "labels.csv").write_text("ID,Channel,StartTime,EndTime\n", encoding="utf-8")
    with pytest.raises(ValueError, match="outside"):
        run_smed.validate_mission_folder(
            "mission1",
            m1_plain / "channels",
            m1_plain / "labels.csv",
            ["../../mission2/channels/channel_18"],
        )


def test_resisted_random_control_per_window_counts_seeds_and_ties() -> None:
    """training.judge matches per-window silence counts, reproduces seeds, and counts exact ties."""
    t0 = pd.Timestamp("2005-01-01")
    cfg = Config(HOUR, HOUR, DAY, 4 * HOUR, DAY, 0.5, True)

    def _window_case(offset_days: int, tag: str) -> Case:
        base = t0 + offset_days * DAY
        events = pd.DataFrame(
            [
                (f"r0_{tag}", "rare", "A", "s", base - 2 * DAY, base - 2 * DAY + HOUR, "train"),
                (f"r1_{tag}", "rare", "A", "s", base + 2 * HOUR, base + 3 * HOUR, "train"),
                (f"r2_{tag}", "rare", "A", "s", base + 10 * HOUR, base + 11 * HOUR, "train"),
                (f"a1_{tag}", "anomaly", "B", "s", base + 20 * HOUR, base + 21 * HOUR, "train"),
            ],
            columns=EVENT_COLUMNS,
        )
        manifest = Manifest(events, events[["event_id", "start", "end"]].assign(channel="x"))
        active = pd.DataFrame(
            {
                "start": [base + 2 * HOUR, base + 10 * HOUR, base + 20 * HOUR],
                "end": [base + 2 * HOUR + MIN, base + 10 * HOUR + MIN, base + 20 * HOUR + MIN],
            }
        )
        win = prepare_window(
            active, manifest, cfg, start=base, end=base + 2 * DAY, test_start=t0 + 30 * DAY
        )
        return Case("std", tag, win, {}, ())

    c1 = _window_case(0, "w1")
    c2 = _window_case(5, "w2")
    # Window 1 silences 2 of 3 notifications; window 2 silences 0 of 3 notifications.
    d1 = pd.DataFrame({"notification_id": [0, 1, 2], "emitted": [False, False, True]})
    d2 = pd.DataFrame({"notification_id": [0, 1, 2], "emitted": [True, True, True]})

    verdict = judge([c1, c2], [d1, d2], repeats=40, seed=11)
    assert verdict == judge([c1, c2], [d1, d2], repeats=40, seed=11)

    # Compare against official random_silence_reports using exact per-window counts (2 and 0).
    ref1 = random_silence_reports(
        c1.window.events,
        c1.window.notes,
        c1.window.matches,
        silenced=2,
        known_rare=c1.window.known_rare,
        overlapping_rare=c1.window.overlapping_rare,
        valid_hours=c1.window.valid_hours,
        alarm_hours=c1.window.alarm_hours,
        repetitions=40,
        seed=11,
    )
    ref2 = random_silence_reports(
        c2.window.events,
        c2.window.notes,
        c2.window.matches,
        silenced=0,
        known_rare=c2.window.known_rare,
        overlapping_rare=c2.window.overlapping_rare,
        valid_hours=c2.window.valid_hours,
        alarm_hours=c2.window.alarm_hours,
        repetitions=40,
        seed=12,
    )
    expected_points = tuple(
        (
            len(c1.window.baseline.alerted_anomaly_ids - r1.alerted_anomaly_ids)
            + len(c2.window.baseline.alerted_anomaly_ids - r2.alerted_anomaly_ids),
            (c1.window.baseline.repetition.hits - r1.repetition.hits)
            + (c2.window.baseline.repetition.hits - r2.repetition.hits),
        )
        for r1, r2 in zip(ref1, ref2, strict=True)
    )
    assert verdict.random_points == expected_points

    # Exact joint ties with 0 silences: every random run ties (0 lost, 0 avoided) -> k == n.
    d1_zero = pd.DataFrame({"notification_id": [0, 1, 2], "emitted": [True, True, True]})
    v_zero = judge([c1, c2], [d1_zero, d2], repeats=25, seed=3)
    assert v_zero.random_matches == Rate(25, 25)
    assert v_zero.random_control.rate == Rate(26, 26)
    assert v_zero.random_control.passed is False
    assert random_silence([], silenced=0, seed=0) == set()


def test_resisted_empty_cases_across_selection_verdict_robustness_dilution_recovery(
    tmp_path: Path,
) -> None:
    """Zero alerted anomalies, zero silences, and zero known rares never give silent false passes."""
    cols = [
        "config_id",
        "detector",
        "window",
        "alerted_anomalies",
        "lost_anomalies",
        "alerted_known_rares",
        "known_rares",
        "silenced_notifications",
    ]
    # selection.choose: 0 alerted anomalies -> NoEligibleConfiguration; 0 known rares -> ValueError.
    with pytest.raises(NoEligibleConfiguration):
        choose(
            pd.DataFrame([("c1", "std", "w1", 0, 0, 0, 5, 0)], columns=cols), max_lost_fraction=0.1
        )
    with pytest.raises(ValueError, match="known rare"):
        choose(
            pd.DataFrame([("c1", "std", "w1", 10, 0, 0, 0, 0)], columns=cols), max_lost_fraction=0.1
        )

    # verdict.evaluate_verdict: 0 anomalies, 0 known rares, 0 silences -> never "useful".
    zero_anom = Report(
        anomaly_recall=Rate(0, 0),
        repetition=Rate(12, 12),
        novel_rare_alerted=Rate(0, 0),
        overlapping_rare_alerted=Rate(0, 0),
        unannotated_notifications=0,
        unannotated_per_1000h=0.0,
        alarm_hours=1.0,
        alarm_fraction=0.01,
        alerted_anomaly_ids=frozenset(),
        alerted_known_rare_ids=frozenset(f"R{i}" for i in range(12)),
    )
    zero_anom_pol = Report(
        anomaly_recall=Rate(0, 0),
        repetition=Rate(0, 12),
        novel_rare_alerted=Rate(0, 0),
        overlapping_rare_alerted=Rate(0, 0),
        unannotated_notifications=0,
        unannotated_per_1000h=0.0,
        alarm_hours=1.0,
        alarm_fraction=0.01,
        alerted_anomaly_ids=frozenset(),
        alerted_known_rare_ids=frozenset(),
    )
    v_no_anom = evaluate_verdict(zero_anom, zero_anom_pol, [zero_anom] * 30)
    assert v_no_anom.status == "not_evaluable"
    assert v_no_anom.lost_anomalies.rate == Rate(0, 0)

    # robustness.run_robustness: empty notifications, 0 alerted anomalies, 0 known rares.
    t0 = pd.Timestamp("2005-01-01")
    empty_notes = pd.DataFrame(
        {
            "notification_id": pd.Series(dtype="int64"),
            "decision_time": pd.Series(dtype="datetime64[us]"),
        }
    )
    empty_matches = pd.DataFrame(
        {"notification_id": pd.Series(dtype="int64"), "event_id": pd.Series(dtype="object")}
    )
    no_known = pd.DataFrame(
        [("r1", "rare", "A", "s", t0, t0 + HOUR, "test")], columns=EVENT_COLUMNS
    )
    runs = run_robustness(
        empty_notes,
        empty_matches,
        no_known,
        {},
        examples=(),
        threshold=0.5,
        overlapping_rare=set(),
        test_start=t0 + DAY,
        probabilities=[0.1],
        seeds=[0, 1],
    )
    assert (runs["alerted"] == 0).all()
    assert (runs["known"] == 0).all()
    assert "targeted" not in set(runs["scenario"])
    assert random_errors([], 0.5, 0) == set()

    # dilution.compare_distances: 0 silences of A returns an empty table cleanly.
    notes_one = pd.DataFrame({"notification_id": [0], "decision_time": [t0 + HOUR]})
    matches_one = pd.DataFrame({"notification_id": [0], "event_id": ["r1"]})
    win = Window(notes_one, matches_one, no_known, set(), set(), 1.0, 0.0)
    case = Case("smed", "w", win, {0: np.ones(3)}, (), usual=np.ones(1))
    assert dilution.compare_distances(case, threshold=0.5).empty

    # recovery.measure: zero alarms and zero recovered samples produce clean 0 counts.
    m1 = tmp_path / "mission1"
    _write_mini_recovery_mission(
        m1,
        start=pd.Timestamp("2000-01-01"),
        end=pd.Timestamp("2000-01-03"),
        events=[("r1", "channel_41", "2000-01-02 06:00:00", "2000-01-02 06:05:00", "Rare Event")],
        spikes=[],
    )
    rec = recovery.measure(m1, pd.to_datetime(["2000-01-02", "2000-01-03"]))
    assert (rec.summary["alarms"] == 0).all()
    assert (rec.summary["unannotated_alarms"] == 0).all()
    assert not rec.events["official"].any()


def test_resisted_controls_perfect_class_causality_and_nan_class() -> None:
    """perfect_class ignores gaps/invalid, emits on NaN or unknown classes, and blocks self-silence."""
    t0 = pd.Timestamp("2005-01-01")
    events = pd.DataFrame(
        [
            ("r_done", "rare", "A", "s", t0, t0 + HOUR, "train"),
            ("r_repeat", "rare", "A", "s", t0 + 5 * HOUR, t0 + 6 * HOUR, "test"),
            ("gap_ov", "gap", np.nan, np.nan, t0 + 5 * HOUR, t0 + 6 * HOUR, "test"),
            ("a_nan", "anomaly", np.nan, np.nan, t0 + 10 * HOUR, t0 + 11 * HOUR, "test"),
            ("r_open", "rare", "B", "s", t0 + 12 * HOUR, t0 + 20 * HOUR, "test"),
            ("r_same_b", "rare", "B", "s", t0 + 14 * HOUR, t0 + 15 * HOUR, "test"),
        ],
        columns=EVENT_COLUMNS,
    )
    notes = pd.DataFrame(
        {
            "notification_id": [0, 1, 2],
            "decision_time": [t0 + 6 * HOUR, t0 + 11 * HOUR, t0 + 15 * HOUR],
        }
    )
    matches = pd.DataFrame(
        {
            "notification_id": [0, 0, 1, 2],
            "event_id": ["r_repeat", "gap_ov", "a_nan", "r_same_b"],
        }
    )
    win = Window(notes, matches, events, {"r_repeat"}, set(), 24.0, 0.0)
    policy = perfect_class(win)
    assert isinstance(policy, PerfectClassMemory)
    # 0: r_repeat is known (gap_ov ignored) -> silenced.
    assert policy.decide(0, t0 + 6 * HOUR).emit is False
    # 1: NaN event_class -> emitted.
    assert policy.decide(1, t0 + 11 * HOUR).emit is True
    # 2: r_open of class B is still open at r_same_b.start -> emitted.
    assert policy.decide(2, t0 + 15 * HOUR).emit is True
