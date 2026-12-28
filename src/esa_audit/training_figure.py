"""Generate the README's training comparison figure from result summary CSVs."""

from __future__ import annotations

import argparse
import csv
import html
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_PAIR = "gap1h-wait6h"
_DETECTOR = "smed"
_STYLE = """<defs>
<pattern id="goal-hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
<line x1="0" y1="0" x2="0" y2="7" class="hatch-line"/></pattern>
<style>
:root { --bg:#fff; --plot:#f8fafc; --fg:#0f172a; --muted:#475569; --grid:#cbd5e1;
  --axis:#334155; --memory:#0369a1; --focus:#7c3aed; --cooldown:#b45309;
  --oracle:#047857; --random:#475569; --goal:rgba(217,119,6,.18); --hatch:rgba(217,119,6,.45); }
@media (prefers-color-scheme: dark) {
  :root { --bg:#0d1117; --plot:#161b22; --fg:#f0f6fc; --muted:#9ca3af; --grid:#30363d;
    --axis:#8b949e; --memory:#38bdf8; --focus:#c4b5fd; --cooldown:#fbbf24;
    --oracle:#34d399; --random:#cbd5e1; --goal:rgba(251,191,36,.14); --hatch:rgba(251,191,36,.55); }
}
text { font-family:system-ui,-apple-system,Segoe UI,sans-serif; fill:var(--fg); }
.title { font-size:15px; font-weight:700; } .panel-title { font-size:13px; font-weight:700; }
.sub,.tick,.note,.legend { font-size:9.5px; fill:var(--muted); }
.axis-label { font-size:9.5px; font-weight:600; }
.point-label { font-size:9.5px; font-weight:700; paint-order:stroke; stroke:var(--plot);
  stroke-width:3px; stroke-linejoin:round; }
.count-label { font-size:9.5px; fill:var(--fg); }
.bg { fill:var(--bg); } .plot { fill:var(--plot); stroke:var(--axis); stroke-width:1; }
.grid { stroke:var(--grid); stroke-width:1; } .axis { stroke:var(--axis); stroke-width:1; }
.goal { fill:var(--goal); stroke:var(--cooldown); stroke-width:1; stroke-dasharray:3 2; }
.hatch-line { stroke:var(--hatch); stroke-width:1.5; }
.memory { fill:var(--memory); stroke:var(--fg); stroke-width:1.1; }
.focus { fill:var(--focus); stroke:var(--fg); stroke-width:1.1; }
.cooldown { fill:var(--cooldown); stroke:var(--fg); stroke-width:1.1; }
.oracle { fill:var(--oracle); stroke:var(--fg); stroke-width:1.1; }
.random { fill:none; stroke:var(--random); stroke-width:1.8; stroke-linecap:round; }
.goal-boundary { stroke:var(--cooldown); stroke-width:1.2; stroke-dasharray:4 3; }
</style></defs>"""


@dataclass(frozen=True)
class FigurePoint:
    name: str
    kind: str
    avoided: float
    lost: float
    repeat_total: int
    fault_total: int
    silenced: int
    random_avoided: float
    random_lost: float


@dataclass(frozen=True)
class TrainingPanel:
    mission: str
    repeat_total: int
    fault_total: int
    notifications: int
    valid_hours: float
    points: tuple[FigurePoint, ...]


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def _one_row(path: Path, *, policy: str, run: str | None = None) -> dict[str, str]:
    matching = [
        row
        for row in _read_rows(path)
        if row["policy"] == policy
        and row["detector"] == _DETECTOR
        and row["pair"] == _PAIR
        and (run is None or row.get("run", "") == run)
    ]
    if len(matching) != 1:
        raise ValueError(
            f"Expected one {policy!r} SMED row for {_PAIR} in {path.name}, found {len(matching)}"
        )
    return matching[0]


def _integer(row: dict[str, str], column: str, path: Path) -> int:
    value = float(row[column])
    if not value.is_integer():
        raise ValueError(f"Expected an integer in {path.name}:{column}, found {row[column]!r}")
    return int(value)


def _policy_point(
    path: Path,
    *,
    policy: str,
    name: str,
    kind: str,
    run: str | None = None,
) -> FigurePoint:
    row = _one_row(path, policy=policy, run=run)
    repeat_total = _integer(row, "baseline_known_rares", path)
    fault_total = _integer(row, "alerted_anomalies", path)
    return FigurePoint(
        name=name,
        kind=kind,
        avoided=repeat_total - _integer(row, "alerted_known_rares", path),
        lost=_integer(row, "lost_anomalies", path),
        repeat_total=repeat_total,
        fault_total=fault_total,
        silenced=_integer(row, "silenced_notifications", path),
        random_avoided=float(row["random_mean_avoided"]),
        random_lost=float(row["random_mean_lost"]),
    )


def _random_point(source: FigurePoint) -> FigurePoint:
    return FigurePoint(
        name=f"Random mean ({source.name})",
        kind="random",
        avoided=source.random_avoided,
        lost=source.random_lost,
        repeat_total=source.repeat_total,
        fault_total=source.fault_total,
        silenced=source.silenced,
        random_avoided=source.random_avoided,
        random_lost=source.random_lost,
    )


def _panel(
    results_dir: Path,
    *,
    mission: str,
    repeat_total: int,
    baseline_run: str | None,
    a_run: str | None,
    f_run: str | None,
) -> TrainingPanel:
    if mission == "Mission1":
        base_path = results_dir / "entrenamiento-resumen.csv"
        a_path = base_path
        f_path = results_dir / "descriptor-v2-resumen.csv"
        control_path = base_path
    else:
        base_path = results_dir / "mission2-resumen.csv"
        a_path = base_path
        f_path = base_path
        control_path = base_path

    baseline = _one_row(base_path, policy="always_emit", run=baseline_run)
    notifications = _integer(baseline, "notifications", base_path)
    valid_hours = float(baseline["valid_hours"])
    fault_total = _integer(baseline, "alerted_anomalies", base_path)
    a = _policy_point(
        a_path,
        policy="history+learning+contrast",
        name="A",
        kind="memory",
        run=a_run,
    )
    focus = _policy_point(
        f_path,
        policy="history+learning+contrast",
        name="F",
        kind="focus",
        run=f_run,
    )
    cooldown = _policy_point(
        control_path,
        policy="cooldown_1d",
        name="1d",
        kind="cooldown",
        run=baseline_run,
    )
    oracle = _policy_point(
        control_path,
        policy="perfect_class",
        name="True class",
        kind="oracle",
        run=baseline_run,
    )
    points = (a, focus, cooldown, oracle)
    if any(point.repeat_total != repeat_total for point in points):
        raise ValueError(f"Unexpected repeated-alert denominator for {mission}")
    if any(point.fault_total != fault_total for point in points):
        raise ValueError(f"Fault-alert denominator differs across {mission} policies")
    return TrainingPanel(
        mission=mission,
        repeat_total=repeat_total,
        fault_total=fault_total,
        notifications=notifications,
        valid_hours=valid_hours,
        points=tuple(
            point
            for policy_point in points
            for point in (policy_point, _random_point(policy_point))
        ),
    )


def load_training_panels(results_dir: Path) -> tuple[TrainingPanel, TrainingPanel]:
    """Load the preregistered SMED 1 h / 6 h training comparison from summary CSVs."""
    mission1 = _panel(
        results_dir,
        mission="Mission1",
        repeat_total=25,
        baseline_run=None,
        a_run=None,
        f_run=None,
    )
    mission2 = _panel(
        results_dir,
        mission="Mission2",
        repeat_total=183,
        baseline_run="m2-a-transferida",
        a_run="m2-a-transferida",
        f_run="m2-f-transferida",
    )
    return mission1, mission2


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _label(point: FigurePoint) -> str:
    if point.kind == "random":
        method = point.name.removeprefix("Random mean (").removesuffix(")")
        return f"R-{method.replace('True class', 'Class')}"
    return point.name


def _count_label(point: FigurePoint) -> str:
    first = _number(point.avoided) if point.kind == "random" else str(int(point.avoided))
    second = _number(point.lost) if point.kind == "random" else str(int(point.lost))
    names = {
        "memory": "A (all channels)",
        "focus": "F (outlier channels)",
        "cooldown": "1d cooldown",
        "oracle": "True class",
    }
    name = f"{_label(point)} mean" if point.kind == "random" else names[point.kind]
    return f"{name} {first}/{point.repeat_total}, {second}/{point.fault_total}"


def _marker(point: FigurePoint, x: float, y: float) -> str:
    cls = point.kind
    if cls == "memory":
        return f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="4.2"/>'
    if cls == "focus":
        return f'<polygon class="{cls}" points="{x:.1f},{y - 4.8:.1f} {x - 4.5:.1f},{y + 3.7:.1f} {x + 4.5:.1f},{y + 3.7:.1f}"/>'
    if cls == "cooldown":
        return f'<rect class="{cls}" x="{x - 3.8:.1f}" y="{y - 3.8:.1f}" width="7.6" height="7.6"/>'
    if cls == "oracle":
        return f'<polygon class="{cls}" points="{x:.1f},{y - 4.8:.1f} {x + 4.8:.1f},{y:.1f} {x:.1f},{y + 4.8:.1f} {x - 4.8:.1f},{y:.1f}"/>'
    return f'<path class="random" d="M{x - 4:.1f},{y:.1f} h8 M{x:.1f},{y - 4:.1f} v8"/>'


def _place_labels(
    points: Iterable[tuple[FigurePoint, float, float]],
    left: float,
    right: float,
    top: float,
    bottom: float,
) -> list[str]:
    placed: list[tuple[float, float, float, float]] = []
    result: list[str] = []
    offsets = (
        (8, -7, "start"),
        (8, 13, "start"),
        (-8, -7, "end"),
        (-8, 13, "end"),
        (0, -12, "middle"),
        (0, 16, "middle"),
    )
    for point, x, y in points:
        text = _label(point)
        width = len(text) * 5.0
        candidates = []
        for dx, dy, anchor in offsets:
            if anchor == "end":
                tx = min(right - 2, max(left + width + 2, x + dx))
            elif anchor == "middle":
                tx = min(right - width / 2 - 2, max(left + width / 2 + 2, x + dx))
            else:
                tx = min(right - width - 2, max(left + 2, x + dx))
            baseline = min(bottom - 2, max(top + 9, y + dy))
            x0 = tx - width if anchor == "end" else tx if anchor == "start" else tx - width / 2
            box = (x0, baseline - 9, x0 + width, baseline + 2)
            collisions = sum(
                max(0.0, min(box[2], other[2]) - max(box[0], other[0]))
                * max(0.0, min(box[3], other[3]) - max(box[1], other[1]))
                for other in placed
            )
            candidates.append((collisions, abs(dx) + abs(dy), tx, baseline, anchor, box))
        collisions, _, tx, baseline, anchor, box = min(candidates)
        placed.append(box)
        result.append(
            f'<text class="point-label" x="{tx:.1f}" y="{baseline:.1f}" text-anchor="{anchor}">{html.escape(text)}</text>'
        )
    return result


def _panel_svg(panel: TrainingPanel, top: int) -> str:
    left, right = 55.0, 380.0
    plot_top, plot_bottom = top + 48.0, top + 194.0
    plot_width, plot_height, y_max = right - left, plot_bottom - plot_top, 50.0
    x_scale = lambda value: left + value / panel.repeat_total * plot_width
    y_scale = lambda value: plot_bottom - value / y_max * plot_height
    max_fault_loss = 100 / panel.fault_total
    goal_x, goal_y = x_scale(panel.repeat_total / 2), y_scale(max_fault_loss)
    body = [
        f'<text class="panel-title" x="18" y="{top + 17}">{panel.mission}</text>',
        f'<text class="sub" x="18" y="{top + 33}">SMED · 1 h gap · 6 h wait</text>',
        f'<rect class="plot" x="{left}" y="{plot_top}" width="{plot_width}" height="{plot_height}"/>',
        f'<rect class="goal" x="{goal_x:.1f}" y="{goal_y:.1f}" width="{right - goal_x:.1f}" height="{plot_bottom - goal_y:.1f}"/>',
    ]
    for tick in (0, 25, 50, 75, 100):
        x = left + tick / 100 * plot_width
        body.extend(
            (
                f'<line class="grid" x1="{x:.1f}" y1="{plot_top}" x2="{x:.1f}" y2="{plot_bottom}"/>',
                f'<text class="tick" x="{x:.1f}" y="{plot_bottom + 13:.1f}" text-anchor="middle">{tick}%</text>',
            )
        )
    for tick in (0, 10, 20, 30, 40, 50):
        y = plot_bottom - tick / y_max * plot_height
        body.extend(
            (
                f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}"/>',
                f'<text class="tick" x="{left - 6:.1f}" y="{y + 3:.1f}" text-anchor="end">{tick}%</text>',
            )
        )
    body.extend(
        (
            f'<line class="goal-boundary" x1="{goal_x:.1f}" y1="{plot_top}" x2="{goal_x:.1f}" y2="{plot_bottom}"/>',
            f'<line class="goal-boundary" x1="{left}" y1="{goal_y:.1f}" x2="{right}" y2="{goal_y:.1f}"/>',
            f'<text class="axis-label" x="{(left + right) / 2:.1f}" y="{plot_bottom + 29:.1f}" text-anchor="middle">Known-rare repetitions avoided (%)</text>',
            f'<text class="axis-label" x="12" y="{(plot_top + plot_bottom) / 2:.1f}" text-anchor="middle" transform="rotate(-90 12 {(plot_top + plot_bottom) / 2:.1f})">Faults lost (%)</text>',
        )
    )
    coordinates: list[tuple[FigurePoint, float, float]] = []
    for point in panel.points:
        x_value = point.avoided / point.repeat_total * 100
        y_value = point.lost / point.fault_total * 100
        x, y = left + x_value / 100 * plot_width, plot_bottom - y_value / y_max * plot_height
        coordinates.append((point, x, y))
        title = html.escape(
            f"{point.name}: {point.avoided:g}/{point.repeat_total} avoided, "
            f"{point.lost:g}/{point.fault_total} faults lost; {point.silenced} alerts silenced",
            quote=False,
        )
        body.append(
            f'<g aria-label="{html.escape(point.name, quote=True)}">'
            f"{_marker(point, x, y)}<title>{title}</title></g>"
        )
    body.extend(_place_labels(coordinates, left, right, plot_top, plot_bottom))
    every_days = panel.valid_hours / panel.notifications / 24
    body.append(
        f'<text class="note" x="18" y="{top + 245}">Baseline: {panel.notifications:,} alerts in '
        f"{panel.valid_hours:,.0f} valid hours (1 every {every_days:.1f} days)</text>"
    )
    for index in range(4):
        y = top + 270 + index * 13
        for column, point in enumerate(panel.points[index * 2 : index * 2 + 2]):
            x = 22.0 if column == 0 else 203.0
            body.append(_marker(point, x, y - 2))
            body.append(
                f'<text class="count-label" x="{x + 9:.1f}" y="{y + 1:.1f}">'
                f"{html.escape(_count_label(point))}</text>"
            )
    return "\n".join(body)


def render_training_figure(panels: tuple[TrainingPanel, TrainingPanel]) -> str:
    """Render the two-mission training comparison as a responsive light/dark SVG."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 390 735" width="100%" '
        'height="auto" role="img" aria-label="Training comparison: repeated alerts avoided '
        "versus fault alerts lost, for Mission1 and Mission2. The hatched target is at least "
        'half of known-rare repetitions avoided and no more than one fault lost.">'
        f'{_STYLE}<rect class="bg" x="0" y="0" width="390" height="735"/>'
        '<text class="title" x="18" y="22">Training: fewer repeated alerts, faults kept visible</text>'
        f"{_panel_svg(panels[0], 32)}{_panel_svg(panels[1], 362)}"
        '<g class="legend">'
        '<text x="20" y="700">R = random mean at the same silence count as its method.</text>'
        '<rect class="goal" x="20" y="713" width="13" height="9"/>'
        '<text x="39" y="721">Hatched target: at least 50% avoided and at most 1 fault lost</text>'
        "</g></svg>\n"
    )


def write_training_figure(results_dir: Path, output_path: Path) -> None:
    """Generate and write the README comparison SVG using the result summary CSVs."""
    output_path.write_text(
        render_training_figure(load_training_panels(results_dir)),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=Path("docs") / "resultados",
        help="Directory containing the three result summary CSV files.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("docs") / "resultados" / "figura-principal.svg",
        help="Output SVG path.",
    )
    args = parser.parse_args()
    write_training_figure(args.results_dir, args.out)


if __name__ == "__main__":
    main()
