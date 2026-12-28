"""Check on the known cases whether small events were lost because they were diluted.

It replays memory A exactly as it was measured. At each of its silences it asks what the same
memory, with the same examples and threshold, would do comparing only the channels that stand
out (F). Nothing else changes, so any difference comes from the distance.

This is a diagnosis of a few cases seen before. It says nothing about success. Run it after
measuring F: see docs/resultados/descriptor-v2-protocolo.md.
"""

import argparse
import json
from collections.abc import Sequence
from functools import cache, partial
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.memory import NearestMemory, stands_out
from esa_audit.replay import Decision, FeedbackLabel, replay
from esa_audit.selection import temporal_windows
from esa_audit.training import (
    MISSIONS,
    Case,
    Period,
    check_mission_folder,
    configurations,
    load_manifest,
    prepare,
    run_global_std,
    window_name,
)

MISSION = MISSIONS["mission1"]  # The known cases are all from Mission1.
PAIR = "gap1h-wait6h"
# The first one is the main case; the others are secondary.
TARGETS = ["smed:id_92", "global_std:id_2", "global_std:id_8", "global_std:id_108"]


COLUMNS = [
    "decision_time",
    "moved_channels",
    "neighbor_a",
    "distance_a",
    "neighbor_f",
    "distance_f",
    "distance_f_to_anomaly",
    "neighbor_changed",
    "outcome",
]


def nearest(memory: NearestMemory, vector: np.ndarray, label: str) -> tuple[str | None, float]:
    """Return the closest example with a label and its distance."""
    keys = [key for key, example in memory._examples.items() if example.label == label]
    if not keys:
        return None, np.inf
    distances = pd.Series(memory._distances(vector), index=list(memory._examples))[keys]
    return distances.idxmin(), float(distances.min())


class Both:
    """Follow memory A and note what F would have done with the same examples."""

    def __init__(self, a: NearestMemory, f: NearestMemory, case: Case) -> None:
        self.a, self.f, self.case = a, f, case
        self.silences: list[dict[str, object]] = []

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Decide as A."""
        decision = self.a.decide(notification_id, time)
        if not decision.emit:
            self.silences.append(self._compare(notification_id, time, decision))
        return decision

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Give both memories the answers that A received."""
        self.a.learn(notification_id, label, time)
        self.f.learn(notification_id, label, time)

    def _compare(
        self, notification_id: int, time: pd.Timestamp, decision: Decision
    ) -> dict[str, object]:
        vector = self.case.vectors[notification_id]
        moved = int(stands_out(vector, self.case.usual).sum())
        row = {
            "notification_id": notification_id,
            "decision_time": time,
            "moved_channels": moved,
            "neighbor_a": decision.reason,
            "distance_a": nearest(self.a, vector, "normal")[1],
        }
        if not moved:
            return row | {"neighbor_changed": False, "outcome": "emitted: nothing stands out"}
        neighbor, distance = nearest(self.f, vector, "normal")
        emitted = self.f.decide(notification_id, time).emit
        return row | {
            "neighbor_f": neighbor,
            "distance_f": distance,
            "distance_f_to_anomaly": nearest(self.f, vector, "anomaly")[1],
            "neighbor_changed": neighbor != decision.reason,
            "outcome": "emitted: distance" if emitted else "still silenced",
        }


def compare_distances(case: Case, *, threshold: float) -> pd.DataFrame:
    """Return every silence of A that covers an event, with what F would have done."""
    a, f = (
        NearestMemory(
            case.vectors, threshold=threshold, contrast=True, examples=case.examples, usual=usual
        )
        for usual in (None, case.usual)
    )
    both = Both(a, f, case)
    replay(case.window.notes, case.window.matches, case.window.events, both)
    silences = pd.DataFrame(both.silences, columns=["notification_id", *COLUMNS])
    return case.window.matches.merge(silences, on="notification_id").assign(detector=case.detector)


def main(argv: Sequence[str] | None = None) -> None:
    """Compare both distances on the target events and save the table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True, help="output of the run of A")
    parser.add_argument("--focus-run", type=Path, required=True, help="output of the run of F")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--targets", nargs="+", default=TARGETS, metavar="DETECTOR:EVENT")
    args = parser.parse_args(argv)
    run, focus_run = (
        json.loads((folder / "run.json").read_text(encoding="utf8"))
        for folder in (args.run, args.focus_run)
    )
    if run["parameters"].get("focus", False) or not focus_run["parameters"].get("focus", False):
        parser.error("Expected the run of A in --run and the finished run of F in --focus-run")
    if (
        run["parameters"].get("mission") != MISSION.name
        or focus_run["parameters"].get("mission", MISSION.name) != MISSION.name
    ):
        parser.error(f"Expected {MISSION.name} in run.json")

    start = pd.Timestamp(run["parameters"]["history_start"])
    boundaries = list(pd.to_datetime(run["parameters"]["boundaries"]))
    windows = temporal_windows(boundaries, test_start=MISSION.test_start)
    if pd.isna(start) or start.tzinfo is not None or not start < windows[0][0]:
        parser.error(f"Expected history_start before {windows[0][0]}, found {start}")
    try:
        check_mission_folder(
            args.data,
            MISSION.name,
            channels=run["parameters"]["channels"],
            smed=[f"{window_name(*w)}.parquet" for w in windows],
            require_smed=True,
        )
    except ValueError as error:
        parser.error(str(error))

    config = configurations()[run["chosen"][PAIR]]
    manifest = load_manifest(args.data, MISSION.name, before=boundaries[-1])
    starts = manifest.events.set_index("event_id")["start"]
    index = pd.date_range(start, boundaries[-1], freq=MISSION.step, inclusive="left")
    values = np.load(args.run / "grid.npy", mmap_mode="r")
    grid = pd.DataFrame(values, index=index, columns=run["parameters"]["channels"], copy=False)

    tables = []
    for begin, end in windows:
        wanted: dict[str, list[str]] = {}
        for target in args.targets:
            detector, event = target.split(":")
            if begin <= starts[event] < end:
                wanted.setdefault(detector, []).append(event)
        if not wanted:
            continue
        active, scale = run_global_std(grid, manifest.intervals, start=begin, end=end)
        smed = pd.read_parquet(args.data / "smed" / f"{window_name(begin, end)}.parquet")
        alarms = {"global_std": active, "smed": smed}
        period = Period(begin, end, {name: alarms[name] for name in wanted}, scale)
        describe = cache(
            partial(
                simple_descriptor,
                grid,
                window=config.window,
                reference=config.reference,
                scale=scale,
            )
        )
        cases = prepare(
            manifest,
            [period],
            config,
            lambda p, c, d=describe: d,
            test_start=MISSION.test_start,
            history_start=start,
        )
        for case in cases:
            table = compare_distances(case, threshold=config.threshold)
            tables.append(table[table.event_id.isin(wanted[case.detector])])
    result = pd.concat(tables, ignore_index=True)
    result.to_csv(args.out, index=False)
    print(result.to_string(index=False))
    for target in args.targets:
        detector, event = target.split(":")
        own = result[(result.detector == detector) & (result.event_id == event)]
        emitted = own.outcome.str.startswith("emitted").sum()
        print(f"{target}: the new distance alone lifts {emitted}/{len(own)} silences of A")


if __name__ == "__main__":
    main()
