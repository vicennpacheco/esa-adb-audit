"""Official ESA-ADB benchmark replica: GlobalSTD 5-sigma on Mission1 light (anomalies only).

This module reproduces the published reference figure (recall 0.241 = 7/29, F0.5 0.211)
from the ESA Anomaly Detection Benchmark to verify our understanding of the benchmark
before adding anything new.

TEST-DATA ISOLATION:
This module is the ONLY authorized exception in the project that reads the test split
before the evaluation protocol is frozen, solely to reproduce the published aggregate
benchmark number. No other module in ``esa_audit`` may import it, and its CLI prints
only aggregate counts and metrics — never test event IDs, timestamps, or per-event
details.

Official source and license:
Preprocessing, GlobalSTD fitting, and corrected event-wise metrics are adapted from
``kplabs-pl/ESA-ADB`` (https://github.com/kplabs-pl/ESA-ADB), commit
``c0b6b7273e3700c22a2fc02187bf2ae293e7027d``, MIT License:
- ``notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py``
- ``TimeEval-algorithms/std/algorithm.py``
- ``timeeval/metrics/ESA_ADB_metrics.py`` and ``timeeval/metrics/utils.py``

Known differences from the official scripts:
1. ``align_official_grid`` builds ``full_index`` from the 6 Mission1 light channels
   (``channel_41``..``channel_46``) rather than all 76 channels plus telecommands, which
   could only differ at leading/trailing edges if another channel spanned wider bounds.
2. ``fit_official_global_std`` computes mean and std (``ddof=0``) in ``float32`` to match
   ``TimeEval-algorithms/std/algorithm.py``, instead of calling ``global_std.fit_global_std``
   which intentionally accumulates in ``float64``. Detection reuses ``global_std.detect``
   (``float64`` comparison, matching official ``np.loadtxt`` promotion).
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.global_std import GlobalStdModel, detect
from esa_audit.grid import STEP, resample_channel
from esa_audit.manifest import LIGHT_CHANNELS, TEST_START

MISSION1_LIGHT_CHANNELS: tuple[str, ...] = tuple(f"channel_{n}" for n in LIGHT_CHANNELS["mission1"])
OFFICIAL_TOL: float = 5.0
PUBLISHED_TP: int = 7
PUBLISHED_TOTAL: int = 29
PUBLISHED_RECALL: float = 0.241
PUBLISHED_F05: float = 0.211

_LABEL_CODE: dict[str, int] = {"Anomaly": 1, "Rare Event": 2}


@dataclass(frozen=True)
class EventWiseScore:
    """Aggregate corrected event-wise metrics (no per-event details)."""

    tp: int
    total: int
    fp: int
    precision: float
    recall: float
    f05: float


def _to_naive_utc(series: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(series):
        if series.dt.tz is not None:
            return series.dt.tz_convert("UTC").dt.tz_localize(None)
        return series.copy()
    return pd.to_datetime(series, format="mixed", utc=True).dt.tz_localize(None)


def prepare_official_channel(
    channel: pd.DataFrame,
    channel_labels: pd.DataFrame,
    *,
    split: str,
    cutoff: pd.Timestamp,
) -> tuple[pd.Series, pd.Series]:
    """Label raw samples, split train/test, resample to 30 s ZOH, and restore lost anomalies."""
    if split not in ("train", "test"):
        raise ValueError(f"Expected split 'train' or 'test', found {split!r}")

    timestamps = _to_naive_utc(channel["timestamp"]).reset_index(drop=True)
    if not timestamps.is_monotonic_increasing:
        raise ValueError("Channel timestamps must be sorted")

    values_raw = channel["value"].reset_index(drop=True).astype(np.float32)
    labels_raw = np.zeros(len(timestamps), dtype=np.uint8)

    if not channel_labels.empty:
        starts = _to_naive_utc(channel_labels["StartTime"])
        ends = _to_naive_utc(channel_labels["EndTime"])
        ts_index = pd.DatetimeIndex(timestamps)
        for start, end, category in zip(starts, ends, channel_labels["Category"], strict=True):
            code = _LABEL_CODE.get(category, 3)  # Gaps and other annotations map to 3.
            first = ts_index.searchsorted(start, side="left")
            after_last = ts_index.searchsorted(end, side="right")
            labels_raw[first:after_last] = code

    keep = (timestamps <= cutoff) if split == "train" else (timestamps > cutoff)
    if not keep.any():
        raise ValueError(f"No samples left in {split!r} split")

    ts_split = timestamps[keep].reset_index(drop=True)
    val_split = values_raw[keep].reset_index(drop=True)
    lbl_split = pd.Series(labels_raw[keep], dtype=np.uint8)

    index = pd.date_range(ts_split.iloc[0].floor(STEP), ts_split.iloc[-1].ceil(STEP), freq=STEP)
    split_df = pd.DataFrame({"timestamp": ts_split, "value": val_split, "label": lbl_split})

    resampled_vals = resample_channel(split_df[["timestamp", "value"]], index)
    latest_lbls = split_df.drop_duplicates("timestamp", keep="last").set_index("timestamp")["label"]
    resampled_lbls = latest_lbls.reindex(index, method="ffill")

    # Official prep initializes the first bin with the first raw sample.
    resampled_vals.iloc[0] = val_split.iloc[0]
    resampled_lbls.iloc[0] = lbl_split.iloc[0]
    resampled_lbls = resampled_lbls.astype(np.uint8)

    # Restore Anomaly (1) or Rare Event (2) samples lost when a 30 s bin ends with nominal (0).
    is_ann = (lbl_split == 1) | (lbl_split == 2)
    if is_ann.any():
        bins = ts_split.dt.floor(STEP)
        in_ann_bin = bins.isin(bins[is_ann].unique())
        sub = pd.DataFrame(
            {
                "bin": bins[in_ann_bin],
                "value": val_split[in_ann_bin],
                "label": lbl_split[in_ann_bin],
            }
        )
        grouped = sub.groupby("bin", sort=False)
        last_in_bin = grouped.last()
        lost_bins = last_in_bin.index[(grouped.size() > 1) & (last_in_bin["label"] == 0)]
        if len(lost_bins):
            ann_only = sub[(sub["label"] == 1) | (sub["label"] == 2)]
            restored = ann_only.groupby("bin", sort=False).last().loc[lost_bins]
            for bin_start, row in restored.iterrows():
                target = bin_start + STEP
                resampled_vals.loc[target] = np.float32(row["value"])
                resampled_lbls.loc[target] = np.uint8(row["label"])

    return resampled_vals.astype(np.float32), resampled_lbls.astype(np.uint8)


def align_official_grid(
    channels: dict[str, tuple[pd.Series, pd.Series]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Align resampled channels onto their joint 30 s range with forward- then back-fill."""
    if not channels:
        raise ValueError("Expected at least one channel")
    start = min(vals.index[0] for vals, _ in channels.values())
    end = max(vals.index[-1] for vals, _ in channels.values())
    full_index = pd.date_range(start, end, freq=STEP)

    values = {}
    labels = {}
    for name, (vals, lbls) in channels.items():
        values[name] = vals.reindex(full_index).ffill().bfill().astype(np.float32)
        labels[name] = lbls.reindex(full_index).ffill().bfill().astype(np.uint8)
    return pd.DataFrame(values, index=full_index), pd.DataFrame(labels, index=full_index)


def fit_official_global_std(grid: pd.DataFrame, labels: pd.DataFrame) -> GlobalStdModel:
    """Fit mean and std (ddof=0) in float32 on unannotated (label == 0) cells."""
    if not (grid.index.equals(labels.index) and grid.columns.equals(labels.columns)):
        raise ValueError("Grid and labels must have the same rows and columns")
    mean, std = {}, {}
    for name in grid.columns:
        arr = grid[name].to_numpy(dtype=np.float32)
        nominal = arr[(labels[name].to_numpy() == 0) & ~np.isnan(arr)]
        if not len(nominal):
            raise ValueError(f"Channel {name} has no valid unannotated cells")
        mean[name] = float(np.mean(nominal))
        channel_std = float(np.std(nominal, ddof=0))
        std[name] = channel_std if channel_std != 0.0 else 1.0
    return GlobalStdModel(pd.Series(mean, dtype="float64"), pd.Series(std, dtype="float64"))


def _merge_closed(
    spans: list[tuple[pd.Timestamp, pd.Timestamp]],
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    if not spans:
        return []
    ordered = sorted(spans, key=lambda item: (item[0], item[1]))
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _intersects_closed(
    pred: tuple[pd.Timestamp, pd.Timestamp, bool],
    gs: pd.Timestamp,
    ge: pd.Timestamp,
) -> bool:
    ps, pe, right_closed = pred
    return (ps <= ge) and (gs <= pe if right_closed else gs < pe)


def _overlap_seconds(
    a: list[tuple[pd.Timestamp, pd.Timestamp]],
    b: list[tuple[pd.Timestamp, pd.Timestamp]],
) -> float:
    total = 0.0
    i = j = 0
    while i < len(a) and j < len(b):
        start = max(a[i][0], b[j][0])
        end = min(a[i][1], b[j][1])
        if end > start:
            total += (end - start).total_seconds()
        if a[i][1] <= b[j][1]:
            i += 1
        else:
            j += 1
    return total


def corrected_event_wise(
    y_true: pd.DataFrame,
    timestamps: pd.DatetimeIndex,
    predictions: np.ndarray,
    *,
    categories: Sequence[str] = ("Anomaly",),
    full_range: tuple[pd.Timestamp, pd.Timestamp] | None = None,
    beta: float = 0.5,
) -> EventWiseScore:
    """Compute ESA-ADB corrected event-wise precision, recall, and F-beta.

    Adapted from ``timeeval/metrics/ESA_ADB_metrics.py`` (``ESAScores.score``) in
    https://github.com/kplabs-pl/ESA-ADB at commit c0b6b7273e3700c22a2fc02187bf2ae293e7027d
    (MIT License). Non-selected events in ``y_true`` (e.g. rare events, gaps) are excluded
    from TP/FN, never counted as FP, and subtracted from nominal duration in the TNR factor.
    """
    preds = np.asarray(predictions, dtype=np.uint8)
    ts = pd.DatetimeIndex(timestamps)
    if len(ts) == 0:
        raise ValueError("Predictions must not be empty")
    if len(ts) != len(preds):
        raise ValueError(
            f"Expected equal lengths, found {len(ts)} timestamps and {len(preds)} predictions"
        )
    if not ts.is_monotonic_increasing:
        raise ValueError("Prediction timestamps must be sorted")

    if full_range is None:
        lo, hi = ts[0], ts[-1]
        if not y_true.empty:
            lo = min(lo, y_true["StartTime"].min())
            hi = max(hi, y_true["EndTime"].max())
        full_range = (lo, hi)
    else:
        lo, hi = full_range
        if lo > ts[0] or hi < ts[-1]:
            raise ValueError("full_range must cover all prediction timestamps")
        if not y_true.empty and (lo > y_true["StartTime"].min() or hi < y_true["EndTime"].max()):
            raise ValueError("full_range must cover all ground-truth intervals")

    # Extend boundary predictions to full_range, matching ESAScores.score.
    if ts[0] > full_range[0]:
        ts = pd.DatetimeIndex([full_range[0]]).append(ts)
        preds = np.concatenate([[preds[0]], preds])
    if ts[-1] < full_range[1]:
        ts = ts.append(pd.DatetimeIndex([full_range[1]]))
        preds = np.concatenate([preds, [preds[-1]]])

    # Convert positive runs [x, y) to [t[x], t[y]) or [t[x], t[y-1]] at the final sample.
    active = (preds > 0).astype(np.int8)
    changes = np.diff(active, prepend=0, append=0)
    run_starts = np.flatnonzero(changes == 1)
    run_ends = np.flatnonzero(changes == -1)
    n = len(preds)
    pred_spans: list[tuple[pd.Timestamp, pd.Timestamp, bool]] = [
        (ts[x], ts[y - 1], True) if y == n else (ts[x], ts[y], False)
        for x, y in zip(run_starts, run_ends, strict=True)
    ]

    filtered = y_true[y_true["Category"].isin(categories)]
    tp = 0
    fn = 0
    matched = [False] * len(pred_spans)
    for _, gt_group in filtered.groupby("ID", sort=False):
        gt_spans = list(zip(gt_group["StartTime"], gt_group["EndTime"], strict=True))
        hit = False
        for idx, pred in enumerate(pred_spans):
            if any(_intersects_closed(pred, gs, ge) for gs, ge in gt_spans):
                matched[idx] = True
                hit = True
        if hit:
            tp += 1
        else:
            fn += 1

    all_gt = _merge_closed(list(zip(y_true["StartTime"], y_true["EndTime"], strict=True)))
    fp = sum(
        1
        for idx, pred in enumerate(pred_spans)
        if not matched[idx] and not any(_intersects_closed(pred, gs, ge) for gs, ge in all_gt)
    )

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    if precision > 0.0:
        total_s = (full_range[1] - full_range[0]).total_seconds()
        gt_s = sum((ge - gs).total_seconds() for gs, ge in all_gt)
        nominal_s = total_s - gt_s
        if nominal_s <= 0.0:
            raise ValueError("Nominal duration must be positive for TNR correction")
        pred_pairs = [(ps, pe) for ps, pe, _ in pred_spans]
        pred_s = sum((pe - ps).total_seconds() for ps, pe in pred_pairs)
        fp_s = pred_s - _overlap_seconds(pred_pairs, all_gt)
        precision *= 1.0 - fp_s / nominal_s

    total = tp + fn
    recall = tp / total if total > 0 else 0.0
    denom = (beta**2) * precision + recall
    f_beta = ((1.0 + beta**2) * precision * recall) / denom if denom > 0.0 else 0.0
    return EventWiseScore(tp=tp, total=total, fp=fp, precision=precision, recall=recall, f05=f_beta)


def run_replica(
    data_dir: Path,
    *,
    channels: Sequence[str] = MISSION1_LIGHT_CHANNELS,
    cutoff: pd.Timestamp = TEST_START["mission1"],
    tol: float = OFFICIAL_TOL,
) -> EventWiseScore:
    """Run the official GlobalSTD 5-sigma Mission1 light replica on a data directory."""
    data_dir = Path(data_dir)
    labels_df = pd.read_csv(data_dir / "labels.csv")
    types_df = pd.read_csv(data_dir / "anomaly_types.csv")
    labels_df = labels_df.merge(
        types_df[["ID", "Category"]], on="ID", how="left", validate="many_to_one"
    )
    if labels_df["Category"].isna().any():
        raise ValueError("labels.csv contains event IDs missing from anomaly_types.csv")
    labels_df["StartTime"] = _to_naive_utc(labels_df["StartTime"])
    labels_df["EndTime"] = _to_naive_utc(labels_df["EndTime"])

    channels_dir = data_dir / "channels" if (data_dir / "channels").is_dir() else data_dir
    train_channels: dict[str, tuple[pd.Series, pd.Series]] = {}
    test_channels: dict[str, tuple[pd.Series, pd.Series]] = {}
    for name in channels:
        raw = pd.read_parquet(channels_dir / f"{name}.parquet")
        ch_labels = labels_df[labels_df["Channel"] == name]
        train_channels[name] = prepare_official_channel(
            raw, ch_labels, split="train", cutoff=cutoff
        )
        test_channels[name] = prepare_official_channel(raw, ch_labels, split="test", cutoff=cutoff)

    train_grid, train_labels = align_official_grid(train_channels)
    test_grid, _ = align_official_grid(test_channels)

    model = fit_official_global_std(train_grid, train_labels)
    flags = detect(model, test_grid, tol=tol)
    pred_any = flags.to_numpy(dtype=bool).any(axis=1).astype(np.uint8)

    test_start, test_end = test_grid.index[0], test_grid.index[-1]
    y_true = labels_df[
        labels_df["Channel"].isin(channels)
        & (labels_df["StartTime"] >= test_start)
        & (labels_df["EndTime"] <= test_end)
    ]
    return corrected_event_wise(y_true, test_grid.index, pred_any, categories=("Anomaly",))


def format_report(score: EventWiseScore) -> str:
    """Format aggregate-only output alongside published Mission1 light GlobalSTD 5-sigma figures."""
    return "\n".join(
        [
            "Mission1 light GlobalSTD (5 sigma, anomalies only)",
            f"Detected:  {score.tp} / {score.total} (published: {PUBLISHED_TP} / {PUBLISHED_TOTAL})",
            f"Recall:    {score.recall:.4f} (published: {PUBLISHED_RECALL:.3f})",
            f"Precision: {score.precision:.4f}",
            f"F0.5:      {score.f05:.4f} (published: {PUBLISHED_F05:.3f})",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m esa_audit.replica",
        description="Reproduce the official ESA-ADB Mission1 light GlobalSTD 5-sigma aggregate score.",
    )
    parser.add_argument(
        "--data", type=Path, required=True, help="Directory with labels CSVs and channel Parquets."
    )
    args = parser.parse_args(argv)
    score = run_replica(args.data)
    print(format_report(score))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
