"""Measure the operator memory end to end, using training data of one mission only.

For each validation window, everything the detector and the memory know comes from before
the window starts. The configurations were fixed in writing before the first run: see
docs/resultados/entrenamiento-protocolo.md. The second round (--focus) has its own:
docs/resultados/descriptor-v2-protocolo.md. So does Mission2:
docs/resultados/mission2-protocolo.md.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache, partial
from importlib.metadata import version
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.controls import PerfectClassMemory, random_silence
from esa_audit.descriptors import channel_size, simple_descriptor
from esa_audit.evaluation import Rate, Report, compare
from esa_audit.experiment import (
    HOUR,
    TICK,
    Config,
    Descriptor,
    Window,
    event_examples,
    prepare_window,
)
from esa_audit.figure import render_svg
from esa_audit.global_std import detect, fit_global_std
from esa_audit.grid import STEP, annotated_mask, flags_to_active, resample_channel
from esa_audit.manifest import TEST_START, Manifest, build_manifest
from esa_audit.memory import Example, NearestMemory, stands_out
from esa_audit.provenance import (
    ORIGIN_NOT_RECORDED,
    read_csv_hashed,
    read_parquet_hashed,
    read_smed_note,
    sha256_file,
)
from esa_audit.replay import AlwaysEmit, Cooldown, Policy
from esa_audit.robustness import run_robustness
from esa_audit.selection import NoEligibleConfiguration, choose, temporal_windows
from esa_audit.verdict import Verdict, evaluate_verdict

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
MAIN_POLICY = "history+learning+contrast"
COOLDOWNS = [DAY, 3 * DAY, 7 * DAY]

# Second round: what counts as normal for a channel (see its protocol).
QUIET_INSTANTS = 300
MIN_QUIET_INSTANTS = 100  # Fewer cannot tell where the top 1 % begins.
USUAL_QUANTILE = 0.99

# Wrong operator answers.
ERROR_RATES = [0.05, 0.1]
ERROR_SEEDS = range(20)


@dataclass(frozen=True)
class Mission:
    """Everything that differs from one mission to the other."""

    name: str
    step: pd.Timedelta  # Pace of its fastest target channel.
    boundaries: tuple[pd.Timestamp, ...]  # Edges of the validation windows.

    @property
    def test_start(self) -> pd.Timestamp:
        return TEST_START[self.name]


MISSIONS = {
    "mission1": Mission(
        "mission1",
        STEP,
        tuple(
            pd.to_datetime(["2000-07-01", "2001-01-01", "2003-01-01", "2005-01-01", "2007-01-01"])
        ),
    ),
    "mission2": Mission(
        "mission2",
        pd.Timedelta("18s"),
        tuple(pd.to_datetime(["2000-04-01", "2000-10-01", "2001-04-01", "2001-10-01"])),
    ),
}


@dataclass(frozen=True, eq=False)  # Compared by identity, so it can be a cache key.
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
    # Only when comparing the channels that stand out:
    usual: np.ndarray | None = None  # The size that each channel rarely exceeds.
    quiet_instants: int | None = None  # How many instants it was learned from.


DescriptorFor = Callable[[Period, Config], Descriptor]


def window_name(start: pd.Timestamp, end: pd.Timestamp) -> str:
    return f"{start:%Y-%m-%d}_{end:%Y-%m-%d}"


def pair_name(config: Config) -> str:
    return f"gap{config.gap // HOUR}h-wait{config.wait // HOUR}h"


def configurations() -> dict[str, Config]:
    """Return every configuration by name."""
    configs = {}
    for gap, wait, reference, threshold, contrast in product(
        GAPS, WAITS, REFERENCES, THRESHOLDS, [True, False]
    ):
        window = wait + LOOK_BACK
        config = Config(gap, wait, MAX_DURATION, window, reference, threshold, contrast)
        name = f"{pair_name(config)}-ref{reference // HOUR}h-t{threshold:g}"
        configs[name + ("-contrast" if contrast else "-simple")] = config
    return configs


def _check_inside(path: Path, folder: Path, mission: str) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(folder):
        raise ValueError(f"{path} resolves outside the {mission} folder")
    return resolved


def check_mission_folder(
    data: Path,
    mission: str,
    *,
    channels: Sequence[str] = (),
    smed: Sequence[str] = (),
    require_smed: bool = False,
) -> Path:
    """Verify the mission folder name and that every read path resolves inside it."""
    folder = data.resolve()
    if folder.name != mission:
        raise ValueError(f"Expected a folder called {mission}, found {data}")
    for name in ("labels.csv", "anomaly_types.csv", "channels.csv"):
        _check_inside(folder / name, folder, mission)
    channels_dir = _check_inside(folder / "channels", folder, mission)
    for name in channels:
        if (channels_dir / f"{name}.parquet").resolve().parent != channels_dir:
            raise ValueError(f"Channel {name!r} resolves outside the {mission} channels folder")
    if require_smed or smed:
        smed_dir = _check_inside(folder / "smed", folder, mission)
        for name in smed:
            if (smed_dir / name).resolve().parent != smed_dir:
                raise ValueError(f"SMED file {name!r} resolves outside the {mission} smed folder")
    return folder


def labels_starting_before(
    labels: pd.DataFrame, before: pd.Timestamp, *, channels: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Keep every row of target-channel events whose first channel starts before the limit."""
    if pd.isna(before):
        raise ValueError("before must not be NaT")
    if channels is not None:
        targets = set(channels.loc[channels["Target"] == "YES", "Channel"])
        labels = labels[labels["Channel"].isin(targets)]
    if labels.empty:
        return labels
    starts = pd.to_datetime(labels["StartTime"], format="mixed", utc=True).dt.tz_localize(None)
    return labels[starts.groupby(labels["ID"]).transform("min") < before]


def load_manifest(
    data: Path,
    mission: str,
    *,
    before: pd.Timestamp,
    hashes: dict[str, str] | None = None,
    channels: pd.DataFrame | None = None,
) -> Manifest:
    """Build the event tables from annotations of events that start before the limit."""
    folder = data.resolve()
    for name in ("labels.csv", "anomaly_types.csv", "channels.csv"):
        _check_inside(folder / name, folder, mission)
    labels, labels_sha = read_csv_hashed(data / "labels.csv")
    types, types_sha = read_csv_hashed(data / "anomaly_types.csv")
    channels_sha = None
    if channels is None:
        channels, channels_sha = read_csv_hashed(data / "channels.csv")
    if hashes is not None:
        hashes["labels.csv"] = labels_sha
        hashes["anomaly_types.csv"] = types_sha
        if channels_sha is not None:
            hashes["channels.csv"] = channels_sha
    return build_manifest(
        labels_starting_before(labels, before, channels=channels),
        types,
        channels,
        mission=mission,
        subset="full",
    )


def open_telemetry(
    directory: Path,
    channels: Sequence[str],
    path: Path,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    step: pd.Timedelta,
    hashes: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Put telemetry in [start, end) on a regular grid, kept on disk to save memory."""
    channels_dir = directory.resolve()
    for name in channels:
        if (channels_dir / f"{name}.parquet").resolve().parent != channels_dir:
            raise ValueError(f"Channel {name!r} resolves outside {channels_dir}")
    index = pd.date_range(start, end, freq=step, inclusive="left")
    layout = {"descr": "<f4", "fortran_order": True, "shape": (len(index), len(channels))}
    with path.open("wb") as file:
        np.lib.format.write_array_header_1_0(file, layout)
        for name in channels:
            # The filter drops later rows while reading, so they never reach this program.
            channel, digest = read_parquet_hashed(
                channels_dir / f"{name}.parquet", filters=[("timestamp", "<", end)]
            )
            if hashes is not None:
                hashes[f"{name}.parquet"] = digest
            resample_channel(channel, index).to_numpy(dtype="<f4").tofile(file)
    return pd.DataFrame(np.load(path, mmap_mode="r"), index=index, columns=channels, copy=False)


def confirmed_before(intervals: pd.DataFrame, start: pd.Timestamp) -> pd.DataFrame:
    """Keep the annotations of events already over: the operator confirms them at the end."""
    if intervals.empty:
        return intervals
    ends = intervals.groupby("event_id")["end"].transform("max")
    return intervals[ends < start]


def run_global_std(
    grid: pd.DataFrame, intervals: pd.DataFrame, *, start: pd.Timestamp, end: pd.Timestamp
) -> tuple[pd.DataFrame, pd.Series]:
    """Return the alarms in [start, end) and the channel deviations learned before start."""
    intervals = confirmed_before(intervals, start)
    scale = {}
    alarms = 0
    for name in grid.columns:  # One channel at a time, to keep memory low.
        channel = grid[[name]]
        past = channel.loc[: start - TICK]
        model = fit_global_std(past, annotated_mask(intervals, past.index, [name]))
        flags = detect(model, channel.loc[start : end - TICK], tol=TOLERANCE)
        alarms = alarms | flags.rename(columns={name: "any"})
        scale[name] = model.std[name]
    step = grid.index[1] - grid.index[0]
    return flags_to_active(alarms, step=step), pd.Series(scale)


def usual_sizes(
    descriptor: Descriptor,
    intervals: pd.DataFrame,
    *,
    first: pd.Timestamp,
    start: pd.Timestamp,
    window: pd.Timedelta,
) -> tuple[np.ndarray, int]:
    """Return the size that each channel rarely exceeds in quiet instants, and their number.

    Quiet instants are evenly spaced in [first, start). Their window (time - window, time],
    the one the descriptor uses, sees no annotation known by start. The reference period
    before the window may contain annotations, as it does for any alert.
    """
    if (
        pd.isna(first)
        or pd.isna(start)
        or first.tzinfo is not None
        or start.tzinfo is not None
        or not first < start
    ):
        raise ValueError(f"Expected timezone-naive first < start, got {first} and {start}")
    intervals = confirmed_before(intervals, start)
    times = pd.date_range(first, start, periods=QUIET_INSTANTS + 1, inclusive="left")
    vectors = [
        descriptor(time)
        for time in times
        if not ((intervals.start <= time) & (intervals.end > time - window)).any()
    ]
    vectors = [vector for vector in vectors if np.isfinite(vector).all()]
    if len(vectors) < MIN_QUIET_INSTANTS:
        raise ValueError(f"Only {len(vectors)} quiet instants before {start}")
    return np.quantile(channel_size(np.stack(vectors)), USUAL_QUANTILE, axis=0), len(vectors)


def prepare(
    manifest: Manifest,
    periods: Sequence[Period],
    config: Config,
    descriptor_for: DescriptorFor,
    *,
    test_start: pd.Timestamp,
    history_start: pd.Timestamp | None = None,
) -> list[Case]:
    """Compute everything that does not depend on the threshold or the contrast.

    Give `history_start`, when telemetry begins, to compare only the channels that stand out.
    """
    cases = []
    for period in periods:
        descriptor = descriptor_for(period, config)
        examples = event_examples(
            manifest,
            descriptor,
            before=period.start,
            offsets=[config.wait + lag for lag in LAGS],
            window=config.window,
        )
        usual, quiet = None, None
        if history_start is not None:
            usual, quiet = usual_sizes(
                descriptor,
                manifest.intervals,
                first=history_start + config.window + config.reference,
                start=period.start,
                window=config.window,
            )
        for detector, active in period.active.items():
            window = prepare_window(
                active,
                manifest,
                config,
                start=period.start,
                end=period.end,
                test_start=test_start,
            )
            vectors = {
                row.notification_id: descriptor(row.decision_time)
                for row in window.notes.itertuples()
            }
            cases.append(Case(detector, period.name, window, vectors, examples, usual, quiet))
    return cases


def count(window: Window, report: Report, silenced: int) -> dict[str, object]:
    """Count events with and without a policy, starting with the columns `choose` needs."""
    baseline = window.baseline
    lost = compare(baseline, report).lost_anomaly_ids
    classes = window.events.set_index("event_id")["event_class"]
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
        "lost_ids": " ".join(f"{name}:{classes[name]}" for name in sorted(lost)),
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
        usual=case.usual,
    )


def moved_channels(case: Case) -> pd.Series:
    """Count the channels that stand out in each notification."""
    return pd.Series({i: int(stands_out(v, case.usual).sum()) for i, v in case.vectors.items()})


def decision_table(case: Case, decided: pd.DataFrame) -> pd.DataFrame:
    """Join each notification with its decision and, if used, how many channels stood out."""
    table = case.window.notes.merge(decided)
    if case.usual is not None:
        table["moved_channels"] = table["notification_id"].map(moved_channels(case))
    return table


def focus_summary(case: Case, config: Config) -> dict[str, object]:
    """Describe what counted as normal and how often alerts without annotations exceed it."""
    moved = moved_channels(case)
    unannotated = moved[~moved.index.isin(case.window.matches["notification_id"])]
    return {
        "pair": pair_name(config),
        "reference_hours": config.reference // HOUR,
        "window": case.period,
        "detector": case.detector,
        "quiet_instants": case.quiet_instants,
        "unannotated_notifications": len(unannotated),
        "mean_moved_channels": round(float(unannotated.mean()), 3) if len(unannotated) else None,
    }


def perfect_class(window: Window) -> PerfectClassMemory:
    """Build the control that knows the true class of every event."""
    events = window.events[window.events.category.isin(["anomaly", "rare"])]
    known_since = events[events.category == "rare"].groupby("event_class")["end"].min()
    by_notification: dict[int, list[tuple[str, pd.Timestamp]]] = {}
    for row in window.matches.merge(events, on="event_id").itertuples():
        by_notification.setdefault(row.notification_id, []).append((row.event_class, row.start))
    return PerfectClassMemory(by_notification, known_since.to_dict())


def random_reports(window: Window, *, silenced: int, repeats: int, seed: int) -> list[Report]:
    """Do the same as `verdict.random_silence_reports`, about ten times faster.

    An event stays alerted while any of its notifications is emitted. Only the fields that
    the verdict reads are updated: event counts and IDs.
    """
    base = window.baseline
    notes = window.matches.groupby("event_id")["notification_id"].agg(set)
    ids = window.notes["notification_id"].tolist()
    reports = []
    for draw in np.random.default_rng(seed).integers(0, 2**63, size=repeats):
        emitted = random_silence(ids, silenced=silenced, seed=int(draw))
        anomalies = {e for e in base.alerted_anomaly_ids if not emitted.isdisjoint(notes[e])}
        rares = {e for e in base.alerted_known_rare_ids if not emitted.isdisjoint(notes[e])}
        reports.append(
            replace(
                base,
                anomaly_recall=Rate(len(anomalies), base.anomaly_recall.total),
                repetition=Rate(len(rares), base.repetition.total),
                alerted_anomaly_ids=frozenset(anomalies),
                alerted_known_rare_ids=frozenset(rares),
            )
        )
    return reports


def pool(reports: Sequence[Report]) -> Report:
    """Add up the windows. Each event is scored in one window only, so nothing repeats."""

    def total(name: str) -> Rate:
        rates = [getattr(report, name) for report in reports]
        return Rate(sum(rate.hits for rate in rates), sum(rate.total for rate in rates))

    return Report(
        anomaly_recall=total("anomaly_recall"),
        repetition=total("repetition"),
        novel_rare_alerted=total("novel_rare_alerted"),
        overlapping_rare_alerted=total("overlapping_rare_alerted"),
        unannotated_notifications=sum(report.unannotated_notifications for report in reports),
        unannotated_per_1000h=None,
        alarm_hours=sum(report.alarm_hours for report in reports),
        alarm_fraction=None,
        alerted_anomaly_ids=frozenset().union(*(r.alerted_anomaly_ids for r in reports)),
        alerted_known_rare_ids=frozenset().union(*(r.alerted_known_rare_ids for r in reports)),
    )


def judge(
    cases: Sequence[Case], decisions: Sequence[pd.DataFrame], *, repeats: int, seed: int
) -> Verdict:
    """Apply the criteria of the design to one detector, adding up its windows."""
    if len({case.period for case in cases}) != len(cases):
        raise ValueError("Each window must have a unique name")
    if len(cases) > 1:
        bounds = [case.window.bounds for case in cases]
        if None in bounds or pd.IntervalIndex(bounds).is_overlapping:
            raise ValueError("Pooled windows must have known, non-overlapping bounds")

    scored = set()
    policy, randoms = [], []
    for i, (case, decided) in enumerate(zip(cases, decisions, strict=True)):
        events = case.window.events
        ids = events.loc[events.split == "test", "event_id"].astype(str)
        if not ids.is_unique or not scored.isdisjoint(ids):
            raise ValueError(f"{case.period}: scored event IDs must be unique across windows")
        scored.update(ids)

        notes = case.window.notes.notification_id
        if (
            not {"notification_id", "emitted"} <= set(decided.columns)
            or not notes.is_unique
            or not decided.notification_id.is_unique
            or set(decided.notification_id) != set(notes)
            or not pd.api.types.is_bool_dtype(decided.emitted)
            or decided.emitted.isna().any()
        ):
            raise ValueError(f"{case.period}: expected one boolean decision per notification")
        emitted = set(decided.loc[decided.emitted, "notification_id"])
        policy.append(case.window.report(emitted))
        silenced = len(notes) - len(emitted)
        randoms.append(
            random_reports(case.window, silenced=silenced, repeats=repeats, seed=seed + i)
        )
    baseline = pool([case.window.baseline for case in cases])
    draws = [pool(r) for r in zip(*randoms, strict=True)]
    return evaluate_verdict(baseline, pool(policy), draws, expected_repeats=repeats)


def edge_silenced(cases: Sequence[Case], decisions: Sequence[pd.DataFrame]) -> set[str]:
    """Return anomalies silenced just after an edge that no window counts as lost.

    They start in one window, which scores them, but their notification is decided in the next.
    """
    missing = set()
    for i in range(1, len(cases)):
        before, after = cases[i - 1].window, cases[i].window
        scored = before.events[before.events.split == "test"]
        anomalies = set(scored.loc[scored.category == "anomaly", "event_id"])
        decided = after.matches.merge(decisions[i], on="notification_id")
        silenced = set(decided["event_id"]) - set(decided.loc[decided.emitted, "event_id"])
        # If the earlier window alerted of it, that window already counts it, lost or not.
        missing |= (anomalies & silenced) - before.baseline.alerted_anomaly_ids
    return missing


def choose_main(results: pd.DataFrame, max_lost_fraction: float) -> str:
    """Choose the main memory, which always has contrast. The simple ones are only shown."""
    contrast = results["config_id"].str.endswith("-contrast")
    return choose(results[contrast], max_lost_fraction=max_lost_fraction)


def leave_one_window_out(results: pd.DataFrame, max_lost_fraction: float) -> pd.DataFrame:
    """Score each window with the configuration chosen on the others.

    Choosing and scoring on the same windows is optimistic; this shows by how much.
    """
    rows = []
    for window in results["window"].unique():
        others = results[results["window"] != window]
        try:
            chosen = choose_main(others, max_lost_fraction)
        except NoEligibleConfiguration:
            rows.append(pd.DataFrame({"config_id": ["none eligible"], "window": [window]}))
            continue
        rows.append(results[(results["window"] == window) & (results["config_id"] == chosen)])
    return pd.concat(rows, ignore_index=True)


def policies_for(config: Config) -> dict[str, Callable[[Case], Policy]]:
    """Return the memory variants of the design (5.5) and its controls (5.6)."""
    policies: dict[str, Callable[[Case], Policy]] = {"always_emit": lambda case: AlwaysEmit()}
    for contrast, suffix in [(True, "+contrast"), (False, "+simple")]:
        variant = replace(config, contrast=contrast)
        policies["history+learning" + suffix] = partial(memory, config=variant)
        policies["frozen" + suffix] = partial(memory, config=variant, learning=False)
        policies["empty" + suffix] = partial(memory, config=variant, history=False)
    for duration in COOLDOWNS:
        policies[f"cooldown_{duration // DAY}d"] = lambda case, d=duration: Cooldown(d)
    policies["perfect_class"] = lambda case: perfect_class(case.window)
    return policies


def evaluate_chosen(
    cases: Sequence[Case], config: Config, *, repeats: int, seed: int, first_alerts: bool = False
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Verdict]]:
    """Compare the chosen memory with its variants and controls.

    Returns the counts per window, their sums with the verdict, every decision, and the full
    verdict of the main memory for each detector.
    """
    rows, totals, decisions, main_verdicts = [], [], [], {}
    for policy, build in policies_for(config).items():
        if first_alerts and policy not in (MAIN_POLICY, "cooldown_1d"):
            continue
        for detector in dict.fromkeys(case.detector for case in cases):
            own = [case for case in cases if case.detector == detector]
            counts, decided = zip(*(measure(case, build(case)) for case in own), strict=True)
            rows += [{"policy": policy} | row for row in counts]
            decisions += [
                decision_table(case, table).assign(
                    policy=policy, detector=detector, window=case.period
                )
                for case, table in zip(own, decided, strict=True)
            ]
            table = pd.DataFrame(counts).drop(columns=["detector", "window", "lost_ids"])
            verdict = judge(own, decided, repeats=repeats, seed=seed)
            if policy == MAIN_POLICY:
                main_verdicts[detector] = verdict
            points = np.array(verdict.random_points)  # (lost, avoided) of each repetition.
            totals.append(
                {"policy": policy, "detector": detector}
                | table.sum().to_dict()
                | {
                    "lost_ids": " ".join(row["lost_ids"] for row in counts if row["lost_ids"]),
                    "edge_silenced_ids": " ".join(sorted(edge_silenced(own, decided))),
                    "random_as_good": verdict.random_matches.hits,
                    "random_repeats": verdict.random_matches.total,
                    "random_mean_lost": points[:, 0].mean(),
                    "random_mean_avoided": points[:, 1].mean(),
                    "passes_a": verdict.repetition_reduction.passed,
                    "passes_b": verdict.lost_anomalies.passed,
                    "passes_c": verdict.random_control.passed,
                    "verdict": verdict.status,
                }
            )
    decisions = pd.concat(decisions, ignore_index=True)
    return pd.DataFrame(rows), pd.DataFrame(totals), decisions, main_verdicts


def scored_matches(case: Case) -> pd.DataFrame:
    """Keep only events credited to this window, even when an event spans an edge."""
    window = case.window
    base = window.baseline
    ids = base.alerted_anomaly_ids | base.alerted_known_rare_ids
    events = window.events.loc[
        window.events.event_id.isin(ids), ["event_id", "category", "event_class"]
    ]
    return window.matches.merge(events, on="event_id").assign(
        detector=case.detector, window=case.period
    )


def wrong_answers(
    cases: Sequence[Case], config: Config, *, test_start: pd.Timestamp
) -> pd.DataFrame:
    """Repeat the measurement with an operator who sometimes answers the opposite."""
    trials = []
    for case in cases:
        trial = run_robustness(
            case.window.notes,
            case.window.matches,
            case.window.events,
            case.vectors,
            examples=case.examples,
            threshold=config.threshold,
            overlapping_rare=case.window.overlapping_rare,
            test_start=test_start,
            probabilities=ERROR_RATES,
            seeds=ERROR_SEEDS,
            usual=case.usual,
        )
        trials.append(trial.assign(detector=case.detector, window=case.period))
    trials = pd.concat(trials, ignore_index=True)
    trials["lost_ids"] = trials["lost_ids"].map(lambda ids: " ".join(sorted(ids)))
    return trials


def peak_memory_mb() -> float:
    """Return the most memory used so far. It counts the pages of the telemetry file in use."""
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
    parser.add_argument("--mission", choices=MISSIONS, default="mission1")
    parser.add_argument("--data", type=Path, help="folder of the mission (data/<mission>)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--boundaries",
        nargs="+",
        type=pd.Timestamp,
        help="edges of the validation windows (those of the mission)",
    )
    parser.add_argument("--history-start", type=pd.Timestamp, default=pd.Timestamp("2000-01-01"))
    parser.add_argument("--repeats", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--first-alerts",
        action="store_true",
        help="save scored matches and run only the main policy and one-day cooldown",
    )
    parser.add_argument(
        "--focus", action="store_true", help="compare only the channels that stand out"
    )
    parser.add_argument(
        "--configs",
        nargs="+",
        choices=[name for name in configurations() if name.endswith("-contrast")],
        metavar="CONFIG",
        help="use these configurations, one per gap and wait pair, instead of choosing here",
    )
    args = parser.parse_args(argv)
    mission = MISSIONS[args.mission]
    data = args.data or Path("data") / mission.name

    def check_folder(**extra: Sequence[str]) -> None:
        try:
            check_mission_folder(data, mission.name, require_smed=True, **extra)
        except ValueError as error:
            parser.error(str(error))

    # With the wrong folder, the test period of Mission2 would pass as training of Mission1.
    check_folder()
    configs = configurations()
    if args.configs:
        configs = {name: configs[name] for name in args.configs}
        if len({pair_name(config) for config in configs.values()}) < len(args.configs):
            parser.error("Expected one configuration per gap and wait pair")
    # Mixing two measurements in one folder would lose the first one.
    if args.out.exists() and any(args.out.iterdir()):
        parser.error(f"Expected a new or empty folder, found files in {args.out}")
    selection = "transferred" if args.configs else "chosen"
    memory_name = "F" if args.focus else "A"
    boundaries = list(args.boundaries or mission.boundaries)
    began = time.perf_counter()
    # Read now: the files may change while this runs.
    code = {
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(git("status", "--porcelain")),
    }
    windows = temporal_windows(boundaries, test_start=mission.test_start)
    limit = windows[-1][1]
    check_folder(smed=[f"{window_name(*w)}.{ext}" for w in windows for ext in ("parquet", "json")])

    # Check these first: they come from another program and the rest takes a while.
    smed, smed_sha256, smed_json_sha256 = {}, {}, {}
    for window in windows:
        path = data / "smed" / f"{window_name(*window)}.parquet"
        smed[window], smed_sha256[path.name] = read_parquet_hashed(path)
        sidecar = path.with_suffix(".json")
        if sidecar.is_file():
            note, smed_json_sha256[sidecar.name] = read_smed_note(
                sidecar, mission.name, args.history_start, *window, allow_missing=True
            )
            alarms = {path.name: smed_sha256[path.name]}
            if note.get("output_sha256", alarms) != alarms:  # Older notes do not have it.
                raise ValueError(f"{sidecar} does not describe {path.name}")
        else:
            smed_json_sha256[sidecar.name] = ORIGIN_NOT_RECORDED

    labels_sha256: dict[str, str] = {}
    table, labels_sha256["channels.csv"] = read_csv_hashed(data / "channels.csv")
    channels = table.loc[table["Target"] == "YES", "Channel"].tolist()
    check_folder(channels=channels)
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(data, mission.name, before=limit, hashes=labels_sha256, channels=table)
    channels_sha256: dict[str, str] = {}
    grid = open_telemetry(
        data / "channels",
        channels,
        args.out / "grid.npy",
        start=args.history_start,
        end=limit,
        step=mission.step,
        hashes=channels_sha256,
    )

    periods = []
    for start, end in windows:
        active, scale = run_global_std(grid, manifest.intervals, start=start, end=end)
        alarms = {"global_std": active, "smed": smed[start, end]}
        periods.append(Period(start, end, alarms, scale))
        print(f"{window_name(start, end)}: alarms ready", flush=True)

    @cache
    def describe(period: Period, window: pd.Timedelta, reference: pd.Timedelta) -> Descriptor:
        # Remembering each instant lets every gap and detector share the same descriptors.
        return cache(
            partial(simple_descriptor, grid, window=window, reference=reference, scale=period.scale)
        )

    # Configurations that only differ in threshold or contrast share the same preparation.
    prepared: dict[Config, list[Case]] = {}
    rows = []
    for name, config in configs.items():
        shared = replace(config, threshold=0, contrast=False)
        if shared not in prepared:
            prepared[shared] = prepare(
                manifest,
                periods,
                shared,
                lambda p, c: describe(p, c.window, c.reference),
                test_start=mission.test_start,
                history_start=args.history_start if args.focus else None,
            )
        for case in prepared[shared]:
            counts, _ = measure(case, memory(case, config))
            rows.append({"config_id": name, "pair": pair_name(config)} | counts)
        pd.DataFrame(rows).assign(selection=selection if args.configs else "candidate").to_csv(
            args.out / "configurations.csv", index=False
        )
        print(f"{name} measured", flush=True)
    results = pd.DataFrame(rows)

    # Gap and wait change what the detector alerts of, so each pair is a separate choice.
    chosen: dict[str, str | None] = {}
    tables: dict[str, list[pd.DataFrame]] = {}

    def save(name: str, pair: str, table: pd.DataFrame) -> None:
        tables.setdefault(name, []).append(table.assign(pair=pair, selection=selection))
        pd.concat(tables[name]).to_csv(args.out / f"{name}.csv", index=False)

    for pair, own in results.groupby("pair"):
        try:
            chosen[pair] = (
                own["config_id"].iloc[0] if args.configs else choose_main(own, MAX_LOST_FRACTION)
            )
        except NoEligibleConfiguration:
            chosen[pair] = None
            print(f"{pair}: no eligible configuration", flush=True)
            continue
        if len(windows) > 1 and not args.configs:
            save("leave_one_window_out", pair, leave_one_window_out(own, MAX_LOST_FRACTION))
        config = configs[chosen[pair]]
        cases = prepared[replace(config, threshold=0, contrast=False)]
        by_window, summary, decisions, verdicts = evaluate_chosen(
            cases, config, repeats=args.repeats, seed=args.seed, first_alerts=args.first_alerts
        )
        if args.first_alerts:
            save("matches", pair, pd.concat(map(scored_matches, cases)))
        save("policies", pair, by_window)
        save("summary", pair, summary)
        save("decisions", pair, decisions)
        for detector, verdict in verdicts.items():
            title = (
                f"TRAINING, not test: {mission.name}, {selection}, memory {memory_name}, "
                f"{detector}, {pair}"
            )
            path = args.out / f"{pair}-{detector}.svg"
            path.write_text(render_svg(verdict, title=title), encoding="utf8")
        print(f"{pair}: {selection} {chosen[pair]}, memory {memory_name}", flush=True)
    for pair, name in chosen.items():
        if name is None or args.first_alerts:
            continue
        cases = prepared[replace(configs[name], threshold=0, contrast=False)]
        save("robustness", pair, wrong_answers(cases, configs[name], test_start=mission.test_start))
        print(f"{pair}: wrong answers done", flush=True)

    # grid.npy is left out: it is large, often deleted and rebuilt from the channels above.
    outputs_sha256 = {
        path.name: sha256_file(path)
        for path in sorted(args.out.iterdir())
        if path.is_file() and path.name not in ("run.json", "grid.npy")
    }
    metadata = code | {
        "versions": {"python": platform.python_version()}
        | {name: version(name) for name in ("numpy", "pandas", "pyarrow")},
        "parameters": {
            "mission": mission.name,
            "grid_step": str(mission.step),
            "boundaries": [str(date.date()) for date in boundaries],
            "history_start": str(args.history_start),
            "channels": channels,
            "tolerance": TOLERANCE,
            "max_lost_fraction": MAX_LOST_FRACTION,
            "lags": [str(lag) for lag in LAGS],
            "repeats": args.repeats,
            "focus": args.focus,
            "first_alerts": args.first_alerts,
            "quiet_instants": QUIET_INSTANTS,
            "usual_quantile": USUAL_QUANTILE,
            "operator_error_rates": ERROR_RATES,
            "operator_error_seeds": len(ERROR_SEEDS),
        },
        "labels_sha256": labels_sha256,
        "channels_sha256": channels_sha256,
        "smed_sha256": smed_sha256,
        "smed_json_sha256": smed_json_sha256,
        "outputs_sha256": outputs_sha256,
        "seed": args.seed,
        "configurations": {
            name: {key: str(value) for key, value in vars(config).items()}
            for name, config in configs.items()
        },
        selection: chosen,
        "focus_cases": [
            focus_summary(case, config)
            for config, cases in prepared.items()
            for case in cases
            if args.focus
        ],
        "seconds": round(time.perf_counter() - began, 1),
        "peak_memory_mb": round(peak_memory_mb()),
    }
    (args.out / "run.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
