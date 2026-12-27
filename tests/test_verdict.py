import re
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

from esa_audit.evaluation import Rate, Report, evaluate
from esa_audit.verdict import (
    MAX_LOST_ANOMALIES,
    MAX_RANDOM_MATCH_RATE,
    MIN_ALERTED_ANOMALIES,
    MIN_ALERTED_KNOWN_RARES,
    MIN_REPETITION_REDUCTION,
    Criterion,
    Point,
    evaluate_verdict,
    format_markdown,
    random_silence_reports,
    render_svg,
)


def _make_report(
    *,
    alerted_anomalies: int,
    total_anomalies: int,
    alerted_known_rares: int,
    total_known_rares: int,
    anomaly_ids: set[str] | None = None,
    known_rare_ids: set[str] | None = None,
) -> Report:
    anomalies = (
        frozenset(anomaly_ids)
        if anomaly_ids is not None
        else frozenset(f"A{i}" for i in range(alerted_anomalies))
    )
    rares = (
        frozenset(known_rare_ids)
        if known_rare_ids is not None
        else frozenset(f"R{i}" for i in range(alerted_known_rares))
    )
    return Report(
        anomaly_recall=Rate(hits=alerted_anomalies, total=total_anomalies),
        repetition=Rate(hits=alerted_known_rares, total=total_known_rares),
        novel_rare_alerted=Rate(hits=0, total=0),
        overlapping_rare_alerted=Rate(hits=0, total=0),
        unannotated_notifications=0,
        unannotated_per_1000h=0.0,
        alarm_hours=10.0,
        alarm_fraction=0.01,
        alerted_anomaly_ids=anomalies,
        alerted_known_rare_ids=rares,
    )


def _synthetic_dataset(n_anomalies: int = 10, n_known_rares: int = 10):
    """Build a small synthetic dataset with one notification per event."""
    start = pd.Timestamp("2007-02-01 00:00:00")
    event_rows = []
    notif_rows = []
    match_rows = []
    known_rare: set[str] = set()
    nid = 0

    for i in range(n_anomalies):
        eid = f"A{i}"
        t = start + pd.Timedelta(hours=2 * nid)
        event_rows.append(
            {
                "event_id": eid,
                "category": "anomaly",
                "event_class": "CA",
                "subclass": "SA",
                "start": t,
                "end": t + pd.Timedelta(hours=1),
                "split": "test",
            }
        )
        notif_rows.append(
            {
                "notification_id": nid,
                "episode_id": nid,
                "window_start": t,
                "decision_time": t + pd.Timedelta(minutes=10),
            }
        )
        match_rows.append({"notification_id": nid, "event_id": eid})
        nid += 1

    for i in range(n_known_rares):
        eid = f"R{i}"
        known_rare.add(eid)
        t = start + pd.Timedelta(hours=2 * nid)
        event_rows.append(
            {
                "event_id": eid,
                "category": "rare",
                "event_class": "CR",
                "subclass": "SR",
                "start": t,
                "end": t + pd.Timedelta(hours=1),
                "split": "test",
            }
        )
        notif_rows.append(
            {
                "notification_id": nid,
                "episode_id": nid,
                "window_start": t,
                "decision_time": t + pd.Timedelta(minutes=10),
            }
        )
        match_rows.append({"notification_id": nid, "event_id": eid})
        nid += 1

    events = pd.DataFrame(
        event_rows,
        columns=["event_id", "category", "event_class", "subclass", "start", "end", "split"],
    )
    notifications = pd.DataFrame(
        notif_rows,
        columns=["notification_id", "episode_id", "window_start", "decision_time"],
    )
    matches = pd.DataFrame(match_rows, columns=["notification_id", "event_id"])
    return events, notifications, matches, known_rare


def test_named_threshold_constants():
    assert MIN_ALERTED_ANOMALIES == 10
    assert MIN_ALERTED_KNOWN_RARES == 10
    assert MIN_REPETITION_REDUCTION == 0.5
    assert MAX_LOST_ANOMALIES == 1
    assert MAX_RANDOM_MATCH_RATE == 0.05


def test_perfect_memory_is_useful_end_to_end():
    events, notifications, matches, known_rare = _synthetic_dataset(10, 10)
    all_ids = set(notifications["notification_id"].tolist())
    # Notifications 0..9 are anomalies, 10..19 are known rares.
    anomaly_nids = set(range(10))

    baseline = evaluate(
        events,
        notifications,
        matches,
        all_ids,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
    )
    memory = evaluate(
        events,
        notifications,
        matches,
        anomaly_nids,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
    )
    random_reports = random_silence_reports(
        events,
        notifications,
        matches,
        silenced=10,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
        repetitions=50,
        seed=42,
    )

    result = evaluate_verdict(baseline, memory, random_reports)

    assert result.status == "useful"
    assert result.evaluable is True
    assert result.repetition_reduction == Criterion(passed=True, rate=Rate(10, 10))
    assert result.lost_anomalies == Criterion(passed=True, rate=Rate(0, 10))
    assert result.random_matches == Rate(0, 50)
    assert result.random_control == Criterion(passed=True, rate=Rate(1, 51))
    assert result.lost_anomaly_ids == frozenset()
    assert result.memory_point == Point(lost_anomalies=0, avoided_known_rares=10)
    assert len(result.random_points) == 50


def test_silence_everything_memory_is_not_useful():
    events, notifications, matches, known_rare = _synthetic_dataset(10, 10)
    all_ids = set(notifications["notification_id"].tolist())

    baseline = evaluate(
        events,
        notifications,
        matches,
        all_ids,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
    )
    memory = evaluate(
        events,
        notifications,
        matches,
        set(),
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
    )
    random_reports = random_silence_reports(
        events,
        notifications,
        matches,
        silenced=20,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
        repetitions=30,
        seed=7,
    )

    result = evaluate_verdict(baseline, memory, random_reports)

    assert result.status == "not_useful"
    assert result.evaluable is True
    assert result.repetition_reduction == Criterion(passed=True, rate=Rate(10, 10))
    assert result.lost_anomalies == Criterion(passed=False, rate=Rate(10, 10))
    assert result.random_matches == Rate(30, 30)
    assert result.random_control == Criterion(passed=False, rate=Rate(31, 31))
    assert len(result.lost_anomaly_ids) == 10


def test_silence_nothing_memory_is_not_useful():
    events, notifications, matches, known_rare = _synthetic_dataset(10, 10)
    all_ids = set(notifications["notification_id"].tolist())

    baseline = evaluate(
        events,
        notifications,
        matches,
        all_ids,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
    )
    random_reports = random_silence_reports(
        events,
        notifications,
        matches,
        silenced=0,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
        repetitions=30,
        seed=7,
    )

    result = evaluate_verdict(baseline, baseline, random_reports)

    assert result.status == "not_useful"
    assert result.evaluable is True
    assert result.repetition_reduction == Criterion(passed=False, rate=Rate(0, 10))
    assert result.lost_anomalies == Criterion(passed=True, rate=Rate(0, 10))
    assert result.random_matches == Rate(30, 30)
    assert result.random_control == Criterion(passed=False, rate=Rate(31, 31))


@pytest.mark.parametrize(
    ("anomalies", "known_rares", "expected_evaluable"),
    [
        (10, 10, True),
        (9, 10, False),
        (10, 9, False),
        (0, 10, False),
        (10, 0, False),
    ],
)
def test_evaluability_boundaries(anomalies, known_rares, expected_evaluable):
    baseline = _make_report(
        alerted_anomalies=anomalies,
        total_anomalies=max(anomalies, 12),
        alerted_known_rares=known_rares,
        total_known_rares=max(known_rares, 12),
    )
    policy = _make_report(
        alerted_anomalies=anomalies,
        total_anomalies=max(anomalies, 12),
        alerted_known_rares=0,
        total_known_rares=max(known_rares, 12),
    )
    worse = _make_report(
        alerted_anomalies=max(anomalies - 2, 0),
        total_anomalies=max(anomalies, 12),
        alerted_known_rares=known_rares,
        total_known_rares=max(known_rares, 12),
    )
    result = evaluate_verdict(baseline, policy, [worse] * 25)

    assert result.evaluable is expected_evaluable
    if expected_evaluable:
        assert result.status == "useful"
    else:
        assert result.status == "not_evaluable"


@pytest.mark.parametrize(
    ("baseline_rares", "policy_rares", "expected_pass"),
    [
        (10, 5, True),  # exact 50% boundary passes
        (10, 6, False),  # 40% fails
        (11, 5, True),  # 6/11 > 50% passes
        (11, 6, False),  # 5/11 < 50% fails
    ],
)
def test_repetition_reduction_exact_boundary(baseline_rares, policy_rares, expected_pass):
    baseline = _make_report(
        alerted_anomalies=10,
        total_anomalies=15,
        alerted_known_rares=baseline_rares,
        total_known_rares=20,
    )
    policy = _make_report(
        alerted_anomalies=10,
        total_anomalies=15,
        alerted_known_rares=policy_rares,
        total_known_rares=20,
    )
    worse = _make_report(
        alerted_anomalies=8,
        total_anomalies=15,
        alerted_known_rares=baseline_rares,
        total_known_rares=20,
    )

    result = evaluate_verdict(baseline, policy, [worse] * 25)

    assert result.repetition_reduction.passed is expected_pass
    assert result.repetition_reduction.rate == Rate(baseline_rares - policy_rares, baseline_rares)
    assert result.status == ("useful" if expected_pass else "not_useful")


@pytest.mark.parametrize(
    ("lost", "expected_pass"),
    [
        (0, True),
        (1, True),  # exact boundary <= 1 passes
        (2, False),
    ],
)
def test_lost_anomalies_exact_boundary(lost, expected_pass):
    baseline = _make_report(
        alerted_anomalies=10,
        total_anomalies=12,
        alerted_known_rares=10,
        total_known_rares=12,
    )
    policy = _make_report(
        alerted_anomalies=10 - lost,
        total_anomalies=12,
        alerted_known_rares=4,
        total_known_rares=12,
    )
    worse = _make_report(
        alerted_anomalies=7,
        total_anomalies=12,
        alerted_known_rares=9,
        total_known_rares=12,
    )

    result = evaluate_verdict(baseline, policy, [worse] * 25)

    assert result.lost_anomalies == Criterion(passed=expected_pass, rate=Rate(lost, 10))
    assert len(result.lost_anomaly_ids) == lost
    assert result.status == ("useful" if expected_pass else "not_useful")


def test_random_control_joint_dominance_and_ties():
    baseline = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=10,
        total_known_rares=10,
    )
    # Memory: loses 1 anomaly, avoids 6 known rares (4 alerted).
    policy = _make_report(
        alerted_anomalies=9,
        total_anomalies=10,
        alerted_known_rares=4,
        total_known_rares=10,
    )
    exact_tie = _make_report(
        alerted_anomalies=9,
        total_anomalies=10,
        alerted_known_rares=4,
        total_known_rares=10,
    )
    fewer_losses_same_reduction = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=4,
        total_known_rares=10,
    )
    more_reduction_same_losses = _make_report(
        alerted_anomalies=9,
        total_anomalies=10,
        alerted_known_rares=3,
        total_known_rares=10,
    )
    # Better on reduction alone (avoids 8) but loses 2 anomalies -> does NOT match jointly.
    more_reduction_more_losses = _make_report(
        alerted_anomalies=8,
        total_anomalies=10,
        alerted_known_rares=2,
        total_known_rares=10,
    )
    # Better on losses alone (loses 0) but avoids only 5 -> does NOT match jointly.
    fewer_losses_less_reduction = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=5,
        total_known_rares=10,
    )

    random_reports = [
        exact_tie,
        fewer_losses_same_reduction,
        more_reduction_same_losses,
        more_reduction_more_losses,
        fewer_losses_less_reduction,
    ]
    result = evaluate_verdict(baseline, policy, random_reports)

    assert result.random_matches == Rate(3, 5)
    assert result.random_control == Criterion(passed=False, rate=Rate(4, 6))
    assert result.status == "not_useful"


@pytest.mark.parametrize(
    ("matched", "total_runs", "expected_pass"),
    [
        (0, 19, False),  # (0+1)/(19+1) = 1/20 = 5.0% exact boundary fails (< 5%)
        (0, 20, True),  # (0+1)/(20+1) = 1/21 = 4.76% passes
        (4, 99, False),  # (4+1)/(99+1) = 5/100 = 5.0% exact boundary fails
        (3, 99, True),  # (3+1)/(99+1) = 4/100 = 4.0% passes
        (0, 5, False),  # too few runs can never produce 0% and falsely pass
    ],
)
def test_random_control_five_percent_boundary(matched, total_runs, expected_pass):
    baseline = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=10,
        total_known_rares=10,
    )
    policy = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=4,
        total_known_rares=10,
    )
    tie = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=4,
        total_known_rares=10,
    )
    worse = _make_report(
        alerted_anomalies=8,
        total_anomalies=10,
        alerted_known_rares=9,
        total_known_rares=10,
    )
    runs = [tie] * matched + [worse] * (total_runs - matched)

    result = evaluate_verdict(baseline, policy, runs)

    assert result.random_matches == Rate(matched, total_runs)
    assert result.random_control == Criterion(
        passed=expected_pass, rate=Rate(matched + 1, total_runs + 1)
    )
    assert result.status == ("useful" if expected_pass else "not_useful")


def test_zero_denominators_do_not_divide_by_zero_or_false_pass():
    empty = _make_report(
        alerted_anomalies=0,
        total_anomalies=0,
        alerted_known_rares=0,
        total_known_rares=0,
    )
    result = evaluate_verdict(empty, empty, [])

    assert result.status == "not_evaluable"
    assert result.evaluable is False
    assert result.repetition_reduction == Criterion(passed=False, rate=Rate(0, 0))
    assert result.repetition_reduction.rate.value is None
    assert result.lost_anomalies == Criterion(passed=True, rate=Rate(0, 0))
    assert result.lost_anomalies.rate.value is None
    assert result.random_matches == Rate(0, 0)
    assert result.random_control == Criterion(passed=False, rate=Rate(0, 0))
    assert result.random_control.rate.value is None

    # 10 anomalies alerted, 0 known rares alerted: random control must not pass when
    # repetition reduction has a zero denominator even if random runs lose more anomalies.
    no_rares = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=0,
        total_known_rares=5,
    )
    random_loses_fault = _make_report(
        alerted_anomalies=8,
        total_anomalies=10,
        alerted_known_rares=0,
        total_known_rares=5,
    )
    res_no_rares = evaluate_verdict(no_rares, no_rares, [random_loses_fault] * 30)
    assert res_no_rares.status == "not_evaluable"
    assert res_no_rares.repetition_reduction.passed is False
    assert res_no_rares.random_control.passed is False


def test_empty_random_reports_on_evaluable_detector_is_not_useful():
    baseline = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=10,
        total_known_rares=10,
    )
    policy = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=2,
        total_known_rares=10,
    )
    result = evaluate_verdict(baseline, policy, [])

    assert result.evaluable is True
    assert result.random_control == Criterion(passed=False, rate=Rate(0, 0))
    assert result.status == "not_useful"


def test_random_silence_reports_is_deterministic_and_order_invariant():
    events, notifications, matches, known_rare = _synthetic_dataset(6, 6)
    first = random_silence_reports(
        events,
        notifications,
        matches,
        silenced=5,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=500.0,
        alarm_hours=12.0,
        repetitions=15,
        seed=123,
    )
    reversed_notes = notifications.iloc[::-1].reset_index(drop=True)
    second = random_silence_reports(
        events,
        reversed_notes,
        matches,
        silenced=5,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=500.0,
        alarm_hours=12.0,
        repetitions=15,
        seed=123,
    )
    other_seed = random_silence_reports(
        events,
        notifications,
        matches,
        silenced=5,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=500.0,
        alarm_hours=12.0,
        repetitions=15,
        seed=124,
    )

    assert first == second
    assert first != other_seed


def test_random_silence_reports_scores_multi_notification_events_with_evaluate():
    """An event matched by two notifications stays alerted if only one is silenced."""
    events, notifications, matches, known_rare = _synthetic_dataset(1, 0)
    extra_note = pd.DataFrame(
        [
            {
                "notification_id": 1,
                "episode_id": 1,
                "window_start": notifications["window_start"].iloc[0] + pd.Timedelta(minutes=20),
                "decision_time": notifications["decision_time"].iloc[0] + pd.Timedelta(minutes=20),
            }
        ]
    )
    notifications = pd.concat([notifications, extra_note], ignore_index=True)
    matches = pd.concat(
        [matches, pd.DataFrame([{"notification_id": 1, "event_id": "A0"}])],
        ignore_index=True,
    )

    reports = random_silence_reports(
        events,
        notifications,
        matches,
        silenced=1,
        known_rare=known_rare,
        overlapping_rare=set(),
        valid_hours=100.0,
        alarm_hours=2.0,
        repetitions=5,
        seed=0,
    )

    assert all(r.anomaly_recall == Rate(1, 1) for r in reports)
    assert all(r.alerted_anomaly_ids == frozenset({"A0"}) for r in reports)


def test_random_silence_reports_validates_repetitions_and_silenced():
    events, notifications, matches, known_rare = _synthetic_dataset(2, 2)
    with pytest.raises(ValueError, match="repetitions"):
        random_silence_reports(
            events,
            notifications,
            matches,
            silenced=1,
            known_rare=known_rare,
            overlapping_rare=set(),
            valid_hours=100.0,
            alarm_hours=2.0,
            repetitions=0,
            seed=1,
        )
    with pytest.raises(ValueError):
        random_silence_reports(
            events,
            notifications,
            matches,
            silenced=10,
            known_rare=known_rare,
            overlapping_rare=set(),
            valid_hours=100.0,
            alarm_hours=2.0,
            repetitions=5,
            seed=1,
        )


def test_evaluate_verdict_rejects_inconsistent_reports():
    baseline = _make_report(
        alerted_anomalies=10,
        total_anomalies=12,
        alerted_known_rares=10,
        total_known_rares=12,
    )
    different_total = _make_report(
        alerted_anomalies=10,
        total_anomalies=15,
        alerted_known_rares=5,
        total_known_rares=12,
    )
    extra_alert = _make_report(
        alerted_anomalies=11,
        total_anomalies=12,
        alerted_known_rares=5,
        total_known_rares=12,
    )
    bad_ids = _make_report(
        alerted_anomalies=10,
        total_anomalies=12,
        alerted_known_rares=5,
        total_known_rares=12,
        anomaly_ids={"A0"},
    )

    with pytest.raises(ValueError, match="total"):
        evaluate_verdict(baseline, different_total, [])
    with pytest.raises(ValueError, match="subset"):
        evaluate_verdict(baseline, extra_alert, [])
    with pytest.raises(ValueError, match="alerted_anomaly_ids"):
        evaluate_verdict(baseline, bad_ids, [])


def test_format_markdown_includes_numerators_denominators_and_synthetic_notice():
    baseline = _make_report(
        alerted_anomalies=12,
        total_anomalies=20,
        alerted_known_rares=10,
        total_known_rares=25,
    )
    policy = _make_report(
        alerted_anomalies=11,
        total_anomalies=20,
        alerted_known_rares=4,
        total_known_rares=25,
        anomaly_ids={f"A{i}" for i in range(1, 12)},
    )
    worse = _make_report(
        alerted_anomalies=8,
        total_anomalies=20,
        alerted_known_rares=8,
        total_known_rares=25,
    )
    result = evaluate_verdict(baseline, policy, [worse] * 25)

    md_synth = format_markdown(result, title="Synthetic Demo Verdict", synthetic=True)
    md_real = format_markdown(result, title="Real Verdict", synthetic=False)

    assert "Synthetic Demo Verdict" in md_synth
    assert "synthetic data" in md_synth.lower()
    assert "synthetic data" not in md_real.lower()
    assert "Useful" in md_synth
    assert "A0" in md_synth
    assert "6/10" in md_synth
    assert "1/12" in md_synth
    assert "1/26" in md_synth
    assert "0/25" in md_synth
    assert "(k + 1) / (n + 1)" in md_synth

    # Every percentage in the report must appear next to its numerator/denominator.
    percentages = re.findall(r"\d+(?:\.\d+)?%", md_synth)
    with_fraction = re.findall(
        r"(?:\d+(?:\.\d+)?%\s*\(\d+/\d+\)|\(\d+/\d+\)\s*\d+(?:\.\d+)?%|\d+/\d+\s*\(\d+(?:\.\d+)?%\))",
        md_synth,
    )
    assert len(percentages) > 0
    assert len(percentages) == len(with_fraction)


def test_format_markdown_handles_zero_denominators():
    empty = _make_report(
        alerted_anomalies=0,
        total_anomalies=0,
        alerted_known_rares=0,
        total_known_rares=0,
    )
    result = evaluate_verdict(empty, empty, [])
    md = format_markdown(result, synthetic=True)

    assert "Not evaluable" in md
    assert "n/a (0/0)" in md


def test_render_svg_is_valid_accessible_and_theme_aware():
    baseline = _make_report(
        alerted_anomalies=10,
        total_anomalies=10,
        alerted_known_rares=10,
        total_known_rares=10,
    )
    policy = _make_report(
        alerted_anomalies=9,
        total_anomalies=10,
        alerted_known_rares=3,
        total_known_rares=10,
    )
    match_run = _make_report(
        alerted_anomalies=9,
        total_anomalies=10,
        alerted_known_rares=3,
        total_known_rares=10,
    )
    miss_run = _make_report(
        alerted_anomalies=7,
        total_anomalies=10,
        alerted_known_rares=8,
        total_known_rares=10,
    )
    result = evaluate_verdict(baseline, policy, [match_run] * 2 + [miss_run] * 23)

    svg = render_svg(result, title="Memory & Random <Demo>", synthetic=True)
    svg_real = render_svg(result, title="Memory & Random <Demo>", synthetic=False)
    root = ET.fromstring(svg)

    assert root.tag.endswith("svg")
    assert "prefers-color-scheme: dark" in svg
    assert "Synthetic data" in svg
    assert "Synthetic data" not in svg_real
    assert "Memory &amp; Random &lt;Demo&gt;" in svg
    assert "Lost anomalies" in svg
    assert "Avoided known-rare repetitions" in svg

    # Distinct shapes so meaning does not depend on color alone:
    # circles for non-matching random runs, polygons for matching triangles and memory diamond.
    circles = [el for el in root.iter() if el.tag.endswith("circle")]
    polygons = [el for el in root.iter() if el.tag.endswith("polygon")]
    assert len(circles) >= 2  # at least one plot marker + legend symbol
    assert len(polygons) >= 4  # memory diamond + matching triangle in plot and legend


def test_render_svg_handles_empty_random_runs():
    empty = _make_report(
        alerted_anomalies=0,
        total_anomalies=0,
        alerted_known_rares=0,
        total_known_rares=0,
    )
    result = evaluate_verdict(empty, empty, [])
    svg = render_svg(result, synthetic=True)
    root = ET.fromstring(svg)

    assert root.tag.endswith("svg")
    assert "No random silence runs" in svg
