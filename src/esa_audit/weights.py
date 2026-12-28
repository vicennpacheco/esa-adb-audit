"""Learn from past answers how much the mean, the peak and the dispersion should count.

There are three weights, the same for every channel. The only answers used are "normal" and
"anomaly". The rules are in docs/resultados/pesos-protocolo.md.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction

import numpy as np
import pandas as pd

from esa_audit.bench import CONFIG
from esa_audit.dilution import nearest
from esa_audit.experiment import Config
from esa_audit.memory import TIE, Example, NearestMemory
from esa_audit.replay import AlwaysEmit, Decision, FeedbackLabel, Policy
from esa_audit.training import Case, edge_silenced, judge, measure, memory
from esa_audit.verdict import MAX_LOST_ANOMALIES, Verdict

FRACTIONS = [0.25, 0.5]  # Thresholds, as a part of the usual distance between past events.
REPEATS = 2000
# Which numbers of a vector belong to each part of a squared distance.
PARTS = {
    "part_mean": slice(0, None, 3),
    "part_peak": slice(1, None, 3),
    "part_dispersion": slice(2, None, 3),
}
NOTES = ["notification_id", "to_normal", "to_anomaly", "near_threshold", "near_contrast"]
EDGE = 1e-12  # Closer than this to a limit, rounding could have changed the decision.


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


def contributions(
    vector: np.ndarray, example: np.ndarray, parts: Mapping[str, slice] = PARTS
) -> dict[str, float]:
    """Split the squared distance of two vectors into the mean, the peak and the dispersion."""
    squares = np.square(vector - example)
    return {name: squares[part].sum() / vector.size for name, part in parts.items()}


def distance_scale(vectors: np.ndarray) -> float | None:
    """Return the median positive distance between past events, given one crop of each.

    The memory itself measures them, so that they are rounded like the distances of the alerts.
    """
    examples = [Example(str(i), vector, "normal") for i, vector in enumerate(vectors)]
    distances = [
        NearestMemory({}, threshold=0, contrast=True, examples=examples[i + 1 :])._distances(vector)
        for i, vector in enumerate(vectors[:-1])
    ]
    distances = np.concatenate([np.empty(0), *distances])
    positive = distances[distances > 0]
    return float(np.median(positive)) if len(positive) else None


def history(
    moments: pd.DataFrame, examples: Sequence[Example], ends: pd.Series
) -> tuple[pd.DataFrame, np.ndarray]:
    """Return the first crop of each event among the examples, which must not be empty."""
    used = moments.set_index("key").loc[[example.key for example in examples]].reset_index()
    return first_crops(used, np.stack([example.vector for example in examples]), ends)


def learn(
    moments: pd.DataFrame, examples: Sequence[Example], ends: pd.Series
) -> tuple[Fit, float | None]:
    """Return the weights and the usual distance of an archive. Without examples there is none."""
    if not examples:
        return Fit(np.ones(3), 0, 0, learned=False), None
    crops, vectors = history(moments, examples, ends)
    fit = fit_weights(crops, vectors)
    return fit, distance_scale(weigh(vectors, fit.weights))


# First filter: does it recognize more without confusing more?


def improves(hits: int, confusions: int) -> bool:
    """Tell whether hits go up or confusions go down, and neither gets worse."""
    return bool(hits >= 0 and confusions <= 0 and (hits > 0 or confusions < 0))


def exact_chance(bench: pd.DataFrame) -> Fraction:
    """Add up the chances of hitting as fractions, so that a tie is seen as a tie."""
    rares = bench[(bench["category"] == "rare") & bench["clear"] & ~bench["abstained"]]
    return sum(
        (
            Fraction(int(row.own_class), int(row.normals + row.anomalies))
            for row in rares.itertuples()
        ),
        Fraction(0),
    )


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
    table.loc[0, "passes"] &= int(new["hit"][rare].sum()) > exact_chance(after)
    return table


# Second filter: does it silence repetitions without losing anomalies?


def policy(case: Case, config: Config, fraction: float, scale: float | None) -> Policy:
    """Build the memory with a threshold in units of the usual distance between past events."""
    if scale is None:
        return AlwaysEmit()
    return memory(case, replace(config, threshold=fraction * scale))


def near_edges(to_normal: float, to_anomaly: float, threshold: float) -> tuple[bool, bool]:
    """Tell whether rounding could decide the threshold or the contrast of a decision."""
    return abs(to_normal - threshold) < EDGE, abs(to_normal - (to_anomaly - TIE)) < EDGE


class Witness:
    """Decide exactly like the memory and note why."""

    def __init__(self, memory: NearestMemory, case: Case, parts: Mapping[str, slice]) -> None:
        self.memory, self.case, self.parts = memory, case, parts
        self.rows: list[dict[str, object]] = []

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Repeat the decision of the memory and measure how far it was from its limits."""
        decision = self.memory.decide(notification_id, time)
        vector = self.case.vectors[notification_id]
        if not np.isfinite(vector).all():
            return decision  # It was emitted without comparing anything.
        to_normal, to_anomaly = (
            nearest(self.memory, vector, label)[1] for label in ("normal", "anomaly")
        )
        limits = near_edges(to_normal, to_anomaly, self.memory._threshold)
        row = {"notification_id": notification_id, "to_normal": to_normal, "to_anomaly": to_anomaly}
        row |= dict(zip(["near_threshold", "near_contrast"], limits, strict=True))
        if not decision.emit:
            example = self.memory._examples[decision.reason].vector
            row |= contributions(vector, example, self.parts)
        self.rows.append(row)
        return decision

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Pass the answer on."""
        self.memory.learn(notification_id, label, time)


def replay_case(case: Case, chosen: Policy, parts: Mapping[str, slice]) -> pd.DataFrame:
    """Return the decisions of a window and, if there was a memory, how it reached them."""
    if not isinstance(chosen, NearestMemory):
        return measure(case, chosen)[1]
    witness = Witness(chosen, case, parts)
    decided = measure(case, witness)[1]
    notes = pd.DataFrame(witness.rows, columns=[*NOTES, *parts])
    return decided.merge(notes, on="notification_id", how="left")


def silence_trial(
    cases: Sequence[Case],
    scales: Sequence[float | None],
    config: Config,
    fraction: float,
    *,
    repeats: int = REPEATS,
    parts: Mapping[str, slice] = PARTS,
) -> tuple[Verdict, set[str], list[pd.DataFrame]]:
    """Replay every alert. Return the verdict, the anomalies hidden by an edge and the decisions."""
    decisions = [
        replay_case(case, policy(case, config, fraction, scale), parts)
        for case, scale in zip(cases, scales, strict=True)
    ]
    verdict = judge(cases, decisions, repeats=repeats, seed=0)
    return verdict, edge_silenced(cases, decisions), decisions


def eligible(verdict: Verdict, hidden: set[str]) -> bool:
    """Apply the verdict and, apart from it, the veto of the anomalies hidden by an edge."""
    lost = verdict.lost_anomalies.rate.hits + len(hidden)
    return verdict.status == "useful" and lost <= MAX_LOST_ANOMALIES


def choose_threshold(trials: pd.DataFrame) -> float | None:
    """Pick the eligible fraction that loses least, avoids most and silences least, in order."""
    allowed = trials[trials["eligible"]]
    if allowed.empty:
        return None
    order = allowed.sort_values(
        ["lost_total", "avoided", "silenced", "fraction"], ascending=[True, False, True, True]
    )
    return float(order["fraction"].iloc[0])
