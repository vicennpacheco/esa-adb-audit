"""Isolated SMED runner producing closed active-alert spans in the esa-audit format.

Imports only ``run_algorithm`` and ``best_match`` from ``tsadbench`` and never invokes
``run_smed`` or any metric/evaluation routines from the upstream repository.
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from tsadbench.detectors.smed.core import run_algorithm
from tsadbench.detectors.smed.distance import best_match

TEST_START: dict[str, pd.Timestamp] = {
    "mission1": pd.Timestamp("2007-01-01"),
    "mission2": pd.Timestamp("2001-10-01"),
}

# Published SMED parameters from esa-adb-benchmarking (configs/base/smed.yaml).
QUERY_LENGTH: int = 100
REFERENCE_LENGTH: int = 750
SLIDE_LENGTH: int = 5
TUKEY_K: float = 1.5
TUKEY_P: float = 0.1


def _to_naive_utc_timestamp(value: str | pd.Timestamp, name: str) -> pd.Timestamp:
    """Parse a timestamp and normalize it to timezone-naive UTC."""
    ts = pd.Timestamp(value)
    if pd.isna(ts):
        raise ValueError(f"{name} must not be NaT")
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC").tz_localize(None)
    return ts


def _to_naive_utc_series(series: pd.Series, name: str) -> pd.Series:
    """Normalize a datetime or timestamp-string Series to timezone-naive UTC."""
    if pd.api.types.is_datetime64_any_dtype(series):
        if getattr(series.dtype, "tz", None) is not None:
            result = series.dt.tz_convert("UTC").dt.tz_localize(None)
        else:
            result = series.copy()
    else:
        result = pd.to_datetime(series, format="mixed", utc=True).dt.tz_localize(None)
    if result.isna().any():
        raise ValueError(f"{name} contains NaT values")
    return result


def validate_test_guard(mission: str, score_end: pd.Timestamp) -> None:
    """Reject any scoring range extending past the mission test cutoff."""
    if mission not in TEST_START:
        raise ValueError(f"Unknown mission: {mission!r}. Expected one of {sorted(TEST_START)}")
    cutoff = TEST_START[mission]
    if score_end > cutoff:
        raise ValueError(
            f"score_end ({score_end}) exceeds {mission} test cutoff ({cutoff}); "
            "scoring on the test split is forbidden before protocol freeze."
        )


def _load_prior_labels(labels_path: Path, score_start: pd.Timestamp) -> pd.DataFrame:
    """Load channel label intervals strictly prior to score_start."""
    raw = pd.read_csv(labels_path)
    required = {"Channel", "StartTime", "EndTime"}
    missing = required.difference(raw.columns)
    if missing:
        raise ValueError(f"labels.csv is missing required column(s): {sorted(missing)}")

    if raw.empty:
        return pd.DataFrame(
            {
                "channel": pd.Series(dtype="object"),
                "start": pd.Series(dtype="datetime64[us]"),
                "end": pd.Series(dtype="datetime64[us]"),
            }
        )

    starts = _to_naive_utc_series(raw["StartTime"], "labels['StartTime']")
    ends = _to_naive_utc_series(raw["EndTime"], "labels['EndTime']")
    if (starts > ends).any():
        raise ValueError("labels.csv contains an interval with StartTime > EndTime")

    prior_mask = starts < score_start
    if not prior_mask.any():
        return pd.DataFrame(
            {
                "channel": pd.Series(dtype="object"),
                "start": pd.Series(dtype="datetime64[us]"),
                "end": pd.Series(dtype="datetime64[us]"),
            }
        )

    clipped_ends = ends.loc[prior_mask].clip(upper=score_start)
    return pd.DataFrame(
        {
            "channel": raw.loc[prior_mask, "Channel"].reset_index(drop=True),
            "start": starts.loc[prior_mask].reset_index(drop=True),
            "end": clipped_ends.reset_index(drop=True),
        }
    )


def _load_channel(path: Path, channel: str) -> tuple[np.ndarray, np.ndarray]:
    """Load a single channel Parquet file as sorted naive UTC timestamps and float32 values."""
    df = pd.read_parquet(path, columns=["timestamp", "value"])
    timestamps = _to_naive_utc_series(df["timestamp"], f"{channel}['timestamp']")
    if not timestamps.is_monotonic_increasing:
        raise ValueError(f"Channel {channel!r} timestamps are not monotonically non-decreasing")
    times = timestamps.to_numpy(copy=False)
    values = np.ascontiguousarray(df["value"].to_numpy(copy=False), dtype=np.float32)
    return times, values


def compute_tukey_threshold(
    warmup_distances: np.ndarray,
    warmup_times: np.ndarray,
    warmup_query_starts: np.ndarray,
    channel_labels: pd.DataFrame,
    *,
    query_length: int = QUERY_LENGTH,
    k: float = TUKEY_K,
    p: float = TUKEY_P,
) -> float:
    """Exclude warm-up windows overlapping prior labels and return the Tukey threshold."""
    window_starts = warmup_times[warmup_query_starts]
    window_ends = warmup_times[warmup_query_starts + query_length]

    if channel_labels.empty:
        clean_distances = warmup_distances
    else:
        lbl_starts_raw = channel_labels["start"].to_numpy(copy=False)
        lbl_ends_raw = channel_labels["end"].to_numpy(copy=False)
        common_dtype = np.result_type(
            window_starts.dtype,
            window_ends.dtype,
            lbl_starts_raw.dtype,
            lbl_ends_raw.dtype,
        )
        w_starts = window_starts.astype(common_dtype, copy=False)
        w_ends = window_ends.astype(common_dtype, copy=False)
        starts = np.sort(lbl_starts_raw.astype(common_dtype, copy=False))
        ends = np.sort(lbl_ends_raw.astype(common_dtype, copy=False))

        n_started_by_end = np.searchsorted(starts, w_ends, side="right")
        n_ended_before_start = np.searchsorted(ends, w_starts, side="left")
        mask_no_overlap = (n_started_by_end - n_ended_before_start) == 0
        clean_distances = warmup_distances[mask_no_overlap]

    if len(clean_distances) == 0:
        raise ValueError("No unlabeled warm-up windows remain after excluding labeled intervals")

    p_l = float(np.percentile(clean_distances, p))
    p_h = float(np.percentile(clean_distances, 100.0 - p))
    return p_h + k * (p_h - p_l)


def labels_to_closed_spans(
    times: np.ndarray,
    query_starts: np.ndarray,
    labels: np.ndarray,
    *,
    max_gap: pd.Timedelta,
    score_end: pd.Timestamp,
) -> pd.DataFrame:
    """Convert per-window binary SMED labels into closed [start, end] spans.

    Semi-open active runs [a, b) are closed as [a, b - 1 us]. Any telemetry gap
    strictly greater than ``max_gap`` closes the current span at the last sample
    before the gap. No span extends beyond ``score_end``.
    """
    common_dtype = np.result_type(times.dtype, np.dtype("datetime64[us]"))
    if len(labels) == 0 or not np.any(labels):
        return pd.DataFrame(
            {
                "start": pd.Series(dtype=common_dtype),
                "end": pd.Series(dtype=common_dtype),
            }
        )

    t_arr = times.astype(common_dtype, copy=False)
    t_int = t_arr.view(np.int64)
    unit = np.datetime_data(common_dtype)[0]

    one_us = int(np.timedelta64(1, "us").astype(f"timedelta64[{unit}]").astype(np.int64))
    max_gap_i = int(np.timedelta64(max_gap.to_timedelta64(), unit).astype(np.int64))
    score_end_i = int(np.datetime64(score_end.to_datetime64(), unit).astype(np.int64))

    if len(t_int) > 1:
        gap_indices = np.flatnonzero((t_int[1:] - t_int[:-1]) > max_gap_i)
    else:
        gap_indices = np.empty(0, dtype=np.intp)

    starts_out: list[int] = []
    ends_out: list[int] = []
    run_start_i: int | None = None
    num_windows = len(labels)

    for j in range(num_windows):
        if labels[j] == 0:
            continue

        idx_a = int(query_starts[j])
        if run_start_i is None:
            run_start_i = int(t_int[idx_a])

        if j == num_windows - 1:
            end_i = min(int(t_int[idx_a]), score_end_i)
            starts_out.append(run_start_i)
            ends_out.append(max(run_start_i, end_i))
            run_start_i = None
            continue

        idx_b = int(query_starts[j + 1])
        pos = int(np.searchsorted(gap_indices, idx_a, side="left"))
        if pos < len(gap_indices) and int(gap_indices[pos]) < idx_b:
            gap_m = int(gap_indices[pos])
            end_i = min(int(t_int[gap_m]), score_end_i)
            starts_out.append(run_start_i)
            ends_out.append(max(run_start_i, end_i))
            run_start_i = None
        elif labels[j + 1] == 0:
            end_i = min(int(t_int[idx_b]) - one_us, score_end_i)
            starts_out.append(run_start_i)
            ends_out.append(max(run_start_i, end_i))
            run_start_i = None

    return pd.DataFrame(
        {
            "start": np.asarray(starts_out, dtype=np.int64).view(common_dtype),
            "end": np.asarray(ends_out, dtype=np.int64).view(common_dtype),
        }
    )


def merge_closed_spans(spans: Sequence[pd.DataFrame]) -> pd.DataFrame:
    """Merge closed [start, end] span tables across channels into sorted disjoint spans."""
    non_empty = [df for df in spans if not df.empty]
    if not non_empty:
        return pd.DataFrame(
            {
                "start": pd.Series(dtype="datetime64[us]"),
                "end": pd.Series(dtype="datetime64[us]"),
            }
        )

    combined = pd.concat(non_empty, ignore_index=True)
    common_dtype = np.result_type(combined["start"].dtype, combined["end"].dtype)
    s_int = combined["start"].to_numpy(dtype=common_dtype, copy=False).view(np.int64)
    e_int = combined["end"].to_numpy(dtype=common_dtype, copy=False).view(np.int64)

    order = np.argsort(s_int, kind="mergesort")
    s_sorted = s_int[order]
    e_sorted = e_int[order]

    running_max_end = np.maximum.accumulate(e_sorted)
    is_new = np.empty(len(s_sorted), dtype=bool)
    is_new[0] = True
    is_new[1:] = s_sorted[1:] > running_max_end[:-1]

    new_indices = np.flatnonzero(is_new)
    end_indices = np.empty(len(new_indices), dtype=np.intp)
    end_indices[:-1] = new_indices[1:] - 1
    end_indices[-1] = len(s_sorted) - 1

    return pd.DataFrame(
        {
            "start": s_sorted[new_indices].view(common_dtype),
            "end": running_max_end[end_indices].view(common_dtype),
        }
    )


def _atomic_write_parquet(df: pd.DataFrame, target: Path) -> None:
    """Atomically write a DataFrame to Parquet via a temporary sibling file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
        df.to_parquet(tmp_path, index=False)
        os.replace(tmp_path, target)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def run_smed_channels(
    *,
    channels_dir: Path,
    channels: Sequence[str],
    mission: str,
    max_gap: pd.Timedelta,
    warmup_start: pd.Timestamp,
    score_start: pd.Timestamp,
    score_end: pd.Timestamp,
    labels_path: Path,
    out_path: Path,
    query_length: int = QUERY_LENGTH,
    reference_length: int = REFERENCE_LENGTH,
    slide_length: int = SLIDE_LENGTH,
    k: float = TUKEY_K,
    p: float = TUKEY_P,
) -> pd.DataFrame:
    """Run SMED sequentially across channels and write merged closed active spans to Parquet."""
    if not channels:
        raise ValueError("At least one channel must be specified")
    seen: set[str] = set()
    for ch in channels:
        if ch in seen:
            raise ValueError(f"Duplicate channel specified: {ch!r}")
        seen.add(ch)

    wu_start = _to_naive_utc_timestamp(warmup_start, "warmup_start")
    sc_start = _to_naive_utc_timestamp(score_start, "score_start")
    sc_end = _to_naive_utc_timestamp(score_end, "score_end")

    # Enforce test-split guard before touching any input files.
    validate_test_guard(mission, sc_end)

    max_gap_td = pd.Timedelta(max_gap)
    if pd.isna(max_gap_td) or max_gap_td <= pd.Timedelta(0):
        raise ValueError(f"max_gap must be positive, got {max_gap!r}")
    if wu_start >= sc_start:
        raise ValueError(f"warmup_start ({wu_start}) must be < score_start ({sc_start})")
    if sc_start >= sc_end:
        raise ValueError(f"score_start ({sc_start}) must be < score_end ({sc_end})")
    if query_length <= 0 or reference_length < query_length or slide_length <= 0:
        raise ValueError("Invalid SMED window parameters")
    if not (0.0 < p < 50.0) or k < 0.0:
        raise ValueError("Invalid Tukey threshold parameters")

    prior_labels = _load_prior_labels(labels_path, sc_start)
    per_channel_spans: list[pd.DataFrame] = []

    for channel in channels:
        channel_path = channels_dir / f"{channel}.parquet"
        times, values = _load_channel(channel_path, channel)

        wu_ts_dtype = times.dtype
        wu_start_np = np.datetime64(wu_start.to_datetime64(), np.datetime_data(wu_ts_dtype)[0])
        sc_start_np = np.datetime64(sc_start.to_datetime64(), np.datetime_data(wu_ts_dtype)[0])
        sc_end_np = np.datetime64(sc_end.to_datetime64(), np.datetime_data(wu_ts_dtype)[0])

        wu_mask = (times >= wu_start_np) & (times < sc_start_np)
        wu_times = times[wu_mask]
        wu_values = np.ascontiguousarray(values[wu_mask], dtype=np.float32)

        _, wu_query_starts, wu_distances = run_algorithm(
            values=wu_values,
            slide_length=slide_length,
            query_length=query_length,
            reference_length=reference_length,
            threshold=np.inf,
            dist_fn=best_match,
        )

        ch_labels = prior_labels.loc[prior_labels["channel"] == channel]
        threshold = compute_tukey_threshold(
            warmup_distances=wu_distances,
            warmup_times=wu_times,
            warmup_query_starts=wu_query_starts,
            channel_labels=ch_labels,
            query_length=query_length,
            k=k,
            p=p,
        )

        del wu_mask, wu_times, wu_values, wu_query_starts, wu_distances

        sc_mask = (times >= sc_start_np) & (times <= sc_end_np)
        sc_times = times[sc_mask]
        sc_values = np.ascontiguousarray(values[sc_mask], dtype=np.float32)

        del times, values, sc_mask

        sc_labels, sc_query_starts, _ = run_algorithm(
            values=sc_values,
            slide_length=slide_length,
            query_length=query_length,
            reference_length=reference_length,
            threshold=threshold,
            dist_fn=best_match,
        )

        spans = labels_to_closed_spans(
            times=sc_times,
            query_starts=sc_query_starts,
            labels=sc_labels,
            max_gap=max_gap_td,
            score_end=sc_end,
        )
        per_channel_spans.append(spans)

        del sc_times, sc_values, sc_labels, sc_query_starts
        gc.collect()

    merged = merge_closed_spans(per_channel_spans)
    _atomic_write_parquet(merged, out_path)
    return merged


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run SMED in an isolated environment and export closed active spans."
    )
    parser.add_argument(
        "--channels-dir",
        type=Path,
        required=True,
        help="Directory containing <channel>.parquet files.",
    )
    parser.add_argument(
        "--channels",
        nargs="+",
        required=True,
        help="Target channel names (e.g. channel_41 channel_42).",
    )
    parser.add_argument(
        "--mission",
        choices=sorted(TEST_START),
        required=True,
        help="Mission identifier used for the test-split cutoff guard.",
    )
    parser.add_argument(
        "--max-gap",
        required=True,
        help="Maximum telemetry gap (pandas Timedelta string, e.g. '10min').",
    )
    parser.add_argument(
        "--warmup-start",
        required=True,
        help="Warm-up start timestamp (UTC).",
    )
    parser.add_argument(
        "--score-start",
        required=True,
        help="Scoring start timestamp (UTC); warm-up ends strictly before this instant.",
    )
    parser.add_argument(
        "--score-end",
        required=True,
        help="Scoring end timestamp (UTC); must not exceed the mission test cutoff.",
    )
    parser.add_argument(
        "--labels",
        type=Path,
        required=True,
        help="Path to labels.csv (only labels prior to --score-start are used).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Output Parquet path for merged closed active spans.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for the isolated SMED runner."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        run_smed_channels(
            channels_dir=args.channels_dir,
            channels=args.channels,
            mission=args.mission,
            max_gap=pd.Timedelta(args.max_gap),
            warmup_start=pd.Timestamp(args.warmup_start),
            score_start=pd.Timestamp(args.score_start),
            score_end=pd.Timestamp(args.score_end),
            labels_path=args.labels,
            out_path=args.out,
        )
    except ValueError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
