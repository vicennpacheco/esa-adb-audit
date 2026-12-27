"""Measure the operator memory end to end, using Mission1 training data only.

For each validation window, everything the detector and the memory know comes from before
the window starts. The configurations were fixed in writing before the first run: see
docs/resultados/entrenamiento-protocolo.md.
"""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache, partial
from importlib.metadata import version
from itertools import product
from pathlib import Path
from random import Random

import numpy as np
import pandas as pd

from esa_audit.controls import PerfectClassMemory, random_silence
from esa_audit.descriptors import simple_descriptor
from esa_audit.evaluation import Report, compare
from esa_audit.experiment import HOUR, TICK, Config, Window, event_examples, prepare_window
from esa_audit.global_std import detect, fit_global_std
from esa_audit.grid import STEP, annotated_mask, flags_to_active, resample_channel
from esa_audit.manifest import TEST_START, Manifest, build_manifest
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import AlwaysEmit, Cooldown, Policy
from esa_audit.selection import choose, temporal_windows

DAY = pd.Timedelta("1D")
TOLERANCE = 5.0  # GlobalSTD sigmas.
MAX_LOST_FRACTION = 0.10

# The grid. Each value is justified in the protocol document.
GAPS = [HOUR, 6 * HOUR]
WAITS = [HOUR, 6 * HOUR]
LOOK_BACK = 3 * HOUR  # The descriptor window is the wait plus this.
MAX_DURATION = DAY
REFERENCES = [DAY, 7 * DAY]
THRESHOLDS = [0.125, 0.25, 0.5, 1.0]

# Each past event is described as if its notification had been opened this long after it began.
LAGS = [0 * HOUR, 2 * HOUR, DAY, 3 * DAY, 7 * DAY]
COOLDOWNS = [DAY, 3 * DAY, 7 * DAY]


@dataclass(frozen=True)
class Period:
    """One validation window with its alarms and the channel scales learned before it."""

    start: pd.Timestamp
    end: pd.Timestamp
    active: dict[str, pd.DataFrame]
    scale: pd.Series

    @property
    def name(self) -> str:
        return window_name(self.start, self.end)


@dataclass(frozen=True)
class Case:
    """One detector in one period: what the memory needs, whatever its threshold."""

    detector: str
    period: str
    window: Window
    vectors: Mapping[int, np.ndarray]
    examples: Sequence[Example]


def window_name(start: pd.Timestamp, end: pd.Timestamp) -> str:
    return f"{start:%Y-%m-%d}_{end:%Y-%m-%d}"


def configurations() -> dict[str, Config]:
    """Return every configuration by name."""
    configs = {}
    for gap, wait, reference, threshold, contrast in product(
        GAPS, WAITS, REFERENCES, THRESHOLDS, [True, False]
    ):
        name = f"gap{gap // HOUR}h-wait{wait // HOUR}h-ref{reference // HOUR}h-t{threshold:g}"
        name += "-contrast" if contrast else "-simple"
        window = wait + LOOK_BACK
        configs[name] = Config(gap, wait, MAX_DURATION, window, reference, threshold, contrast)
    return configs


def load_manifest(data: Path, *, before: pd.Timestamp) -> Manifest:
    """Build the event tables from annotations that start before the limit."""
    labels = pd.read_csv(data / "labels.csv")
    starts = pd.to_datetime(labels["StartTime"], format="mixed", utc=True).dt.tz_localize(None)
    types = pd.read_csv(data / "anomaly_types.csv")
    channels = pd.read_csv(data / "channels.csv")
    return build_manifest(
        labels[starts < before], types, channels, mission="mission1", subset="full"
    )


def open_telemetry(
    directory: Path,
    channels: Sequence[str],
    path: Path,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    """Put telemetry in [start, end) on the 30-second grid, kept on disk to save memory."""
    index = pd.date_range(start, end, freq=STEP, inclusive="left")
    values = np.lib.format.open_memmap(
        path, "w+", dtype="float32", shape=(len(index), len(channels)), fortran_order=True
    )
    for i, name in enumerate(channels):
        # The filter drops later rows while reading, so they never reach this program.
        channel = pd.read_parquet(directory / f"{name}.parquet", filters=[("timestamp", "<", end)])
        values[:, i] = resample_channel(channel, index)
    values.flush()
    return pd.DataFrame(np.load(path, mmap_mode="r"), index=index, columns=channels, copy=False)


def run_global_std(
    grid: pd.DataFrame, intervals: pd.DataFrame, *, start: pd.Timestamp, end: pd.Timestamp
) -> tuple[pd.DataFrame, pd.Series]:
    """Return the alarms in [start, end) and the channel deviations learned before start."""
    scale = {}
    alarms = 0
    for name in grid.columns:  # One channel at a time, to keep memory low.
        channel = grid[[name]]
        past = channel.loc[: start - TICK]
        model = fit_global_std(past, annotated_mask(intervals, past.index, [name]))
        flags = detect(model, channel.loc[start : end - TICK], tol=TOLERANCE)
        alarms = alarms | flags.rename(columns={name: "any"})
        scale[name] = model.std[name]
    return flags_to_active(alarms), pd.Series(scale)


def prepare(
    grid: pd.DataFrame, manifest: Manifest, periods: Sequence[Period], config: Config
) -> list[Case]:
    """Compute everything that does not depend on the threshold or the contrast."""
    cases = []
    for period in periods:
        descriptor = cache(
            partial(
                simple_descriptor,
                grid,
                window=config.window,
                reference=config.reference,
                scale=period.scale,
            )
        )
        examples = event_examples(
            manifest,
            descriptor,
            before=period.start,
            offsets=[config.wait + lag for lag in LAGS],
            window=config.window,
        )
        for detector, active in period.active.items():
            window = prepare_window(
                active,
                manifest,
                config,
                start=period.start,
                end=period.end,
                test_start=TEST_START["mission1"],
            )
            vectors = {
                row.notification_id: descriptor(row.decision_time)
                for row in window.notes.itertuples()
            }
            cases.append(Case(detector, period.name, window, vectors, examples))
    return cases


def count(window: Window, report: Report, silenced: int) -> dict[str, object]:
    """Count events with and without a policy, starting with the columns `choose` needs."""
    baseline = window.baseline
    lost = compare(baseline, report).lost_anomaly_ids
    return {
        "anomalies": baseline.anomaly_recall.total,
        "alerted_anomalies": baseline.anomaly_recall.hits,
        "lost_anomalies": len(lost),
        "known_rares": baseline.repetition.total,
        "baseline_known_rares": baseline.repetition.hits,
        "alerted_known_rares": report.repetition.hits,
        "notifications": len(window.notes),
        "silenced_notifications": silenced,
        "baseline_unannotated": baseline.unannotated_notifications,
        "unannotated": report.unannotated_notifications,
        "valid_hours": window.valid_hours,
        "lost_ids": " ".join(sorted(lost)),
    }


def measure(case: Case, policy: Policy) -> tuple[dict[str, object], pd.DataFrame]:
    """Replay one case with a policy and return its counts and decisions."""
    report, decisions = case.window.score(policy)
    counts = count(case.window, report, int((~decisions.emitted).sum()))
    return {"detector": case.detector, "window": case.period} | counts, decisions


def memory(case: Case, config: Config, *, history: bool = True, learning: bool = True) -> Policy:
    """Build the memory of a case, with or without past events and operator answers."""
    return NearestMemory(
        case.vectors,
        threshold=config.threshold,
        contrast=config.contrast,
        learning=learning,
        examples=case.examples if history else (),
    )


def perfect_class(window: Window) -> PerfectClassMemory:
    """Build the control that knows the true class of every event."""
    events = window.events[window.events.category.isin(["anomaly", "rare"])]
    known_since = events[events.category == "rare"].groupby("event_class")["end"].min()
    by_notification: dict[int, list[tuple[str, pd.Timestamp]]] = {}
    for row in window.matches.merge(events, on="event_id").itertuples():
        by_notification.setdefault(row.notification_id, []).append((row.event_class, row.start))
    return PerfectClassMemory(by_notification, known_since.to_dict())


def notifications_by_event(window: Window, event_ids: Iterable[str]) -> list[set[int]]:
    """Return, for each event, the notifications that alerted of it."""
    matches = window.matches[window.matches.event_id.isin(event_ids)]
    return [set(ids) for _, ids in matches.groupby("event_id")["notification_id"]]


def random_control(cases: Sequence[tuple[Window, int]], *, repeats: int, seed: int) -> pd.DataFrame:
    """Silence the given number of notifications of each window at random, many times.

    Each row adds up one repetition over all windows. An event stays alerted while any of
    its notifications is emitted.
    """
    seeds = Random(seed)
    alerted, lost = np.zeros(repeats, dtype=int), np.zeros(repeats, dtype=int)
    for window, silenced in cases:
        ids = window.notes.notification_id.tolist()
        rares = notifications_by_event(window, window.baseline.alerted_known_rare_ids)
        anomalies = notifications_by_event(window, window.baseline.alerted_anomaly_ids)
        for i in range(repeats):
            emitted = random_silence(ids, silenced=silenced, seed=seeds.getrandbits(32))
            alerted[i] += sum(not emitted.isdisjoint(event) for event in rares)
            lost[i] += sum(emitted.isdisjoint(event) for event in anomalies)
    return pd.DataFrame({"alerted_known_rares": alerted, "lost_anomalies": lost})


def leave_one_window_out(results: pd.DataFrame, *, max_lost_fraction: float) -> pd.DataFrame:
    """Score each window with the configuration chosen on the others.

    Choosing and scoring on the same windows is optimistic; this shows by how much.
    """
    rows = []
    for window in results["window"].unique():
        others = results[results["window"] != window]
        chosen = choose(others, max_lost_fraction=max_lost_fraction)
        rows.append(results[(results["window"] == window) & (results["config_id"] == chosen)])
    return pd.concat(rows, ignore_index=True)


def summarize(rows: pd.DataFrame) -> pd.DataFrame:
    """Add up the windows of each policy and detector."""
    keys = ["policy", "detector"]
    lost = rows.groupby(keys, sort=False)["lost_ids"].agg(lambda ids: " ".join(filter(None, ids)))
    counts = rows.drop(columns=["window", "lost_ids"]).groupby(keys, sort=False).sum()
    return counts.join(lost).reset_index()


def evaluate_chosen(
    cases: Sequence[Case], config: Config, *, repeats: int, seed: int
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compare the chosen memory with its variants and controls.

    Returns the counts per window, their sums and every decision.
    """
    policies = {"always_emit": lambda case: AlwaysEmit()}
    for contrast, suffix in [(True, "+contrast"), (False, "+simple")]:
        variant = replace(config, contrast=contrast)
        policies["history+learning" + suffix] = partial(memory, config=variant)
        policies["frozen" + suffix] = partial(memory, config=variant, learning=False)
        policies["empty" + suffix] = partial(memory, config=variant, history=False)
    for duration in COOLDOWNS:
        policies[f"cooldown_{duration // DAY}d"] = lambda case, d=duration: Cooldown(d)
    policies["perfect_class"] = lambda case: perfect_class(case.window)

    rows, decisions = [], []
    for policy, build in policies.items():
        for case in cases:
            counts, decided = measure(case, build(case))
            rows.append({"policy": policy} | counts)
            labels = {"policy": policy, "detector": case.detector, "window": case.period}
            decisions.append(case.window.notes.merge(decided).assign(**labels))
    rows = pd.DataFrame(rows)

    summary = summarize(rows)
    for i, row in summary.iterrows():
        silenced = rows[(rows.policy == row.policy) & (rows.detector == row.detector)]
        silenced = silenced.set_index("window")["silenced_notifications"]
        windows = [
            (case.window, silenced[case.period]) for case in cases if case.detector == row.detector
        ]
        draws = random_control(windows, repeats=repeats, seed=seed)
        as_good = (draws.alerted_known_rares <= row.alerted_known_rares) & (
            draws.lost_anomalies <= row.lost_anomalies
        )
        summary.loc[i, "random_as_good"] = as_good.sum()
        summary.loc[i, "random_repeats"] = repeats
        summary.loc[i, "random_mean_known_rares"] = draws.alerted_known_rares.mean()
        summary.loc[i, "random_mean_lost"] = draws.lost_anomalies.mean()
    return rows, summary, pd.concat(decisions, ignore_index=True)


def peak_memory_mb() -> float:
    """Return the most memory this process has used, counting mapped files."""
    if sys.platform == "win32":
        query = f"(Get-Process -Id {os.getpid()}).PeakWorkingSet64"
        shell = ["powershell", "-NoProfile", "-Command", query]
        return int(subprocess.run(shell, capture_output=True, check=True).stdout) / 1e6
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e3


def git(*arguments: str) -> str:
    """Run Git in this repository and return what it prints."""
    here = Path(__file__).parent
    return subprocess.run(
        ["git", *arguments], cwd=here, capture_output=True, text=True, check=True
    ).stdout.strip()


def main(argv: Sequence[str] | None = None) -> None:
    """Run the whole measurement and save its tables."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--boundaries",
        nargs="+",
        type=pd.Timestamp,
        # Provisional until the user decides.
        default=pd.to_datetime(
            ["2000-07-01", "2001-01-01", "2003-01-01", "2005-01-01", "2007-01-01"]
        ),
    )
    parser.add_argument("--history-start", type=pd.Timestamp, default=pd.Timestamp("2000-01-01"))
    parser.add_argument("--repeats", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    began = time.perf_counter()
    windows = temporal_windows(list(args.boundaries), test_start=TEST_START["mission1"])
    limit = windows[-1][1]

    # Check these first: they come from another program and the rest takes a while.
    smed_files = {
        window: args.data / "smed" / f"{window_name(*window)}.parquet" for window in windows
    }
    smed = {window: pd.read_parquet(path) for window, path in smed_files.items()}

    args.out.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(args.data, before=limit)
    table = pd.read_csv(args.data / "channels.csv")
    channels = table.loc[table["Target"] == "YES", "Channel"].tolist()
    grid = open_telemetry(
        args.data / "channels",
        channels,
        args.out / "grid.npy",
        start=args.history_start,
        end=limit,
    )

    periods = []
    for start, end in windows:
        active, scale = run_global_std(grid, manifest.intervals, start=start, end=end)
        alarms = {"global_std": active, "smed": smed[start, end]}
        periods.append(Period(start, end, alarms, scale))
        print(f"{window_name(start, end)}: alarms ready", flush=True)

    configs = configurations()
    # Configurations that only differ in threshold or contrast share the same preparation.
    groups: dict[Config, list[str]] = {}
    for name, config in configs.items():
        groups.setdefault(replace(config, threshold=0, contrast=False), []).append(name)
    rows = []
    for number, (shared, names) in enumerate(groups.items(), start=1):
        cases = prepare(grid, manifest, periods, shared)
        for name in names:
            for case in cases:
                counts, _ = measure(case, memory(case, configs[name]))
                rows.append({"config_id": name} | counts)
        print(f"group {number}/{len(groups)} done", flush=True)
    results = pd.DataFrame(rows)
    results.to_csv(args.out / "configurations.csv", index=False)

    chosen = choose(results, max_lost_fraction=MAX_LOST_FRACTION)
    held_out = leave_one_window_out(results, max_lost_fraction=MAX_LOST_FRACTION)
    held_out.to_csv(args.out / "leave_one_window_out.csv", index=False)
    cases = prepare(grid, manifest, periods, configs[chosen])
    by_window, summary, decisions = evaluate_chosen(
        cases, configs[chosen], repeats=args.repeats, seed=args.seed
    )
    by_window.to_csv(args.out / "policies.csv", index=False)
    summary.to_csv(args.out / "summary.csv", index=False)
    decisions.to_csv(args.out / "decisions.csv", index=False)

    metadata = {
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(git("status", "--porcelain")),
        "versions": {"python": platform.python_version()}
        | {name: version(name) for name in ("numpy", "pandas", "pyarrow")},
        "parameters": {
            "boundaries": [str(date.date()) for date in args.boundaries],
            "history_start": str(args.history_start),
            "channels": channels,
            "tolerance": TOLERANCE,
            "max_lost_fraction": MAX_LOST_FRACTION,
            "lags": [str(lag) for lag in LAGS],
            "repeats": args.repeats,
        },
        "smed_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in smed_files.values()
        },
        "seed": args.seed,
        "configurations": {
            name: {key: str(value) for key, value in vars(config).items()}
            for name, config in configs.items()
        },
        "chosen": chosen,
        "seconds": round(time.perf_counter() - began, 1),
        "peak_memory_mb": round(peak_memory_mb()),
    }
    (args.out / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
    print(f"chosen: {chosen}")


if __name__ == "__main__":
    main()
