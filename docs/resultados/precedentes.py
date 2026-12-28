"""Measure the precedents as precedentes-protocolo.md says. Mission1 training data only.

It reads the vectors that the TSPulse measurement already checked. Do not run it on real data
until another provider has reviewed it and the director orders it.
"""

import argparse
import json
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from diagnostico_parecido import Case
from pesos import save
from tspulse import CHANNELS, REVISION, Shapes, load_inputs, saved_vectors, usual_distance

from esa_audit.origin import load_checked
from esa_audit.precedents import (
    FRACTION,
    REPEATS,
    SHOWN,
    judge,
    make_panels,
    past_cases,
    permutations,
    score_events,
    summary,
)
from esa_audit.provenance import sha256_file
from esa_audit.training import git

LIMITS = ["half", "none"]  # With the limit of the protocol and without any.


def number(table: pd.DataFrame, position: int) -> pd.DataFrame:
    """Give each alert an ID that no other window has."""
    return table.assign(notification_id=table.notification_id + position * 1_000_000)


def by_group(events: pd.DataFrame, column: str) -> pd.DataFrame:
    """Count hits and failures by class or by window."""
    rare, fault = (events.category == "rare") & events.clear, events.category == "anomaly"
    shown = events.shown > 0
    counted = events.assign(
        rares=rare, rares_covered=rare & shown, faults=fault, faults_covered=fault & shown
    )
    counted["hit"] &= rare
    counts = ["rares", "rares_covered", "hit", "faults", "faults_covered", "only_normal"]
    groups = counted.groupby(["variant", "limit", column], dropna=False)
    return groups[[*counts, "only_normal_contrast"]].sum().reset_index()


def run(
    cases: Sequence[Case], shapes: Callable[[Case], Shapes], *, repeats: int = REPEATS
) -> dict[str, pd.DataFrame]:
    """Describe the panels of A and 3b, with and without limit. Judge only A."""
    scales, seen, panels, events, rows = [], [], [], [], {}
    for variant in ("A", "3b"):
        parts = {name: [] for name in LIMITS}
        rngs = {name: np.random.default_rng(0) for name in LIMITS}
        for position, case in enumerate(cases):
            vectors, examples = case.vectors("A") if variant == "A" else shapes(case)
            history = case.manifest.events.set_index("event_id")
            known = number(past_cases(case.window, vectors, examples, history), position)
            usual = usual_distance(case, examples)
            half = None if usual is None else FRACTION * usual
            names = {"window": case.name, "variant": variant}
            scales.append(names | {"usual_distance": usual, "limit": half})
            seen.append(known.assign(**names))
            matches = number(case.window.matches, position)
            for name, limit in zip(LIMITS, (half, np.inf), strict=True):
                notes = number(case.window.notes, position)
                own = make_panels(known, notes.notification_id, limit)
                scored = score_events(number(case.first, position), known, own, limit)
                shuffled = permutations(scored, known, limit, repeats=repeats, rng=rngs[name])
                parts[name].append((scored, own, matches, shuffled))
                panels.append(own.assign(limit=name, **names))
                events.append(scored.assign(limit=name, **names))
        for name, own in parts.items():
            scored, shown, matches, shuffled = zip(*own, strict=True)
            total = {key: sum(one[key] for one in shuffled) for key in shuffled[0]}
            rows[variant, name] = summary(
                *(pd.concat(tables, ignore_index=True) for tables in (scored, shown, matches)),
                total,
            )
    table = pd.concat(events, ignore_index=True)
    return {
        "escalas": pd.DataFrame(scales),
        "resumen": pd.DataFrame(
            {"variant": variant, "limit": name} | row for (variant, name), row in rows.items()
        ),
        "criterios": judge(rows["A", "half"], rows["A", "none"], repeats=repeats).assign(
            variant="A"
        ),
        "ventanas": by_group(table, "window"),
        "clases": by_group(table, "event_class"),
        "eventos": table,
        "paneles": pd.concat(panels, ignore_index=True),
        "casos": pd.concat(seen, ignore_index=True),
    }


def main(argv: Sequence[str] | None = None) -> None:
    """Check where everything comes from, measure once and save every table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    parser.add_argument("--folder", type=Path, required=True, help="folder of descriptors")
    parser.add_argument("--previous", type=Path, required=True, help="run.json of TSPulse")
    parser.add_argument("--out", type=Path, required=True, help="new folder for the tables")
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"There is already a measurement in {args.out}")
    if git("status", "--porcelain"):
        parser.error("Commit every change first: the result must belong to one commit")
    cases, origins, _ = load_inputs(args.data, args.folder, build=False)
    shapes, files = {}, {}
    for case, origin in zip(cases, origins, strict=True):
        load_checked(case.folder / "A.npz", origin, (3 * CHANNELS,))
        shapes[case.name] = saved_vectors(case, origin)
        names = ("A", "cells", "tspulse")
        files[case.name] = {name: sha256_file(case.folder / f"{name}.npz") for name in names}
    if files != json.loads(args.previous.read_text(encoding="utf8"))["files"]:
        raise ValueError("These are not the vectors that the TSPulse measurement used")
    tables = run(cases, lambda case: shapes[case.name])
    # The folder gets its name at the end: one that has it is always complete.
    partial = args.out.with_name(args.out.name + ".partial")
    partial.mkdir(parents=True)
    # `save` prints every table except the long ones.
    long = {name: tables.pop(name) for name in ("paneles", "casos")}
    for name, table in long.items():
        table.to_csv(partial / f"{name}.csv", index=False, lineterminator="\n")
    rules = {"shown": SHOWN, "shuffles": REPEATS}
    save(tables, partial, revision=REVISION, files=files, fractions=[FRACTION], precedents=rules)
    partial.rename(args.out)


if __name__ == "__main__":
    main()
