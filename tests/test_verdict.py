import re
from dataclasses import replace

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
    evaluate_verdict,
    format_markdown,
    random_silence_reports,
)


def _report(
    alerted_a: int, total_a: int, alerted_r: int, total_r: int, *, a_ids: set[str] | None = None
) -> Report:
    anomalies = frozenset(f"A{i}" for i in range(alerted_a)) if a_ids is None else frozenset(a_ids)
    rares = frozenset(f"R{i}" for i in range(alerted_r))
    return Report(
        anomaly_recall=Rate(alerted_a, total_a),
        repetition=Rate(alerted_r, total_r),
        novel_rare_alerted=Rate(0, 0),
        overlapping_rare_alerted=Rate(0, 0),
        unannotated_notifications=0,
        unannotated_per_1000h=0.0,
        alarm_hours=10.0,
        alarm_fraction=0.01,
        alerted_anomaly_ids=anomalies,
        alerted_known_rare_ids=rares,
    )


def _dataset(n_anomalies: int = 10, n_rares: int = 10):
    """Build a synthetic dataset with one notification per event (0..a-1 anomalies, rest rares)."""
    start = pd.Timestamp("2007-02-01")
    items = [(f"A{i}", "anomaly") for i in range(n_anomalies)] + [
        (f"R{i}", "rare") for i in range(n_rares)
    ]
    events, notes, matches = [], [], []
    for nid, (eid, cat) in enumerate(items):
        t = start + pd.Timedelta(hours=2 * nid)
        events.append(
            {
                "event_id": eid,
                "category": cat,
                "event_class": cat[0].upper(),
                "subclass": "S1",
                "start": t,
                "end": t + pd.Timedelta(hours=1),
                "split": "test",
            }
        )
        notes.append(
            {
                "notification_id": nid,
                "episode_id": nid,
                "window_start": t,
                "decision_time": t + pd.Timedelta(minutes=10),
            }
        )
        matches.append({"notification_id": nid, "event_id": eid})
    known = {f"R{i}" for i in range(n_rares)}
    return pd.DataFrame(events), pd.DataFrame(notes), pd.DataFrame(matches), known


def _score(events, notes, matches, emitted, known):
    return evaluate(
        events,
        notes,
        matches,
        emitted,
        known_rare=known,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
    )


def test_named_threshold_constants():
    assert (MIN_ALERTED_ANOMALIES, MIN_ALERTED_KNOWN_RARES) == (10, 10)
    assert (MIN_REPETITION_REDUCTION, MAX_LOST_ANOMALIES, MAX_RANDOM_MATCH_RATE) == (0.5, 1, 0.05)


@pytest.mark.parametrize(
    ("emitted", "silenced", "status", "red_pass", "lost_pass", "rand_pass", "raw_matches"),
    [
        (set(range(10)), 10, "useful", True, True, True, Rate(0, 30)),  # perfect memory
        (set(), 20, "not_useful", True, False, False, Rate(30, 30)),  # silences everything
        (set(range(20)), 0, "not_useful", False, True, False, Rate(30, 30)),  # silences nothing
    ],
)
def test_extreme_memories_end_to_end(
    emitted, silenced, status, red_pass, lost_pass, rand_pass, raw_matches
):
    events, notes, matches, known = _dataset(10, 10)
    baseline = _score(events, notes, matches, set(range(20)), known)
    memory = _score(events, notes, matches, emitted, known)
    randoms = random_silence_reports(
        events,
        notes,
        matches,
        silenced=silenced,
        known_rare=known,
        overlapping_rare=set(),
        valid_hours=1000.0,
        alarm_hours=20.0,
        repetitions=30,
        seed=42,
    )
    result = evaluate_verdict(baseline, memory, randoms)

    assert result.status == status
    assert result.evaluable is True
    assert result.repetition_reduction.passed is red_pass
    assert result.lost_anomalies.passed is lost_pass
    assert result.random_control.passed is rand_pass
    assert result.random_matches == raw_matches


@pytest.mark.parametrize(
    ("anomalies", "rares", "evaluable"),
    [(10, 10, True), (9, 10, False), (10, 9, False), (0, 10, False), (10, 0, False)],
)
def test_evaluability_boundaries(anomalies, rares, evaluable):
    base = _report(anomalies, 12, rares, 12)
    mem = _report(anomalies, 12, 0, 12)
    worse = _report(max(anomalies - 2, 0), 12, rares, 12)
    result = evaluate_verdict(base, mem, [worse] * 25)

    assert result.evaluable is evaluable
    assert result.status == ("useful" if evaluable else "not_evaluable")


@pytest.mark.parametrize(
    ("base_r", "mem_r", "passes"),
    [(10, 5, True), (10, 6, False), (11, 5, True), (11, 6, False)],
)
def test_repetition_reduction_exact_boundary(base_r, mem_r, passes):
    base = _report(10, 15, base_r, 20)
    mem = _report(10, 15, mem_r, 20)
    worse = _report(8, 15, base_r, 20)
    result = evaluate_verdict(base, mem, [worse] * 25)

    assert result.repetition_reduction == Criterion(passes, Rate(base_r - mem_r, base_r))
    assert result.status == ("useful" if passes else "not_useful")


@pytest.mark.parametrize(("lost", "passes"), [(0, True), (1, True), (2, False)])
def test_lost_anomalies_exact_boundary(lost, passes):
    base = _report(10, 12, 10, 12)
    mem = _report(10 - lost, 12, 4, 12)
    worse = _report(7, 12, 9, 12)
    result = evaluate_verdict(base, mem, [worse] * 25)

    assert result.lost_anomalies == Criterion(passes, Rate(lost, 10))
    assert len(result.lost_anomaly_ids) == lost
    assert result.status == ("useful" if passes else "not_useful")


def test_random_control_joint_dominance_and_ties():
    base = _report(10, 10, 10, 10)
    mem = _report(9, 10, 4, 10)  # loses 1, avoids 6
    runs = [
        _report(9, 10, 4, 10),  # exact tie -> counts
        _report(10, 10, 4, 10),  # fewer losses, same reduction -> counts
        _report(9, 10, 3, 10),  # more reduction, same losses -> counts
        _report(8, 10, 2, 10),  # more reduction, MORE losses -> does not count
        _report(7, 10, 4, 10),  # same reduction, MORE losses -> does not count
        _report(10, 10, 5, 10),  # fewer losses, LESS reduction -> does not count
    ]
    result = evaluate_verdict(base, mem, runs)

    assert result.random_matches == Rate(3, 6)
    assert result.random_control == Criterion(False, Rate(4, 7))
    assert result.status == "not_useful"


@pytest.mark.parametrize(
    ("k", "n", "passes"),
    [(0, 19, False), (0, 20, True), (4, 99, False), (3, 99, True), (0, 5, False)],
)
def test_random_control_five_percent_boundary(k, n, passes):
    base, mem = _report(10, 10, 10, 10), _report(10, 10, 4, 10)
    runs = [_report(10, 10, 4, 10)] * k + [_report(8, 10, 9, 10)] * (n - k)
    result = evaluate_verdict(base, mem, runs)

    assert result.random_matches == Rate(k, n)
    assert result.random_control == Criterion(passes, Rate(k + 1, n + 1))
    assert result.status == ("useful" if passes else "not_useful")


def test_zero_denominators_and_empty_random_runs():
    empty = _report(0, 0, 0, 0)
    res_empty = evaluate_verdict(empty, empty, [])
    assert res_empty.status == "not_evaluable"
    assert res_empty.repetition_reduction == Criterion(False, Rate(0, 0))
    assert res_empty.lost_anomalies == Criterion(True, Rate(0, 0))
    assert res_empty.random_control == Criterion(False, Rate(0, 0))

    # Zero baseline known rares must not pass (c) even if random runs lose more anomalies.
    no_rares = _report(10, 10, 0, 5)
    res_no_rares = evaluate_verdict(no_rares, no_rares, [_report(8, 10, 0, 5)] * 30)
    assert res_no_rares.status == "not_evaluable"
    assert res_no_rares.random_control.passed is False

    # Evaluable detector with 0 random runs fails (c) cleanly without dividing by zero.
    res_no_runs = evaluate_verdict(_report(10, 10, 10, 10), _report(10, 10, 2, 10), [])
    assert res_no_runs.status == "not_useful"
    assert res_no_runs.random_control == Criterion(False, Rate(0, 0))


def test_random_silence_reports_reproducibility_multi_note_and_validation():
    events, notes, matches, known = _dataset(4, 4)
    kw = {"known_rare": known, "overlapping_rare": set(), "valid_hours": 500.0, "alarm_hours": 8.0}
    r1 = random_silence_reports(events, notes, matches, silenced=3, repetitions=10, seed=9, **kw)
    rev = notes.iloc[::-1].reset_index(drop=True)
    r2 = random_silence_reports(events, rev, matches, silenced=3, repetitions=10, seed=9, **kw)
    r3 = random_silence_reports(events, notes, matches, silenced=3, repetitions=10, seed=10, **kw)
    assert r1 == r2 and r1 != r3

    # An event matched by two notifications stays alerted when only one is silenced.
    ev1, n1, m1, k1 = _dataset(1, 0)
    extra = n1.assign(notification_id=1, episode_id=1)
    two = random_silence_reports(
        ev1,
        pd.concat([n1, extra], ignore_index=True),
        pd.concat(
            [m1, pd.DataFrame([{"notification_id": 1, "event_id": "A0"}])], ignore_index=True
        ),
        silenced=1,
        known_rare=k1,
        overlapping_rare=set(),
        valid_hours=100.0,
        alarm_hours=2.0,
        repetitions=5,
        seed=0,
    )
    assert all(r.anomaly_recall == Rate(1, 1) for r in two)

    with pytest.raises(ValueError, match="repetitions"):
        random_silence_reports(events, notes, matches, silenced=1, repetitions=0, seed=1, **kw)
    with pytest.raises(ValueError):
        random_silence_reports(events, notes, matches, silenced=99, repetitions=2, seed=1, **kw)


@pytest.mark.parametrize(
    "changes",
    [
        {"anomaly_recall": Rate(10, 0)},
        {"anomaly_recall": Rate(float("nan"), 10)},
        {"anomaly_recall": Rate(10, 10.0)},
        {"anomaly_recall": Rate(9, 10)},
        {"repetition": Rate(1, 10)},
        {"repetition": Rate(10.0, 10)},
        {"novel_rare_alerted": Rate(-1, 0)},
        {"overlapping_rare_alerted": Rate(True, 1)},
        {"unannotated_notifications": 0.5},
        {"alarm_hours": float("nan")},
    ],
)
def test_verdict_rejects_invalid_counts_even_when_all_reports_agree(changes):
    bad = replace(_report(10, 10, 10, 10), **changes)
    with pytest.raises(ValueError):
        evaluate_verdict(bad, bad, [bad])


def test_verdict_checks_policy_and_random_ids_and_requested_draws():
    base = _report(10, 10, 10, 10)
    bad = replace(base, repetition=Rate(1, 10))
    with pytest.raises(ValueError, match="IDs"):
        evaluate_verdict(base, bad, [base])
    with pytest.raises(ValueError, match="IDs"):
        evaluate_verdict(base, base, [bad])
    with pytest.raises(ValueError, match="2000"):
        evaluate_verdict(base, base, [base] * 20, expected_repeats=2000)


def test_evaluate_verdict_rejects_mismatched_reports():
    base = _report(10, 12, 10, 12)
    with pytest.raises(ValueError, match="totals"):
        evaluate_verdict(base, _report(10, 15, 5, 12), [])
    with pytest.raises(ValueError, match="subset"):
        evaluate_verdict(base, _report(11, 12, 5, 12), [])
    with pytest.raises(ValueError, match="totals"):
        evaluate_verdict(base, _report(10, 12, 5, 15), [])
    # The random runs are checked too, not only the memory.
    with pytest.raises(ValueError, match="totals"):
        evaluate_verdict(base, _report(10, 12, 5, 12), [_report(10, 15, 5, 12)])


def test_format_markdown_ratios_synthetic_banner_and_zero_denominators():
    base = _report(12, 20, 10, 25)
    mem = _report(11, 20, 4, 25, a_ids={f"A{i}" for i in range(1, 12)})
    result = evaluate_verdict(base, mem, [_report(8, 20, 8, 25)] * 25)

    md_synth = format_markdown(result, title="Demo Verdict", synthetic=True)
    md_real = format_markdown(result, title="Real Verdict", synthetic=False)
    assert "synthetic data" in md_synth.lower() and "synthetic data" not in md_real.lower()
    assert all(tok in md_synth for tok in ("Useful", "`A0`", "6/10", "1/12", "1/26", "0/25"))

    # Every percentage in the report must appear next to its numerator/denominator.
    pcts = re.findall(r"\d+(?:\.\d+)?%", md_synth)
    with_ratio = re.findall(r"\d+(?:\.\d+)?%\s*\(\d+/\d+\)", md_synth)
    assert len(pcts) > 0 and len(pcts) == len(with_ratio)

    empty_md = format_markdown(evaluate_verdict(_report(0, 0, 0, 0), _report(0, 0, 0, 0), []))
    assert "Not evaluable" in empty_md and "n/a (0/0)" in empty_md


def test_verdict_rejects_an_event_that_is_both_a_fault_and_a_repeat():
    names = {f"R{i}" for i in range(10)}  # The same IDs as the ten repeats.
    base = _report(10, 10, 10, 10, a_ids=names)
    with pytest.raises(ValueError, match="both an anomaly and a known rare"):
        evaluate_verdict(base, _report(10, 10, 0, 10, a_ids=names), [base] * 100)


def test_verdict_rejects_negative_hours():
    base = _report(10, 10, 10, 10)
    with pytest.raises(ValueError, match="non-negative"):
        evaluate_verdict(base, replace(base, alarm_hours=-1.0), [base] * 100)
