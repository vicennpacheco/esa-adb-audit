"""Learn from past answers how much the mean, the peak and the dispersion should count.

There are three weights, the same for every channel. The only answers used are "normal" and
"anomaly". The rules are in docs/resultados/pesos-protocolo.md.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import combinations

import numpy as np
import pandas as pd

from esa_audit.bench import CONFIG
from esa_audit.experiment import Config
from esa_audit.replay import AlwaysEmit, Policy
from esa_audit.training import Case, edge_silenced, judge, measure, memory
from esa_audit.verdict import MAX_LOST_ANOMALIES, Verdict

FRACTIONS = [0.25, 0.5]  # Thresholds, as a part of the usual distance between past events.
REPEATS = 2000


# Learning.


@dataclass(frozen=True)
class Fit:
    """The three weights of a window and how many events of each kind taught them."""

    weights: np.ndarray
    anomalies: int
    normals: int
    learned: bool  # If false, every weight is 1 and the distance is that of memory A.


def first_crops(
    moments: pd.DataFrame, vectors: np.ndarray, ends: pd.Series
) -> tuple[pd.DataFrame, np.ndarray]:
    """Keep the first valid crop of each event of the archive. `ends` says when each one ended."""
    moments = moments.reset_index(drop=True)  # So that the index is the row in `vectors`.
    crops = moments[np.isfinite(vectors).all(axis=1)].drop_duplicates("event_id")
    kept = vectors[crops.index]
    return crops.assign(end=crops["event_id"].map(ends)).reset_index(drop=True), kept


def fit_weights(crops: pd.DataFrame, vectors: np.ndarray) -> Fit:
    """Give more weight to what sets anomalies apart from normal events.

    Each event is compared with the normal events that were already known when it opened.
    """
    # A normal is known when it is over and its own alert would have been decided.
    known_since = np.maximum(crops["end"], crops["opening"] + CONFIG.wait)
    differences = {"anomaly": [], "normal": []}
    for i, crop in enumerate(crops.itertuples()):
        known = (crops["label"] == "normal") & (known_since < crop.opening)
        if known.any():
            squares = np.square(vectors[known.to_numpy()] - vectors[i]).reshape(-1, 3)
            # The mean of its pairs and channels: every event counts the same.
            differences[crop.label].append(squares.mean(axis=0))
    counts = {"anomalies": len(differences["anomaly"]), "normals": len(differences["normal"])}
    same = Fit(np.ones(3), learned=False, **counts)
    if not all(counts.values()):
        return same
    d, n = (np.mean(differences[label], axis=0) for label in ("anomaly", "normal"))
    total = d + n
    weights = 1 + np.divide(d - n, total, out=np.zeros(3), where=total > 0)
    return Fit(weights, learned=True, **counts) if weights.any() else same


# Distance.


def weigh(vectors: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Stretch the vectors so that the distance of the memory becomes the weighted one.

    The memory takes the root of the mean square difference. After multiplying each component
    by the root of its weight over the mean weight, that is the root of the weighted mean.
    """
    return vectors * np.tile(np.sqrt(weights / weights.mean()), vectors.shape[-1] // 3)


def contributions(vector: np.ndarray, example: np.ndarray) -> np.ndarray:
    """Split the squared distance of two weighted vectors into mean, peak and dispersion."""
    return np.square(vector - example).reshape(-1, 3).sum(axis=0) / vector.size


def distance_scale(vectors: np.ndarray) -> float | None:
    """Return the median positive distance between past events, given one crop of each."""
    distances = np.array(
        [np.sqrt(np.mean(np.square(a - b))) for a, b in combinations(vectors, 2)], dtype=float
    )
    positive = distances[distances > 0]
    return float(np.median(positive)) if len(positive) else None


# First filter: does it recognize more without confusing more?


def improves(hits: int, confusions: int) -> bool:
    """Tell whether hits go up or confusions go down, and neither gets worse."""
    return bool(hits >= 0 and confusions <= 0 and (hits > 0 or confusions < 0))


def passes_filter(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    """Compare two benches with every window and then without each one. All rows must pass."""
    key = ["window", "event_id"]
    old, new = before.set_index(key), after.set_index(key)
    rare = (old["category"] == "rare") & old["clear"]
    changes = pd.DataFrame(
        {
            "R_change": (new["hit"].astype(int) - old["hit"].astype(int)).where(rare, 0),
            "C_change": new["confused"].astype(int) - old["confused"].astype(int),
        }
    )
    windows = changes.index.get_level_values("window")
    rows = [{"without": "none"} | changes.sum().to_dict()]
    for window in windows.unique():
        rows.append({"without": window} | changes[windows != window].sum().to_dict())
    table = pd.DataFrame(rows)
    table["passes"] = [
        improves(row.R_change, row.C_change) for row in table.itertuples(index=False)
    ]
    beats_chance = new["hit"][rare].sum() > new["chance_hit"][rare].sum()
    table.loc[0, "passes"] &= beats_chance
    return table


# Second filter: does it silence repetitions without losing anomalies?


def policy(case: Case, config: Config, fraction: float, scale: float | None) -> Policy:
    """Build the memory with a threshold in units of the usual distance between past events."""
    if scale is None:
        return AlwaysEmit()
    return memory(case, replace(config, threshold=fraction * scale))


def silence_trial(
    cases: Sequence[Case],
    scales: Sequence[float | None],
    config: Config,
    fraction: float,
    *,
    repeats: int = REPEATS,
) -> tuple[Verdict, set[str], list[pd.DataFrame]]:
    """Replay every alert. Return the verdict, the anomalies hidden by an edge and the decisions."""
    decisions = [
        measure(case, policy(case, config, fraction, scale))[1]
        for case, scale in zip(cases, scales, strict=True)
    ]
    verdict = judge(cases, decisions, repeats=repeats, seed=0)
    return verdict, edge_silenced(cases, decisions), decisions


def eligible(verdict: Verdict, hidden: set[str]) -> bool:
    """Apply every limit at once. An anomaly hidden by an edge counts as lost."""
    lost = verdict.lost_anomalies.rate.hits + len(hidden)
    return verdict.status == "useful" and lost <= MAX_LOST_ANOMALIES


def choose_threshold(trials: pd.DataFrame) -> float | None:
    """Pick the eligible fraction that loses least, avoids most and silences least, in order."""
    allowed = trials[trials["eligible"]]
    if allowed.empty:
        return None
    order = allowed.sort_values(
        ["lost", "avoided", "silenced", "fraction"], ascending=[True, False, True, True]
    )
    return float(order["fraction"].iloc[0])
