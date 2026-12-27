"""Measure the three learned weights as pesos-protocolo.md says. Training data only.

It reads the vectors of A that `esa_audit.bench` saved, so it opens no telemetry.
Do not run it on real data until the director orders it.
"""

import argparse
import json
import platform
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


def bench(case: Case, vectors: dict[int, np.ndarray], examples: list[Example], name: str):
    """Ask the archive about each first alert, without any threshold, and split each distance."""
    memory = NearestMemory({}, threshold=np.inf, contrast=True, examples=examples)
    table = run_bench(case.first, vectors, memory, case.classes)
    by_key = {example.key: example.vector for example in examples}
    parts = [
        contributions(vectors[row.notification_id], by_key[row.winner])
        if not row.abstained
        else np.full(3, np.nan)
        for row in table.itertuples()
    ]
    table[PARTS] = np.array(parts).reshape(-1, 3)
    return table.assign(bench=name, window=case.name)


def rare_classes(case: Case, examples: list[Example]) -> pd.Series:
    """Return the class of each rare event of the archive."""
    normal = [example.key.split("@")[0] for example in examples if example.label == "normal"]
    return case.classes[list(dict.fromkeys(normal))]


def summary(table: pd.DataFrame, archives: dict[str, pd.Series]) -> pd.DataFrame:
    """Count R and C of each bench beside what chance gives."""
    rows = []
    for name, own in table.groupby("bench"):
        rares, faults = own[(own.category == "rare") & own.clear], own[own.category == "anomaly"]
        parts = [(own[own.window == window], classes) for window, classes in archives.items()]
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


def run(cases: list[Case], *, repeats: int = REPEATS) -> dict[str, pd.DataFrame]:
    """Learn the weights of each window, compare P with A and, only if better, try silences."""
    fits, benches, weighted, scales, archives = [], [], [], [], {}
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
        benches += [bench(case, vectors, examples, "A")]
        benches += [bench(case, new_vectors, new_examples, "P")]
        weighted.append(TrainingCase("smed", case.name, case.window, new_vectors, new_examples))
        scales.append(scale)
        archives[case.name] = rare_classes(case, examples)

    table = pd.concat(benches, ignore_index=True)
    before, after = (table[table.bench == name] for name in ("A", "P"))
    results = {
        "ajuste": pd.DataFrame(fits),
        "resumen": summary(table, archives),
        "filtro": passes_filter(before, after),
        "cambios": pd.DataFrame([compare(table, "A", "P")]),
        "ventanas": by_group(table, "window"),
        "clases": by_group(table, "event_class"),
        "eventos": table,
    }
    if not results["filtro"].passes.all():
        return results  # The protocol stops here.

    trials, decisions, classes = [], [], []
    names = pd.concat([case.classes for case in cases])
    names = names[~names.index.duplicated()]
    for fraction in FRACTIONS:
        verdict, hidden, decided = silence_trial(weighted, scales, CONFIG, fraction, repeats=repeats)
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
    return results | {
        "silencios": silences,
        "silencios_clase": pd.concat(classes),
        "decisiones": pd.concat(decisions),
    }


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
    mission = MISSIONS["mission1"]
    windows = temporal_windows(list(mission.boundaries), test_start=mission.test_start)
    cases = [Case(args.data / "mission1", args.saved, "mission1", *window) for window in windows]
    for name, table in run(cases).items():
        table.to_csv(args.out / f"{name}.csv", index=False, lineterminator="\n")
        if name not in ("eventos", "decisiones"):
            print(name, table.to_string(index=False), sep="\n")
    metadata = {
        "commit": git("rev-parse", "HEAD"),
        "python": platform.python_version(),
        "numpy": version("numpy"),
        "pandas": version("pandas"),
        "boundaries": [str(date.date()) for date in mission.boundaries],
        "fractions": FRACTIONS,
        "random_repeats": REPEATS,
        "seed": 0,
    }
    (args.out / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
