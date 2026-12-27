"""Measure the three learned weights as pesos-protocolo.md says. Training data only.

It reads the vectors of A that `esa_audit.bench` saved, so it opens no telemetry.
Do not run it on real data until the director orders it.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from diagnostico_parecido import Case, compare

from esa_audit.bench import CONFIG, run_bench
from esa_audit.memory import Example, NearestMemory
from esa_audit.selection import temporal_windows
from esa_audit.training import MISSIONS
from esa_audit.training import Case as TrainingCase
from esa_audit.weights import (
    FRACTIONS,
    REPEATS,
    choose_threshold,
    distance_scale,
    eligible,
    first_crops,
    fit_weights,
    passes_filter,
    silence_trial,
    weigh,
)


def bench(case: Case, vectors: dict[int, np.ndarray], examples: list[Example], name: str):
    """Ask the archive about each first alert, without any threshold."""
    memory = NearestMemory({}, threshold=np.inf, contrast=True, examples=examples)
    table = run_bench(case.first, vectors, memory, case.classes)
    return table.assign(bench=name, window=case.name)


def run(cases: list[Case], *, repeats: int = REPEATS) -> dict[str, pd.DataFrame]:
    """Learn the weights of each window, compare P with A and, only if better, try silences."""
    fits, benches, weighted, scales = [], [], [], []
    for case in cases:
        vectors, examples = case.vectors("A")
        moments = case.moments.set_index("key").loc[[example.key for example in examples]]
        ends = case.manifest.events.set_index("event_id")["end"]
        crops, values = first_crops(
            moments.reset_index(), np.stack([example.vector for example in examples]), ends
        )
        fit = fit_weights(crops, values)
        scale = distance_scale(weigh(values, fit.weights))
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

    table = pd.concat(benches, ignore_index=True)
    before, after = (table[table.bench == name] for name in ("A", "P"))
    results = {
        "ajuste": pd.DataFrame(fits),
        "eventos": table,
        "filtro": passes_filter(before, after),
        "cambios": pd.DataFrame([compare(table, "A", "P")]),
    }
    if not results["filtro"].passes.all():
        return results  # The protocol stops here.

    trials, decisions = [], []
    for fraction in FRACTIONS:
        verdict, hidden, decided = silence_trial(weighted, scales, CONFIG, fraction, repeats=repeats)
        trials.append(
            {
                "fraction": fraction,
                "avoided": verdict.repetition_reduction.rate.hits,
                "known_rares": verdict.repetition_reduction.rate.total,
                "lost": verdict.lost_anomalies.rate.hits + len(hidden),
                "anomalies": verdict.lost_anomalies.rate.total,
                "lost_ids": " ".join(sorted(verdict.lost_anomaly_ids)),
                "hidden_by_edge": " ".join(sorted(hidden)),
                "random_as_good": verdict.random_matches.hits,
                "random_repeats": verdict.random_matches.total,
                "silenced": sum(int((~one.emitted).sum()) for one in decided),
                "eligible": eligible(verdict, hidden),
            }
        )
        for case, one in zip(cases, decided, strict=True):
            decisions.append(one.assign(window=case.name, fraction=fraction))
    silences = pd.DataFrame(trials)
    silences["chosen"] = silences.fraction == choose_threshold(silences)
    return results | {"silencios": silences, "decisiones": pd.concat(decisions)}


def main() -> None:
    """Measure Mission1 and save every table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    parser.add_argument("--saved", type=Path, default=Path("data/diagnostico-parecido"))
    parser.add_argument("--out", type=Path, required=True, help="new folder for the tables")
    args = parser.parse_args()
    args.out.mkdir(parents=True)  # It fails if a measurement is already there.
    mission = MISSIONS["mission1"]
    windows = temporal_windows(list(mission.boundaries), test_start=mission.test_start)
    cases = [Case(args.data / "mission1", args.saved, "mission1", *window) for window in windows]
    for name, table in run(cases).items():
        table.to_csv(args.out / f"{name}.csv", index=False, lineterminator="\n")
        if name not in ("eventos", "decisiones"):
            print(name, table.to_string(index=False), sep="\n")


if __name__ == "__main__":
    main()
