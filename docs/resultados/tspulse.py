"""Measure the frozen TSPulse descriptors as tspulse-protocolo.md says. Training data only.

There are three steps: `preparar` describes every alert with A and cuts the input of the model,
tools/tspulse/encode.py runs the model in its own environment and `medir` compares 3a and 3b
with A. Do not run any of them on real data until the director orders it.
"""

import argparse
import json
import subprocess
from collections.abc import Callable, Sequence
from functools import partial
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd
from diagnostico_parecido import Case, compare
from pesos import as_a, ask, by_group, load_cases, save, summary, try_silences

from esa_audit.bench import open_grid, vector_for
from esa_audit.memory import Example
from esa_audit.origin import (
    Origin,
    check_smed,
    load_checked,
    origin_of,
    save_checked,
    vectors_sha256,
)
from esa_audit.provenance import sha256_file
from esa_audit.shape import CELLS, balance, cells
from esa_audit.training import (
    MISSIONS,
    check_mission_folder,
    git,
    open_telemetry,
    run_global_std,
    window_name,
)
from esa_audit.training import Case as TrainingCase
from esa_audit.weights import PARTS, REPEATS, distance_scale, history, passes_filter

REVISION = "b12164578f7b893ada0028c00d292ba10383d25a"
WIDTH = 240  # Numbers that the model gives for each channel.
CHANNELS = 58
CHANNELS_2 = 47  # Those of Mission2, which tspulse_mission2.py measures with these same steps.
# The commits that corrected the alarms of SMED (faults 6 and 10). The first is in the branch where
# they were measured. The second brought the same file to main.
SMED_FIXES = ("edcdb89", "ae1db1e")
HISTORY_START = pd.Timestamp("2000-01-01")
Shapes = tuple[dict[int, np.ndarray], list[Example]]


def grid_parameters(channels: list[str], name: str = "mission1") -> dict[str, object]:
    """Say which rows and columns the grid must have."""
    mission = MISSIONS[name]
    return {
        "mission": name,
        "boundaries": [str(date.date()) for date in mission.boundaries],
        "history_start": str(HISTORY_START),
        "channels": channels,
    }


def check_smed_commit(commit: str) -> None:
    """Refuse alarms made before SMED was corrected."""
    for fix in SMED_FIXES:
        try:
            git("merge-base", "--is-ancestor", fix, commit)
        except subprocess.CalledProcessError:
            continue
        return
    raise ValueError(f"The alarms come from {commit}, without the fix {SMED_FIXES}")


def build_grid(source: Path, channels: list[str], folder: Path, name: str = "mission1") -> None:
    """Put the telemetry before the test on the grid of A. The note is written at the end."""
    if (folder / "run.json").exists():
        return  # `load_inputs` checks that it is the right one.
    folder.mkdir(parents=True, exist_ok=True)
    mission, hashes = MISSIONS[name], {}
    open_telemetry(
        source / "channels",
        channels,
        folder / "grid.npy",
        start=HISTORY_START,
        end=mission.boundaries[-1],
        step=mission.step,
        hashes=hashes,
    )
    note = {"parameters": grid_parameters(channels, name), "channels_sha256": hashes}
    note |= {"grid_sha256": sha256_file(folder / "grid.npy"), "invented": False}
    (folder / "run.json").write_text(json.dumps(note, indent=2), encoding="utf8")


def load_inputs(
    data: Path, folder: Path, *, build: bool, mission: str = "mission1"
) -> tuple[list[Case], list[Origin], dict[str, dict]]:
    """Check the alarms and the grid. Return the windows, their origins and the SMED notes."""
    windows = [window_name(*edges) for edges in pairwise(MISSIONS[mission].boundaries)]
    alarm_files = [f"{name}.{kind}" for name in windows for kind in ("parquet", "json")]
    source = check_mission_folder(data / mission, mission, smed=alarm_files)
    table = pd.read_csv(source / "channels.csv")
    channels = table.loc[table["Target"] == "YES", "Channel"].tolist()
    expected = {"mission1": CHANNELS, "mission2": CHANNELS_2}[mission]
    if len(channels) != expected:
        raise ValueError(f"Expected {expected} channels, found {len(channels)}")
    names = ("labels.csv", "anomaly_types.csv", "channels.csv")
    annotations = {name: sha256_file(source / name) for name in names}
    alarms = {}
    cases = load_cases(data, folder, mission)
    for case in cases:
        path = source / "smed" / f"{case.name}.parquet"
        labels = annotations["labels.csv"]
        alarms[case.name] = check_smed(
            path, mission, case.start, case.end, channels=channels, labels_sha256=labels
        )
        check_smed_commit(alarms[case.name]["commit"])

    if build:  # After checking the alarms: it takes a while.
        build_grid(source, channels, folder / "rejilla", mission)
    grid = json.loads((folder / "rejilla" / "run.json").read_text(encoding="utf8"))
    if grid["parameters"] != grid_parameters(channels, mission):
        raise ValueError("The grid has other channels or dates")
    if grid["grid_sha256"] != sha256_file(folder / "rejilla" / "grid.npy"):
        raise ValueError("The grid has changed since it was built")
    origins = []
    for case in cases:
        if alarms[case.name]["channels_sha256"] != grid["channels_sha256"]:
            raise ValueError(f"{case.name}: the alarms and the grid differ in channels_sha256")
        smed = alarms[case.name]["output_sha256"][f"{case.name}.parquet"]
        origin = origin_of(
            case,
            mission=mission,
            channels=channels,
            grid=grid["grid_sha256"],
            smed=smed,
            annotations=annotations,
        )
        origins.append(origin)
    return cases, origins, alarms


def prepare(case: Case, origin: Origin, grid: pd.DataFrame) -> None:
    """Describe every alert and every example with A, and cut the input of the model."""
    case.folder.mkdir(parents=True, exist_ok=True)
    openings = {"alerts": case.window.notes.window_start, "examples": case.moments.opening}
    for name, size in {"A": (3 * grid.shape[1],), "cells": (CELLS, grid.shape[1])}.items():
        path = case.folder / f"{name}.npz"
        if path.exists():
            load_checked(path, origin, size)
            continue
        describe = partial(cells, grid)
        if name == "A":
            spans = case.manifest.intervals
            _, scale = run_global_std(grid, spans, start=case.start, end=case.end)
            describe = partial(vector_for, "A", grid, scale=scale)
        rows = {key: np.stack([describe(time) for time in own]) for key, own in openings.items()}
        save_checked(path, origin, **rows)
        print(f"{case.name} {name}: {len(rows['alerts'])} + {len(rows['examples'])}", flush=True)


def prepare_all(folder: Path, cases: list[Case], origins: list[Origin], mission: str) -> None:
    """Describe and cut every window with the grid that `load_inputs` checked."""
    grid, _ = open_grid(folder / "rejilla", mission)
    for case, origin in zip(cases, origins, strict=True):
        prepare(case, origin, grid)


def saved_vectors(case: Case, origin: Origin) -> Shapes:
    """Return the vectors of the alerts and the examples that have one."""
    path, width = case.folder / "cells.npz", len(origin["channels"])
    crops = load_checked(path, origin, (CELLS, width))
    saved = load_checked(case.folder / "tspulse.npz", origin, (WIDTH * width,))
    valid = saved["cells_sha256"] == sha256_file(path) and saved["revision"] == REVISION
    valid = valid and saved["checked"] and saved["vectors_sha256"] == vectors_sha256(saved)
    for name in ("alerts", "examples"):
        # Only a crop with an empty channel may lack its vector, and then it lacks it all.
        whole = np.isfinite(crops[name]).any(axis=1).all(axis=1)
        valid = valid and (np.isfinite(saved[name]) == whole[:, None]).all()
    if not valid:
        raise ValueError(f"Extract and check {case.name} again: its vectors are not valid")
    # The model works in float32 and the memory in float64.
    vectors, archive = saved["alerts"].astype(float), saved["examples"].astype(float)
    alerts = dict(zip(case.window.notes.notification_id, vectors, strict=True))
    rows = zip(case.moments.itertuples(), archive, strict=True)
    return alerts, [Example(r.key, v, r.label) for r, v in rows if np.isfinite(v).all()]


def checked_vectors(
    cases: list[Case], origins: list[Origin], alarms: dict[str, dict]
) -> tuple[dict[str, Shapes], dict[str, dict], dict[str, dict]]:
    """Check the vectors of every window. Return those of the model, the hashes and the origins."""
    shapes, files, notes = {}, {}, {}
    for case, origin in zip(cases, origins, strict=True):
        load_checked(case.folder / "A.npz", origin, (3 * len(origin["channels"]),))
        shapes[case.name] = saved_vectors(case, origin)
        names = ("A", "cells", "tspulse")
        files[case.name] = {name: sha256_file(case.folder / f"{name}.npz") for name in names}
        notes[case.name] = {name: origin[name] for name in ("grid", "smed", "annotations")}
        own = alarms[case.name]
        notes[case.name]["smed_note"] = {k: own[k] for k in ("commit", "dates", "parameters")}
    return shapes, files, notes


def add_shape(case: Case, shapes: Shapes) -> tuple[Shapes, list[float | None]]:
    """Put A and the shape side by side with equal weight. Both must exist."""
    (simple, simple_examples), (shape, shape_examples) = case.vectors("A"), shapes
    by_key = {example.key: example.vector for example in shape_examples}
    examples = [
        Example(e.key, np.concatenate([e.vector, by_key[e.key]]), e.label)
        for e in simple_examples
        if e.key in by_key
    ]
    alerts = {i: np.concatenate([vector, shape[i]]) for i, vector in simple.items()}
    ends = case.manifest.events.set_index("event_id")["end"]
    width = next(iter(simple.values())).size
    vectors, examples, scales = balance(case.moments, examples, alerts, ends, width=width)
    return (vectors, examples), scales


def usual_distance(case: Case, examples: list[Example]) -> float | None:
    """Return the median distance between the past events, which the thresholds multiply."""
    if not examples:
        return None
    ends = case.manifest.events.set_index("event_id")["end"]
    return distance_scale(history(case.moments, examples, ends)[1])


def run(
    cases: list[Case], shapes: Callable[[Case], Shapes], *, repeats: int = REPEATS
) -> dict[str, pd.DataFrame]:
    """Compare 3a and 3b with A. Try the silences in that order and stop at the first success."""
    trials, notes = {"3a": [], "3b": []}, []
    for case in cases:
        alone = shapes(case)
        both, blocks = add_shape(case, alone)
        for name, (vectors, examples) in {"3a": both, "3b": alone}.items():
            trials[name].append(TrainingCase("smed", case.name, case.window, vectors, examples))
        scales = [*blocks, usual_distance(case, both[1]), usual_distance(case, alone[1])]
        names = ["block_simple", "block_shape", "3a", "3b"]
        notes.append({"window": case.name} | dict(zip(names, scales, strict=True)))
    width = next(iter(cases[0].vectors("A")[0].values())).size
    parts = {
        "3a": {name: slice(part.start, width, 3) for name, part in PARTS.items()}
        | {"part_shape": slice(width, None)},
        "3b": {"part_shape": slice(None)},
    }

    before, archives = ask(cases, as_a(cases), "A", PARTS)
    benches, filters = [before], []
    for name, trial in trials.items():
        after, own = ask(cases, trial, name, parts[name])
        benches.append(after)
        archives |= own
        filters.append(passes_filter(before, after).assign(variant=name))
    table = pd.concat(benches, ignore_index=True)
    changes = [("A", "3a"), ("A", "3b"), ("3a", "3b")]
    results = {
        "escalas": pd.DataFrame(notes),
        "resumen": summary(table, archives),
        "filtro": pd.concat(filters),
        "cambios": pd.DataFrame([compare(table, *pair) for pair in changes]),
        "ventanas": by_group(table, "window"),
        "clases": by_group(table, "event_class"),
        "eventos": table,
    }

    tried = []
    for (name, trial), own in zip(trials.items(), filters, strict=True):
        if not own.passes.all():
            continue
        limits = [None if pd.isna(note[name]) else note[name] for note in notes]
        silences = try_silences(cases, trial, limits, repeats=repeats, parts=parts[name])
        tried.append({key: found.assign(variant=name) for key, found in silences.items()})
        if silences["silencios"].chosen.any():
            break  # The protocol stops here: 3b cannot replace 3a.
    if tried:
        results |= {key: pd.concat([one[key] for one in tried]) for key in tried[0]}
    return results


def differences(before: pd.DataFrame, now: pd.DataFrame) -> pd.DataFrame:
    """Compare what A alerted of and recognized with the earlier alarms and with these."""

    def events(table: pd.DataFrame) -> dict[str, set[str]]:
        rare, fault = table.category == "rare", table.category == "anomaly"
        groups = {
            "rares": rare,
            "clear_rares": rare & table.clear,
            "anomalies": fault,
            "R": rare & table.clear & table.hit,
            "C": fault & table.confused,
        }
        return {name: set(table.event_id[chosen]) for name, chosen in groups.items()}

    if "mission" in before:  # The earlier diagnosis has both missions in one table.
        before = before[before.mission == "mission1"]
    old, new = events(before[before.bench == "A"]), events(now[now.bench == "A"])
    return pd.DataFrame(
        {
            "what": name,
            "before": len(old[name]),
            "now": len(new[name]),
            "gone": " ".join(sorted(old[name] - new[name])),
            "added": " ".join(sorted(new[name] - old[name])),
        }
        for name in old
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Prepare the descriptors or measure, both on Mission1."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    parser.add_argument("--folder", type=Path, required=True, help="new folder of descriptors")
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("preparar", help="describe with A and cut the input of the model")
    final = steps.add_parser("medir", help="compare 3a and 3b with A")
    final.add_argument("--previous", type=Path, required=True, help="earlier eventos.csv with A")
    final.add_argument("--out", type=Path, required=True, help="new folder for the tables")
    args = parser.parse_args(argv)
    if git("status", "--porcelain"):
        parser.error("Commit every change first: the result must belong to one commit")
    cases, origins, alarms = load_inputs(args.data, args.folder, build=args.step == "preparar")
    if args.step == "preparar":
        prepare_all(args.folder, cases, origins, "mission1")
        return

    shapes, files, notes = checked_vectors(cases, origins, alarms)
    previous = pd.read_csv(args.previous)
    args.out.mkdir(parents=True)  # It fails if a measurement is already there.
    tables = run(cases, lambda case: shapes[case.name])
    tables["antecedentes"] = differences(previous, tables["eventos"])
    save(tables, args.out, revision=REVISION, files=files, origins=notes)


if __name__ == "__main__":
    main()
