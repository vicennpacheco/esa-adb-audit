"""Synthetic unit and integration tests for the isolated SMED runner."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import run_smed


@pytest.fixture
def tmp_path(tmp_path: Path) -> Path:
    """Return an empty Mission1 folder: the runner only accepts data from the named mission."""
    folder = tmp_path / "mission1"
    folder.mkdir()
    return folder


def _make_periodic_channel(
    start: pd.Timestamp,
    n_samples: int,
    *,
    step_seconds: int = 10,
    period_samples: int = 50,
    noise_scale: float = 0.02,
    seed: int = 42,
) -> pd.DataFrame:
    """Create a synthetic periodic channel with small deterministic noise."""
    rng = np.random.default_rng(seed)
    idx = np.arange(n_samples, dtype=np.int64)
    timestamps = pd.date_range(start=start, periods=n_samples, freq=f"{step_seconds}s")
    signal = np.sin(2.0 * np.pi * idx / period_samples) + rng.normal(
        0.0, noise_scale, size=n_samples
    )
    return pd.DataFrame({"timestamp": timestamps, "value": signal.astype(np.float32)})


def _write_labels_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """Write a minimal ESA-ADB compatible labels.csv file."""
    columns = ["ID", "Channel", "StartTime", "EndTime"]
    df = pd.DataFrame(rows, columns=columns)
    df.to_csv(path, index=False)


def test_periodic_signal_detects_injected_anomaly_locally(tmp_path: Path) -> None:
    """A periodic signal with one injected burst triggers alerts near the burst only."""
    warmup_start = pd.Timestamp("2006-01-01 00:00:00")
    n_warmup = 1_400
    n_score = 1_800
    step_s = 10

    df = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=step_s, seed=7)
    score_start = df["timestamp"].iloc[n_warmup]
    score_end = df["timestamp"].iloc[-1]

    # Inject a distinct anomalous shape well inside the scoring window.
    anom_start_idx = n_warmup + 1_100
    anom_end_idx = anom_start_idx + 60
    df.loc[anom_start_idx : anom_end_idx - 1, "value"] += np.float32(6.0)
    anom_start_ts = df["timestamp"].iloc[anom_start_idx]
    anom_end_ts = df["timestamp"].iloc[anom_end_idx]

    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    df.to_parquet(channels_dir / "channel_41.parquet", index=False)

    labels_path = tmp_path / "labels.csv"
    _write_labels_csv(labels_path, [])

    out_path = tmp_path / "active.parquet"
    exit_code = run_smed.main(
        [
            "--channels-dir",
            str(channels_dir),
            "--channels",
            "channel_41",
            "--mission",
            "mission1",
            "--max-gap",
            "10min",
            "--warmup-start",
            warmup_start.isoformat(),
            "--score-start",
            score_start.isoformat(),
            "--score-end",
            score_end.isoformat(),
            "--labels",
            str(labels_path),
            "--out",
            str(out_path),
        ]
    )
    assert exit_code == 0
    assert out_path.exists()

    active = pd.read_parquet(out_path)
    assert list(active.columns) == ["start", "end"]
    assert not active.empty
    assert getattr(active["start"].dtype, "tz", None) is None
    assert getattr(active["end"].dtype, "tz", None) is None
    assert (active["start"] <= active["end"]).all()
    assert (active["end"] <= score_end).all()

    # Alert occurs near the injected anomaly.
    margin = pd.Timedelta("30min")
    near_anomaly = (active["end"] >= anom_start_ts - margin) & (
        active["start"] <= anom_end_ts + margin
    )
    assert near_anomaly.any()

    # Alerts do not cover the whole scoring period.
    total_active = (active["end"] - active["start"]).sum()
    score_duration = score_end - score_start
    assert total_active < score_duration * 0.25


@pytest.mark.parametrize(
    ("mission", "bad_score_end"),
    [
        ("mission1", "2007-01-01T00:00:01"),
        ("mission1", "2007-06-01T00:00:00"),
        ("mission2", "2001-10-01T00:00:01"),
        ("mission2", "2002-01-01T00:00:00"),
    ],
)
def test_test_split_guard_rejects_after_cutoff_before_reading_channels(
    tmp_path: Path, mission: str, bad_score_end: str
) -> None:
    """Scoring past the mission test cutoff fails immediately before reading any files."""
    missing_dir = tmp_path / "does_not_exist"
    missing_labels = tmp_path / "missing_labels.csv"
    out_path = tmp_path / "active.parquet"

    with pytest.raises(ValueError, match="test cutoff"):
        run_smed.run_smed_channels(
            channels_dir=missing_dir,
            channels=["channel_41"],
            mission=mission,
            max_gap=pd.Timedelta("10min"),
            warmup_start=pd.Timestamp("2000-01-01"),
            score_start=pd.Timestamp("2000-06-01"),
            score_end=pd.Timestamp(bad_score_end),
            labels_path=missing_labels,
            out_path=out_path,
        )

    assert not out_path.exists()


def test_cli_test_split_guard_exits_nonzero(tmp_path: Path) -> None:
    """CLI exits with non-zero status when score-end exceeds the mission test cutoff."""
    with pytest.raises(SystemExit) as exc_info:
        run_smed.main(
            [
                "--channels-dir",
                str(tmp_path / "missing"),
                "--channels",
                "channel_41",
                "--mission",
                "mission1",
                "--max-gap",
                "10min",
                "--warmup-start",
                "2006-01-01T00:00:00",
                "--score-start",
                "2006-06-01T00:00:00",
                "--score-end",
                "2007-01-01T00:00:01",
                "--labels",
                str(tmp_path / "missing.csv"),
                "--out",
                str(tmp_path / "active.parquet"),
            ]
        )
    assert exc_info.value.code != 0


def test_sample_exactly_at_the_end_is_not_scored(tmp_path: Path, monkeypatch) -> None:
    """The first sample of the test period sits exactly at the cutoff and must stay out."""
    cutoff = run_smed.TEST_START["mission1"]
    step = pd.Timedelta("10s")
    channel = _make_periodic_channel(cutoff - 2_600 * step, 2_601)
    assert channel["timestamp"].iloc[-1] == cutoff
    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    channel.to_parquet(channels_dir / "channel_41.parquet", index=False)
    _write_labels_csv(tmp_path / "labels.csv", [])
    lengths = []

    def record(values, threshold):
        lengths.append(len(values))
        return original(values, threshold)

    original = run_smed.run_windows
    monkeypatch.setattr(run_smed, "run_windows", record)
    run_smed.run_smed_channels(
        channels_dir=channels_dir,
        channels=["channel_41"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=cutoff - 2_600 * step,
        score_start=cutoff - 1_300 * step,
        score_end=cutoff,
        labels_path=tmp_path / "labels.csv",
        out_path=tmp_path / "active.parquet",
    )
    assert lengths == [1_300, 1_300]  # Warm-up and scoring, without the last sample.


def test_future_changes_do_not_alter_past_alerts(tmp_path: Path) -> None:
    """Mutating telemetry and labels in the future does not change earlier alerts."""
    warmup_start = pd.Timestamp("2006-02-01 00:00:00")
    n_warmup = 1_400
    n_score = 2_000
    step_s = 10

    base_df = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=step_s, seed=11)
    score_start = base_df["timestamp"].iloc[n_warmup]
    score_end = base_df["timestamp"].iloc[-1]

    # Inject an early anomaly in scoring.
    early_idx = n_warmup + 1_000
    base_df.loc[early_idx : early_idx + 50, "value"] += np.float32(7.0)

    # Mutation point strictly after the early anomaly and its query windows.
    mutate_idx = n_warmup + 1_500
    mutate_ts = base_df["timestamp"].iloc[mutate_idx]

    mutated_df = base_df.copy()
    mutated_df.loc[mutate_idx:, "value"] = np.float32(50.0)

    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    base_df.to_parquet(dir_a / "channel_41.parquet", index=False)
    mutated_df.to_parquet(dir_b / "channel_41.parquet", index=False)

    labels_a = tmp_path / "labels_a.csv"
    labels_b = tmp_path / "labels_b.csv"
    _write_labels_csv(labels_a, [])
    # Add a future label after score_start in B: must not affect warm-up threshold.
    _write_labels_csv(
        labels_b,
        [
            {
                "ID": "id_future",
                "Channel": "channel_41",
                "StartTime": (score_start + pd.Timedelta("10min")).isoformat(),
                "EndTime": (score_start + pd.Timedelta("20min")).isoformat(),
            }
        ],
    )

    active_a = run_smed.run_smed_channels(
        channels_dir=dir_a,
        channels=["channel_41"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=labels_a,
        out_path=tmp_path / "out_a.parquet",
    )
    active_b = run_smed.run_smed_channels(
        channels_dir=dir_b,
        channels=["channel_41"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=labels_b,
        out_path=tmp_path / "out_b.parquet",
    )

    # Up to the very instant of the change, both runs must be in the same alarm state.
    past_a, past_b = (
        spans[spans["start"] < mutate_ts].assign(
            end=lambda x: x["end"].clip(upper=mutate_ts - pd.Timedelta("1us"))
        )
        for spans in (active_a, active_b)
    )
    assert not past_a.empty
    pd.testing.assert_frame_equal(past_a, past_b)


def test_alarm_starts_when_its_window_is_complete_and_stops_at_a_gap() -> None:
    """An alarm is dated at the last sample SMED needed, and does not cross a gap."""
    minute = pd.Timedelta("1min")
    times = pd.Series(pd.date_range("2006-03-01", periods=130, freq="1min"))
    times[112:] += pd.Timedelta("30min")  # Telemetry stops after sample 111.
    first = np.array([0, 5, 10, 15, 20])  # Their last samples are 99, 104, 109, 114 and 119.

    spans = run_smed.windows_to_spans(
        times, first, np.array([0, 1, 1, 1, 0]), max_gap=pd.Timedelta("10min")
    )
    merged = run_smed.merge_spans(spans)

    assert merged["start"].tolist() == [times[104], times[114]]
    assert merged["end"].tolist() == [
        times[111] + pd.Timedelta("10min"),
        times[114] + 5 * minute - pd.Timedelta("1us"),
    ]


def test_end_to_end_telemetry_gap_does_not_bridge_gap(tmp_path: Path) -> None:
    """End-to-end SMED run never produces an active span crossing a gap > max_gap."""
    warmup_start = pd.Timestamp("2006-04-01 00:00:00")
    n_warmup = 1_300
    n_before_gap = 1_100
    n_after_gap = 500
    step_s = 10

    df_first = _make_periodic_channel(
        warmup_start, n_warmup + n_before_gap, step_seconds=step_s, seed=19
    )
    last_before_gap = df_first["timestamp"].iloc[-1]
    gap_duration = pd.Timedelta("45min")
    first_after_gap = last_before_gap + gap_duration

    df_second = _make_periodic_channel(first_after_gap, n_after_gap, step_seconds=step_s, seed=23)
    df = pd.concat([df_first, df_second], ignore_index=True)

    # Inject anomaly spanning the samples right before and right after the gap.
    gap_idx = n_warmup + n_before_gap
    df.loc[gap_idx - 120 : gap_idx + 120, "value"] += np.float32(8.0)

    score_start = df["timestamp"].iloc[n_warmup]
    score_end = df["timestamp"].iloc[-1]

    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    df.to_parquet(channels_dir / "channel_41.parquet", index=False)

    labels_path = tmp_path / "labels.csv"
    _write_labels_csv(labels_path, [])

    max_gap = pd.Timedelta("10min")
    active = run_smed.run_smed_channels(
        channels_dir=channels_dir,
        channels=["channel_41"],
        mission="mission1",
        max_gap=max_gap,
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=labels_path,
        out_path=tmp_path / "active.parquet",
    )

    assert not active.empty
    # No span may bridge the gap to first_after_gap.
    bridging = (active["start"] <= last_before_gap) & (active["end"] >= first_after_gap)
    assert not bridging.any()
    # Any span active into the gap closes causally at last_before_gap + max_gap.
    before = active[active["start"] <= last_before_gap]
    assert not before.empty
    assert (before["end"] <= last_before_gap + max_gap).all()


def test_warmup_excludes_labeled_windows(tmp_path: Path) -> None:
    """Labeled anomalies during warm-up are excluded from the Tukey threshold."""
    warmup_start = pd.Timestamp("2006-05-01 00:00:00")
    n_warmup = 1_500
    n_score = 1_500
    step_s = 10

    df = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=step_s, seed=31)
    # Huge anomaly in warm-up.
    wu_anom_start = 1_000
    wu_anom_end = 1_080
    df.loc[wu_anom_start:wu_anom_end, "value"] += np.float32(100.0)

    # Moderate anomaly in scoring.
    sc_anom_start = n_warmup + 1_000
    sc_anom_end = sc_anom_start + 50
    df.loc[sc_anom_start:sc_anom_end, "value"] += np.float32(4.0)

    score_start = df["timestamp"].iloc[n_warmup]
    score_end = df["timestamp"].iloc[-1]

    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    df.to_parquet(channels_dir / "channel_41.parquet", index=False)

    # Without the warm-up label, the huge warm-up anomaly inflates the Tukey threshold.
    empty_labels = tmp_path / "empty_labels.csv"
    _write_labels_csv(empty_labels, [])
    active_unlabeled = run_smed.run_smed_channels(
        channels_dir=channels_dir,
        channels=["channel_41"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=empty_labels,
        out_path=tmp_path / "active_unlabeled.parquet",
    )

    # With the warm-up anomaly labeled, those windows are excluded and the scoring anomaly fires.
    with_labels = tmp_path / "with_labels.csv"
    _write_labels_csv(
        with_labels,
        [
            {
                "ID": "id_wu",
                "Channel": "channel_41",
                "StartTime": df["timestamp"].iloc[wu_anom_start].isoformat(),
                "EndTime": df["timestamp"].iloc[wu_anom_end].isoformat(),
            }
        ],
    )
    active_labeled = run_smed.run_smed_channels(
        channels_dir=channels_dir,
        channels=["channel_41"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=with_labels,
        out_path=tmp_path / "active_labeled.parquet",
    )

    assert active_unlabeled.empty
    assert not active_labeled.empty


@pytest.mark.parametrize("mission", ["mission1", "mission2"])
def test_test_period_is_dropped_while_reading(tmp_path: Path, mission: str) -> None:
    """Rows from the cutoff on never reach the program, whatever they contain."""
    folder = tmp_path.with_name(mission)
    (folder / "channels").mkdir(parents=True)
    cutoff = run_smed.TEST_START[mission]
    step = pd.Timedelta("10s")
    channel = _make_periodic_channel(cutoff - 2_600 * step, 2_600)
    # Unsorted rows in the test period: noticing them would mean having read them.
    later = pd.DataFrame({"timestamp": [cutoff + step, cutoff], "value": [1e9, -1e9]})
    channel = pd.concat([channel, later.astype({"value": np.float32})], ignore_index=True)
    channel.to_parquet(folder / "channels" / "channel_18.parquet", index=False)
    _write_labels_csv(folder / "labels.csv", [])
    active = run_smed.run_smed_channels(
        channels_dir=folder / "channels",
        channels=["channel_18"],
        mission=mission,
        max_gap=pd.Timedelta("10min"),
        warmup_start=cutoff - 2_600 * step,
        score_start=cutoff - 1_300 * step,
        score_end=cutoff,
        labels_path=folder / "labels.csv",
        out_path=folder / "active.parquet",
    )
    assert active.empty


@pytest.mark.parametrize(
    ("channels_dir", "labels", "channel"),
    [
        # Scoring Mission2 as if it were Mission1 would reach its test period.
        ("mission2/channels", "mission2/labels.csv", "channel_18"),
        ("mission1/channels", "mission2/labels.csv", "channel_18"),
        ("mission2/channels", "mission1/labels.csv", "channel_18"),
        ("mission1/../mission2/channels", "mission1/../mission2/labels.csv", "channel_18"),
        ("mission1/channels", "mission1/labels.csv", "../../mission2/channels/channel_18"),
    ],
)
def test_data_from_another_mission_is_rejected_before_reading(
    tmp_path: Path, monkeypatch, channels_dir: str, labels: str, channel: str
) -> None:
    """Nothing is read unless every path belongs to the folder of the mission."""

    def fail(*args, **kwargs):
        pytest.fail("It read a file before checking the folder")

    monkeypatch.setattr(run_smed.pd, "read_csv", fail)
    monkeypatch.setattr(run_smed.pd, "read_parquet", fail)
    root = tmp_path.parent
    with pytest.raises(ValueError, match="mission1"):
        run_smed.run_smed_channels(
            channels_dir=root / channels_dir,
            channels=[channel],
            mission="mission1",
            max_gap=pd.Timedelta("1h"),
            warmup_start=pd.Timestamp("2001-01-01"),
            score_start=pd.Timestamp("2001-06-01"),
            score_end=pd.Timestamp("2002-01-01"),
            labels_path=root / labels,
            out_path=root / "active.parquet",
        )


def test_warmup_only_uses_events_finished_before_scoring(tmp_path: Path) -> None:
    """An event still open when scoring starts has not been confirmed by anyone yet."""
    path = tmp_path / "labels.csv"
    rows = [
        ("done", "channel_1", "2006-01-01T00:00:00Z", "2006-01-02T00:00:00Z"),
        # This interval ended, but its event goes on in another channel.
        ("just ended", "channel_1", "2006-01-03T00:00:00Z", "2006-01-05T00:00:00Z"),
        ("open", "channel_1", "2006-01-03T00:00:00Z", "2006-01-04T00:00:00Z"),
        ("open", "channel_2", "2006-01-03T00:00:00Z", "2006-01-06T00:00:00Z"),
    ]
    _write_labels_csv(path, rows)
    assert run_smed.load_prior_labels(path, pd.Timestamp("2006-01-05"))["ID"].tolist() == ["done"]
    assert len(run_smed.load_prior_labels(path, pd.Timestamp("2006-01-07"))) == 4


def test_multichannel_union_merges_and_handles_empty(tmp_path: Path) -> None:
    """Multiple channels are unioned into sorted disjoint closed intervals."""
    warmup_start = pd.Timestamp("2006-06-01 00:00:00")
    n_warmup = 1_300
    n_score = 1_600
    step_s = 10

    df1 = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=step_s, seed=41)
    df2 = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=step_s, seed=42)

    # Overlapping anomalies on ch41 and ch42, plus a disjoint one on ch42.
    df1.loc[n_warmup + 950 : n_warmup + 1_000, "value"] += np.float32(8.0)
    df2.loc[n_warmup + 970 : n_warmup + 1_020, "value"] += np.float32(8.0)
    df2.loc[n_warmup + 1_350 : n_warmup + 1_400, "value"] += np.float32(8.0)

    score_start = df1["timestamp"].iloc[n_warmup]
    score_end = df1["timestamp"].iloc[-1]

    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    df1.to_parquet(channels_dir / "channel_41.parquet", index=False)
    df2.to_parquet(channels_dir / "channel_42.parquet", index=False)

    labels_path = tmp_path / "labels.csv"
    _write_labels_csv(labels_path, [])

    active = run_smed.run_smed_channels(
        channels_dir=channels_dir,
        channels=["channel_41", "channel_42"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=labels_path,
        out_path=tmp_path / "active.parquet",
    )

    assert len(active) >= 2
    # Sorted and strictly disjoint.
    assert (active["start"].iloc[1:].to_numpy() > active["end"].iloc[:-1].to_numpy()).all()
    assert (active["end"] <= score_end).all()


def test_only_allowed_tsadbench_imports() -> None:
    """run_smed.py must only import run_algorithm and distance functions from tsadbench."""
    source_path = Path(run_smed.__file__).resolve()
    tree = ast.parse(source_path.read_text(encoding="utf-8"))

    allowed_modules = {
        "tsadbench.detectors.smed.core": {"run_algorithm"},
        "tsadbench.detectors.smed.distance": {"best_match", "mass", "fft_convolve"},
    }
    imported_tsadbench: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("tsadbench"):
                    pytest.fail(f"Forbidden bare import from tsadbench: {alias.name}")
        elif (
            isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("tsadbench")
        ):
            allowed_names = allowed_modules.get(node.module)
            assert allowed_names is not None, f"Forbidden tsadbench module: {node.module}"
            for alias in node.names:
                assert alias.name in allowed_names, (
                    f"Forbidden symbol {alias.name!r} from {node.module}"
                )
                imported_tsadbench.append((node.module, alias.name))

    assert ("tsadbench.detectors.smed.core", "run_algorithm") in imported_tsadbench
    assert ("tsadbench.detectors.smed.distance", "best_match") in imported_tsadbench


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_provenance_json_records_metadata_and_sha256(tmp_path: Path) -> None:
    """Running SMED writes an accompanying JSON with config, git state and SHA-256 digests."""
    warmup_start = pd.Timestamp("2006-06-01 00:00:00")
    n_warmup, n_score = 1_300, 1_500
    df1 = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=10, seed=51)
    df2 = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=10, seed=52)
    df1.loc[n_warmup + 950 : n_warmup + 1_000, "value"] += np.float32(8.0)

    score_start = df1["timestamp"].iloc[n_warmup]
    score_end = df1["timestamp"].iloc[-1]

    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    ch1 = channels_dir / "channel_41.parquet"
    ch2 = channels_dir / "channel_42.parquet"
    df1.to_parquet(ch1, index=False)
    df2.to_parquet(ch2, index=False)

    labels_path = tmp_path / "labels.csv"
    _write_labels_csv(labels_path, [])

    out_path = tmp_path / "2006-06-01_2006-06-02.parquet"
    run_smed.run_smed_channels(
        channels_dir=channels_dir,
        channels=["channel_41", "channel_42"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=labels_path,
        out_path=out_path,
    )

    json_path = out_path.with_suffix(".json")
    assert json_path.is_file()
    assert not list(tmp_path.glob("*.tmp"))

    meta = json.loads(json_path.read_text(encoding="utf-8"))
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=Path(run_smed.__file__).parent,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert meta["commit"] == head
    assert isinstance(meta["uncommitted_changes"], bool)
    assert meta["mission"] == "mission1"
    assert meta["dates"] == {
        "warmup_start": warmup_start.isoformat(),
        "score_start": score_start.isoformat(),
        "score_end": score_end.isoformat(),
    }
    assert meta["channels"] == ["channel_41", "channel_42"]
    assert meta["parameters"] == {
        "max_gap": str(pd.Timedelta("10min")),
        "query_length": run_smed.QUERY_LENGTH,
        "reference_length": run_smed.REFERENCE_LENGTH,
        "slide_length": run_smed.SLIDE_LENGTH,
        "tukey_k": run_smed.TUKEY_K,
        "tukey_p": run_smed.TUKEY_P,
    }
    assert {"python", "numpy", "pandas", "pyarrow", "tsadbench"} <= set(meta["versions"])
    assert meta["labels_sha256"] == {"labels.csv": _sha256(labels_path)}
    assert meta["channels_sha256"] == {
        "channel_41.parquet": _sha256(ch1),
        "channel_42.parquet": _sha256(ch2),
    }
    assert meta["output_sha256"] == {out_path.name: _sha256(out_path)}


def test_provenance_changes_no_alarms(tmp_path: Path) -> None:
    """Provenance recording produces the exact same alarm spans as before on synthetic data."""
    warmup_start = pd.Timestamp("2006-06-01 00:00:00")
    n_warmup, n_score = 1_400, 1_800
    df1 = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=10, seed=101)
    df2 = _make_periodic_channel(warmup_start, n_warmup + n_score, step_seconds=10, seed=202)
    df1.loc[900:960, "value"] += np.float32(50.0)
    df1.loc[n_warmup + 950 : n_warmup + 1_010, "value"] += np.float32(8.0)
    df2.loc[n_warmup + 970 : n_warmup + 1_030, "value"] += np.float32(8.0)
    df2.loc[n_warmup + 1_400 : n_warmup + 1_450, "value"] += np.float32(7.0)
    df1.loc[n_warmup + 1_200 :, "timestamp"] += pd.Timedelta("30min")

    score_start = df2["timestamp"].iloc[n_warmup]
    score_end = df2["timestamp"].iloc[-1]

    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    df1.to_parquet(channels_dir / "channel_41.parquet", index=False)
    df2.to_parquet(channels_dir / "channel_42.parquet", index=False)

    labels_path = tmp_path / "labels.csv"
    _write_labels_csv(
        labels_path,
        [
            {
                "ID": "wu1",
                "Channel": "channel_41",
                "StartTime": df1["timestamp"].iloc[900].isoformat(),
                "EndTime": df1["timestamp"].iloc[960].isoformat(),
            }
        ],
    )

    # Golden spans recorded from the unmodified runner before adding provenance.
    expected_before = pd.DataFrame(
        {
            "start": pd.to_datetime(["2006-06-01T06:32:20", "2006-06-01T07:47:20"]),
            "end": pd.to_datetime(["2006-06-01T07:02:19.999999", "2006-06-01T08:12:19.999999"]),
        },
        dtype="datetime64[us]",
    )

    out_path = tmp_path / "active.parquet"
    active = run_smed.run_smed_channels(
        channels_dir=channels_dir,
        channels=["channel_41", "channel_42"],
        mission="mission1",
        max_gap=pd.Timedelta("10min"),
        warmup_start=warmup_start,
        score_start=score_start,
        score_end=score_end,
        labels_path=labels_path,
        out_path=out_path,
    )
    saved = pd.read_parquet(out_path)
    pd.testing.assert_frame_equal(active, expected_before)
    pd.testing.assert_frame_equal(saved, expected_before)


@pytest.mark.parametrize("bad_value", [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize("where", ["warm-up", "scoring"])
def test_nonfinite_values_raise_value_error_with_channel_name(
    tmp_path: Path, bad_value: float, where: str
) -> None:
    """Any NaN or Inf in warm-up or scoring fails loudly with the channel name."""
    warmup_start = pd.Timestamp("2006-01-01 00:00:00")
    df = _make_periodic_channel(warmup_start, 2_600, step_seconds=10, seed=9)
    idx = 900 if where == "warm-up" else 2_000
    df.loc[idx, "value"] = np.float32(bad_value)

    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()
    df.to_parquet(channels_dir / "channel_41.parquet", index=False)
    labels_path = tmp_path / "labels.csv"
    _write_labels_csv(labels_path, [])

    with pytest.raises(ValueError, match="channel_41"):
        run_smed.run_smed_channels(
            channels_dir=channels_dir,
            channels=["channel_41"],
            mission="mission1",
            max_gap=pd.Timedelta("1h"),
            warmup_start=df["timestamp"].iloc[0],
            score_start=df["timestamp"].iloc[1_300],
            score_end=df["timestamp"].iloc[-1],
            labels_path=labels_path,
            out_path=tmp_path / "active.parquet",
        )


def test_validate_test_guard_rejects_nat_tz_and_unknown_mission() -> None:
    """validate_test_guard rejects NaT, timezone-aware dates, and unknown missions."""
    with pytest.raises(ValueError):
        run_smed.validate_test_guard("mission1", pd.NaT)
    with pytest.raises(ValueError):
        run_smed.validate_test_guard("mission1", pd.Timestamp("2006-01-01", tz="UTC"))
    with pytest.raises(ValueError):
        run_smed.validate_test_guard("mission99", pd.Timestamp("2006-01-01"))


def _clip_spans_up_to(spans: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """Restrict closed spans to (-inf, cutoff]."""
    kept = spans[spans["start"] <= cutoff].copy()
    kept["end"] = kept["end"].clip(upper=cutoff)
    return kept.reset_index(drop=True)


def test_windows_to_spans_truncation_causality_and_score_end_clip() -> None:
    """Truncating telemetry at any T must not alter spans clipped to (-inf, T]."""
    max_gap = pd.Timedelta("10min")
    tick = pd.Timedelta("1us")
    warmup_start = pd.Timestamp("2006-05-01 00:00:00")
    df = _make_periodic_channel(warmup_start, 2_800, step_seconds=10, seed=13)
    warmup = df.iloc[:1_200].reset_index(drop=True)
    scored = df.iloc[1_200:].copy().reset_index(drop=True)

    # Inject alarms across a short gap (<= max_gap), exact == max_gap, long gap (> max_gap),
    # and right up to the final sample near score_end.
    scored.loc[890:940, "value"] += np.float32(10.0)
    scored.loc[1_040:1_090, "value"] += np.float32(10.0)
    scored.loc[1_200:1_260, "value"] += np.float32(10.0)
    scored.loc[1_560:, "value"] += np.float32(10.0)

    scored.loc[915:, "timestamp"] += pd.Timedelta("5min")  # <= max_gap
    scored.loc[1_065:, "timestamp"] += max_gap - pd.Timedelta("10s")  # exact == max_gap
    scored.loc[1_225:, "timestamp"] += pd.Timedelta("30min")  # > max_gap

    score_end = scored["timestamp"].iloc[-1] + pd.Timedelta("20s")
    threshold = run_smed.learn_threshold(warmup, pd.DataFrame(columns=["StartTime", "EndTime"]))
    alarms, first, _ = run_smed.run_windows(scored["value"], threshold)
    full_spans = run_smed.merge_spans(
        run_smed.windows_to_spans(
            scored["timestamp"], first, alarms, max_gap=max_gap, score_end=score_end
        )
    )
    assert not full_spans.empty
    assert (full_spans["end"] < score_end).all()
    assert full_spans["end"].iloc[-1] == score_end - tick

    # Probe exact boundary instants around every gap plus evenly spaced instants.
    ts = scored["timestamp"]
    probe_times: list[pd.Timestamp] = [score_end - pd.Timedelta("5s"), score_end - tick]
    for gap_idx in (914, 1_064, 1_224):
        t_before, t_after = ts.iloc[gap_idx], ts.iloc[gap_idx + 1]
        probe_times.extend(
            [
                t_before,
                t_before + tick,
                t_before + max_gap - tick,
                t_before + max_gap,
                t_before + max_gap + tick,
                t_after - tick,
                t_after,
            ]
        )
    probe_times.extend(ts.iloc[range(850, len(ts), 40)].tolist())

    for cutoff in probe_times:
        if cutoff >= score_end:
            continue
        truncated = scored[scored["timestamp"] <= cutoff].reset_index(drop=True)
        if len(truncated) < run_smed.REFERENCE_LENGTH + run_smed.QUERY_LENGTH + 1:
            trunc_spans = pd.DataFrame(columns=["start", "end"], dtype="datetime64[us]")
        else:
            t_alarms, t_first, _ = run_smed.run_windows(truncated["value"], threshold)
            trunc_spans = run_smed.merge_spans(
                run_smed.windows_to_spans(
                    truncated["timestamp"],
                    t_first,
                    t_alarms,
                    max_gap=max_gap,
                    score_end=score_end,
                )
            )
        pd.testing.assert_frame_equal(
            _clip_spans_up_to(full_spans, cutoff), _clip_spans_up_to(trunc_spans, cutoff)
        )


def test_learn_threshold_uses_inclusive_query_end_index() -> None:
    """A label right after the last sample of a query window does not exclude that window."""
    times = pd.date_range("2006-01-01", periods=1_200, freq="10s")
    values = np.sin(np.arange(1_200) * 0.1).astype(np.float32)
    # Last window is first=1095 (samples 1095..1194); spike in 1190..1194 hits only that window.
    values[1_190:1_195] += np.float32(50.0)
    warmup = pd.DataFrame({"timestamp": times, "value": values})
    empty = pd.DataFrame(columns=["ID", "Channel", "StartTime", "EndTime"])
    just_after = pd.DataFrame(
        [{"ID": "e1", "Channel": "c", "StartTime": times[1_195], "EndTime": times[1_195]}]
    )
    at_end = pd.DataFrame(
        [{"ID": "e1", "Channel": "c", "StartTime": times[1_194], "EndTime": times[1_194]}]
    )
    th_empty = run_smed.learn_threshold(warmup, empty)
    assert run_smed.learn_threshold(warmup, just_after) == pytest.approx(th_empty)
    assert run_smed.learn_threshold(warmup, at_end) < th_empty / 10.0


def _claimed_repository(tmp_path: Path, monkeypatch) -> tuple[Path, Path, dict[str, object]]:
    """Create a repository with an open claim and make the runner believe it lives there."""
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    git("init", "--quiet")
    who = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
    git(*who, "commit", "--quiet", "--allow-empty", "-m", "Freeze")
    monkeypatch.setattr(run_smed, "git", git)
    plan = {
        "mission": "mission1",
        "warmup_start": "2006-12-01T00:00:00",
        "score_start": "2007-01-01T00:00:00",
        "score_end": "2007-02-01T00:00:00",
        "channels": ["channel_41"],
        "max_gap": "0 days 01:00:00",
    }
    claim = {"commit": git("rev-parse", "HEAD"), "state": "started", "smed": {"mission1": plan}}
    path = repo / ".git" / "test-runs" / "final.json"
    path.parent.mkdir()
    path.write_text(json.dumps(claim), encoding="utf-8")
    return repo, path, plan


def test_the_test_period_opens_only_with_the_exact_claim(tmp_path: Path, monkeypatch) -> None:
    repo, path, plan = _claimed_repository(tmp_path, monkeypatch)
    run_smed.validate_claim(path, plan)
    for change in (
        {"mission": "mission2"},
        {"score_end": "2007-03-01T00:00:00"},
        {"warmup_start": "2006-11-01T00:00:00"},
        {"channels": ["channel_42"]},
        {"max_gap": "0 days 02:00:00"},
    ):
        with pytest.raises(ValueError, match="differ from the claim"):
            run_smed.validate_claim(path, plan | change)

    copy = tmp_path / "final.json"
    copy.write_bytes(path.read_bytes())
    with pytest.raises(ValueError, match="claim of this repository"):
        run_smed.validate_claim(copy, plan)

    (repo / "new.py").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="Uncommitted"):
        run_smed.validate_claim(path, plan)
    (repo / "new.py").unlink()

    claim = json.loads(path.read_text(encoding="utf-8"))
    for change in ({"state": "measured"}, {"state": "published"}, {"commit": "0" * 40}):
        path.write_text(json.dumps(claim | change), encoding="utf-8")
        with pytest.raises(ValueError, match="not open"):
            run_smed.validate_claim(path, plan)


def test_a_claim_is_compared_before_reading_data(tmp_path: Path, monkeypatch) -> None:
    """The folder has no data: a wrong request must fail because of the claim."""
    _, path, plan = _claimed_repository(tmp_path, monkeypatch)
    dates = {key: pd.Timestamp(plan[key]) for key in ("warmup_start", "score_start", "score_end")}
    options = dates | {
        "channels_dir": tmp_path / "channels",
        "labels_path": tmp_path / "labels.csv",
        "channels": ["channel_41"],
        "mission": "mission1",
        "max_gap": pd.Timedelta("1h"),
        "out_path": tmp_path / "out.parquet",
    }
    with pytest.raises(ValueError, match="differ from the claim"):
        run_smed.run_smed_channels(**options | {"channels": ["channel_42"]}, claim=path)
    with pytest.raises(ValueError):  # Without the claim, the test period stays closed.
        run_smed.run_smed_channels(**options)
    with pytest.raises(FileNotFoundError):  # With it, the runner reaches the data.
        run_smed.run_smed_channels(**options, claim=path)
