"""Reproduce exploratory training-only operator and event-streak summaries.

This script reads published summary CSVs, annotation metadata, and saved SMED alarms.
It never opens channel telemetry and never evaluates either mission's test partition.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import pandas as pd

from esa_audit.experiment import Config, Window, prepare_window
from esa_audit.evaluation import Report
from esa_audit.manifest import TEST_START, Manifest
from esa_audit.replay import Decision, FeedbackLabel
from esa_audit.training import (
    MAIN_POLICY,
    configurations,
    load_manifest,
    pair_name,
    perfect_class,
)

PAIR = "gap1h-wait6h"
MISSION2_PAIRS = ((1, 1), (1, 6), (6, 1), (6, 6))
STREAK_DAYS = (1, 3, 7, 30)
MISSION1_DATA = Path("data/mission1")
MISSION2_DATA = Path("data/mission2")
RESULTS_DIR = Path(__file__).resolve().parent


def _integer(value: object, name: str) -> int:
    """Convert an integral summary value without silently rounding it."""
    number = float(value)
    if not number.is_integer():
        raise ValueError(f"{name} must be an integer, got {value!r}")
    return int(number)


def notification_volume(row: Mapping[str, object]) -> dict[str, int | float]:
    """Calculate per-week alert counts and unannotated counts for one summary row."""
    valid_hours = float(row["valid_hours"])
    if valid_hours <= 0:
        raise ValueError(f"valid_hours must be positive, got {valid_hours}")
    notifications = _integer(row["notifications"], "notifications")
    silenced = _integer(row["silenced_notifications"], "silenced_notifications")
    before_unannotated = _integer(row["baseline_unannotated"], "baseline_unannotated")
    after_unannotated = _integer(row["unannotated"], "unannotated")
    if min(notifications, silenced, before_unannotated, after_unannotated) < 0:
        raise ValueError("notification counts must be non-negative")
    if silenced > notifications:
        raise ValueError("silenced_notifications cannot exceed notifications")

    weeks = valid_hours / 168
    after = notifications - silenced
    return {
        "weeks": weeks,
        "before_per_week": notifications / weeks,
        "after_per_week": after / weeks,
        "unannotated_before": before_unannotated,
        "unannotated_after": after_unannotated,
        "unannotated_before_per_week": before_unannotated / weeks,
        "unannotated_after_per_week": after_unannotated / weeks,
    }


def break_even_metrics(
    *,
    avoided_repetitions: int,
    lost_anomalies: int,
    alerted_anomalies: int,
    random_avoided: float,
    random_lost: float,
) -> dict[str, float | None]:
    """Compare the memory's repetition/loss ratio with equal-count random silence."""
    if min(avoided_repetitions, lost_anomalies, alerted_anomalies) < 0:
        raise ValueError("event counts must be non-negative")
    ratio = avoided_repetitions / lost_anomalies if lost_anomalies else None
    upper = None
    if lost_anomalies == 0 and alerted_anomalies:
        upper = 1 - 0.05 ** (1 / alerted_anomalies)
    random_ratio = random_avoided / random_lost if random_lost > 0 else None
    return {
        "repetitions_per_lost_anomaly": ratio,
        "upper_95_lost_fraction": upper,
        "random_repetitions_per_lost_anomaly": random_ratio,
    }


def count_alerted_streaks(
    events: pd.DataFrame,
    alerted_rare_ids: set[str],
    alerted_anomaly_ids: set[str],
    *,
    days: int,
) -> tuple[int, int]:
    """Count alerted rare and anomaly streaks after grouping event starts by class."""
    if days < 0:
        raise ValueError(f"days must be non-negative, got {days}")
    selected = events.loc[
        events["category"].isin(["rare", "anomaly"]),
        ["event_id", "category", "event_class", "start"],
    ].sort_values(
        ["category", "event_class", "start", "event_id"], kind="stable", na_position="last"
    )
    gap = pd.Timedelta(days=days)
    streak_by_event: dict[str, tuple[str, int] | tuple[str, str]] = {}
    previous: pd.Timestamp | None = None
    previous_category: str | None = None
    previous_class: object = object()
    streak_number = 0

    for row in selected.itertuples(index=False):
        event_class = row.event_class
        start = pd.Timestamp(row.start)
        if pd.isna(event_class):
            streak_by_event[row.event_id] = ("unclassified", str(row.event_id))
            previous = None
            previous_category = None
            previous_class = object()
            continue
        if (
            previous is None
            or row.category != previous_category
            or event_class != previous_class
            or start - previous > gap
        ):
            streak_number += 1
        streak_by_event[row.event_id] = (str(event_class), streak_number)
        previous = start
        previous_category = row.category
        previous_class = event_class

    rare_streaks = {streak_by_event[event_id] for event_id in alerted_rare_ids}
    anomaly_streaks = {streak_by_event[event_id] for event_id in alerted_anomaly_ids}
    return len(rare_streaks), len(anomaly_streaks)


def completed_rare_classes(
    events: pd.DataFrame, before: pd.Timestamp, *, not_before: pd.Timestamp | None = None
) -> set[str]:
    """Return classes of rare events that ended strictly before a window boundary."""
    mask = (events["category"] == "rare") & (events["end"] < before)
    if not_before is not None:
        mask &= events["end"] >= not_before
    completed = events.loc[mask, "event_class"].dropna()
    return set(completed.astype(str))


class StrictClassMemory:
    """Class ceiling limited to completed rares and normal replies already received."""

    def __init__(self, known_classes: set[str]) -> None:
        self.known_classes = {str(value) for value in known_classes}
        self._event_classes: dict[int, tuple[str | None, ...]] = {}
        self._pending: list[tuple[pd.Timestamp, int, tuple[str, ...]]] = []

    def set_window(self, window: Window) -> None:
        """Map each notification to the annotated anomaly/rare classes it covers."""
        event_table = window.events.set_index("event_id")
        grouped: dict[int, list[str | None]] = {}
        for match in window.matches.itertuples():
            event = event_table.loc[match.event_id]
            if event.category not in ("rare", "anomaly"):
                continue
            value = event.event_class
            event_class = None if pd.isna(value) else str(value)
            classes = grouped.setdefault(int(match.notification_id), [])
            if event_class not in classes:
                classes.append(event_class)
        self._event_classes = {nid: tuple(classes) for nid, classes in grouped.items()}

    def _learn_received_before(self, time: pd.Timestamp) -> None:
        ready = [item for item in self._pending if item[0] < time]
        self._pending = [item for item in self._pending if item[0] >= time]
        for _, _, classes in sorted(ready):
            self.known_classes.update(classes)

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Silence only fully known classes, after applying feedback already received."""
        self._learn_received_before(time)
        classes = self._event_classes.get(notification_id, ())
        if (
            classes
            and None not in classes
            and all(event_class in self.known_classes for event_class in classes)
        ):
            return Decision(emit=False, reason=f"class:{min(classes)}")
        return Decision(emit=True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Queue normal-answer classes until their actual response time has passed."""
        if label != "normal":
            return
        classes = tuple(
            event_class
            for event_class in self._event_classes.get(notification_id, ())
            if event_class is not None
        )
        if classes:
            self._pending.append((pd.Timestamp(time), notification_id, classes))


def strict_class_policy(window: Window, known_classes: set[str]) -> StrictClassMemory:
    """Create a strict class policy for a prepared window."""
    policy = StrictClassMemory(known_classes)
    policy.set_window(window)
    return policy


def _summary_cases(
    training: pd.DataFrame, descriptor_v2: pd.DataFrame, mission2: pd.DataFrame
) -> list[tuple[str, str, str, pd.Series]]:
    """Find the published A/F, detector, and mission rows for the main pair."""
    cases = []
    for memory, table in (("A", training), ("F", descriptor_v2)):
        rows = table.loc[
            (table["policy"] == MAIN_POLICY)
            & (table["pair"] == PAIR)
            & table["detector"].isin(["global_std", "smed"])
        ]
        for row in rows.itertuples(index=False):
            cases.append(("mission1", memory, row.detector, pd.Series(row._asdict())))

    for memory, run in (("A", "m2-a-transferida"), ("F", "m2-f-transferida")):
        rows = mission2.loc[
            (mission2["policy"] == MAIN_POLICY)
            & (mission2["pair"] == PAIR)
            & (mission2["selection"] == "transferred")
            & (mission2["run"] == run)
            & mission2["detector"].isin(["global_std", "smed"])
        ]
        for row in rows.itertuples(index=False):
            cases.append(("mission2", memory, row.detector, pd.Series(row._asdict())))

    expected = 8
    if len(cases) != expected:
        raise ValueError(f"Expected {expected} published main-pair rows, found {len(cases)}")
    return cases


def build_volume_table(
    training_csv: Path, descriptor_csv: Path, mission2_csv: Path
) -> pd.DataFrame:
    """Calculate pre/post alert and unannotated-alert rates from published summaries."""
    frames = [pd.read_csv(path) for path in (training_csv, descriptor_csv, mission2_csv)]
    cases = _summary_cases(*frames)
    rows = []
    for mission, memory, detector, summary in cases:
        metrics = notification_volume(summary)
        rows.append(
            {
                "mission": mission,
                "memory": memory,
                "policy": MAIN_POLICY,
                "detector": detector,
                "pair": PAIR,
                "summary_file": {
                    ("mission1", "A"): training_csv.name,
                    ("mission1", "F"): descriptor_csv.name,
                    ("mission2", "A"): mission2_csv.name,
                    ("mission2", "F"): mission2_csv.name,
                }[(mission, memory)],
                "notifications_before": _integer(summary["notifications"], "notifications"),
                "notifications_after": _integer(summary["notifications"], "notifications")
                - _integer(summary["silenced_notifications"], "silenced_notifications"),
                "valid_hours": float(summary["valid_hours"]),
                **metrics,
            }
        )
    return pd.DataFrame(rows)


def build_break_even_table(
    training_csv: Path, descriptor_csv: Path, mission2_csv: Path
) -> pd.DataFrame:
    """Calculate repetition/loss tradeoffs and the equal-count random comparison."""
    frames = [pd.read_csv(path) for path in (training_csv, descriptor_csv, mission2_csv)]
    rows = []
    for mission, memory, detector, summary in _summary_cases(*frames):
        avoided = _integer(summary["baseline_known_rares"], "baseline_known_rares") - _integer(
            summary["alerted_known_rares"], "alerted_known_rares"
        )
        lost = _integer(summary["lost_anomalies"], "lost_anomalies")
        alerted = _integer(summary["alerted_anomalies"], "alerted_anomalies")
        random_avoided = float(summary["random_mean_avoided"])
        random_lost = float(summary["random_mean_lost"])
        rows.append(
            {
                "mission": mission,
                "memory": memory,
                "detector": detector,
                "pair": PAIR,
                "repetitions_avoided": avoided,
                "baseline_known_rare_alerts": _integer(
                    summary["baseline_known_rares"], "baseline_known_rares"
                ),
                "lost_anomalies": lost,
                "alerted_anomalies": alerted,
                "random_repetitions_avoided_mean": random_avoided,
                "random_anomalies_lost_mean": random_lost,
                **break_even_metrics(
                    avoided_repetitions=avoided,
                    lost_anomalies=lost,
                    alerted_anomalies=alerted,
                    random_avoided=random_avoided,
                    random_lost=random_lost,
                ),
            }
        )
    return pd.DataFrame(rows)


def _training_windows(
    data: Path, mission: str, manifest: Manifest, config: Config
) -> Iterator[tuple[pd.Timestamp, Window]]:
    """Prepare windows from saved SMED alarms, excluding the test partition."""
    alarms = sorted((data / "smed").glob("*.parquet"))
    if not alarms:
        raise FileNotFoundError(f"No saved SMED alarms under {data / 'smed'}")
    for path in alarms:
        start, end = (pd.Timestamp(value) for value in path.stem.split("_"))
        if end > TEST_START[mission]:
            continue
        yield (
            start,
            prepare_window(
                pd.read_parquet(path),
                manifest,
                config,
                start=start,
                end=end,
                test_start=TEST_START[mission],
            ),
        )


def build_streak_table(mission1_data: Path, mission2_data: Path) -> pd.DataFrame:
    """Count SMED-alerted rare and anomaly streaks for both training missions."""
    rows = []
    config = configurations()["gap1h-wait6h-ref168h-t0.5-contrast"]
    for mission, data in (("mission1", mission1_data), ("mission2", mission2_data)):
        manifest = load_manifest(data, mission, before=TEST_START[mission])
        windows = list(_training_windows(data, mission, manifest, config))
        alerted_rares: set[str] = set()
        alerted_anomalies: set[str] = set()
        for _, window in windows:
            alerted_rares.update(window.baseline.alerted_known_rare_ids)
            alerted_anomalies.update(window.baseline.alerted_anomaly_ids)
        for days in STREAK_DAYS:
            rare_streaks, anomaly_streaks = count_alerted_streaks(
                manifest.events, alerted_rares, alerted_anomalies, days=days
            )
            rows.append(
                {
                    "mission": mission,
                    "detector": "smed",
                    "pair": PAIR,
                    "max_start_gap_days": days,
                    "alerted_known_rare_events": len(alerted_rares),
                    "alerted_rare_streaks": rare_streaks,
                    "alerted_anomaly_events": len(alerted_anomalies),
                    "alerted_anomaly_streaks": anomaly_streaks,
                }
            )
    return pd.DataFrame(rows)


def _pair_config(gap_hours: int, wait_hours: int) -> Config:
    prefix = f"gap{gap_hours}h-wait{wait_hours}h"
    return configurations()[f"{prefix}-ref168h-t0.5-contrast"]


def _report_event_ids(reports: Sequence[Report]) -> tuple[set[str], set[str]]:
    """Union alerted event IDs from reports in their corresponding windows."""
    rare_ids: set[str] = set()
    anomaly_ids: set[str] = set()
    for report in reports:
        rare_ids.update(report.alerted_known_rare_ids)
        anomaly_ids.update(report.alerted_anomaly_ids)
    return rare_ids, anomaly_ids


def _score_published_class(windows: Sequence[Window]) -> tuple[set[str], set[str]]:
    reports = [window.score(perfect_class(window))[0] for window in windows]
    return _report_event_ids(reports)


def _score_strict_class(
    windows: Sequence[tuple[pd.Timestamp, Window]],
    events: pd.DataFrame,
    *,
    archive: bool,
) -> tuple[set[str], set[str]]:
    if not windows:
        return set(), set()
    first_start = windows[0][0]
    first_known = completed_rare_classes(events, first_start) if archive else set()
    policy: StrictClassMemory | None = None
    reports = []
    for start, window in windows:
        if policy is None:
            policy = strict_class_policy(window, first_known)
        else:
            policy.set_window(window)
        policy.known_classes.update(
            completed_rare_classes(
                events,
                start,
                not_before=None if archive else first_start,
            )
        )
        report, _ = window.score(policy)
        reports.append(report)
    return _report_event_ids(reports)


def build_mission2_strict_table(data: Path) -> pd.DataFrame:
    """Compare strict class knowledge with the published ceiling across four pairs."""
    manifest = load_manifest(data, "mission2", before=TEST_START["mission2"])
    rows = []
    for gap, wait in MISSION2_PAIRS:
        config = _pair_config(gap, wait)
        windows = list(_training_windows(data, "mission2", manifest, config))
        just_windows = [window for _, window in windows]
        baseline_rare, baseline_anomaly = _report_event_ids(
            [window.baseline for window in just_windows]
        )
        modes = {
            "published": _score_published_class(just_windows),
            "strict_archive": _score_strict_class(windows, manifest.events, archive=True),
            "strict_no_archive": _score_strict_class(windows, manifest.events, archive=False),
        }
        for mode, (remaining_rare, remaining_anomaly) in modes.items():
            rows.append(
                {
                    "mission": "mission2",
                    "detector": "smed",
                    "memory": mode,
                    "pair": pair_name(config),
                    "gap_hours": gap,
                    "wait_hours": wait,
                    "baseline_known_rare_alerts": len(baseline_rare),
                    "repetitions_avoided": len(baseline_rare - remaining_rare),
                    "known_rare_alerts_after": len(remaining_rare),
                    "baseline_anomaly_alerts": len(baseline_anomaly),
                    "lost_anomalies": len(baseline_anomaly - remaining_anomaly),
                    "anomaly_alerts_after": len(remaining_anomaly),
                }
            )
    return pd.DataFrame(rows)


def main() -> None:
    """Write the four requested CSV tables from published training inputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission1-data", type=Path, default=MISSION1_DATA)
    parser.add_argument("--mission2-data", type=Path, default=MISSION2_DATA)
    parser.add_argument("--out-dir", type=Path, default=RESULTS_DIR)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (
        build_volume_table(
            RESULTS_DIR / "entrenamiento-resumen.csv",
            RESULTS_DIR / "descriptor-v2-resumen.csv",
            RESULTS_DIR / "mission2-resumen.csv",
        )
    ).to_csv(args.out_dir / "operador-volumen.csv", index=False, lineterminator="\n")
    (
        build_break_even_table(
            RESULTS_DIR / "entrenamiento-resumen.csv",
            RESULTS_DIR / "descriptor-v2-resumen.csv",
            RESULTS_DIR / "mission2-resumen.csv",
        )
    ).to_csv(args.out_dir / "operador-punto-equilibrio.csv", index=False, lineterminator="\n")
    build_streak_table(args.mission1_data, args.mission2_data).to_csv(
        args.out_dir / "operador-rachas.csv", index=False, lineterminator="\n"
    )
    build_mission2_strict_table(args.mission2_data).to_csv(
        args.out_dir / "operador-mission2-estricto.csv", index=False, lineterminator="\n"
    )


if __name__ == "__main__":
    main()
