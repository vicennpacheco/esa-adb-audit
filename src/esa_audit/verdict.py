"""Pre-registered verdict criteria, random-silence control, Markdown report and SVG plot.

Implements the test criteria from section 6 of the design document:
- A detector is evaluable if, without memory, it alerts at least 10 anomalies and
  10 known rare events.
- Memory is useful if it meets all three criteria:
  (a) reduces the repetition rate by at least half;
  (b) loses at most 1 anomaly;
  (c) fewer than 5% of random silences (same number of silenced notifications)
      simultaneously achieve at least the same reduction and no more lost anomalies.

Criterion (c) uses the Phipson-Smyth Monte Carlo estimator ``(k + 1) / (n + 1)``:
the observed memory outcome is counted alongside the ``n`` random runs, so finite
``n`` never yields an artificial zero rate and at least 20 runs are required even
with ``k = 0`` matches (``1 / 21 = 4.8% < 5%``; ``1 / 20 = 5.0%`` fails).
"""

from __future__ import annotations

import html
import math
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

import numpy as np
import pandas as pd

from esa_audit.controls import random_silence
from esa_audit.evaluation import Rate, Report, compare, evaluate

MIN_ALERTED_ANOMALIES = 10
MIN_ALERTED_KNOWN_RARES = 10
MIN_REPETITION_REDUCTION = 0.5
MAX_LOST_ANOMALIES = 1
MAX_RANDOM_MATCH_RATE = 0.05
DEFAULT_RANDOM_REPETITIONS = 1000

# Exact rational thresholds avoid binary floating-point drift at exact boundaries (e.g. 0.05).
_MIN_REDUCTION_FRACTION = Fraction(str(MIN_REPETITION_REDUCTION))
_MAX_RANDOM_MATCH_FRACTION = Fraction(str(MAX_RANDOM_MATCH_RATE))

VerdictStatus = Literal["useful", "not_useful", "not_evaluable"]

_STATUS_LABELS: dict[VerdictStatus, str] = {
    "useful": "Useful",
    "not_useful": "Not useful",
    "not_evaluable": "Not evaluable",
}


@dataclass(frozen=True)
class Point:
    """Outcome of one policy in the (lost anomalies, avoided repetitions) plane."""

    lost_anomalies: int
    avoided_known_rares: int


@dataclass(frozen=True)
class Criterion:
    """Pass/fail check together with the explicit numerator/denominator ratio behind it."""

    passed: bool
    rate: Rate


@dataclass(frozen=True)
class Verdict:
    """Pre-registered verdict for a memory policy against its baseline detector."""

    status: VerdictStatus
    evaluable: bool
    baseline_anomalies: Rate
    baseline_known_rares: Rate
    policy_anomaly_recall: Rate
    policy_repetition: Rate
    repetition_reduction: Criterion
    lost_anomalies: Criterion
    random_control: Criterion
    random_matches: Rate
    lost_anomaly_ids: frozenset[str]
    random_points: tuple[Point, ...]

    @property
    def memory_point(self) -> Point:
        """Coordinates of the memory policy in the trade-off plane."""
        return Point(
            lost_anomalies=self.lost_anomalies.rate.hits,
            avoided_known_rares=self.repetition_reduction.rate.hits,
        )


def _validate_report(report: Report, *, label: str) -> None:
    if len(report.alerted_anomaly_ids) != report.anomaly_recall.hits:
        raise ValueError(
            f"{label}: alerted_anomaly_ids size ({len(report.alerted_anomaly_ids)}) "
            f"does not match anomaly_recall.hits ({report.anomaly_recall.hits})"
        )
    if len(report.alerted_known_rare_ids) != report.repetition.hits:
        raise ValueError(
            f"{label}: alerted_known_rare_ids size ({len(report.alerted_known_rare_ids)}) "
            f"does not match repetition.hits ({report.repetition.hits})"
        )


def _validate_against_baseline(baseline: Report, policy: Report, *, label: str) -> None:
    _validate_report(policy, label=label)
    if policy.anomaly_recall.total != baseline.anomaly_recall.total:
        raise ValueError(
            f"{label}: anomaly total ({policy.anomaly_recall.total}) "
            f"differs from baseline ({baseline.anomaly_recall.total})"
        )
    if policy.repetition.total != baseline.repetition.total:
        raise ValueError(
            f"{label}: known-rare total ({policy.repetition.total}) "
            f"differs from baseline ({baseline.repetition.total})"
        )
    if not (policy.alerted_anomaly_ids <= baseline.alerted_anomaly_ids):
        raise ValueError(f"{label}: alerted_anomaly_ids must be a subset of baseline")
    if not (policy.alerted_known_rare_ids <= baseline.alerted_known_rare_ids):
        raise ValueError(f"{label}: alerted_known_rare_ids must be a subset of baseline")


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
    """Generate and score seeded random-silence controls using the same evaluator as memory."""
    if repetitions < 1:
        raise ValueError(f"repetitions must be at least 1, got {repetitions}")

    notification_ids = notifications["notification_id"].tolist()
    run_seeds = np.random.default_rng(seed).integers(0, 2**63, size=repetitions)

    reports: list[Report] = []
    for run_seed in run_seeds:
        emitted = random_silence(notification_ids, silenced=silenced, seed=int(run_seed))
        reports.append(
            evaluate(
                events,
                notifications,
                matches,
                emitted,
                known_rare=known_rare,
                overlapping_rare=overlapping_rare,
                valid_hours=valid_hours,
                alarm_hours=alarm_hours,
            )
        )
    return reports


def evaluate_verdict(
    baseline: Report,
    policy: Report,
    random_reports: Sequence[Report],
) -> Verdict:
    """Apply the pre-registered criteria to baseline, memory, and random-silence reports."""
    _validate_report(baseline, label="baseline")
    _validate_against_baseline(baseline, policy, label="policy")
    for idx, run in enumerate(random_reports):
        _validate_against_baseline(baseline, run, label=f"random_reports[{idx}]")

    evaluable = (
        baseline.anomaly_recall.hits >= MIN_ALERTED_ANOMALIES
        and baseline.repetition.hits >= MIN_ALERTED_KNOWN_RARES
    )

    comparison = compare(baseline, policy)
    avoided = baseline.repetition.hits - policy.repetition.hits
    reduction_rate = Rate(hits=avoided, total=baseline.repetition.hits)
    passes_reduction = (
        reduction_rate.total > 0
        and Fraction(reduction_rate.hits, reduction_rate.total) >= _MIN_REDUCTION_FRACTION
    )

    lost_count = len(comparison.lost_anomaly_ids)
    lost_rate = Rate(hits=lost_count, total=baseline.anomaly_recall.hits)
    passes_lost = lost_count <= MAX_LOST_ANOMALIES

    if random_reports:
        rand_lost = np.array(
            [len(compare(baseline, run).lost_anomaly_ids) for run in random_reports],
            dtype=int,
        )
        rand_avoided = np.array(
            [baseline.repetition.hits - run.repetition.hits for run in random_reports],
            dtype=int,
        )
        # With a fixed baseline denominator, more avoided known rares equals higher reduction.
        matched = int(np.sum((rand_avoided >= avoided) & (rand_lost <= lost_count)))
        total_runs = len(random_reports)
        random_matches = Rate(hits=matched, total=total_runs)
        random_rate = Rate(hits=matched + 1, total=total_runs + 1)
        passes_random = (
            reduction_rate.total > 0
            and Fraction(random_rate.hits, random_rate.total) < _MAX_RANDOM_MATCH_FRACTION
        )
        random_points = tuple(
            Point(lost_anomalies=int(lost), avoided_known_rares=int(avoid))
            for lost, avoid in zip(rand_lost.tolist(), rand_avoided.tolist(), strict=True)
        )
    else:
        random_matches = Rate(hits=0, total=0)
        random_rate = Rate(hits=0, total=0)
        passes_random = False
        random_points = ()

    if not evaluable:
        status: VerdictStatus = "not_evaluable"
    elif passes_reduction and passes_lost and passes_random:
        status = "useful"
    else:
        status = "not_useful"

    return Verdict(
        status=status,
        evaluable=evaluable,
        baseline_anomalies=baseline.anomaly_recall,
        baseline_known_rares=baseline.repetition,
        policy_anomaly_recall=policy.anomaly_recall,
        policy_repetition=policy.repetition,
        repetition_reduction=Criterion(passed=passes_reduction, rate=reduction_rate),
        lost_anomalies=Criterion(passed=passes_lost, rate=lost_rate),
        random_control=Criterion(passed=passes_random, rate=random_rate),
        random_matches=random_matches,
        lost_anomaly_ids=comparison.lost_anomaly_ids,
        random_points=random_points,
    )


def _format_rate(rate: Rate) -> str:
    if rate.value is None:
        return f"n/a ({rate.hits}/{rate.total})"
    return f"{rate.value:.1%} ({rate.hits}/{rate.total})"


def _format_fraction_threshold(fraction: Fraction) -> str:
    return f"{float(fraction):.1%} ({fraction.numerator}/{fraction.denominator})"


def _pass_label(passed: bool) -> str:
    return "PASS" if passed else "FAIL"


def format_markdown(
    verdict: Verdict,
    *,
    title: str = "Memory Verdict",
    synthetic: bool = False,
) -> str:
    """Render an English Markdown summary where every percentage carries its ratio."""
    lines = [f"## {title}", ""]
    if synthetic:
        lines.append(
            "> **Synthetic data:** These results come from synthetic data, "
            "not real spacecraft telemetry."
        )
        lines.append("")

    lines.append(f"**Verdict:** {_STATUS_LABELS[verdict.status]}")
    if not verdict.evaluable:
        lines.append(
            f"Detector is not evaluable: baseline must alert at least "
            f"{MIN_ALERTED_ANOMALIES} anomalies (got {verdict.baseline_anomalies.hits}) "
            f"and at least {MIN_ALERTED_KNOWN_RARES} known rare events "
            f"(got {verdict.baseline_known_rares.hits})."
        )

    min_red_text = _format_fraction_threshold(_MIN_REDUCTION_FRACTION)
    max_rand_text = _format_fraction_threshold(_MAX_RANDOM_MATCH_FRACTION)
    anom_ok = verdict.baseline_anomalies.hits >= MIN_ALERTED_ANOMALIES
    rare_ok = verdict.baseline_known_rares.hits >= MIN_ALERTED_KNOWN_RARES

    lines.extend(
        [
            "",
            "| Check | Threshold | Result | Status |",
            "|---|---|---|---|",
            (
                f"| Evaluability: baseline anomalies alerted | >= {MIN_ALERTED_ANOMALIES} "
                f"| {_format_rate(verdict.baseline_anomalies)} | {_pass_label(anom_ok)} |"
            ),
            (
                f"| Evaluability: baseline known rares alerted | >= {MIN_ALERTED_KNOWN_RARES} "
                f"| {_format_rate(verdict.baseline_known_rares)} | {_pass_label(rare_ok)} |"
            ),
            (
                f"| (a) Repetition reduction | >= {min_red_text} "
                f"| {_format_rate(verdict.repetition_reduction.rate)} "
                f"| {_pass_label(verdict.repetition_reduction.passed)} |"
            ),
            (
                f"| (b) Lost anomalies | <= {MAX_LOST_ANOMALIES} anomaly "
                f"| {_format_rate(verdict.lost_anomalies.rate)} "
                f"| {_pass_label(verdict.lost_anomalies.passed)} |"
            ),
            (
                f"| (c) Random silence match rate `(k + 1) / (n + 1)` | < {max_rand_text} "
                f"| {_format_rate(verdict.random_control.rate)} "
                f"| {_pass_label(verdict.random_control.passed)} |"
            ),
            "",
            "### Metrics",
            (
                f"- **Anomaly recall:** baseline {_format_rate(verdict.baseline_anomalies)} -> "
                f"memory {_format_rate(verdict.policy_anomaly_recall)}"
            ),
            (
                f"- **Repetition rate:** baseline {_format_rate(verdict.baseline_known_rares)} -> "
                f"memory {_format_rate(verdict.policy_repetition)}"
            ),
            (
                f"- **Random silences matching or beating memory jointly:** "
                f"{_format_rate(verdict.random_matches)} raw; "
                f"{_format_rate(verdict.random_control.rate)} with `(k + 1) / (n + 1)`"
            ),
        ]
    )

    lost_ids = sorted(verdict.lost_anomaly_ids)
    lost_text = ", ".join(f"`{eid}`" for eid in lost_ids) if lost_ids else "none"
    lines.append(f"- **Lost anomaly IDs:** {lost_text}")
    lines.append("")
    lines.append(
        "Criterion (c) estimates the random match probability as `(k + 1) / (n + 1)`, "
        "counting the observed memory together with the `n` random-silence runs so that "
        "small `n` never produces an exact zero rate."
    )
    return "\n".join(lines) + "\n"


def _triangle_points(cx: float, cy: float, radius: float) -> str:
    top = (cx, cy - radius)
    left = (cx - radius * 0.92, cy + radius * 0.78)
    right = (cx + radius * 0.92, cy + radius * 0.78)
    return f"{top[0]:.1f},{top[1]:.1f} {left[0]:.1f},{left[1]:.1f} {right[0]:.1f},{right[1]:.1f}"


def _diamond_points(cx: float, cy: float, radius: float) -> str:
    pts = [(cx, cy - radius), (cx + radius, cy), (cx, cy + radius), (cx - radius, cy)]
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def _integer_ticks(upper: int, max_ticks: int) -> list[int]:
    step = max(1, math.ceil(upper / max_ticks))
    ticks = list(range(0, upper + 1, step))
    if ticks[-1] != upper:
        ticks.append(upper)
    return ticks


def render_svg(
    verdict: Verdict,
    *,
    title: str = "Operator Memory vs. Random Silence",
    synthetic: bool = False,
) -> str:
    """Render a standalone light/dark-accessible SVG comparing memory to random silence."""
    width, height = 720, 468
    left, right, top, bottom = 78, 32, 76, 118
    plot_width = width - left - right
    plot_height = height - top - bottom
    plot_right = left + plot_width
    plot_bottom = top + plot_height

    mem = verdict.memory_point
    rand_x = [p.lost_anomalies for p in verdict.random_points]
    rand_y = [p.avoided_known_rares for p in verdict.random_points]

    x_max = max([MAX_LOST_ANOMALIES, mem.lost_anomalies, *rand_x, 2])
    y_max = max([mem.avoided_known_rares, verdict.baseline_known_rares.hits, *rand_y, 2])
    x_lo, x_hi = -0.5, x_max + 0.5
    y_lo, y_hi = -0.5, y_max + 0.5

    def sx(value: float) -> float:
        return left + (value - x_lo) / (x_hi - x_lo) * plot_width

    def sy(value: float) -> float:
        return plot_bottom - (value - y_lo) / (y_hi - y_lo) * plot_height

    full_title = title
    if synthetic and "synthetic" not in title.lower():
        full_title = f"{title} (Synthetic data)"
    subtitle = (
        f"Verdict: {_STATUS_LABELS[verdict.status]} | "
        f"(a) {_format_rate(verdict.repetition_reduction.rate)} | "
        f"(b) {verdict.lost_anomalies.rate.hits}/{verdict.lost_anomalies.rate.total} lost | "
        f"(c) {_format_rate(verdict.random_control.rate)}, "
        f"raw {verdict.random_matches.hits}/{verdict.random_matches.total}"
    )

    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" role="img" '
            f'aria-label="{html.escape(full_title, quote=True)}">'
        ),
        "<defs>",
        (
            '<pattern id="match-hatch" width="8" height="8" patternUnits="userSpaceOnUse" '
            'patternTransform="rotate(45)">'
        ),
        '<line x1="0" y1="0" x2="0" y2="8" class="hatch-line"/>',
        "</pattern>",
        "<style>",
        ":root {",
        "  --bg: #ffffff; --plot-bg: #f8fafc; --fg: #0f172a; --muted: #475569;",
        "  --grid: #cbd5e1; --axis: #334155; --thresh: #64748b;",
        "  --miss-fill: rgba(37, 99, 235, 0.25); --miss-stroke: #1d4ed8;",
        "  --match-fill: rgba(217, 119, 6, 0.45); --match-stroke: #b45309;",
        "  --mem-fill: #059669; --mem-stroke: #ffffff; --mem-halo: #064e3b;",
        "  --zone-stroke: #d97706; --hatch: rgba(217, 119, 6, 0.22);",
        "}",
        "@media (prefers-color-scheme: dark) {",
        "  :root {",
        "    --bg: #0d1117; --plot-bg: #161b22; --fg: #f0f6fc; --muted: #9ca3af;",
        "    --grid: #30363d; --axis: #8b949e; --thresh: #94a3b8;",
        "    --miss-fill: rgba(96, 165, 250, 0.30); --miss-stroke: #60a5fa;",
        "    --match-fill: rgba(251, 191, 36, 0.45); --match-stroke: #fbbf24;",
        "    --mem-fill: #34d399; --mem-stroke: #0d1117; --mem-halo: #a7f3d0;",
        "    --zone-stroke: #f59e0b; --hatch: rgba(251, 191, 36, 0.24);",
        "  }",
        "}",
        "text { font-family: system-ui, -apple-system, Segoe UI, sans-serif; fill: var(--fg); }",
        ".title { font-size: 16px; font-weight: 700; }",
        ".subtitle { font-size: 11px; fill: var(--muted); }",
        ".axis-label { font-size: 12.5px; font-weight: 600; }",
        ".tick-label { font-size: 11px; fill: var(--muted); }",
        ".note-label { font-size: 11px; fill: var(--muted); }",
        ".mem-label { font-size: 12px; font-weight: 700; }",
        ".bg { fill: var(--bg); }",
        ".plot-bg { fill: var(--plot-bg); stroke: var(--axis); stroke-width: 1; }",
        ".grid { stroke: var(--grid); stroke-width: 1; }",
        ".thresh { stroke: var(--thresh); stroke-width: 1.4; stroke-dasharray: 6 4; }",
        ".hatch-line { stroke: var(--hatch); stroke-width: 2; }",
        (
            ".match-zone { fill: url(#match-hatch); stroke: var(--zone-stroke); "
            "stroke-width: 1; stroke-dasharray: 3 3; }"
        ),
        ".rand-miss { fill: var(--miss-fill); stroke: var(--miss-stroke); stroke-width: 1.6; }",
        ".rand-match { fill: var(--match-fill); stroke: var(--match-stroke); stroke-width: 1.6; }",
        ".mem-halo { fill: none; stroke: var(--mem-halo); stroke-width: 4; }",
        ".memory { fill: var(--mem-fill); stroke: var(--mem-stroke); stroke-width: 1.8; }",
        "</style>",
        "</defs>",
        f'<rect class="bg" x="0" y="0" width="{width}" height="{height}" rx="8"/>',
        f'<text class="title" x="{left}" y="28">{html.escape(full_title)}</text>',
        f'<text class="subtitle" x="{left}" y="48">{html.escape(subtitle)}</text>',
        f'<rect class="plot-bg" x="{left}" y="{top}" width="{plot_width}" height="{plot_height}"/>',
    ]

    # Grid lines and axis ticks.
    for tick in _integer_ticks(x_max, 8):
        px = sx(tick)
        parts.append(
            f'<line class="grid" x1="{px:.1f}" y1="{top}" x2="{px:.1f}" y2="{plot_bottom}"/>'
        )
        parts.append(
            f'<text class="tick-label" x="{px:.1f}" y="{plot_bottom + 18}" '
            f'text-anchor="middle">{tick}</text>'
        )
    for tick in _integer_ticks(y_max, 6):
        py = sy(tick)
        parts.append(
            f'<line class="grid" x1="{left}" y1="{py:.1f}" x2="{plot_right}" y2="{py:.1f}"/>'
        )
        parts.append(
            f'<text class="tick-label" x="{left - 10}" y="{py + 4:.1f}" '
            f'text-anchor="end">{tick}</text>'
        )

    # Shaded region where random silence matches or beats memory jointly.
    mem_px, mem_py = sx(mem.lost_anomalies), sy(mem.avoided_known_rares)
    zone_w = max(0.0, mem_px - left)
    zone_h = max(0.0, mem_py - top)
    if zone_w > 0 and zone_h > 0:
        parts.append(
            f'<rect class="match-zone" x="{left}" y="{top}" '
            f'width="{zone_w:.1f}" height="{zone_h:.1f}"/>'
        )

    # Reference threshold lines for criteria (a) and (b).
    b_x = sx(MAX_LOST_ANOMALIES)
    parts.append(
        f'<line class="thresh" x1="{b_x:.1f}" y1="{top}" x2="{b_x:.1f}" y2="{plot_bottom}"/>'
    )
    b_label_y = top + 14 if mem_py > plot_bottom - 36 else plot_bottom - 8
    parts.append(
        f'<text class="note-label" x="{b_x + 4:.1f}" y="{b_label_y}">'
        f"(b) &lt;= {MAX_LOST_ANOMALIES} lost</text>"
    )
    if verdict.baseline_known_rares.hits > 0:
        a_target = float(_MIN_REDUCTION_FRACTION * verdict.baseline_known_rares.hits)
        a_y = sy(a_target)
        a_str = f"{a_target:g}"
        parts.append(
            f'<line class="thresh" x1="{left}" y1="{a_y:.1f}" x2="{plot_right}" y2="{a_y:.1f}"/>'
        )
        parts.append(
            f'<text class="note-label" x="{plot_right - 6}" y="{a_y - 5:.1f}" '
            f'text-anchor="end">(a) &gt;= {_format_fraction_threshold(_MIN_REDUCTION_FRACTION)}, '
            f"target {a_str}</text>"
        )

    # Random-silence cloud aggregated by integer coordinates so overlaps stay visible.
    if verdict.random_points:
        coords = np.array(
            [(p.lost_anomalies, p.avoided_known_rares) for p in verdict.random_points],
            dtype=int,
        )
        unique_coords, counts = np.unique(coords, axis=0, return_counts=True)
        max_count = int(counts.max())
        for (lost, avoided), count in zip(unique_coords.tolist(), counts.tolist(), strict=True):
            px, py = sx(lost), sy(avoided)
            radius = 5.0 if max_count == 1 else 4.5 + 7.5 * math.sqrt(count / max_count)
            matches_memory = avoided >= mem.avoided_known_rares and lost <= mem.lost_anomalies
            run_word = "run" if count == 1 else "runs"
            tip = f"Random silence: {lost} lost, {avoided} avoided ({count} {run_word})"
            if matches_memory:
                pts = _triangle_points(px, py, radius * 1.15)
                parts.append(
                    f'<polygon class="rand-match" points="{pts}">'
                    f"<title>{html.escape(tip)}</title></polygon>"
                )
            else:
                parts.append(
                    f'<circle class="rand-miss" cx="{px:.1f}" cy="{py:.1f}" r="{radius:.1f}">'
                    f"<title>{html.escape(tip)}</title></circle>"
                )
    else:
        parts.append(
            f'<text class="note-label" x="{left + plot_width / 2:.1f}" '
            f'y="{top + plot_height / 2:.1f}" text-anchor="middle">'
            "No random silence runs</text>"
        )

    # Memory marker (diamond) drawn on top with a halo so it stays legible over any cloud point.
    mem_pts = _diamond_points(mem_px, mem_py, 9.5)
    mem_tip = f"Memory: {mem.lost_anomalies} lost, {mem.avoided_known_rares} avoided"
    parts.append(f'<polygon class="mem-halo" points="{mem_pts}"/>')
    parts.append(
        f'<polygon class="memory" points="{mem_pts}"><title>{html.escape(mem_tip)}</title></polygon>'
    )
    if mem_px > left + plot_width * 0.72:
        parts.append(
            f'<text class="mem-label" x="{mem_px - 14:.1f}" y="{mem_py + 4:.1f}" '
            f'text-anchor="end">Memory</text>'
        )
    else:
        parts.append(
            f'<text class="mem-label" x="{mem_px + 14:.1f}" y="{mem_py + 4:.1f}" '
            f'text-anchor="start">Memory</text>'
        )

    # Axis names.
    parts.append(
        f'<text class="axis-label" x="{left + plot_width / 2:.1f}" y="{plot_bottom + 42}" '
        f'text-anchor="middle">Lost anomalies (fewer is better)</text>'
    )
    y_mid = top + plot_height / 2
    parts.append(
        f'<text class="axis-label" x="22" y="{y_mid:.1f}" text-anchor="middle" '
        f'transform="rotate(-90 22 {y_mid:.1f})">'
        "Avoided known-rare repetitions (more is better)</text>"
    )

    # Legend strip below the x-axis so it never overlaps plotted points.
    leg_y = plot_bottom + 72
    parts.extend(
        [
            f'<polygon class="memory" points="{_diamond_points(left + 8, leg_y, 7)}"/>',
            f'<text class="note-label" x="{left + 20}" y="{leg_y + 4}">Memory</text>',
            f'<circle class="rand-miss" cx="{left + 104}" cy="{leg_y}" r="5.5"/>',
            f'<text class="note-label" x="{left + 116}" y="{leg_y + 4}">Random (worse)</text>',
            f'<polygon class="rand-match" points="{_triangle_points(left + 238, leg_y, 6.5)}"/>',
            (
                f'<text class="note-label" x="{left + 250}" y="{leg_y + 4}">'
                "Random (matches/beats)</text>"
            ),
            f'<rect class="match-zone" x="{left + 412}" y="{leg_y - 6}" width="14" height="12"/>',
            (
                f'<text class="note-label" x="{left + 432}" y="{leg_y + 4}">'
                "Match zone (size = runs)</text>"
            ),
            (
                f'<text class="subtitle" x="{left}" y="{leg_y + 24}">'
                "Shape and color distinguish groups; larger markers mean more random runs "
                "at the same count.</text>"
            ),
            "</svg>",
        ]
    )
    return "\n".join(parts) + "\n"
