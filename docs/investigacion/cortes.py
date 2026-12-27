"""Audit Mission1 training telemetry one channel at a time. All integers are UTC microseconds."""

import sys
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

from esa_audit.descriptors import simple_descriptor
from esa_audit.manifest import TEST_START, build_manifest

US = 1_000_000
STOP = TEST_START["mission1"]
JAN_END = pd.Timestamp("2000-02-01").value // 1000
HOUR = pd.Timedelta("1h")
LIMITS = ["base", "5x", "10x", "10min", "1h", "6h"]


def periods(counts: np.ndarray) -> tuple[int, int]:
    """Median rounded interval by number of readings and by elapsed seconds."""
    weights = counts * np.arange(len(counts))
    return tuple(int(np.searchsorted(x.cumsum(), x.sum() / 2)) for x in (counts, weights))


def runs(gaps: np.ndarray, minimum: int, exact: bool = False) -> np.ndarray:
    """Merge closed intervals with at least minimum simultaneous gaps."""
    edges, index = np.unique(np.r_[gaps[:, 0], gaps[:, 1] + 1], return_inverse=True)
    changes = np.bincount(index[: len(gaps)], minlength=len(edges)) - np.bincount(
        index[len(gaps) :], minlength=len(edges)
    )
    active = changes.cumsum() == minimum if exact else changes.cumsum() >= minimum
    return np.column_stack(
        (
            edges[np.diff(active.astype(int), prepend=0) == 1],
            edges[np.diff(active.astype(int), prepend=0) == -1] - 1,
        )
    )


def sample(
    ticks: np.ndarray, values: np.ndarray, ages: np.ndarray, times: np.ndarray, readings: np.ndarray
) -> None:
    """Update only grid cells at or after the first sample in this batch."""
    start = ticks.searchsorted(times[0])
    pos = times.searchsorted(ticks[start:], side="right") - 1
    values[start:] = readings[pos]
    ages[start:] = (ticks[start:] - times[pos]) / US


def batches(path: Path, columns: list[str]) -> Iterator[tuple[np.ndarray, pa.RecordBatch]]:
    """Stream only pre-cutoff rows, without prefetching."""
    batches = ds.dataset(str(path)).to_batches(
        columns=columns,
        filter=ds.field("timestamp") < STOP,
        use_threads=False,
        batch_readahead=0,
        fragment_readahead=0,
    )
    for batch in batches:
        if not len(batch):
            continue
        t = batch[0].to_numpy().astype("datetime64[us]").view("i8")
        if t[-1] >= STOP.value // 1000:
            raise ValueError(path)
        yield t, batch


def intervals(path: Path) -> tuple[np.ndarray, int]:
    """Estimate rhythm in January and list long intervals across training."""
    counts = np.zeros(86401, dtype="i8")
    january = counts.copy()
    candidates = []
    previous = None
    for t, _ in batches(path, ["timestamp"]):
        if previous is None:
            first = t[0]
        else:
            t = np.r_[previous, t]
        previous = t[-1]
        delta = np.diff(t)
        if (delta < 0).any():
            raise ValueError(path)
        seconds = np.rint(delta / US).astype(int)
        if seconds.max(initial=0) >= len(counts):
            counts = np.pad(counts, (0, seconds.max() + 1 - len(counts)))
            january = np.pad(january, (0, len(counts) - len(january)))
        counts += np.bincount(seconds, minlength=len(counts))
        if t[0] < JAN_END:
            january += np.bincount(seconds[t[1:] < JAN_END], minlength=len(counts))
        # Ten grid steps are the smallest possible cutoff.
        i = np.flatnonzero(delta > 300 * US)
        candidates.append(np.column_stack((t[i], t[i + 1])))
    median, typical = periods(counts)
    calibration = periods(january)[1]
    rhythm = max(30, calibration)
    pairs = np.concatenate(candidates)
    duration = pairs[:, 1] - pairs[:, 0]
    gaps = pairs[duration > 10 * rhythm * US]
    lengths = (gaps[:, 1] - gaps[:, 0]) / US
    print(
        path.stem,
        median,
        typical,
        calibration,
        len(gaps),
        *np.round(np.quantile(lengths, [0.5, 0.99, 1]), 2),
        round(lengths.sum(), 2),
        round((previous - first) / US, 2),
        counts[10 * median + 1 :].sum(),
        flush=True,
    )
    return gaps + [1, -1], rhythm


def measure(path: Path, ticks: np.ndarray, decisions: pd.DatetimeIndex, rhythm: int) -> np.ndarray:
    """Compare descriptors at the same instants with each expiry rule."""
    values = np.full(len(ticks), np.nan, dtype="f4")
    ages = np.full(len(ticks), np.inf)
    previous = None
    for t, batch in batches(path, ["timestamp", "value"]):
        v = batch[1].to_numpy()
        if previous is not None:
            t = np.r_[previous[0], t]
            v = np.r_[previous[1], v]
        previous = t[-1], v[-1]
        end = ticks.searchsorted(t[-1], side="right")
        sample(ticks[:end], values[:end], ages[:end], t, v)
    sample(ticks, values, ages, np.array([previous[0]]), np.array([previous[1]]))
    scale = pd.Series([np.nanstd(values[ticks < JAN_END], dtype=float) or 1.0])
    vectors = []
    for decision in decisions:
        lo, hi = ticks.searchsorted(
            [decision.value // 1000 - 26 * 3600 * US, decision.value // 1000], side="right"
        )
        grid = pd.DataFrame(values[lo:hi], index=pd.to_datetime(ticks[lo:hi], unit="us"))
        cache = {}
        row = []
        for limit in [np.inf, 5 * rhythm, 10 * rhythm, 600, 3600, 21600]:
            missing = ages[lo:hi] > limit
            key = missing.tobytes()
            if key not in cache:
                cache[key] = simple_descriptor(
                    grid.mask(missing[:, None]),
                    decision,
                    window=2 * HOUR,
                    reference=24 * HOUR,
                    scale=scale,
                )
            row.append(cache[key])
        vectors.append(row)
    return np.array(vectors)


def hit(spans: np.ndarray, left: np.ndarray, right: np.ndarray) -> np.ndarray:
    """Check each closed query against sorted, disjoint spans."""
    return spans[:, 0].searchsorted(right, side="right") > spans[:, 1].searchsorted(left)


def report(events: pd.DataFrame, labels: np.ndarray, gaps: np.ndarray, vectors: np.ndarray) -> None:
    """Compare events once per ID and measure RMS displacement."""
    start = events.start.to_numpy("datetime64[us]").view("i8")
    end = events.end.to_numpy("datetime64[us]").view("i8")
    windows = [(start - h * 3600 * US, start - 1) for h in (4, 24)] + [(start, end)]
    selected = np.zeros(len(events), bool)
    print("isolated", len(runs(gaps, 1, exact=True)))
    for n in (1, 58):
        spans = runs(gaps, n)
        matches = hit(runs(labels, 1), *spans.T)
        print(
            "coverage",
            n,
            len(spans),
            matches.sum(),
            hit(spans, *labels.T).sum(),
            len(labels),
            (spans[:, 1] - spans[:, 0] + 1).sum() / US,
        )
        for category in ("anomaly", "rare"):
            group = events.category.to_numpy() == category
            hits = [hit(spans, a, b) & group for a, b in windows]
            union = hits[1] | hits[2]
            print(category, group.sum(), *[h.sum() for h in hits], union.sum())
            if n == 1:
                selected |= union
    for group in (selected, np.ones(len(events), bool)):
        print("events", group.sum())
        for name, vec in zip(LIMITS, vectors[group].transpose(1, 0, 2), strict=True):
            distances = np.sqrt(np.mean((vec - vectors[group, 0]) ** 2, axis=1))
            good = distances[np.isfinite(distances)]
            print(
                name,
                len(vec) - len(good),
                len(good),
                (good > 0).sum(),
                np.quantile(good, [0.5, 0.95, 1]) if len(good) else "-",
            )


def main(root: Path) -> None:
    """Read only training rows and print aggregate results."""
    labels = pd.read_csv(root / "labels.csv")
    labels = labels[labels.StartTime < "2007-01-01"].copy()
    labels["EndTime"] = (
        pd.to_datetime(labels.EndTime, format="mixed", utc=True)
        .dt.tz_localize(None)
        .clip(upper=STOP - pd.Timedelta("1us"))
    )
    types = pd.read_csv(root / "anomaly_types.csv")
    channels = pd.read_csv(root / "channels.csv")
    manifest = build_manifest(
        labels, types[types.ID.isin(labels.ID)], channels, mission="mission1", subset="full"
    )
    events = manifest.events
    annotated = (
        events[events.category == "gap"][["start", "end"]].to_numpy("datetime64[us]").view("i8")
    )
    events = events[events.category.isin(["anomaly", "rare"])]
    paths = sorted((root / "channels").glob("*.parquet"))
    assert len(paths) == 58 and {p.stem for p in paths} == set(
        channels[channels.Target == "YES"].Channel
    )
    print("channel median weighted January gaps p50 p99 max gap_seconds total_seconds naive")
    gaps, rhythms = zip(*(intervals(path) for path in paths), strict=True)
    gaps = np.concatenate(gaps)
    returns = pd.to_datetime(runs(gaps, 1)[:, 1], unit="us")
    decisions = pd.DatetimeIndex(events.start + HOUR).append(returns)
    assert decisions.max() < STOP and decisions.min() - 26 * HOUR >= pd.Timestamp("2000-02-01")
    ticks = np.unique(
        np.concatenate(
            [
                pd.date_range("2000-01-01", "2000-02-01", freq="30s", inclusive="left")
                .as_unit("us")
                .asi8
            ]
            + [
                pd.date_range(end=t.floor("30s"), periods=3120, freq="30s").as_unit("us").asi8
                for t in decisions
            ]
        )
    )
    vectors = np.concatenate(
        [
            measure(path, ticks, decisions, rhythm)
            for path, rhythm in zip(paths, rhythms, strict=True)
        ],
        axis=2,
    )
    report(events, annotated, gaps, vectors[: len(events)])
    print(
        "incomplete before return",
        len(returns),
        (~np.isfinite(vectors[len(events) :]).all(axis=2)).sum(axis=0),
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
