"""Measure the frozen TSPulse descriptors as tspulse-protocolo.md says. Training data only.

There are three steps: `celdas` cuts the input of the model, tools/tspulse/encode.py runs the
model in its own environment and `medir` compares 3a and 3b with A.
Do not run any of them on real data until the director orders it.
"""

import argparse
import hashlib
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd
from diagnostico_parecido import Case, compare
from pesos import as_a, ask, by_group, load_cases, save, summary, try_silences

from esa_audit.bench import open_grid
from esa_audit.memory import Example
from esa_audit.shape import balance, cells
from esa_audit.training import Case as TrainingCase
from esa_audit.training import git
from esa_audit.weights import PARTS, REPEATS, distance_scale, history, passes_filter

REVISION = "b12164578f7b893ada0028c00d292ba10383d25a"
Shapes = tuple[dict[int, np.ndarray], list[Example]]


def digest(path: Path) -> str:
    """Return the SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_cells(case: Case, grid: pd.DataFrame, root: Path) -> None:
    """Cut the input of the model for every alert and every example of a window."""
    folder = root / case.name
    if (folder / "cells.npz").exists():
        return
    folder.mkdir(parents=True, exist_ok=True)
    openings = {"alerts": case.window.notes.window_start, "examples": case.moments.opening}
    # Rename at the end: a file that exists is always complete.
    with (folder / "partial").open("wb") as file:
        np.savez(file, **{k: np.stack([cells(grid, s) for s in v]) for k, v in openings.items()})
    (folder / "partial").replace(folder / "cells.npz")
    print(f"{case.name}: {len(openings['alerts'])} + {len(openings['examples'])}", flush=True)


def saved_vectors(root: Path, case: Case) -> Shapes:
    """Return the vectors of the alerts and the examples that have one."""
    folder = root / case.name
    with np.load(folder / "tspulse.npz") as file:
        saved = dict(file)
    same = saved["cells_sha256"] == digest(folder / "cells.npz") and saved["revision"] == REVISION
    if not (same and saved["checked"]):
        raise ValueError(f"Extract and check {case.name} again: its vectors are not valid")
    # The model works in float32 and the memory in float64.
    vectors, archive = saved["alerts"].astype(float), saved["examples"].astype(float)
    alerts = dict(zip(case.window.notes.notification_id, vectors, strict=True))
    rows = zip(case.moments.itertuples(), archive, strict=True)
    return alerts, [Example(r.key, v, r.label) for r, v in rows if np.isfinite(v).all()]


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


def main() -> None:
    """Cut the cells or measure, both on Mission1."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    parser.add_argument("--saved", type=Path, default=Path("data/diagnostico-parecido"))
    parser.add_argument("--vectors", type=Path, default=Path("data/tspulse-vectores"))
    steps = parser.add_subparsers(dest="step", required=True)
    cut = steps.add_parser("celdas", help="cut the input of the model")
    cut.add_argument("--run", type=Path, required=True, help="earlier run with its grid.npy")
    ask_all = steps.add_parser("medir", help="compare 3a and 3b with A")
    ask_all.add_argument("--out", type=Path, required=True, help="new folder for the tables")
    args = parser.parse_args()
    if git("status", "--porcelain"):
        parser.error("Commit every change first: the result must belong to one commit")
    cases = load_cases(args.data, args.saved)
    if args.step == "celdas":
        grid, _ = open_grid(args.run, "mission1")
        for case in cases:
            save_cells(case, grid, args.vectors)
        return
    shapes = {case.name: saved_vectors(args.vectors, case) for case in cases}
    inputs = {case.name: digest(args.vectors / case.name / "tspulse.npz") for case in cases}
    args.out.mkdir(parents=True)  # It fails if a measurement is already there.
    save(run(cases, lambda case: shapes[case.name]), args.out, revision=REVISION, vectors=inputs)


if __name__ == "__main__":
    main()
