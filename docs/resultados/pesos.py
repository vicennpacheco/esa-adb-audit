"""Measure the three learned weights as pesos-protocolo.md says. Training data only.

It reads the vectors of A that `esa_audit.bench` saved, so it opens no telemetry.
Do not run it on real data until the director orders it.
"""

import argparse
import json
import platform
from collections.abc import Mapping, Sequence
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from diagnostico_parecido import Case, compare

from esa_audit.bench import CONFIG, permuted_hits, run_bench
from esa_audit.memory import Example, NearestMemory
from esa_audit.selection import temporal_windows
from esa_audit.training import MISSIONS, git
from esa_audit.training import Case as TrainingCase
from esa_audit.weights import (
    FRACTIONS,
    PARTS,
    REPEATS,
    choose_threshold,
    contributions,
    eligible,
    exact_chance,
    learn,
    near_edges,
    passes_filter,
    silence_trial,
    weigh,
)


def bench(
    case: Case,
    vectors: Mapping[int, np.ndarray],
    examples: Sequence[Example],
    name: str,
    parts: Mapping[str, slice] = PARTS,
) -> pd.DataFrame:
    """Ask the archive about each first alert, without any threshold, and split each distance."""
    memory = NearestMemory({}, threshold=np.inf, contrast=True, examples=examples)
    table = run_bench(case.first, vectors, memory, case.classes)
    by_key = {example.key: example.vector for example in examples}
    split = [
        {}
        if row.abstained
        else contributions(vectors[row.notification_id], by_key[row.winner], parts)
        for row in table.itertuples()
    ]
    table = table.join(pd.DataFrame(split, index=table.index, columns=list(parts)))
    return table.assign(bench=name, window=case.name)


def rare_classes(case: Case, examples: Sequence[Example]) -> pd.Series:
    """Return the class of each rare event of the archive."""
    normal = [example.key.split("@")[0] for example in examples if example.label == "normal"]
    return case.classes[list(dict.fromkeys(normal))]


def summary(table: pd.DataFrame, archives: dict[tuple[str, str], pd.Series]) -> pd.DataFrame:
    """Count R and C of each bench beside what chance gives. Each archive is of a bench and window."""
    rows = []
    for name, own in table.groupby("bench"):
        rares, faults = own[(own.category == "rare") & own.clear], own[own.category == "anomaly"]
        parts = [
            (own[own.window == window], classes)
            for (bench_name, window), classes in archives.items()
            if bench_name == name
        ]
        permuted = permuted_hits(parts, repeats=1000, seed=0)
        chance = exact_chance(own)
        near = 0
        if not own.abstained.all():
            distances = zip(own.to_normal, own.to_anomaly, strict=True)
            near = sum(near_edges(*pair, np.inf)[1] for pair in distances)
        rows.append(
            {
                "bench": name,
                "R": rares.hit.sum(),
                "rares": len(rares),
                "R_chance_exact": str(chance),
                "R_chance": float(chance),
                "permuted_as_good": (permuted >= rares.hit.sum()).sum(),
                "permuted_mean": permuted.mean(),
                "macro": rares.groupby("event_class").hit.mean().mean(),
                "reciprocal_rank": rares.reciprocal_rank.mean(),
                "C": faults.confused.sum(),
                "faults": len(faults),
                "C_chance": faults.chance_confused.sum(),
                "abstained": own.abstained.sum(),
                "near_contrast": near,
            }
        )
    return pd.DataFrame(rows)


def by_group(table: pd.DataFrame, column: str) -> pd.DataFrame:
    """Count R and C of each bench by class or by window."""
    rare, fault = (table.category == "rare") & table.clear, table.category == "anomaly"
    counted = table.assign(R=table.hit & rare, rares=rare, C=table.confused & fault, faults=fault)
    return counted.groupby(["bench", column])[["R", "rares", "C", "faults"]].sum().reset_index()


def ask(
    cases: Sequence[Case], trial: Sequence[TrainingCase], name: str, parts: Mapping[str, slice]
) -> tuple[pd.DataFrame, dict[tuple[str, str], pd.Series]]:
    """Run the bench of a variant in every window. Return it with the classes of its archives."""
    table = pd.concat(
        [
            bench(case, own.vectors, own.examples, name, parts)
            for case, own in zip(cases, trial, strict=True)
        ],
        ignore_index=True,
    )
    archives = {
        (name, case.name): rare_classes(case, own.examples)
        for case, own in zip(cases, trial, strict=True)
    }
    return table, archives


def as_a(cases: Sequence[Case]) -> list[TrainingCase]:
    """Return the control: the alerts and examples of memory A."""
    return [TrainingCase("smed", case.name, case.window, *case.vectors("A")) for case in cases]


def try_silences(
    cases: Sequence[Case],
    trial: Sequence[TrainingCase],
    scales: Sequence[float | None],
    *,
    repeats: int,
    parts: Mapping[str, slice] = PARTS,
) -> dict[str, pd.DataFrame]:
    """Replay every alert with both thresholds and choose one if any meets every limit."""
    trials, decisions, classes = [], [], []
    names = pd.concat([case.classes for case in cases])
    names = names[~names.index.duplicated()]
    for fraction in FRACTIONS:
        verdict, hidden, decided = silence_trial(
            trial, scales, CONFIG, fraction, repeats=repeats, parts=parts
        )
        together = pd.concat(
            [one.assign(window=case.name) for case, one in zip(cases, decided, strict=True)]
        ).assign(fraction=fraction)
        decisions.append(together)
        lost = verdict.lost_anomalies.rate.hits
        trials.append(
            {
                "fraction": fraction,
                "avoided": verdict.repetition_reduction.rate.hits,
                "known_rares": verdict.repetition_reduction.rate.total,
                "lost": lost,
                "lost_at_edges": len(hidden),
                "lost_total": lost + len(hidden),
                "anomalies": verdict.lost_anomalies.rate.total,
                "lost_ids": " ".join(sorted(verdict.lost_anomaly_ids)),
                "edge_ids": " ".join(sorted(hidden)),
                "random_as_good": verdict.random_matches.hits,
                "random_repeats": verdict.random_matches.total,
                "silenced": (~together.emitted).sum(),
                "near_threshold": together.near_threshold.sum(),
                "near_contrast": together.near_contrast.sum(),
                "eligible": eligible(verdict, hidden),
            }
        )
        base, left = verdict.baseline, verdict.policy
        groups = {
            "alerted_rares": base.alerted_known_rare_ids,
            "avoided": base.alerted_known_rare_ids - left.alerted_known_rare_ids,
            "alerted_anomalies": base.alerted_anomaly_ids,
            "lost": verdict.lost_anomaly_ids,
            "lost_at_edges": hidden,
        }
        counts = {name: names[sorted(ids)].value_counts() for name, ids in groups.items()}
        counts = pd.DataFrame(counts).fillna(0).astype(int).rename_axis("event_class")
        classes.append(counts.reset_index().assign(fraction=fraction))
    silences = pd.DataFrame(trials)
    silences["chosen"] = silences.fraction == choose_threshold(silences)
    return {
        "silencios": silences,
        "silencios_clase": pd.concat(classes),
        "decisiones": pd.concat(decisions),
    }


def run(cases: list[Case], *, repeats: int = REPEATS) -> dict[str, pd.DataFrame]:
    """Learn the weights of each window, compare P with A and, only if better, try silences."""
    fits, weighted, scales = [], [], []
    for case in cases:
        vectors, examples = case.vectors("A")
        ends = case.manifest.events.set_index("event_id")["end"]
        fit, scale = learn(case.moments, examples, ends)
        fits.append(
            {"window": case.name, "learned": fit.learned}
            | {"anomalies": fit.anomalies, "normals": fit.normals}
            | dict(zip(["weight_mean", "weight_peak", "weight_dispersion"], fit.weights))
            | {"scale": scale}
        )
        new_vectors = {i: weigh(vector, fit.weights) for i, vector in vectors.items()}
        new_examples = [Example(e.key, weigh(e.vector, fit.weights), e.label) for e in examples]
        weighted.append(TrainingCase("smed", case.name, case.window, new_vectors, new_examples))
        scales.append(scale)

    before, archives = ask(cases, as_a(cases), "A", PARTS)
    after, own = ask(cases, weighted, "P", PARTS)
    # In each window, first A and then P.
    table = pd.concat([before, after]).sort_values("window", kind="stable", ignore_index=True)
    results = {
        "ajuste": pd.DataFrame(fits),
        "resumen": summary(table, archives | own),
        "filtro": passes_filter(before, after),
        "cambios": pd.DataFrame([compare(table, "A", "P")]),
        "ventanas": by_group(table, "window"),
        "clases": by_group(table, "event_class"),
        "eventos": table,
    }
    if not results["filtro"].passes.all():
        return results  # The protocol stops here.
    return results | try_silences(cases, weighted, scales, repeats=repeats)


def save(tables: Mapping[str, pd.DataFrame], out: Path, **extra: object) -> None:
    """Write and print the tables, and note the commit that made them."""
    for name, table in tables.items():
        table.to_csv(out / f"{name}.csv", index=False, lineterminator="\n")
        if name not in ("eventos", "decisiones"):
            print(name, table.to_string(index=False), sep="\n")
    metadata = {
        "commit": git("rev-parse", "HEAD"),
        "python": platform.python_version(),
        "numpy": version("numpy"),
        "pandas": version("pandas"),
        "boundaries": [str(date.date()) for date in MISSIONS["mission1"].boundaries],
        "fractions": FRACTIONS,
        "random_repeats": REPEATS,
        "seed": 0,
    }
    (out / "run.json").write_text(json.dumps(metadata | extra, indent=2), encoding="utf8")


def load_cases(data: Path, saved: Path, name: str = "mission1") -> list[Case]:
    """Load the windows of a mission with the saved vectors of A."""
    mission = MISSIONS[name]
    windows = temporal_windows(list(mission.boundaries), test_start=mission.test_start)
    return [Case(data / name, saved, name, *window) for window in windows]


def main() -> None:
    """Measure Mission1 and save every table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    parser.add_argument("--saved", type=Path, default=Path("data/diagnostico-parecido"))
    parser.add_argument("--out", type=Path, required=True, help="new folder for the tables")
    args = parser.parse_args()
    if git("status", "--porcelain"):
        parser.error("Commit every change first: the result must belong to one commit")
    args.out.mkdir(parents=True)  # It fails if a measurement is already there.
    save(run(load_cases(args.data, args.saved)), args.out)


if __name__ == "__main__":
    main()
