"""Compare notification policies on one training window."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.episodes import build_notifications, match_notifications, merge_intervals
from esa_audit.evaluation import Comparison, Report, compare, evaluate
from esa_audit.manifest import Manifest, known_rare_ids, rare_ids_overlapping_anomalies
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import AlwaysEmit, Policy, replay

HOUR = pd.Timedelta("1h")
TICK = pd.Timedelta("1us")


@dataclass(frozen=True)
class Config:
    gap: pd.Timedelta
    wait: pd.Timedelta
    max_duration: pd.Timedelta
    window: pd.Timedelta
    reference: pd.Timedelta
    threshold: float
    contrast: bool


@dataclass(frozen=True)
class WindowResult:
    baseline: Report
    memory: Report
    comparison: Comparison
    decisions: pd.DataFrame


def _before(manifest: Manifest, cutoff: pd.Timestamp) -> Manifest:
    """Keep earlier annotations with their true ends for feedback timing."""
    return Manifest(
        manifest.events[manifest.events.start < cutoff].copy(),
        manifest.intervals[manifest.intervals.start < cutoff],
    )


def event_examples(
    manifest: Manifest,
    grid: pd.DataFrame,
    *,
    before: pd.Timestamp,
    offsets: Sequence[pd.Timedelta],
    window: pd.Timedelta,
    reference: pd.Timedelta,
    scale: pd.Series,
) -> list[Example]:
    """Sample confirmed events at fixed offsets while the window still sees an annotated span.

    A short event may already be over, as it is when a notification is decided after its
    wait. A rare event overlapping a fault is never used as normal.
    """
    events = manifest.events[manifest.events.end < before]
    intervals = manifest.intervals[manifest.intervals.event_id.isin(events.event_id)]
    overlapping = rare_ids_overlapping_anomalies(Manifest(events, intervals))
    examples = []
    offsets = list(dict.fromkeys(offsets))
    for event in events.itertuples():
        if event.category == "anomaly":
            label = "anomaly"
        elif event.category == "rare" and event.event_id not in overlapping:
            label = "normal"
        else:
            continue
        spans = intervals[intervals.event_id == event.event_id]
        for offset in offsets:
            time = event.start + offset
            seen = (spans.start <= time) & (spans.end > time - window)
            if time >= before or not seen.any():
                continue
            vector = simple_descriptor(grid, time, window=window, reference=reference, scale=scale)
            if np.isfinite(vector).all():
                suffix = f"{offset // HOUR}h" if offset % HOUR == pd.Timedelta(0) else str(offset)
                examples.append(Example(f"{event.event_id}@{suffix}", vector, label))
    return examples


def _hours(spans: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> float:
    """Measure the union of closed microsecond spans inside [start, end)."""
    merged = merge_intervals(spans)
    left = merged.start.clip(lower=start)
    right = (merged.end + TICK).clip(upper=end)
    return (right - left).clip(lower=pd.Timedelta(0)).sum() / HOUR


def run_window(
    active: pd.DataFrame,
    grid: pd.DataFrame,
    manifest: Manifest,
    config: Config,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    examples: Sequence[Example],
    scale: pd.Series,
    test_start: pd.Timestamp,
) -> WindowResult:
    """Score events by start and notifications by decision time in [start, end).

    Earlier events still inform feedback and known classes. Events extending past
    the right edge only get credit for decisions inside this window. Supply
    examples and scale derived strictly before start.
    """
    if not start < end <= test_start:
        raise ValueError("Expected start < end <= test_start")

    active = active[active.start < end].copy()
    active["end"] = active.end.clip(upper=end - TICK)
    notes = build_notifications(
        active, gap=config.gap, wait=config.wait, max_duration=config.max_duration
    )
    notes = notes[notes.decision_time.between(start, end, inclusive="left")]

    # The evaluator calls the scored subset "test". Keep the original splits intact.
    manifest = _before(manifest, end)
    events, intervals = manifest.events, manifest.intervals
    events["split"] = np.where(events.start >= start, "test", "train")
    matches = match_notifications(notes, active, intervals)
    known = known_rare_ids(events)
    overlapping = rare_ids_overlapping_anomalies(manifest)

    invalid_ids = events.loc[events.category.isin(["gap", "invalid"]), "event_id"]
    invalid = intervals.loc[intervals.event_id.isin(invalid_ids), ["start", "end"]]
    excluded = _hours(invalid, start, end)
    valid_hours = (end - start) / HOUR - excluded
    # Subtracting invalid time from the union leaves only valid detector activity.
    alarm_hours = _hours(pd.concat([active, invalid]), start, end) - excluded

    def score(policy: Policy) -> tuple[Report, pd.DataFrame]:
        decisions = replay(notes, matches, events, policy)
        emitted = set(decisions.loc[decisions.emitted, "notification_id"])
        report = evaluate(
            events,
            notes,
            matches,
            emitted,
            known_rare=known,
            overlapping_rare=overlapping,
            valid_hours=valid_hours,
            alarm_hours=alarm_hours,
        )
        return report, decisions

    vectors = {
        row.notification_id: simple_descriptor(
            grid, row.decision_time, window=config.window, reference=config.reference, scale=scale
        )
        for row in notes.itertuples()
    }
    memory = NearestMemory(
        vectors, threshold=config.threshold, contrast=config.contrast, examples=examples
    )
    baseline, _ = score(AlwaysEmit())
    report, decisions = score(memory)
    return WindowResult(baseline, report, compare(baseline, report), decisions)
