"""Compare notification policies on one training window."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cached_property

import numpy as np
import pandas as pd

from esa_audit.episodes import build_notifications, match_notifications, merge_intervals
from esa_audit.evaluation import Comparison, Report, compare, evaluate
from esa_audit.manifest import Manifest, known_rare_ids, rare_ids_overlapping_anomalies
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import Policy, replay

HOUR = pd.Timedelta("1h")
TICK = pd.Timedelta("1us")

# Summarizes the telemetry known at an instant. It must never read anything later.
Descriptor = Callable[[pd.Timestamp], np.ndarray]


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
    descriptor: Descriptor,
    *,
    before: pd.Timestamp,
    offsets: Sequence[pd.Timedelta],
    window: pd.Timedelta,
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
            vector = descriptor(time)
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


@dataclass(frozen=True)
class Window:
    """Notifications and true events of one window, ready to score any policy."""

    notes: pd.DataFrame
    matches: pd.DataFrame
    events: pd.DataFrame
    known_rare: set[str]
    overlapping_rare: set[str]
    valid_hours: float
    alarm_hours: float
    bounds: pd.Interval | None = None

    def report(self, emitted: set[int]) -> Report:
        """Evaluate the notifications that reached the operator."""
        return evaluate(
            self.events,
            self.notes,
            self.matches,
            emitted,
            known_rare=self.known_rare,
            overlapping_rare=self.overlapping_rare,
            valid_hours=self.valid_hours,
            alarm_hours=self.alarm_hours,
        )

    @cached_property
    def baseline(self) -> Report:
        """Evaluate the detector alone, with every notification emitted."""
        return self.report(set(self.notes["notification_id"]))

    def score(self, policy: Policy) -> tuple[Report, pd.DataFrame]:
        """Replay the window with a policy and evaluate what it emitted."""
        decisions = replay(self.notes, self.matches, self.events, policy)
        emitted = set(decisions.loc[decisions.emitted, "notification_id"])
        return self.report(emitted), decisions


def prepare_window(
    active: pd.DataFrame,
    manifest: Manifest,
    config: Config,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    test_start: pd.Timestamp,
) -> Window:
    """Score events by start and notifications by decision time in [start, end).

    Earlier events still inform feedback and known classes. Events extending past
    the right edge only get credit for decisions inside this window.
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

    invalid_ids = events.loc[events.category.isin(["gap", "invalid"]), "event_id"]
    invalid = intervals.loc[intervals.event_id.isin(invalid_ids), ["start", "end"]]
    excluded = _hours(invalid, start, end)
    return Window(
        bounds=pd.Interval(start, end, closed="left"),
        notes=notes,
        matches=match_notifications(notes, active, intervals),
        events=events,
        known_rare=known_rare_ids(events),
        overlapping_rare=rare_ids_overlapping_anomalies(manifest),
        valid_hours=(end - start) / HOUR - excluded,
        # Subtracting invalid time from the union leaves only valid detector activity.
        alarm_hours=_hours(pd.concat([active, invalid]), start, end) - excluded,
    )


def run_window(
    active: pd.DataFrame,
    manifest: Manifest,
    config: Config,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    examples: Sequence[Example],
    descriptor: Descriptor,
    test_start: pd.Timestamp,
) -> WindowResult:
    """Compare the memory with always emitting in [start, end).

    Supply examples and a descriptor whose scales come strictly from before start.
    """
    window = prepare_window(active, manifest, config, start=start, end=end, test_start=test_start)
    vectors = {
        row.notification_id: descriptor(row.decision_time) for row in window.notes.itertuples()
    }
    memory = NearestMemory(
        vectors, threshold=config.threshold, contrast=config.contrast, examples=examples
    )
    report, decisions = window.score(memory)
    return WindowResult(window.baseline, report, compare(window.baseline, report), decisions)
