import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from esa_audit.training_figure import (
    _panel_svg,
    _xy,
    load_training_panels,
    render_training_figure,
    write_training_figure,
)

ROOT = Path(__file__).resolve().parents[1]


def _point(panel, name):
    return next(point for point in panel.points if point.name == name)


def test_training_figure_uses_the_requested_summary_rows():
    mission1, mission2 = load_training_panels(ROOT / "docs" / "resultados")

    assert (mission1.fault_total, mission1.repeat_total) == (48, 25)
    assert (mission2.fault_total, mission2.repeat_total) == (13, 183)
    assert (mission1.notifications, round(mission1.valid_hours)) == (135, 56_960)
    assert (mission2.notifications, round(mission2.valid_hours)) == (296, 13_152)
    assert round(mission1.valid_hours / mission1.notifications / 24, 1) == 17.6
    assert round(mission2.valid_hours / mission2.notifications / 24, 1) == 1.9

    a = _point(mission1, "A")
    focus = _point(mission1, "F")
    cooldown = _point(mission1, "1d")
    oracle = _point(mission1, "True class")
    assert (a.avoided, a.lost) == (5, 2)
    assert (focus.avoided, focus.lost) == (11, 4)
    assert (cooldown.avoided, cooldown.lost) == (2, 0)
    assert (oracle.avoided, oracle.lost) == (25, 12)
    assert a.random_avoided == 2.1075
    assert a.random_lost == 4.6465

    mission2_a = _point(mission2, "A")
    mission2_focus = _point(mission2, "F")
    mission2_cooldown = _point(mission2, "1d")
    mission2_oracle = _point(mission2, "True class")
    assert (mission2_a.avoided, mission2_a.lost) == (2, 0)
    assert (mission2_focus.avoided, mission2_focus.lost) == (97, 4)
    assert (mission2_cooldown.avoided, mission2_cooldown.lost) == (36, 3)
    assert (mission2_oracle.avoided, mission2_oracle.lost) == (173, 0)


def test_training_figure_is_responsive_accessible_and_shows_all_counts():
    panels = load_training_panels(ROOT / "docs" / "resultados")
    svg = render_training_figure(panels)
    root = ET.fromstring(svg)

    assert root.tag.endswith("svg")
    assert root.attrib["role"] == "img"
    assert root.attrib["width"] == "100%"
    assert "aria-label" in root.attrib
    assert "prefers-color-scheme: dark" in svg
    assert "Training: neither memory reaches the goal" in svg
    assert "5/25, 2/48" in svg
    assert "11/25, 4/48" in svg
    assert "25/25, 12/48" in svg
    assert "97/183, 4/13" in svg
    assert "135 alerts" in svg and "1 every 17.6 days" in svg
    assert "296 alerts" in svg and "1 every 1.9 days" in svg
    assert "50%" in svg and "1 fault" in svg
    assert "R-1d" not in svg and "R-Class" not in svg
    assert "R-A mean 2.11/25, 4.65/48" in svg
    assert "R-F mean" in svg
    assert "F (outlier channels)" in svg
    assert "three most recent" not in svg.lower()

    random_points = root.findall(".//*[@aria-label='Random mean (A)']")
    assert len(random_points) == 2
    assert len(root.findall(".//*[@aria-label='Random mean (F)']")) == 2
    assert len(root.findall(".//*[@class='comparison']")) == 4
    hundred_ticks = [tick for tick in root.findall(".//*[@class='tick']") if tick.text == "100%"]
    assert len(hundred_ticks) == 2
    assert all(float(tick.attrib["x"]) < 375 for tick in hundred_ticks)


def test_write_training_figure_generates_the_same_svg(tmp_path):
    results = ROOT / "docs" / "resultados"
    output = tmp_path / "figure.svg"

    write_training_figure(results, output)

    assert output.read_text(encoding="utf-8") == render_training_figure(
        load_training_panels(results)
    )


def test_points_and_grid_lines_share_one_scale():
    mission1, _ = load_training_panels(ROOT / "docs" / "resultados")
    root = ET.fromstring(_panel_wrapped(mission1))
    x, y = _xy(_point(mission1, "True class"), mission1, 0)
    lines = [line.attrib for line in root.iter("line") if line.attrib["class"] == "grid"]
    heights = sorted({float(a["y1"]) for a in lines if a["y1"] == a["y2"]})
    # 12/48 faults is 25%, so the point lies midway between the 20% and 30% lines.
    assert y == pytest.approx((heights[2] + heights[3]) / 2, abs=0.1)
    assert x == max(float(a["x1"]) for a in lines)


def _panel_wrapped(panel):
    return f"<svg>{_panel_svg(panel, 0)}</svg>"
