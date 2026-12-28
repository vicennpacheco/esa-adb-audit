"""First visible decisions on training data. See retraso.md for the four training commands."""

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.controls import random_silence
from esa_audit.provenance import sha256_file
from esa_audit.training import MAIN_POLICY, MISSIONS, window_name

HERE = Path(__file__).parent
PAIR = "gap1h-wait6h"
REPEATS = 2000
COOL = "cooldown_1d"


def first_times(notes: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    """Compare decision times within the window that scores each event."""
    keys = ["window", "notification_id"]
    hits = matches.merge(notes[keys + ["decision_time", "emitted"]], on=keys, validate="m:1")
    if len(hits) != len(matches) or hits.groupby("event_id").window.nunique().gt(1).any():
        raise ValueError("Missing decision or event scored in multiple windows")
    hits["visible"] = hits.decision_time.where(hits.emitted)
    events = hits.groupby("event_id")[["decision_time", "visible"]].min()
    events = events.rename(columns={"decision_time": "baseline"})
    return events.assign(delay=events.visible - events.baseline).reset_index()


def summarize(delay: pd.Series) -> tuple:
    """Count all events but measure duration only for strictly positive delays."""
    later = delay[delay > pd.Timedelta(0)]
    return (
        delay.eq(pd.Timedelta(0)).sum(),
        len(later),
        delay.isna().sum(),
        later.median() if len(later) else pd.NaT,
        later.max(),
    )


def check_run(folder: Path, mission: str, memory: str) -> pd.DataFrame:
    """Require the published counts, including the corrected SMED reference."""
    meta = json.loads((folder / "run.json").read_text())
    config = f"{PAIR}-ref168h-t{'0.5' if memory == 'A' else '1'}-contrast"
    params = meta["parameters"]
    if (
        meta["transferred"] != {PAIR: config}
        or params["mission"] != mission
        or params["focus"] != (memory == "F")
        or params["boundaries"] != [str(t.date()) for t in MISSIONS[mission].boundaries]
        or meta["seed"] != 0
        or params["repeats"] != REPEATS
    ):
        raise ValueError(f"Unexpected run: {folder}")
    for name in ("summary.csv", "matches.csv", "decisions.csv", "configurations.csv"):
        if sha256_file(folder / name) != meta["outputs_sha256"][name]:
            raise ValueError(f"Changed file: {folder / name}")
    actual = pd.read_csv(folder / "summary.csv", keep_default_na=False)
    suffix = "entrenamiento" if memory == "A" else "descriptor-v2"
    source = suffix if mission == "mission1" else "mission2"
    # Mission2 also published each transferred configuration in its full candidate grid.
    grid = pd.read_csv(HERE / f"{source}-configuraciones.csv", keep_default_na=False)
    if mission == "mission2":
        grid = grid[grid.run == f"m2-{memory.lower()}-elegida"]
    grid = grid[grid.config_id == config]
    measured = pd.read_csv(folder / "configurations.csv", keep_default_na=False)
    if mission == "mission1":
        grid = grid[grid.detector != "smed"]
        measured = measured[measured.detector != "smed"]
    columns = [
        "window",
        "detector",
        "notifications",
        "silenced_notifications",
        "alerted_anomalies",
        "lost_ids",
        "lost_anomalies",
        "baseline_known_rares",
        "alerted_known_rares",
    ]
    pd.testing.assert_frame_equal(
        measured[columns].reset_index(drop=True),
        grid[columns].reset_index(drop=True),
        check_exact=True,
    )
    ref = pd.read_csv(HERE / f"{source}-resumen.csv", keep_default_na=False)
    if mission == "mission2":
        ref = ref[ref.run == f"m2-{memory.lower()}-transferida"]
    ref = ref[ref.pair == PAIR].set_index(["detector", "policy"])
    fields = columns[2:] + ["random_as_good", "random_repeats"]
    for row in actual.itertuples():
        expected = ref.loc[row.detector, row.policy]
        compare = fields
        if mission == "mission1" and row.detector == "smed":
            # The correction table contains neither cooldown nor silence counts.
            cut = pd.read_csv(HERE / "sensibilidad-corte.csv")
            expected = cut[cut.smed == "corrected"].set_index("memory").loc[memory].copy()
            expected["alerted_known_rares"] = (
                expected.baseline_known_rares - expected.avoided_known_rares
            )
            compare = [f for f in fields if f != "silenced_notifications"]
            if row.policy == COOL:
                compare = ["notifications", "alerted_anomalies", "baseline_known_rares"]
        for field in compare:
            if getattr(row, field) != expected[field]:
                raise ValueError(
                    f"{folder} {row.detector} {row.policy} {field}: {getattr(row, field)} != {expected[field]}"
                )
    return actual.set_index(["detector", "policy"])


def draws(notes: pd.DataFrame, matches: pd.DataFrame, mission: str) -> pd.DataFrame:
    """Replay training.judge's draws, preserving the draw number across windows."""
    rows = []
    edges = MISSIONS[mission].boundaries
    for i, (start, end) in enumerate(itertools.pairwise(edges)):
        key = window_name(start, end)
        own = notes[notes.window == key].set_index("notification_id")
        hits = matches[matches.window == key].join(own.decision_time, on="notification_id")
        ordered = hits.sort_values("decision_time").groupby("event_id").notification_id.agg(list)
        times = own.decision_time.to_dict()
        ids = own.index.tolist()
        silenced = int((~own.emitted).sum())
        for draw, seed in enumerate(np.random.default_rng(i).integers(0, 2**63, size=REPEATS)):
            emitted = random_silence(ids, silenced=silenced, seed=int(seed))
            for event, alerts in ordered.items():
                first = next((times[n] for n in alerts if n in emitted), pd.NaT)
                rows.append((draw, event, times[alerts[0]], first))
    table = pd.DataFrame(rows, columns=["draw", "event_id", "baseline", "visible"])
    return table.assign(delay=table.visible - table.baseline)


def analyze(folder: Path, mission: str, memory: str) -> tuple:
    """Check the decisions against the reports before aggregating any delays."""
    summary = check_run(folder, mission, memory)
    notes = pd.read_csv(folder / "decisions.csv")
    notes["decision_time"] = pd.to_datetime(notes.decision_time, format="mixed")
    matches = pd.read_csv(folder / "matches.csv")
    events, stats, classes = [], [], []
    for detector in ("global_std", "smed"):
        own = matches[matches.detector == detector]
        faults = own[own.category == "anomaly"]
        rares = own[own.category == "rare"]
        decisions = notes[notes.detector == detector]
        for policy in (COOL, MAIN_POLICY):
            selected = decisions[decisions.policy == policy]
            row = summary.loc[detector, policy]
            actual = first_times(selected, faults)
            known = first_times(selected, rares)
            counts = (
                len(selected),
                (~selected.emitted).sum(),
                len(actual),
                actual.visible.isna().sum(),
                len(known),
                known.visible.count(),
            )
            if counts != (
                row.notifications,
                row.silenced_notifications,
                row.alerted_anomalies,
                row.lost_anomalies,
                row.baseline_known_rares,
                row.alerted_known_rares,
            ):
                raise ValueError(f"Decision counts differ: {folder} {detector} {policy}")
            if policy == COOL and memory == "F":
                continue
            label = COOL if policy == COOL else memory
            if mission == "mission1" and detector == "smed":
                by_class = known.join(rares.groupby("event_id").event_class.first(), on="event_id")
                classes.append(by_class.set_index("event_id").visible.isna().rename(label))
            events.append(actual.assign(mission=mission, detector=detector, policy=label, count=1))
            stats.append((mission, detector, label, len(actual), *summarize(actual.delay)))

        random = draws(decisions[decisions.policy == MAIN_POLICY], faults, mission)
        reference = summary.loc[detector, MAIN_POLICY]
        if random.visible.isna().sum() != round(reference.random_mean_lost * REPEATS):
            raise ValueError("Random losses differ")
        label = "random_" + memory
        stats.append((mission, detector, label, len(random), *summarize(random.delay)))
        # Save a frequency table to keep the public CSV small, retaining every possible time.
        freq = random.drop(columns="draw").value_counts(dropna=False).reset_index()
        events.append(freq.assign(mission=mission, detector=detector, policy=label))
        random.to_csv(folder / f"draws-{detector}.csv", index=False)
    if classes:
        classes = (
            pd.concat(classes, axis=1).groupby(by_class.set_index("event_id").event_class).sum()
        )
        classes["alerted"] = by_class.event_class.value_counts()
    return events, stats, classes


def main() -> None:
    """Write all tables only after the four runs agree with the references."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    events, stats, classes = [], [], []
    for mission in MISSIONS:
        for memory in ("A", "F"):
            tables, rows, by_class = analyze(args.runs / f"{mission}-{memory}", mission, memory)
            events.extend(tables)
            stats.extend(rows)
            if mission == "mission1":
                classes.append(by_class)
    output = {
        "eventos": pd.concat(events).sort_values(
            ["mission", "detector", "policy", "event_id", "visible"]
        ),
        "resumen": pd.DataFrame(
            stats,
            columns=[
                "mission",
                "detector",
                "policy",
                "total",
                "unchanged",
                "delayed",
                "lost",
                "median",
                "maximum",
            ],
        ),
        "clases": classes[0].join(classes[1]["F"]).reset_index(),
    }
    args.out.mkdir(exist_ok=True, parents=True)
    for name, table in output.items():
        table.to_csv(args.out / f"retraso-{name}.csv", index=False, lineterminator="\n")


if __name__ == "__main__":
    main()
