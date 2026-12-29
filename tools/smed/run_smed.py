"""Run SMED on one stretch of telemetry and save when it raised alarms.

SMED compares each window of 100 samples with the 750 samples before it. It alarms when
the closest match is further away than usual. "Usual" is learned from a warm-up period.

Only two functions of the original repository are used. Its ``run_smed`` is avoided
because it always evaluates the test period.
"""

import argparse
import hashlib
import io
import json
import platform
import subprocess
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import BinaryIO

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


def sha256_stream(file: BinaryIO) -> str:
    """Return the SHA-256 hex digest of a binary stream, read in 1 MiB chunks."""
    hasher = hashlib.sha256()
    for chunk in iter(lambda: file.read(1 << 20), b""):
        hasher.update(chunk)
    return hasher.hexdigest()


def git(*arguments: str) -> str:
    """Run Git in this repository and return what it prints."""
    return subprocess.run(
        ["git", *arguments], cwd=Path(__file__).parent, capture_output=True, text=True, check=True
    ).stdout.strip()


def validate_test_guard(mission: str, score_end: pd.Timestamp) -> None:
    """Refuse to score any part of the test period."""
    if mission not in TEST_START:
        raise ValueError(f"Unknown mission: {mission!r}")
    if pd.isna(score_end) or score_end.tzinfo is not None:
        raise ValueError(f"score_end must be a timezone-naive non-NaT timestamp, got {score_end!r}")
    if score_end > TEST_START[mission]:
        raise ValueError(f"{score_end} is after the {mission} test cutoff {TEST_START[mission]}")


def validate_claim(claim_path: Path, expected: dict[str, object]) -> None:
    """Accept the test period only for the run claimed by esa_audit.final_test."""
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    official = Path(common) / "test-runs" / "final.json"
    if claim_path.resolve() != official.resolve():
        raise ValueError(f"Expected the claim of this repository, got {claim_path}")
    claim = json.loads(claim_path.read_text(encoding="utf-8"))
    if claim["state"] != "started" or claim["commit"] != git("rev-parse", "HEAD"):
        raise ValueError("The claim is not open for this commit")
    if git("status", "--porcelain"):
        raise ValueError("Uncommitted changes in the claimed repository")
    if claim["smed"].get(expected["mission"]) != expected:
        raise ValueError("Mission, dates, channels or gap differ from the claim")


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


def load_prior_labels(source: Path | io.BytesIO, score_start: pd.Timestamp) -> pd.DataFrame:
    """Read the annotations of events that ended before scoring starts.

    An open event is not known yet: the operator confirms it when it ends.
    """
    labels = pd.read_csv(source)
    for column in ("StartTime", "EndTime"):
        labels[column] = pd.to_datetime(labels[column], format="mixed", utc=True).dt.tz_localize(
            None
        )
    ends = labels.groupby("ID")["EndTime"].transform("max")
    return labels[ends < score_start]


def run_windows(values: pd.Series, threshold: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the label, first sample and distance of each window."""
    array = np.ascontiguousarray(values.to_numpy(dtype=np.float32, na_value=np.nan))
    if not np.isfinite(array).all():
        raise ValueError("Channel values must be finite")
    return run_algorithm(
        values=array,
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
        ends_after_start = times[first + QUERY_LENGTH - 1] >= label.StartTime.to_datetime64()
        annotated |= starts_before_end & ends_after_start
    if annotated.all():
        raise ValueError("No warm-up windows without annotations")
    clean = distances[~annotated]
    if not np.isfinite(clean).all():
        raise ValueError("Warm-up distances must be finite")
    low, high = np.percentile(clean, [TUKEY_P, 100 - TUKEY_P])
    return high + TUKEY_K * (high - low)


def windows_to_spans(
    times: pd.Series,
    first: np.ndarray,
    labels: np.ndarray,
    *,
    max_gap: pd.Timedelta,
    score_end: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Turn window labels into causal closed spans.

    The original code dates each window at its first sample. We use its last one, because
    before that moment SMED could not have raised the alarm. A label holds until the next
    window is complete, or until max_gap elapses after the last sample before a longer gap
    (or after the final sample), clipped to strictly before score_end.
    """
    if pd.isna(max_gap) or max_gap < pd.Timedelta(0):
        raise ValueError(f"max_gap must be a non-negative duration, got {max_gap!r}")
    times = times.reset_index(drop=True)
    last = first + QUERY_LENGTH - 1
    before_gap = np.flatnonzero(times.diff().to_numpy() > max_gap) - 1
    limit = None if score_end is None else score_end - MICROSECOND
    spans = []
    for window in np.flatnonzero(labels):
        begin = last[window]
        has_next = window + 1 < len(last)
        stop = last[window + 1] if has_next else len(times) - 1
        gaps = before_gap[(before_gap >= begin) & (before_gap < stop)]
        if len(gaps):
            end = times[gaps[0]] + max_gap
            if has_next:
                end = min(end, times[stop] - MICROSECOND)
        elif has_next:
            end = times[stop] - MICROSECOND
        else:
            end = times[stop] + max_gap
        if limit is not None:
            end = min(end, limit)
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
    claim: Path | None = None,
) -> pd.DataFrame:
    """Score every channel and save the spans in which any of them raised an alarm.

    Samples in [score_start, score_end) are scored. The end is excluded because the test
    period begins exactly at its cutoff.
    """
    if claim is None:
        validate_test_guard(mission, score_end)
    else:
        plan = {
            "mission": mission,
            "warmup_start": warmup_start.isoformat(),
            "score_start": score_start.isoformat(),
            "score_end": score_end.isoformat(),
            "channels": list(channels),
            "max_gap": str(max_gap),
        }
        validate_claim(claim, plan)
    validate_mission_folder(mission, channels_dir, labels_path, channels)
    if any(pd.isna(t) or t.tzinfo is not None for t in (warmup_start, score_start)) or not (
        warmup_start < score_start < score_end
    ):
        raise ValueError("Expected timezone-naive warmup_start < score_start < score_end")

    # Read Git state now: the working tree may change while SMED runs.
    code = {
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(git("status", "--porcelain")),
    }
    raw_labels = labels_path.read_bytes()
    labels_sha256 = hashlib.sha256(raw_labels).hexdigest()
    labels = load_prior_labels(io.BytesIO(raw_labels), score_start)

    spans = []
    channels_sha256: dict[str, str] = {}
    for name in channels:
        # The filter drops later rows while reading, so nothing after score_end gets here.
        with (channels_dir / f"{name}.parquet").open("rb") as file:
            channels_sha256[f"{name}.parquet"] = sha256_stream(file)
            file.seek(0)
            channel = pd.read_parquet(file, filters=[("timestamp", "<", score_end)])
        time = channel["timestamp"]
        if not time.is_monotonic_increasing:
            raise ValueError(f"Timestamps of {name} are not sorted")
        warmup = channel[(time >= warmup_start) & (time < score_start)]
        scored = channel[time >= score_start]
        for part, frame in (("warm-up", warmup), ("scoring", scored)):
            if not np.isfinite(frame["value"].to_numpy(dtype=np.float32, na_value=np.nan)).all():
                raise ValueError(f"Channel {name} has non-finite values in {part}")
        threshold = learn_threshold(warmup, labels[labels["Channel"] == name])
        alarms, first, _ = run_windows(scored["value"], threshold)
        spans.append(
            windows_to_spans(
                scored["timestamp"], first, alarms, max_gap=max_gap, score_end=score_end
            )
        )

    active = merge_spans(pd.concat(spans))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    active.to_parquet(out_path, index=False)
    with out_path.open("rb") as file:
        output_sha256 = sha256_stream(file)
    metadata = code | {
        "mission": mission,
        "dates": {
            "warmup_start": warmup_start.isoformat(),
            "score_start": score_start.isoformat(),
            "score_end": score_end.isoformat(),
        },
        "channels": list(channels),
        "parameters": {
            "max_gap": str(max_gap),
            "query_length": QUERY_LENGTH,
            "reference_length": REFERENCE_LENGTH,
            "slide_length": SLIDE_LENGTH,
            "tukey_k": TUKEY_K,
            "tukey_p": TUKEY_P,
        },
        "versions": {"python": platform.python_version()}
        | {pkg: version(pkg) for pkg in ("numpy", "pandas", "pyarrow", "tsadbench")},
        "labels_sha256": {labels_path.name: labels_sha256},
        "channels_sha256": channels_sha256,
        "output_sha256": {out_path.name: output_sha256},
    }
    # The note appears complete or not at all: it says that the alarms are finished.
    partial = out_path.with_suffix(".json.tmp")
    partial.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    partial.replace(out_path.with_suffix(".json"))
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
    parser.add_argument("--claim", type=Path, help="claim of the final test, set by final_test")
    try:
        run_smed_channels(**vars(parser.parse_args(argv)))
    except ValueError as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
