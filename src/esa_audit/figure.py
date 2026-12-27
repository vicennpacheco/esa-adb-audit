"""Hand-written SVG plot comparing operator memory against random silence."""

from __future__ import annotations

import html
import math

import numpy as np

from esa_audit.verdict import (
    MAX_LOST_ANOMALIES,
    MIN_REPETITION_REDUCTION,
    STATUS_LABELS,
    Verdict,
    format_rate,
)

_STYLE = """<defs>
<pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
<line x1="0" y1="0" x2="0" y2="8" class="hl"/></pattern>
<style>
:root { --bg:#fff; --plot:#f8fafc; --fg:#0f172a; --muted:#475569; --grid:#cbd5e1; --axis:#334155;
  --miss-f:rgba(37,99,235,.22); --miss-s:#1d4ed8; --match-f:rgba(217,119,6,.36); --match-s:#b45309;
  --mem-f:#059669; --mem-s:#fff; --halo:#064e3b; --zone:#d97706; --hatch:rgba(217,119,6,.22); }
@media (prefers-color-scheme: dark) {
  :root { --bg:#0d1117; --plot:#161b22; --fg:#f0f6fc; --muted:#9ca3af; --grid:#30363d; --axis:#8b949e;
    --miss-f:rgba(96,165,250,.28); --miss-s:#60a5fa; --match-f:rgba(251,191,36,.36); --match-s:#fbbf24;
    --mem-f:#34d399; --mem-s:#0d1117; --halo:#a7f3d0; --zone:#f59e0b; --hatch:rgba(251,191,36,.24); } }
text { font-family:system-ui,-apple-system,Segoe UI,sans-serif; fill:var(--fg); }
.title { font-size:15.5px; font-weight:700; } .sub,.tick,.note { font-size:11px; fill:var(--muted); }
.axis-lbl { font-size:12px; font-weight:600; }
.mem-lbl,.cnt { font-weight:700; paint-order:stroke; stroke:var(--plot); stroke-width:3.5px; stroke-linejoin:round; }
.mem-lbl { font-size:12px; } .cnt { font-size:10px; }
.bg { fill:var(--bg); } .plot { fill:var(--plot); stroke:var(--axis); stroke-width:1; }
.grid { stroke:var(--grid); stroke-width:1; } .hl { stroke:var(--hatch); stroke-width:2; }
.thresh { stroke:var(--muted); stroke-width:1.4; stroke-dasharray:6 4; }
.zone { fill:url(#hatch); stroke:var(--zone); stroke-width:1; stroke-dasharray:3 3; }
.miss { fill:var(--miss-f); stroke:var(--miss-s); stroke-width:1.6; }
.match { fill:var(--match-f); stroke:var(--match-s); stroke-width:1.6; }
.halo { fill:none; stroke:var(--halo); stroke-width:4; }
.mem { fill:var(--mem-f); stroke:var(--mem-s); stroke-width:1.8; }
</style></defs>"""


def _tri(cx: float, cy: float, r: float) -> str:
    return f"{cx:.1f},{cy - r:.1f} {cx - r * 0.95:.1f},{cy + r * 0.8:.1f} {cx + r * 0.95:.1f},{cy + r * 0.8:.1f}"


def _dia(cx: float, cy: float, r: float) -> str:
    return (
        f"{cx:.1f},{cy - r:.1f} {cx + r:.1f},{cy:.1f} {cx:.1f},{cy + r:.1f} {cx - r:.1f},{cy:.1f}"
    )


def render_svg(
    verdict: Verdict, *, title: str = "Operator Memory vs. Random Silence", synthetic: bool = False
) -> str:
    """Render a light/dark-accessible SVG comparing memory to random silence."""
    w, h, left, top, pw, ph, pad = 720, 470, 74, 80, 548, 272, 24
    pr, pb = left + pw, top + ph
    mem_x, mem_y = verdict.memory_point
    base_r = verdict.baseline.repetition.hits
    x_max = max(MAX_LOST_ANOMALIES, mem_x, 2, *(x for x, _ in verdict.random_points))
    y_max = max(mem_y, base_r, 2, *(y for _, y in verdict.random_points))
    sx = lambda v: left + pad + v / x_max * (pw - 2 * pad)
    sy = lambda v: pb - pad - v / y_max * (ph - 2 * pad)

    heading = (
        title if not synthetic or "synthetic" in title.lower() else f"{title} (Synthetic data)"
    )
    sub = (
        f"Verdict: {STATUS_LABELS[verdict.status]} | (a) {format_rate(verdict.repetition_reduction.rate)} | "
        f"(b) {verdict.lost_anomalies.rate.hits}/{verdict.lost_anomalies.rate.total} lost | "
        f"(c) {format_rate(verdict.random_control.rate)}, raw {verdict.random_matches.hits}/{verdict.random_matches.total}"
    )

    body = [
        f'<line class="grid" x1="{sx(t):.1f}" y1="{top}" x2="{sx(t):.1f}" y2="{pb}"/>\n'
        f'<text class="tick" x="{sx(t):.1f}" y="{pb + 18}" text-anchor="middle">{t}</text>'
        for t in range(0, x_max + 1, max(1, math.ceil(x_max / 10)))
    ] + [
        f'<line class="grid" x1="{left}" y1="{sy(t):.1f}" x2="{pr}" y2="{sy(t):.1f}"/>\n'
        f'<text class="tick" x="{left - 10}" y="{sy(t) + 4:.1f}" text-anchor="end">{t}</text>'
        for t in range(0, y_max + 1, max(1, math.ceil(y_max / 7)))
    ]

    mpx, mpy = sx(mem_x), sy(mem_y)
    body.append(
        f'<rect class="zone" x="{left}" y="{top}" width="{mpx - left:.1f}" height="{mpy - top:.1f}"/>'
    )

    # Threshold labels sit outside the plot box so they never overlap data points.
    bx = sx(MAX_LOST_ANOMALIES)
    b_anc = "middle" if bx > left + 48 else "start"
    body.append(
        f'<line class="thresh" x1="{bx:.1f}" y1="{top}" x2="{bx:.1f}" y2="{pb}"/>\n'
        f'<text class="note" x="{bx:.1f}" y="{top - 7}" text-anchor="{b_anc}">(b) &lt;= {MAX_LOST_ANOMALIES} lost</text>'
    )
    if base_r > 0:
        target = MIN_REPETITION_REDUCTION * base_r
        ay = sy(target)
        body.append(
            f'<line class="thresh" x1="{left}" y1="{ay:.1f}" x2="{pr}" y2="{ay:.1f}"/>\n'
            f'<text class="note" x="{pr + 6}" y="{ay - 2:.1f}">(a) &gt;= 50%</text>\n'
            f'<text class="note" x="{pr + 6}" y="{ay + 11:.1f}">(1/2, {target:g})</text>'
        )

    if verdict.random_points:
        xy, counts = np.unique(np.array(verdict.random_points, int), axis=0, return_counts=True)
        max_c = int(counts.max())
        for (lost, avoided), cnt in zip(xy.tolist(), counts.tolist(), strict=True):
            px, py = sx(lost), sy(avoided)
            r = 8.0 if max_c == 1 else 7.0 + 7.0 * math.sqrt(cnt / max_c)
            match = avoided >= mem_y and lost <= mem_x
            tip = html.escape(
                f"Random silence: {lost} lost, {avoided} avoided ({cnt} {'run' if cnt == 1 else 'runs'})"
            )
            shape = (
                f'<polygon class="match" points="{_tri(px, py, r * 1.15)}"><title>{tip}</title></polygon>'
                if match
                else f'<circle class="miss" cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}"><title>{tip}</title></circle>'
            )
            if (lost, avoided) == (mem_x, mem_y):
                cy = py - r - 6 if avoided == 0 else py + r + 12
            else:
                cy = py + (4 if match else 3.5)
            body.append(
                f'{shape}\n<text class="cnt" x="{px:.1f}" y="{cy:.1f}" text-anchor="middle">{cnt}</text>'
            )
    else:
        body.append(
            f'<text class="note" x="{left + pw / 2:.1f}" y="{top + ph / 2:.1f}" text-anchor="middle">No random silence runs</text>'
        )

    mpts, mtip = _dia(mpx, mpy, 9.5), html.escape(f"Memory: {mem_x} lost, {mem_y} avoided")
    dx, anc = (-14, "end") if mpx > left + pw * 0.72 else (14, "start")
    y_mid, ly = top + ph / 2, pb + 70
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'role="img" aria-label="{html.escape(heading, quote=True)}">\n{_STYLE}\n'
        f'<rect class="bg" x="0" y="0" width="{w}" height="{h}" rx="8"/>\n'
        f'<text class="title" x="{left}" y="26">{html.escape(heading)}</text>\n'
        f'<text class="sub" x="{left}" y="46">{html.escape(sub)}</text>\n'
        f'<rect class="plot" x="{left}" y="{top}" width="{pw}" height="{ph}"/>\n'
        + "\n".join(body)
        + f'\n<polygon class="halo" points="{mpts}"/>\n'
        f'<polygon class="mem" points="{mpts}"><title>{mtip}</title></polygon>\n'
        f'<text class="mem-lbl" x="{mpx + dx:.1f}" y="{mpy + 3:.1f}" text-anchor="{anc}">Memory</text>\n'
        f'<text class="axis-lbl" x="{left + pw / 2:.1f}" y="{pb + 40}" text-anchor="middle">Lost anomalies (fewer is better)</text>\n'
        f'<text class="axis-lbl" x="20" y="{y_mid:.1f}" text-anchor="middle" transform="rotate(-90 20 {y_mid:.1f})">Avoided known-rare repetitions (more is better)</text>\n'
        f'<polygon class="mem" points="{_dia(left + 8, ly, 7)}"/>\n'
        f'<text class="note" x="{left + 20}" y="{ly + 4}">Memory</text>\n'
        f'<circle class="miss" cx="{left + 102}" cy="{ly}" r="5.5"/>\n'
        f'<text class="note" x="{left + 114}" y="{ly + 4}">Random (worse)</text>\n'
        f'<polygon class="match" points="{_tri(left + 236, ly, 6.5)}"/>\n'
        f'<text class="note" x="{left + 248}" y="{ly + 4}">Random (matches/beats)</text>\n'
        f'<rect class="zone" x="{left + 406}" y="{ly - 6}" width="14" height="12"/>\n'
        f'<text class="note" x="{left + 426}" y="{ly + 4}">Match zone</text>\n'
        f'<text class="sub" x="{left}" y="{ly + 24}">Numbers and marker area show how many random runs fall on each integer point.</text>\n'
        "</svg>\n"
    )
