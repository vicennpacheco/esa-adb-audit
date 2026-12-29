"""Generate the README training comparison figure from result summary CSVs."""

from __future__ import annotations

import argparse
import csv
import html
from dataclasses import dataclass
from pathlib import Path

_PAIR = "gap1h-wait6h"
_DETECTOR = "smed"
_STYLE = """<defs><pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="7" class="hatch-line"/></pattern><style>
:root { --bg:#fff; --plot:#f8fafc; --fg:#0f172a; --muted:#475569; --grid:#cbd5e1; --memory:#0369a1; --focus:#7c3aed; --cooldown:#b45309; --oracle:#047857; --random:#475569; --goal:rgba(217,119,6,.18); --hatch-color:rgba(217,119,6,.45); }
@media (prefers-color-scheme: dark) { :root { --bg:#0d1117; --plot:#161b22; --fg:#f0f6fc; --muted:#9ca3af; --grid:#30363d; --memory:#38bdf8; --focus:#c4b5fd; --cooldown:#fbbf24; --oracle:#34d399; --random:#cbd5e1; --goal:rgba(251,191,36,.14); --hatch-color:rgba(251,191,36,.55); } }
text { font-family:system-ui,-apple-system,Segoe UI,sans-serif; fill:var(--fg); }
.title { font-size:15px; font-weight:700; } .panel-title { font-size:13px; font-weight:700; }
.tick,.note { font-size:9px; fill:var(--muted); } .axis-label { font-size:9px; font-weight:600; }
.point-label { font-size:9px; font-weight:700; paint-order:stroke; stroke:var(--plot); stroke-width:3px; }
.key-label { font-size:8.5px; } .bg { fill:var(--bg); } .plot { fill:var(--plot); stroke:var(--muted); }
.grid { stroke:var(--grid); } .goal { fill:var(--goal); stroke:var(--cooldown); stroke-dasharray:3 2; }
.hatch-line { stroke:var(--hatch-color); stroke-width:1.5; }
.memory { fill:var(--memory); } .focus { fill:var(--focus); } .cooldown { fill:var(--cooldown); }
.oracle { fill:var(--oracle); } .memory,.focus,.cooldown,.oracle { stroke:var(--fg); stroke-width:1; }
.random { stroke:var(--random); stroke-width:1.8; stroke-linecap:round; }
.comparison { stroke:var(--muted); stroke-width:.8; opacity:.7; } .goal-line { stroke:var(--cooldown); stroke-dasharray:4 3; }
</style></defs>"""

LEFT, RIGHT = 50, 350
PLOT_TOP, PLOT_BOTTOM = 42, 188
MAX_LOST = 0.5  # The vertical axis stops at 50% of faults lost.


@dataclass(frozen=True)
class FigurePoint:
    name: str
    kind: str
    avoided: float
    lost: float
    repeat_total: int
    fault_total: int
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


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def _row(path: Path, policy: str, run: str | None = None) -> dict[str, str]:
    matches = [
        row
        for row in _rows(path)
        if row["policy"] == policy
        and row["detector"] == _DETECTOR
        and row["pair"] == _PAIR
        and (run is None or row.get("run", "") == run)
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one {policy!r} SMED row in {path.name}, found {len(matches)}")
    return matches[0]


def _integer(row: dict[str, str], column: str, path: Path) -> int:
    value = float(row[column])
    if not value.is_integer():
        raise ValueError(f"Expected integer {column} in {path.name}, got {row[column]!r}")
    return int(value)


def _point(path: Path, policy: str, name: str, kind: str, run: str | None) -> FigurePoint:
    row = _row(path, policy, run)
    repeats = _integer(row, "baseline_known_rares", path)
    return FigurePoint(
        name,
        kind,
        repeats - _integer(row, "alerted_known_rares", path),
        _integer(row, "lost_anomalies", path),
        repeats,
        _integer(row, "alerted_anomalies", path),
        float(row["random_mean_avoided"]),
        float(row["random_mean_lost"]),
    )


def _random(source: FigurePoint) -> FigurePoint:
    return FigurePoint(
        f"Random mean ({source.name})",
        "random",
        source.random_avoided,
        source.random_lost,
        source.repeat_total,
        source.fault_total,
        source.random_avoided,
        source.random_lost,
    )


def _panel(
    results: Path, mission: str, repeats: int, run: str | None, focus_run: str | None
) -> TrainingPanel:
    if mission == "Mission1":
        base = results / "entrenamiento-resumen.csv"
        focus_path = results / "descriptor-v2-resumen.csv"
    else:
        base = focus_path = results / "mission2-resumen.csv"
    baseline = _row(base, "always_emit", run)
    fault_total = _integer(baseline, "alerted_anomalies", base)
    points = (
        _point(base, "history+learning+contrast", "A", "memory", run),
        _point(focus_path, "history+learning+contrast", "F", "focus", focus_run),
        _point(base, "cooldown_1d", "1d", "cooldown", run),
        _point(base, "perfect_class", "True class", "oracle", run),
    )
    if any(p.repeat_total != repeats or p.fault_total != fault_total for p in points):
        raise ValueError(f"Unexpected event denominators in {mission}")
    return TrainingPanel(
        mission,
        repeats,
        fault_total,
        _integer(baseline, "notifications", base),
        float(baseline["valid_hours"]),
        (*points, _random(points[0]), _random(points[1])),
    )


def load_training_panels(results_dir: Path) -> tuple[TrainingPanel, TrainingPanel]:
    """Load the SMED 1 h gap / 6 h wait training comparisons."""
    return (
        _panel(results_dir, "Mission1", 25, None, None),
        _panel(results_dir, "Mission2", 183, "m2-a-transferida", "m2-f-transferida"),
    )


def _place(avoided: float, lost: float, top: int) -> tuple[float, float]:
    """Turn two fractions into a position. Points, ticks and goal must all use this scale."""
    x = LEFT + avoided * (RIGHT - LEFT)
    y = top + PLOT_BOTTOM - lost / MAX_LOST * (PLOT_BOTTOM - PLOT_TOP)
    return x, y


def _xy(point: FigurePoint, panel: TrainingPanel, top: int) -> tuple[float, float]:
    return _place(point.avoided / panel.repeat_total, point.lost / panel.fault_total, top)


def _marker(point: FigurePoint, x: float, y: float, size: float = 1) -> str:
    kind = point.kind
    if kind == "memory":
        return f'<circle class="memory" cx="{x:.1f}" cy="{y:.1f}" r="{4 * size:.1f}"/>'
    if kind == "focus":
        return f'<path class="focus" d="M{x:.1f},{y - 4 * size:.1f} l{-4 * size:.1f},{8 * size:.1f} h{8 * size:.1f} z"/>'
    if kind == "cooldown":
        return f'<rect class="cooldown" x="{x - 3 * size:.1f}" y="{y - 3 * size:.1f}" width="{6 * size:.1f}" height="{6 * size:.1f}"/>'
    if kind == "oracle":
        return f'<path class="oracle" d="M{x:.1f},{y - 4 * size:.1f} l{4 * size:.1f},{4 * size:.1f} l{-4 * size:.1f},{4 * size:.1f} l{-4 * size:.1f},{-4 * size:.1f} z"/>'
    return f'<path class="random" d="M{x - 3 * size:.1f},{y:.1f} h{6 * size:.1f} M{x:.1f},{y - 3 * size:.1f} v{6 * size:.1f}"/>'


def _point_label(point: FigurePoint, x: float, y: float, mission: str) -> str:
    offsets = {
        "A": (6, -8, "start"),
        "F": (6, -8, "start"),
        "1d": (6, -5, "start"),
        "True class": (-6, -8, "end"),
        "Random mean (A)": (-6, 3, "end"),
        "Random mean (F)": (0, -7, "middle"),
    }
    if mission == "Mission2":
        offsets |= {
            "A": (0, -8, "middle"),
            "Random mean (A)": (6, -4, "start"),
            "Random mean (F)": (7, 9, "start"),
        }
    dx, dy, anchor = offsets[point.name]
    label = {"Random mean (A)": "R-A", "Random mean (F)": "R-F"}.get(point.name, point.name)
    return (
        f'<text class="point-label" x="{x + dx:.1f}" y="{y + dy:.1f}" '
        f'text-anchor="{anchor}">{html.escape(label)}</text>'
    )


def _panel_svg(panel: TrainingPanel, top: int) -> str:
    left, right, plot_top, plot_bottom = LEFT, RIGHT, top + PLOT_TOP, top + PLOT_BOTTOM
    goal_x, goal_y = _place(0.5, 1 / panel.fault_total, top)
    parts = [
        f'<text class="panel-title" x="18" y="{top + 17}">{panel.mission}</text>',
        f'<text class="note" x="18" y="{top + 32}">SMED · 1 h gap · 6 h wait</text>',
        f'<rect class="plot" x="{left}" y="{plot_top}" width="{right - left}" height="{plot_bottom - plot_top}"/>',
        f'<rect class="goal" x="{goal_x}" y="{goal_y:.1f}" width="{right - goal_x}" height="{plot_bottom - goal_y:.1f}"/>',
    ]
    for tick in (0, 25, 50, 75, 100):
        x, _ = _place(tick / 100, 0, top)
        parts.extend(
            (
                f'<line class="grid" x1="{x}" y1="{plot_top}" x2="{x}" y2="{plot_bottom}"/>',
                f'<text class="tick" x="{x}" y="{plot_bottom + 12}" text-anchor="middle">{tick}%</text>',
            )
        )
    for tick in (0, 10, 20, 30, 40, 50):
        _, y = _place(0, tick / 100, top)
        parts.extend(
            (
                f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}"/>',
                f'<text class="tick" x="{left - 5}" y="{y + 3:.1f}" text-anchor="end">{tick}%</text>',
            )
        )
    parts.extend(
        (
            f'<line class="goal-line" x1="{goal_x}" y1="{plot_top}" x2="{goal_x}" y2="{plot_bottom}"/>',
            f'<line class="goal-line" x1="{left}" y1="{goal_y:.1f}" x2="{right}" y2="{goal_y:.1f}"/>',
            f'<text class="axis-label" x="{(left + right) / 2}" y="{plot_bottom + 27}" text-anchor="middle">Repeated alerts avoided (%)</text>',
            f'<text class="axis-label" x="10" y="{(plot_top + plot_bottom) / 2}" text-anchor="middle" transform="rotate(-90 10 {(plot_top + plot_bottom) / 2})">Faults lost (%)</text>',
        )
    )
    points = panel.points
    coords = {p.name: _xy(p, panel, top) for p in points}
    for name in ("A", "F"):
        a = coords[name]
        r = coords[f"Random mean ({name})"]
        parts.append(
            f'<line class="comparison" x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{r[0]:.1f}" y2="{r[1]:.1f}"/>'
        )
    for point in points:
        if point.kind == "random" and point.name.endswith(("1d)", "class)")):
            continue
        x, y = coords[point.name]
        title = html.escape(
            f"{point.name}: {point.avoided:g}/{point.repeat_total} avoided, "
            f"{point.lost:g}/{point.fault_total} faults lost",
            quote=False,
        )
        parts.append(
            f'<g aria-label="{html.escape(point.name, quote=True)}">'
            f"{_marker(point, x, y)}<title>{title}</title></g>"
        )
        parts.append(_point_label(point, x, y, panel.mission))
    days = panel.valid_hours / panel.notifications / 24
    parts.append(
        f'<text class="note" x="18" y="{top + 230}">Baseline: {panel.notifications:,} alerts / '
        f"{panel.valid_hours:,.0f} valid hours; 1 every {days:.1f} days</text>"
    )
    key_points = (points[0], points[4], points[1], points[5], points[2], points[3])
    for index, point in enumerate(key_points):
        col, row = index % 2, index // 2
        x, y = 24 + col * 183, top + 250 + row * 14
        parts.append(_marker(point, x, y - 3, 0.7))
        name = {
            "A": "A",
            "F": "F (outlier channels)",
            "1d": "1d cooldown",
            "True class": "True class",
            "Random mean (A)": f"R-A mean {_fmt(point.random_avoided)}/{point.repeat_total}, {_fmt(point.random_lost)}/{point.fault_total}",
            "Random mean (F)": f"R-F mean {_fmt(point.random_avoided)}/{point.repeat_total}, {_fmt(point.random_lost)}/{point.fault_total}",
        }[point.name]
        if point.kind != "random":
            name += f" {point.avoided:g}/{point.repeat_total}, {point.lost:g}/{point.fault_total}"
        parts.append(f'<text class="key-label" x="{x + 8}" y="{y}">{html.escape(name)}</text>')
    return "\n".join(parts)


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def render_training_figure(panels: tuple[TrainingPanel, TrainingPanel]) -> str:
    """Render the accessible two-panel training comparison."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 390 632" width="100%" '
        'height="auto" role="img" aria-label="Training results: neither memory reaches the goal '
        'of avoiding at least half of known-rare repetitions while losing no more than one fault.">'
        f'{_STYLE}<rect class="bg" width="390" height="632"/>'
        '<text class="title" x="18" y="22">Training: neither memory reaches the goal</text>'
        f"{_panel_svg(panels[0], 32)}{_panel_svg(panels[1], 322)}"
        '<rect class="goal" x="20" y="610" width="12" height="9"/>'
        '<text class="note" x="39" y="619">Goal: at least 50% avoided; at most 1 fault lost</text>'
        "</svg>\n"
    )


def write_training_figure(results_dir: Path, output_path: Path) -> None:
    """Generate and write the README SVG from the summary CSVs."""
    output_path.write_text(
        render_training_figure(load_training_panels(results_dir)),
        encoding="utf-8",
        newline="\n",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=Path("docs") / "resultados")
    parser.add_argument(
        "--out", type=Path, default=Path("docs") / "resultados" / "figura-principal.svg"
    )
    args = parser.parse_args()
    write_training_figure(args.results_dir, args.out)


if __name__ == "__main__":
    main()
