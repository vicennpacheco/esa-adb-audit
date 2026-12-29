"""Tests for the official ESA-ADB GlobalSTD 5-sigma Mission1 light replica."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from esa_audit.grid import STEP
from esa_audit.replica import (
    MISSION1_LIGHT_CHANNELS,
    EventWiseScore,
    align_official_grid,
    corrected_event_wise,
    fit_official_global_std,
    main,
    prepare_official_channel,
    run_replica,
)


def _ts(value: str) -> pd.Timestamp:
    return pd.Timestamp(value)


def _empty_channel_labels() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "StartTime": pd.Series(dtype="datetime64[us]"),
            "EndTime": pd.Series(dtype="datetime64[us]"),
            "Category": pd.Series(dtype="object"),
        }
    )


def test_prepare_official_channel_splits_train_inclusive_and_test_exclusive() -> None:
    cutoff = _ts("2007-01-01 00:00:00")
    channel = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                [
                    "2006-12-31 23:59:30",
                    "2007-01-01 00:00:00",
                    "2007-01-01 00:00:30",
                    "2007-01-01 00:01:00",
                ]
            ),
            "value": [1.0, 2.0, 3.0, 4.0],
        }
    )
    labels = _empty_channel_labels()

    train_vals, train_lbls = prepare_official_channel(channel, labels, split="train", cutoff=cutoff)
    test_vals, test_lbls = prepare_official_channel(channel, labels, split="test", cutoff=cutoff)

    assert train_vals.index.tolist() == [_ts("2006-12-31 23:59:30"), _ts("2007-01-01 00:00:00")]
    assert train_vals.dtype == np.float32
    assert train_lbls.dtype == np.uint8
    np.testing.assert_array_equal(train_vals.to_numpy(), np.array([1.0, 2.0], dtype=np.float32))

    assert test_vals.index.tolist() == [_ts("2007-01-01 00:00:30"), _ts("2007-01-01 00:01:00")]
    np.testing.assert_array_equal(test_vals.to_numpy(), np.array([3.0, 4.0], dtype=np.float32))
    np.testing.assert_array_equal(test_lbls.to_numpy(), np.array([0, 0], dtype=np.uint8))


def test_prepare_official_channel_restores_lost_anomaly_and_rare_not_gap() -> None:
    cutoff = _ts("2007-01-01 00:00:00")
    channel = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(
                [
                    # Bin [00:00:30, 00:01:00): two anomalies then nominal -> restore last anomaly (99) at 00:01:00
                    "2007-01-01 00:00:35",
                    "2007-01-01 00:00:40",
                    "2007-01-01 00:00:50",
                    # Bin [00:01:30, 00:02:00): rare then nominal -> restore rare (88) at 00:02:00
                    "2007-01-01 00:01:35",
                    "2007-01-01 00:01:50",
                    # Bin [00:02:30, 00:03:00): gap then nominal -> do NOT restore, keep nominal (3)
                    "2007-01-01 00:02:35",
                    "2007-01-01 00:02:50",
                    # Bin [00:03:30, 00:04:00): anomaly then anomaly -> last is already annotated (60)
                    "2007-01-01 00:03:35",
                    "2007-01-01 00:03:50",
                ]
            ),
            "value": [55.0, 99.0, 1.0, 88.0, 2.0, 77.0, 3.0, 50.0, 60.0],
        }
    )
    labels = pd.DataFrame(
        {
            "StartTime": pd.to_datetime(
                [
                    "2007-01-01 00:00:35",
                    "2007-01-01 00:01:35",
                    "2007-01-01 00:02:35",
                    "2007-01-01 00:03:35",
                ]
            ),
            "EndTime": pd.to_datetime(
                [
                    "2007-01-01 00:00:45",
                    "2007-01-01 00:01:40",
                    "2007-01-01 00:02:40",
                    "2007-01-01 00:03:55",
                ]
            ),
            "Category": ["Anomaly", "Rare Event", "Communication Gap", "Anomaly"],
        }
    )

    vals, lbls = prepare_official_channel(channel, labels, split="test", cutoff=cutoff)

    assert vals.loc[_ts("2007-01-01 00:01:00")] == np.float32(99.0)
    assert lbls.loc[_ts("2007-01-01 00:01:00")] == np.uint8(1)

    assert vals.loc[_ts("2007-01-01 00:02:00")] == np.float32(88.0)
    assert lbls.loc[_ts("2007-01-01 00:02:00")] == np.uint8(2)

    assert vals.loc[_ts("2007-01-01 00:03:00")] == np.float32(3.0)
    assert lbls.loc[_ts("2007-01-01 00:03:00")] == np.uint8(0)

    assert vals.loc[_ts("2007-01-01 00:04:00")] == np.float32(60.0)
    assert lbls.loc[_ts("2007-01-01 00:04:00")] == np.uint8(1)


def test_prepare_and_align_initializes_first_bin_and_backfills() -> None:
    cutoff = _ts("2007-01-01 00:00:00")
    ch1 = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2007-01-01 00:00:05", "2007-01-01 00:00:55"]),
            "value": [10.0, 20.0],
        }
    )
    ch2 = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2007-01-01 00:01:00", "2007-01-01 00:01:30"]),
            "value": [30.0, 40.0],
        }
    )
    labels = _empty_channel_labels()

    p1 = prepare_official_channel(ch1, labels, split="test", cutoff=cutoff)
    p2 = prepare_official_channel(ch2, labels, split="test", cutoff=cutoff)
    grid, lbl_grid = align_official_grid({"ch1": p1, "ch2": p2})

    expected_idx = pd.date_range("2007-01-01 00:00:00", "2007-01-01 00:01:30", freq=STEP)
    assert grid.index.equals(expected_idx)
    np.testing.assert_array_equal(
        grid["ch1"].to_numpy(), np.array([10.0, 10.0, 20.0, 20.0], dtype=np.float32)
    )
    np.testing.assert_array_equal(
        grid["ch2"].to_numpy(), np.array([30.0, 30.0, 30.0, 40.0], dtype=np.float32)
    )
    assert (lbl_grid.to_numpy() == 0).all()


def test_prepare_official_channel_empty_split_raises() -> None:
    channel = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2006-01-01 00:00:00"]),
            "value": [1.0],
        }
    )
    with pytest.raises(ValueError, match="test"):
        prepare_official_channel(
            channel, _empty_channel_labels(), split="test", cutoff=_ts("2007-01-01")
        )


def test_fit_official_global_std_excludes_annotations_and_uses_float32_ddof0() -> None:
    index = pd.date_range("2006-01-01 00:00:00", periods=6, freq=STEP)
    grid = pd.DataFrame(
        {
            "ch1": np.array([10.0, 20.0, 999.0, 888.0, 777.0, 30.0], dtype=np.float32),
            "const": np.array([5.0, 5.0, 5.0, 5.0, 5.0, 5.0], dtype=np.float32),
        },
        index=index,
    )
    labels = pd.DataFrame(
        {
            "ch1": np.array([0, 0, 1, 2, 3, 0], dtype=np.uint8),
            "const": np.array([0, 0, 0, 0, 0, 0], dtype=np.uint8),
        },
        index=index,
    )

    model = fit_official_global_std(grid, labels)

    nominal = np.array([10.0, 20.0, 30.0], dtype=np.float32)
    assert model.mean["ch1"] == pytest.approx(float(np.mean(nominal)))
    assert model.std["ch1"] == pytest.approx(float(np.std(nominal, ddof=0)))
    assert model.mean["const"] == pytest.approx(5.0)
    assert model.std["const"] == pytest.approx(1.0)


def test_corrected_event_wise_hand_calculated_basic() -> None:
    # 00:00..00:10 at 1-minute step => 600 s total.
    # GT: id_1 [00:01, 00:02] (60s), id_2 [00:06, 00:07] (60s), rare [00:04, 00:05] (60s).
    # Nominal time = 600 - 180 = 420 s.
    # Pred runs: [00:01, 00:02) hits id_1 (TP=1, 0s nominal FP);
    #            [00:04, 00:05) hits rare (not TP, not FP, 0s nominal FP);
    #            [00:08, 00:09) in nominal (FP=1, 60s nominal FP).
    timestamps = pd.date_range("2020-01-01 00:00:00", periods=11, freq="1min")
    preds = np.array([0, 1, 0, 0, 1, 0, 0, 0, 1, 0, 0], dtype=np.uint8)
    y_true = pd.DataFrame(
        {
            "ID": ["id_1", "id_r", "id_2"],
            "StartTime": pd.to_datetime(
                ["2020-01-01 00:01:00", "2020-01-01 00:04:00", "2020-01-01 00:06:00"]
            ),
            "EndTime": pd.to_datetime(
                ["2020-01-01 00:02:00", "2020-01-01 00:05:00", "2020-01-01 00:07:00"]
            ),
            "Category": ["Anomaly", "Rare Event", "Anomaly"],
        }
    )

    score = corrected_event_wise(y_true, timestamps, preds)

    expected_precision = 0.5 * (1.0 - 60.0 / 420.0)
    expected_recall = 0.5
    expected_f05 = (1.25 * expected_precision * expected_recall) / (
        0.25 * expected_precision + expected_recall
    )
    assert score == EventWiseScore(
        tp=1,
        total=2,
        fp=1,
        precision=pytest.approx(expected_precision),
        recall=pytest.approx(expected_recall),
        f05=pytest.approx(expected_f05),
    )


def test_an_event_in_two_channels_takes_its_time_once() -> None:
    # 240 s in total. The event covers the same 60 s in both channels, so 180 s are nominal.
    timestamps = pd.date_range("2020-01-01", periods=5, freq="1min")
    y_true = pd.DataFrame(
        {"ID": "id_1", "StartTime": timestamps[1], "EndTime": timestamps[2], "Category": "Anomaly"},
        index=range(2),
    )
    score = corrected_event_wise(y_true, timestamps, np.array([0, 1, 0, 1, 0], dtype=np.uint8))
    assert (score.tp, score.fp) == (1, 1)
    assert score.precision == pytest.approx(0.5 * (1 - 60 / 180))


def test_corrected_event_wise_half_open_boundary_vs_closed_end() -> None:
    timestamps = pd.date_range("2020-01-01 00:00:00", periods=5, freq="1min")
    y_true = pd.DataFrame(
        {
            "ID": ["id_mid", "id_end"],
            "StartTime": pd.to_datetime(["2020-01-01 00:01:00", "2020-01-01 00:04:00"]),
            "EndTime": pd.to_datetime(["2020-01-01 00:02:00", "2020-01-01 00:04:00"]),
            "Category": ["Anomaly", "Anomaly"],
        }
    )
    # Run at index 0 -> half-open [00:00, 00:01), does NOT hit [00:01, 00:02] (FP=1).
    # Run at index 4 (last sample) -> closed [00:04, 00:04], DOES hit [00:04, 00:04] (TP=1).
    preds = np.array([1, 0, 0, 0, 1], dtype=np.uint8)

    score = corrected_event_wise(y_true, timestamps, preds)

    # Total = 240s, GT = 60s ([00:01, 00:02]) + 0s ([00:04, 00:04]) = 60s, nominal = 180s.
    # Nominal FP = 60s ([00:00, 00:01)), tnr = 1 - 60/180 = 2/3.
    assert score.tp == 1
    assert score.total == 2
    assert score.fp == 1
    assert score.recall == pytest.approx(0.5)
    assert score.precision == pytest.approx(0.5 * (2.0 / 3.0))


def test_corrected_event_wise_multi_interval_event_counted_once() -> None:
    timestamps = pd.date_range("2020-01-01 00:00:00", periods=6, freq="1min")
    y_true = pd.DataFrame(
        {
            "ID": ["id_1", "id_1"],
            "StartTime": pd.to_datetime(["2020-01-01 00:01:00", "2020-01-01 00:03:00"]),
            "EndTime": pd.to_datetime(["2020-01-01 00:02:00", "2020-01-01 00:04:00"]),
            "Category": ["Anomaly", "Anomaly"],
        }
    )
    preds = np.array([0, 1, 0, 1, 0, 0], dtype=np.uint8)

    score = corrected_event_wise(y_true, timestamps, preds)

    assert score.tp == 1
    assert score.total == 1
    assert score.fp == 0
    assert score.precision == pytest.approx(1.0)
    assert score.recall == pytest.approx(1.0)
    assert score.f05 == pytest.approx(1.0)


def test_corrected_event_wise_zero_predictions_and_invalid_inputs() -> None:
    timestamps = pd.date_range("2020-01-01 00:00:00", periods=4, freq="1min")
    y_true = pd.DataFrame(
        {
            "ID": ["id_1"],
            "StartTime": pd.to_datetime(["2020-01-01 00:01:00"]),
            "EndTime": pd.to_datetime(["2020-01-01 00:02:00"]),
            "Category": ["Anomaly"],
        }
    )
    score = corrected_event_wise(y_true, timestamps, np.zeros(4, dtype=np.uint8))
    assert score == EventWiseScore(tp=0, total=1, fp=0, precision=0.0, recall=0.0, f05=0.0)

    with pytest.raises(ValueError, match="length"):
        corrected_event_wise(y_true, timestamps, np.zeros(3, dtype=np.uint8))

    with pytest.raises(ValueError, match="empty"):
        corrected_event_wise(y_true, timestamps[:0], np.zeros(0, dtype=np.uint8))


def test_run_replica_and_cli_prints_only_aggregates_no_event_details(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    channels_dir = tmp_path / "channels"
    channels_dir.mkdir()

    train_ts = pd.date_range("2006-12-31 23:55:00", "2007-01-01 00:00:00", freq=STEP)
    # Test has a short spike inside bin [00:01:00, 00:01:30) followed by a nominal sample:
    # only the official sample restoration recovers it at 00:01:30!
    test_ts_ch41 = pd.to_datetime(
        [
            "2007-01-01 00:00:30",
            "2007-01-01 00:01:05",
            "2007-01-01 00:01:20",
            "2007-01-01 00:02:00",
            "2007-01-01 00:02:30",
            "2007-01-01 00:03:00",
        ]
    )
    test_vals_ch41 = [0.0, 100.0, 0.0, 0.0, 0.0, 0.0]

    for ch in MISSION1_LIGHT_CHANNELS:
        train_vals = np.resize(np.array([-1.0, 1.0], dtype=np.float32), len(train_ts))
        if ch == "channel_41":
            ts = train_ts.append(test_ts_ch41)
            vals = np.concatenate([train_vals, np.array(test_vals_ch41, dtype=np.float32)])
        else:
            test_ts = pd.date_range("2007-01-01 00:00:30", "2007-01-01 00:03:00", freq=STEP)
            ts = train_ts.append(test_ts)
            vals = np.concatenate([train_vals, np.zeros(len(test_ts), dtype=np.float32)])
        pd.DataFrame({"timestamp": ts, "value": vals}).to_parquet(
            channels_dir / f"{ch}.parquet", index=False
        )

    pd.DataFrame(
        {
            "ID": ["SECRET_TEST_ID_1", "SECRET_TEST_ID_1", "SECRET_TEST_ID_2"],
            "Channel": ["channel_41", "channel_42", "channel_41"],
            "StartTime": ["2007-01-01 00:01:05Z", "2007-01-01 00:01:05Z", "2007-01-01 00:02:30Z"],
            "EndTime": ["2007-01-01 00:01:10Z", "2007-01-01 00:02:00Z", "2007-01-01 00:02:45Z"],
        }
    ).to_csv(tmp_path / "labels.csv", index=False)
    pd.DataFrame(
        {
            "ID": ["SECRET_TEST_ID_1", "SECRET_TEST_ID_2"],
            "Category": ["Anomaly", "Anomaly"],
        }
    ).to_csv(tmp_path / "anomaly_types.csv", index=False)

    score = run_replica(tmp_path)
    assert score.tp == 1
    assert score.total == 2
    assert score.fp == 0
    assert score.recall == pytest.approx(0.5)
    assert score.precision == pytest.approx(1.0)

    exit_code = main(["--data", str(tmp_path)])
    captured = capsys.readouterr().out
    assert exit_code == 0
    assert "1 / 2" in captured
    assert "0.241" in captured
    assert "SECRET_TEST_ID" not in captured
    assert "2007-01-01" not in captured


def test_no_other_module_imports_replica() -> None:
    package_dir = Path(__file__).resolve().parents[1] / "src" / "esa_audit"
    importers: list[str] = []
    for py_file in sorted(package_dir.glob("*.py")):
        if py_file.name == "replica.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(
                    alias.name == "replica" or alias.name.endswith(".replica")
                    for alias in node.names
                ):
                    importers.append(py_file.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if (
                    mod == "replica"
                    or mod.endswith(".replica")
                    or any(alias.name == "replica" for alias in node.names)
                ):
                    importers.append(py_file.name)
    assert importers == []
