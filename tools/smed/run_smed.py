"""Run SMED on one stretch of telemetry and save when it raised alarms.

SMED compares each window of 100 samples with the 750 samples before it. It alarms when
the closest match is further away than usual. "Usual" is learned from a warm-up period.

Only two functions of the original repository are used. Its ``run_smed`` is avoided
because it always evaluates the test period.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from tsadbench.detectors.smed.core import run_algorithm
from tsadbench.detectors.smed.distance import best_match

TEST_START = {"mission1": pd.Timestamp("2007-01-01"), "mission2": pd.Timestamp("2001-10-01")}

# Published parameters (configs/base/smed.yaml in the original repository).
QUERY_LENGTH = 100
REFERENCE_LENGTH = 750
SLIDE_LENGTH = 5
TUKEY_K = 1.5
TUKEY_P = 0.1

MICROSECOND = pd.Timedelta("1us")


def validate_test_guard(mission: str, score_end: pd.Timestamp) -> None:
    """Refuse to score any part of the test period."""
    if score_end > TEST_START[mission]:
        raise ValueError(f"{score_end} is after the {mission} test cutoff {TEST_START[mission]}")


def validate_mission_folder(
    mission: str, channels_dir: Path, labels_path: Path, channels: Sequence[str]
) -> None:
    """Refuse data from anywhere but the folder of the mission.

    With the wrong folder, the test period of Mission2 would pass as training of Mission1.
    """
    channels_dir = channels_dir.resolve()
    folder = channels_dir.parent
    if folder.name != mission or labels_path.resolve().parent != folder:
        raise ValueError(f"Expected the channels and labels of one folder called {mission}")
    for name in channels:
        if (channels_dir / f"{name}.parquet").resolve().parent != channels_dir:
            raise ValueError(f"Channel {name} is outside the {mission} folder")


def load_prior_labels(path: Path, score_start: pd.Timestamp) -> pd.DataFrame:
    """Read the annotations of events that ended before scoring starts.

    An open event is not known yet: the operator confirms it when it ends.
    """
    labels = pd.read_csv(path)
    for column in ("StartTime", "EndTime"):
        labels[column] = pd.to_datetime(labels[column], format="mixed", utc=True).dt.tz_localize(
            None
        )
    ends = labels.groupby("ID")["EndTime"].transform("max")
    return labels[ends < score_start]


def run_windows(values: pd.Series, threshold: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the label, first sample and distance of each window."""
    return run_algorithm(
        values=np.ascontiguousarray(values, dtype=np.float32),
        slide_length=SLIDE_LENGTH,
        query_length=QUERY_LENGTH,
        reference_length=REFERENCE_LENGTH,
        threshold=threshold,
        dist_fn=best_match,
    )


def learn_threshold(warmup: pd.DataFrame, labels: pd.DataFrame) -> float:
    """Learn the largest usual distance from warm-up windows without annotations."""
    _, first, distances = run_windows(warmup["value"], np.inf)
    times = warmup["timestamp"].to_numpy()
    annotated = np.zeros(len(first), dtype=bool)
    for label in labels.itertuples():
        starts_before_end = times[first] <= label.EndTime.to_datetime64()
        ends_after_start = times[first + QUERY_LENGTH] >= label.StartTime.to_datetime64()
        annotated |= starts_before_end & ends_after_start
    if annotated.all():
        raise ValueError("No warm-up windows without annotations")
    low, high = np.percentile(distances[~annotated], [TUKEY_P, 100 - TUKEY_P])
    return high + TUKEY_K * (high - low)


def windows_to_spans(
    times: pd.Series, first: np.ndarray, labels: np.ndarray, *, max_gap: pd.Timedelta
) -> pd.DataFrame:
    """Turn window labels into closed spans.

    The original code dates each window at its first sample. We use its last one, because
    before that moment SMED could not have raised the alarm. A label holds until the next
    window is complete, or until telemetry stops for longer than max_gap.
    """
    times = times.reset_index(drop=True)
    last = first + QUERY_LENGTH - 1
    before_gap = np.flatnonzero(times.diff().to_numpy() > max_gap) - 1
    spans = []
    for window in np.flatnonzero(labels):
        begin = last[window]
        following = last[min(window + 1, len(last) - 1)]
        gaps = before_gap[(before_gap >= begin) & (before_gap < following)]
        end = times[gaps[0]] if len(gaps) else times[following] - MICROSECOND
        spans.append((times[begin], max(times[begin], end)))
    return pd.DataFrame(spans, columns=["start", "end"], dtype="datetime64[us]")


def merge_spans(spans: pd.DataFrame) -> pd.DataFrame:
    """Join spans that overlap or touch."""
    spans = spans.sort_values("start", ignore_index=True)
    latest_end = spans["end"].cummax()
    is_new = spans["start"] > latest_end.shift() + MICROSECOND
    return spans.groupby(is_new.cumsum()).agg({"start": "min", "end": "max"}).reset_index(drop=True)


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
) -> pd.DataFrame:
    """Score every channel and save the spans in which any of them raised an alarm.

    Samples in [score_start, score_end) are scored. The end is excluded because the test
    period begins exactly at its cutoff.
    """
    validate_test_guard(mission, score_end)
    validate_mission_folder(mission, channels_dir, labels_path, channels)
    if not warmup_start < score_start < score_end:
        raise ValueError("Expected warmup_start < score_start < score_end")
    labels = load_prior_labels(labels_path, score_start)

    spans = []
    for name in channels:
        # The filter drops later rows while reading, so the test period never gets here.
        channel = pd.read_parquet(
            channels_dir / f"{name}.parquet", filters=[("timestamp", "<", score_end)]
        )
        time = channel["timestamp"]
        if not time.is_monotonic_increasing:
            raise ValueError(f"Timestamps of {name} are not sorted")
        warmup = channel[(time >= warmup_start) & (time < score_start)]
        scored = channel[time >= score_start]
        threshold = learn_threshold(warmup, labels[labels["Channel"] == name])
        alarms, first, _ = run_windows(scored["value"], threshold)
        spans.append(windows_to_spans(scored["timestamp"], first, alarms, max_gap=max_gap))

    active = merge_spans(pd.concat(spans))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    active.to_parquet(out_path, index=False)
    return active


def main(argv: Sequence[str] | None = None) -> int:
    """Read the command line and run SMED."""
    parser = argparse.ArgumentParser(description="Run SMED and save its alarm spans.")
    parser.add_argument("--channels-dir", type=Path, required=True)
    parser.add_argument("--channels", nargs="+", required=True)
    parser.add_argument("--mission", choices=sorted(TEST_START), required=True)
    parser.add_argument("--max-gap", type=pd.Timedelta, required=True)
    parser.add_argument("--warmup-start", type=pd.Timestamp, required=True)
    parser.add_argument("--score-start", type=pd.Timestamp, required=True)
    parser.add_argument("--score-end", type=pd.Timestamp, required=True)
    parser.add_argument("--labels", dest="labels_path", type=Path, required=True)
    parser.add_argument("--out", dest="out_path", type=Path, required=True)
    try:
        run_smed_channels(**vars(parser.parse_args(argv)))
    except ValueError as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
