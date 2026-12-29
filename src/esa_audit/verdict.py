"""Pre-registered verdict criteria (section 6), random-silence control, and Markdown report.

Criterion (c) estimates the random match probability as ``(k + 1) / (n + 1)`` (Phipson & Smyth):
the observed memory is counted alongside the ``n`` random runs so finite ``n`` never gives 0%.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Literal

import numpy as np
import pandas as pd

from esa_audit.controls import random_silence
from esa_audit.evaluation import Rate, Report, compare, evaluate

MIN_ALERTED_ANOMALIES = 10
MIN_ALERTED_KNOWN_RARES = 10
MIN_REPETITION_REDUCTION = 0.5  # at least 1/2: 2 * avoided >= baseline_known_rares
MAX_LOST_ANOMALIES = 1
MAX_RANDOM_MATCH_RATE = 0.05  # below 1/20: 20 * (k + 1) < n + 1
DEFAULT_RANDOM_REPETITIONS = 1000

VerdictStatus = Literal["useful", "not_useful", "not_evaluable"]
STATUS_LABELS: dict[VerdictStatus, str] = {
    "useful": "Useful",
    "not_useful": "Not useful",
    "not_evaluable": "Not evaluable",
}


@dataclass(frozen=True)
class Criterion:
    """Pass/fail check paired with its explicit numerator/denominator ratio."""

    passed: bool
    rate: Rate


@dataclass(frozen=True)
class Verdict:
    """Pre-registered verdict for a memory policy against its baseline detector."""

    status: VerdictStatus
    evaluable: bool
    baseline: Report
    policy: Report
    repetition_reduction: Criterion
    lost_anomalies: Criterion
    random_control: Criterion
    random_matches: Rate
    random_points: tuple[tuple[int, int], ...]

    @property
    def lost_anomaly_ids(self) -> frozenset[str]:
        """IDs of baseline anomalies silenced by the memory."""
        return self.baseline.alerted_anomaly_ids - self.policy.alerted_anomaly_ids

    @property
    def memory_point(self) -> tuple[int, int]:
        """Memory outcome as (lost_anomalies, avoided_known_rares)."""
        return (self.lost_anomalies.rate.hits, self.repetition_reduction.rate.hits)


def random_silence_reports(
    events: pd.DataFrame,
    notifications: pd.DataFrame,
    matches: pd.DataFrame,
    *,
    silenced: int,
    known_rare: set[str],
    overlapping_rare: set[str],
    valid_hours: float,
    alarm_hours: float,
    repetitions: int = DEFAULT_RANDOM_REPETITIONS,
    seed: int = 0,
) -> list[Report]:
    """Generate and score seeded random-silence controls using evaluation.evaluate."""
    if repetitions < 1:
        raise ValueError(f"repetitions must be at least 1, got {repetitions}")
    nids = notifications["notification_id"].tolist()
    seeds = np.random.default_rng(seed).integers(0, 2**63, size=repetitions)
    return [
        evaluate(
            events,
            notifications,
            matches,
            random_silence(nids, silenced=silenced, seed=int(s)),
            known_rare=known_rare,
            overlapping_rare=overlapping_rare,
            valid_hours=valid_hours,
            alarm_hours=alarm_hours,
        )
        for s in seeds
    ]


def _check_report(report: Report) -> None:
    for rate in (
        report.anomaly_recall,
        report.repetition,
        report.novel_rare_alerted,
        report.overlapping_rare_alerted,
    ):
        if not (pd.api.types.is_integer(rate.hits) and pd.api.types.is_integer(rate.total)):
            raise ValueError(f"Expected integer event counts, got {rate}")
        if not 0 <= rate.hits <= rate.total:
            raise ValueError(f"Expected 0 <= hits <= total, got {rate}")
    if report.anomaly_recall.hits != len(report.alerted_anomaly_ids):
        raise ValueError("Anomaly hits do not match alerted anomaly IDs")
    if report.repetition.hits != len(report.alerted_known_rare_ids):
        raise ValueError("Repetition hits do not match alerted known rare IDs")
    if report.alerted_anomaly_ids & report.alerted_known_rare_ids:
        raise ValueError("An event cannot be both an anomaly and a known rare event")
    count = report.unannotated_notifications
    if not pd.api.types.is_integer(count) or count < 0:
        raise ValueError("Expected a non-negative integer count of unannotated notifications")
    for value in (report.alarm_hours, report.alarm_fraction, report.unannotated_per_1000h):
        if value is not None and not (isfinite(value) and value >= 0):
            raise ValueError("Expected finite, non-negative alarm and notification metrics")


def evaluate_verdict(
    baseline: Report,
    policy: Report,
    random_reports: Sequence[Report],
    *,
    expected_repeats: int | None = None,
) -> Verdict:
    """Apply the pre-registered criteria to baseline, memory, and random-silence reports."""
    n = len(random_reports)
    if expected_repeats is not None and n != expected_repeats:
        raise ValueError(f"Expected {expected_repeats} random draws, got {n}")
    _check_report(baseline)
    for report in (policy, *random_reports):
        _check_report(report)
        if (
            report.anomaly_recall.total != baseline.anomaly_recall.total
            or report.repetition.total != baseline.repetition.total
        ):
            raise ValueError("All reports must share the same event totals as baseline")
        if not (
            report.alerted_anomaly_ids <= baseline.alerted_anomaly_ids
            and report.alerted_known_rare_ids <= baseline.alerted_known_rare_ids
        ):
            raise ValueError("Policy and random alerts must be a subset of baseline alerts")

    base_a, base_r = baseline.anomaly_recall.hits, baseline.repetition.hits
    evaluable = base_a >= MIN_ALERTED_ANOMALIES and base_r >= MIN_ALERTED_KNOWN_RARES

    avoided = base_r - policy.repetition.hits
    lost = len(compare(baseline, policy).lost_anomaly_ids)
    # Integer cross-multiplication avoids float drift at exact 1/2 and 1/20 boundaries.
    passes_a = base_r > 0 and round(1 / MIN_REPETITION_REDUCTION) * avoided >= base_r
    passes_b = lost <= MAX_LOST_ANOMALIES

    rand_lost = np.array([len(compare(baseline, r).lost_anomaly_ids) for r in random_reports], int)
    rand_avoid = np.array([base_r - r.repetition.hits for r in random_reports], int)
    k = int(np.sum((rand_avoid >= avoided) & (rand_lost <= lost)))
    rand_rate = Rate(k + 1, n + 1) if n else Rate(0, 0)
    passes_c = (
        base_r > 0 and n > 0 and round(1 / MAX_RANDOM_MATCH_RATE) * rand_rate.hits < rand_rate.total
    )

    status: VerdictStatus = (
        "not_evaluable"
        if not evaluable
        else ("useful" if passes_a and passes_b and passes_c else "not_useful")
    )
    return Verdict(
        status=status,
        evaluable=evaluable,
        baseline=baseline,
        policy=policy,
        repetition_reduction=Criterion(passes_a, Rate(avoided, base_r)),
        lost_anomalies=Criterion(passes_b, Rate(lost, base_a)),
        random_control=Criterion(passes_c, rand_rate),
        random_matches=Rate(k, n),
        random_points=tuple(zip(rand_lost.tolist(), rand_avoid.tolist(), strict=True)),
    )


def format_rate(rate: Rate) -> str:
    """Format a rate as 'pct (hits/total)', or 'n/a (0/0)' when total is zero."""
    if rate.value is None:
        return f"n/a ({rate.hits}/{rate.total})"
    return f"{rate.value:.1%} ({rate.hits}/{rate.total})"


def format_markdown(
    verdict: Verdict, *, title: str = "Memory Verdict", synthetic: bool = False
) -> str:
    """Render an English Markdown report where every percentage carries its ratio."""
    ba, br = verdict.baseline.anomaly_recall, verdict.baseline.repetition
    red_den, rand_den = round(1 / MIN_REPETITION_REDUCTION), round(1 / MAX_RANDOM_MATCH_RATE)
    banner = (
        "> **Synthetic data:** Synthetic data, not real spacecraft telemetry.\n\n"
        if synthetic
        else ""
    )
    note = (
        ""
        if verdict.evaluable
        else f"\nNot evaluable: baseline needs >= {MIN_ALERTED_ANOMALIES} anomalies "
        f"(got {ba.hits}) and >= {MIN_ALERTED_KNOWN_RARES} known rares (got {br.hits}).\n"
    )
    lost_ids = ", ".join(f"`{eid}`" for eid in sorted(verdict.lost_anomaly_ids)) or "none"
    pf = lambda ok: "PASS" if ok else "FAIL"
    return (
        f"## {title}\n\n{banner}**Verdict:** {STATUS_LABELS[verdict.status]}\n{note}\n"
        "| Check | Threshold | Result | Status |\n"
        "|---|---|---|---|\n"
        f"| Evaluability: baseline anomalies | >= {MIN_ALERTED_ANOMALIES} | {format_rate(ba)} | {pf(ba.hits >= MIN_ALERTED_ANOMALIES)} |\n"
        f"| Evaluability: baseline known rares | >= {MIN_ALERTED_KNOWN_RARES} | {format_rate(br)} | {pf(br.hits >= MIN_ALERTED_KNOWN_RARES)} |\n"
        f"| (a) Repetition reduction | >= {MIN_REPETITION_REDUCTION:.1%} (1/{red_den}) | {format_rate(verdict.repetition_reduction.rate)} | {pf(verdict.repetition_reduction.passed)} |\n"
        f"| (b) Lost anomalies | <= {MAX_LOST_ANOMALIES} anomaly | {format_rate(verdict.lost_anomalies.rate)} | {pf(verdict.lost_anomalies.passed)} |\n"
        f"| (c) Random match rate `(k + 1) / (n + 1)` | < {MAX_RANDOM_MATCH_RATE:.1%} (1/{rand_den}) | {format_rate(verdict.random_control.rate)} | {pf(verdict.random_control.passed)} |\n\n"
        "### Metrics\n"
        f"- **Anomaly recall:** baseline {format_rate(ba)} -> memory {format_rate(verdict.policy.anomaly_recall)}\n"
        f"- **Repetition rate:** baseline {format_rate(br)} -> memory {format_rate(verdict.policy.repetition)}\n"
        f"- **Random silences matching or beating memory jointly:** {format_rate(verdict.random_matches)} raw; "
        f"{format_rate(verdict.random_control.rate)} with `(k + 1) / (n + 1)`\n"
        f"- **Lost anomaly IDs:** {lost_ids}\n\n"
        "Criterion (c) uses `(k + 1) / (n + 1)` (counting the observed memory with the `n` "
        "random runs) so small `n` never yields an exact zero rate.\n"
    )
