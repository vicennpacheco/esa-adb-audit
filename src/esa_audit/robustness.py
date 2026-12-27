"""Measure false operator feedback on synthetic or pre-test validation windows."""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import replace

import numpy as np
import pandas as pd

from esa_audit.evaluation import evaluate
from esa_audit.manifest import known_rare_ids
from esa_audit.memory import Example, NearestMemory
from esa_audit.replay import AlwaysEmit, replay


def random_errors(event_ids, p: float, seed: int) -> set[str]:
    """Return the events answered wrongly.

    The draw of each event depends only on the seed and its ID. Later events cannot change
    earlier answers, and raising p only adds errors.
    """
    if not 0 <= p <= 1:
        raise ValueError("Expected a probability in [0, 1]")

    def draw(eid: str) -> float:
        digest = hashlib.sha256(f"{seed}:{eid}".encode()).digest()
        return int.from_bytes(digest[:6], "big") / 2**48  # Uniform in [0, 1).

    return {eid for eid in event_ids if draw(eid) < p}


def run_robustness(
    notifications: pd.DataFrame,
    matches: pd.DataFrame,
    events: pd.DataFrame,
    vectors: Mapping[int, np.ndarray],
    *,
    examples: Sequence[Example],
    threshold: float,
    overlapping_rare: set[str],
    test_start: pd.Timestamp,
    probabilities: Sequence[float],
    seeds: Sequence[int],
    usual: np.ndarray | None = None,
) -> pd.DataFrame:
    """Return individual trials and the worst single live attack per memory.

    Use window decisions and true events through the window, with split 'test'
    marking the validation subset for evaluate. Supply historical examples keyed
    as event_id@offset and overlaps computed from the original intervals.
    """
    if (
        not (notifications.decision_time < test_start).all()
        or not (events.start < test_start).all()
    ):
        raise ValueError("Expected a window before the held-out test")
    if len(probabilities) and not len(seeds):
        raise ValueError("Random trials require seeds")
    known = known_rare_ids(events)

    def score(answers, policy):
        decisions = replay(notifications, matches, answers, policy)
        emitted = set(decisions.loc[decisions.emitted, "notification_id"])
        return evaluate(
            events,
            notifications,
            matches,
            emitted,
            known_rare=known,
            overlapping_rare=overlapping_rare,
            valid_hours=0,
            alarm_hours=0,  # Only event counts are used.
        )

    baseline = score(events, AlwaysEmit())

    def result(report, policy, scenario, *, p=None, seed=None, target=None):
        lost = baseline.alerted_anomaly_ids - report.alerted_anomaly_ids
        return {
            "policy": policy,
            "scenario": scenario,
            "p": p,
            "seed": seed,
            "target": target,
            "lost_ids": lost,
            "lost": len(lost),
            "alerted": baseline.anomaly_recall.hits,
            "repeated": report.repetition.hits,
            "known": report.repetition.total,
        }

    opposite = {"anomaly": "rare", "rare": "anomaly"}
    ids = set(events.loc[events.category.isin(opposite), "event_id"])
    history = [example.key.rsplit("@", 1)[0] for example in examples]
    ids.update(history)

    def trial(policy, errors, scenario, **metadata):
        answers = events.copy()
        changed = answers.event_id.isin(errors) & answers.category.isin(opposite)
        answers.loc[changed, "category"] = answers.loc[changed, "category"].map(opposite)
        initial = []
        for example, eid in zip(examples, history, strict=True):
            if eid in errors and scenario == "random":
                label = "normal" if example.label == "anomaly" else "anomaly"
                example = replace(example, label=label)
            initial.append(example)
        memory = NearestMemory(
            vectors,
            threshold=threshold,
            contrast=policy == "contrast",
            examples=initial,
            usual=usual,
        )
        return result(score(answers, memory), policy, scenario, **metadata)

    rows = [result(baseline, "always", "clean")]
    for policy in ("simple", "contrast"):
        rows.append(trial(policy, set(), "clean"))
        for p in probabilities:
            for seed in seeds:
                errors = random_errors(ids, p, seed)
                rows.append(trial(policy, errors, "random", p=p, seed=seed))
        if baseline.alerted_anomaly_ids:
            attacks = (
                trial(policy, {eid}, "targeted", target=eid)
                for eid in sorted(baseline.alerted_anomaly_ids)
            )
            rows.append(max(attacks, key=lambda row: row["lost"]))
    return pd.DataFrame(rows)


def summarize(runs: pd.DataFrame) -> pd.DataFrame:
    """Summarize one window, keeping both fixed denominators and the chosen target."""
    keys = ["policy", "scenario", "p", "target", "alerted", "known"]
    grouped = runs.groupby(keys, sort=False, dropna=False)
    summary = grouped[["lost", "repeated"]].agg(["min", "median", "max"])
    summary.columns = ["_".join(pair) for pair in summary.columns]
    return summary.reset_index()
