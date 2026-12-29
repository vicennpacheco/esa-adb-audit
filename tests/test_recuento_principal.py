"""Synthetic checks of the independent training count."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

script = Path(__file__).parents[1] / "docs/resultados/recuento-principal.py"
audit = SimpleNamespace(**runpy.run_path(str(script)))
T = pd.Timestamp("2000-02-01")
H = pd.Timedelta("1h")


def test_active_intersection_and_daily_restart():
    alarms = pd.DataFrame(
        {"start": [T, T + 2 * H, T + 24.5 * H], "end": [T + 1.5 * H, T + 23.9 * H, T + 25 * H]}
    )
    spans = pd.DataFrame({"ID": ["gap", "end", "later"], "start": [T + h * H for h in (1.7, 6, 9)]})
    spans["end"] = spans.start
    assert audit.alerts(alarms, spans, T + 40 * H) == {T + 6 * H: {"end"}, T + 30.5 * H: set()}


def test_reply_at_the_decision_is_still_pending_and_silence_cannot_teach():
    events = pd.DataFrame(
        {"Category": ["Rare Event", "Anomaly"], "end": [T + H, T + 2 * H]},
        index=["r", "a"],
    )
    hits = {T: {"r"}, T + H: set(), T + 2 * H: {"a"}, T + 3 * H: set()}
    vectors = {t: np.zeros((1, 3)) for t in hits}
    assert audit.memory(hits, events, {}, vectors, 0.5) == [True, True, False, False]


def test_fault_wins_and_focus_uses_both_sets_of_channels():
    events = pd.DataFrame({"Category": ["Rare Event", "Anomaly"], "end": [T, T]}, index=["r", "a"])
    x = np.array([[2.0] * 3, [0.0] * 3])
    vectors = {T: x, T + H: x, T - H: x[::-1]}
    history = {T - H: False}
    assert audit.memory({T: {"a", "r"}, T + H: set()}, events, history, vectors, 1, np.ones(2)) == [
        True,
        True,
    ]
    vectors[T - H] = np.array([[1.5] * 3, [2.0] * 3])
    assert audit.memory({T: set()}, events, history, vectors, 1, np.ones(2)) == [True]


def test_tied_distances_and_quiet_query_always_emit():
    x = np.ones((1, 3))
    vectors = {T - H: x, T - 2 * H: x, T: x}
    history = {T - H: False, T - 2 * H: True}
    assert audit.memory({T: set()}, pd.DataFrame(), history, vectors, 0.5) == [True]
    assert audit.memory({T: set()}, pd.DataFrame(), {T - H: False}, vectors, 1, np.ones(1)) == [
        True
    ]


def test_descriptor_preserves_peak_sign_and_uses_population_sd():
    actual = audit.descriptor(np.array([2.0, 2.0]), np.array([-2.0, 4.0]), 2.0)
    np.testing.assert_allclose(actual, [-np.log(1.5), -np.log(3), np.log(151)])


def test_known_rare_requires_strict_end_and_real_overlap():
    events = pd.DataFrame(
        {
            "Category": ["Rare Event"] * 4 + ["Anomaly"],
            "Class": ["x"] * 5,
            "start": [T, T + H, T + 2 * H, T + 5 * H, T + 3 * H],
            "end": [T + H, T + H, T + 4 * H, T + 6 * H, T + 5 * H],
        },
        index=["first", "tie", "split", "touch", "fault"],
    )
    spans = pd.DataFrame(
        {
            "ID": ["split", "split", "touch", "fault", "fault"],
            "start": [T + i * H for i in [2, 4, 5, 3, 5]],
        }
    )
    spans["end"] = spans.start
    known, repeats = audit.categories(events, spans)
    assert known == {"split", "touch", "fault"}
    assert repeats == {"split"}


def test_cooldown_does_not_restart_on_silence():
    hits = {T: {"a"}, T + H: {"a", "b"}, T + 24 * H: set()}
    controls = audit.controls(hits, {"a"})
    assert controls["cooldown_1d"] == [True, False, True]
    assert controls["perfect_class"] == [False, True, True]


def test_short_event_still_visible_at_eight_hours_and_overlap_is_not_normal():
    events = pd.DataFrame(
        {
            "Category": ["Rare Event", "Rare Event", "Anomaly"],
            "start": [T, T + H, T + H],
            "end": [T, T + H, T + H],
        },
        index=["short", "overlap", "fault"],
    )
    spans = events.reset_index(names="ID")
    history, _ = audit.archive(events, spans, T + 48 * H)
    assert history == {T + H * h: h in (7, 9) for h in (6, 7, 8, 9)}


def test_missing_reference_does_not_poison_the_archive():
    x = np.ones((1, 3))
    missing = np.array([audit.descriptor(np.array([]), np.ones(2), 1)])
    vectors = {T - H: missing, T - 2 * H: x, T: x, T + H: missing}
    history = {T - H: False, T - 2 * H: False}
    assert audit.memory({T: set(), T + H: set()}, pd.DataFrame(), history, vectors, 0.5) == [
        False,
        True,
    ]


def test_mixed_reply_protects_future_fault():
    events = pd.DataFrame({"Category": ["Rare Event", "Anomaly"], "end": [T, T]}, index=["r", "a"])
    x = np.ones((1, 3))
    vectors = {T - H: x + 0.7, T: x, T + H: x + 0.25}
    assert audit.memory({T: {"r", "a"}, T + H: set()}, events, {T - H: False}, vectors, 0.5) == [
        True,
        True,
    ]
