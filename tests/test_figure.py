import xml.etree.ElementTree as ET

from esa_audit.evaluation import Rate, Report
from esa_audit.figure import render_svg
from esa_audit.verdict import evaluate_verdict


def _report(alerted_a: int, alerted_r: int, total: int = 10) -> Report:
    return Report(
        anomaly_recall=Rate(alerted_a, total),
        repetition=Rate(alerted_r, total),
        novel_rare_alerted=Rate(0, 0),
        overlapping_rare_alerted=Rate(0, 0),
        unannotated_notifications=0,
        unannotated_per_1000h=0.0,
        alarm_hours=10.0,
        alarm_fraction=0.01,
        alerted_anomaly_ids=frozenset(f"A{i}" for i in range(alerted_a)),
        alerted_known_rare_ids=frozenset(f"R{i}" for i in range(alerted_r)),
    )


def test_render_svg_themes_shapes_counts_and_integer_ticks():
    base = _report(10, 10)
    mem = _report(9, 3)  # loses 1, avoids 7
    runs = [_report(9, 3)] * 2 + [_report(7, 8)] * 23  # 2 ties + 23 misses
    verdict = evaluate_verdict(base, mem, runs)

    svg = render_svg(verdict, title="Memory & Random <Demo>", synthetic=True)
    svg_real = render_svg(verdict, title="Memory & Random <Demo>", synthetic=False)
    root = ET.fromstring(svg)

    assert root.tag.endswith("svg")
    assert "prefers-color-scheme: dark" in svg
    assert "Synthetic data" in svg and "Synthetic data" not in svg_real
    assert "Memory &amp; Random &lt;Demo&gt;" in svg
    assert "Lost anomalies" in svg and "Avoided known-rare repetitions" in svg

    # Distinct shapes: circles for non-matching runs, polygons for triangles and memory diamond.
    circles = [el for el in root.iter() if el.tag.endswith("circle")]
    polygons = [el for el in root.iter() if el.tag.endswith("polygon")]
    assert len(circles) >= 2 and len(polygons) >= 4

    # Aggregated run counts appear as visible text and all axis ticks are integers.
    counts = {el.text for el in root.iter() if el.attrib.get("class") == "cnt"}
    ticks = [el.text for el in root.iter() if el.attrib.get("class") == "tick"]
    assert counts == {"2", "23"}
    assert ticks and all(t is not None and t.isdigit() for t in ticks)


def test_render_svg_handles_empty_random_runs():
    empty = _report(0, 0, total=0)
    svg = render_svg(evaluate_verdict(empty, empty, []), synthetic=True)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and "No random silence runs" in svg
