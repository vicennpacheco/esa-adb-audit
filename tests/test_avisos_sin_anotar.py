"""Hand-counted cases with invented data only."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from esa_audit.experiment import Window
from esa_audit.training import Case

sys.path.insert(0, str(Path(__file__).parents[1] / "docs" / "resultados"))
import avisos_sin_anotar as audit

sys.path.pop(0)


def test_only_emitted_unmatched_notes_teach_later_decisions():
    t = pd.Timestamp("2000-01-01")
    notes = pd.DataFrame(
        {
            "notification_id": range(6),
            "decision_time": t + pd.to_timedelta([0, 0, 1, 1, 2, 3], unit="h"),
        }
    )
    events = pd.DataFrame({"event_id": ["g", "i"], "category": ["gap", "invalid"], "end": [t, t]})
    matches = pd.DataFrame({"notification_id": [0, 1], "event_id": ["g", "i"]})
    w = Window(notes, matches, events, set(), set(), 24, 0)
    # 0.4 is silenced by 0.0, so cannot teach the memory to silence 0.8.
    vectors = {i: np.array([x]) for i, x in enumerate([0, 0, 0, 0, 0.4, 0.8])}
    result = audit.plus(Case("global_std", "w", w, vectors, []))
    assert result.emitted.tolist() == [True, True, True, True, False, True]
    assert result.reason.iloc[4] == "notification:2"


def test_minimum_even_after_a_rebound():
    counts = {6: 4, 5: 10, 5.25: 6, 5.5: 9, 5.75: 5}
    assert audit.choose(counts, 6) == 5.25
    assert audit.choose(counts, 3) is None
    assert audit.choose(counts, 10) == 5


def test_ties_and_tradeoffs():
    assert audit.compare(3, 10, 3, 10) == "tie"
    assert audit.compare(3, 9, 3, 10) == "A+"
    assert audit.compare(3, 10, 3, 9) == "control"
    assert audit.compare(4, 10, 3, 9) == "unresolved"
    assert audit.compare(4, 10, 3, 10) == "A+"


def test_delays_pool_events_not_window_medians():
    t = pd.Timestamp("2000-01-01")
    base = dict.fromkeys("abcdefg", t)
    first = audit.Score(5, 2, 168, {"c": t, "d": t + audit.HOUR, "e": t + 3 * audit.HOUR})
    second = audit.Score(3, 1, 168, {"f": t + 10 * audit.HOUR, "g": t - audit.HOUR, "other": t})
    row = audit.summarize(first + second, base, {"a", "c"})
    assert (row["inherited"], row["new_losses"], row["recovered"]) == ("a", "b", "c")
    assert (row["delayed"], row["median_hours"], row["max_hours"]) == (3, 3, 10)
    assert row["earlier"] == 1 and row["added"] == "other"
    assert row["retained"] == 5 and row["per_week"] == 4


def test_no_real_mode_by_default_or_repeated(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        audit.main(["medir", "--data", str(tmp_path), "--out", str(tmp_path / "out")])
    monkeypatch.setattr(audit.tr, "git", lambda *args: "dirty")
    with pytest.raises(ValueError, match="clean"):
        audit.reserve(tmp_path)
    monkeypatch.setattr(audit.tr, "git", lambda *args: "")
    audit.reserve(tmp_path)
    with pytest.raises(FileExistsError):
        audit.reserve(tmp_path)


def test_wrong_reference_stops_before_plus(monkeypatch):
    monkeypatch.setattr(audit, "plus", lambda *_: pytest.fail("A+ ran"))
    with pytest.raises(ValueError, match="published"):
        audit.verify("mission1", [])


def test_all_levels_match_strict_detector_on_both_sides():
    from esa_audit.global_std import detect, fit_global_std

    index = pd.date_range("2000-01-01", periods=9, freq="h")
    grid = pd.DataFrame(
        {"x": [1, 3, 7, -3, -3.25, 7.26, np.nan, 23, 2], "y": [0, 0, 0, np.nan, 0, 0, 20, 0, -21]},
        index=index,
    )
    spans = pd.DataFrame(columns=["channel", "event_id", "start", "end"])
    ranks, _ = audit.levels(grid, spans, index[2], index[-1] + audit.HOUR)
    assert ranks.tolist() == [0, 0, 1, 2, 60, 61, 61]
    model = fit_global_std(grid.iloc[:2], grid.iloc[:2].isna())
    for i, level in enumerate(audit.LEVELS):
        flags = detect(model, grid.iloc[2:], tol=level).any(axis=1)
        assert flags.equals(ranks > i)


def test_scoring_uses_decision_times_and_ignores_prior_faults():
    t = pd.Timestamp("2000-01-01")
    notes = pd.DataFrame(
        {"notification_id": [0, 1, 2], "decision_time": [t + audit.HOUR, t, t + 2 * audit.HOUR]}
    )
    matches = pd.DataFrame({"notification_id": [0, 1, 2], "event_id": ["x", "x", "old"]})
    events = pd.DataFrame(
        {"event_id": ["x", "old"], "category": "anomaly", "split": ["test", "train"]}
    )
    score = audit.scorer(Window(notes, matches, events, set(), set(), 24, 0))
    assert score({0, 1, 2}).first == {"x": t}
    assert score({0, 2}).first == {"x": t + audit.HOUR}
    assert score({2}).unannotated == 0
    with pytest.raises(ValueError, match="two windows"):
        score({0}) + score({1})


def test_missing_threshold_leaves_total_open():
    s = audit.Score(1, 1, 24, {})
    rows = list(audit.report("fake", "total", {5.0: s, "A": s, "A+": s}, None))
    assert rows[-1]["method"] == "selected" and rows[-1]["comparison"] == "unresolved"


def test_second_reference_mismatch_blocks_both_missions(tmp_path, monkeypatch):
    def fake_inputs(mission, *args):
        return [({"window": "fake", "notifications": 3},)]

    def reference(*args, **kwargs):
        return pd.DataFrame(
            [
                {
                    "window": "fake",
                    "config_id": audit.CONFIG_NAME,
                    "detector": "global_std",
                    "run": "m2-a-elegida",
                    "notifications": 4 if "mission2" in str(args[0]) else 3,
                }
            ]
        )

    monkeypatch.setattr(audit, "inputs", fake_inputs)
    monkeypatch.setattr(pd, "read_csv", reference)
    monkeypatch.setattr(audit, "window_scores", lambda *_: pytest.fail("A+ ran"))
    with pytest.raises(AssertionError, match="notifications"):
        audit.run(tmp_path, tmp_path, {})


def test_invented_outputs_and_random_budget(monkeypatch, tmp_path):
    import json

    mission = audit.tr.MISSIONS["mission1"]
    tiny = audit.tr.Mission("mission1", mission.step, mission.boundaries[:2])
    monkeypatch.setattr(audit.tr, "MISSIONS", {"mission1": tiny})
    monkeypatch.setattr(audit, "DRAWS", 3)
    monkeypatch.setattr(audit, "LEVELS", np.array([5.0, 5.25]))
    monkeypatch.setattr(audit.tr, "peak_memory_mb", lambda: 0)
    monkeypatch.setattr(audit.tr, "git", lambda *args: "fake")
    out = tmp_path / "invented"
    audit.main(["ensayo", "--out", str(out)])
    assert json.loads((out / "run.json").read_text())["invented"]
    notes = pd.read_csv(out / "decisions.csv")
    scores = pd.read_csv(out / "summary.csv")
    assert scores.invented.all() and notes.invented.all()
    total = scores[scores.window == "total"].set_index("method")
    assert total.loc["5.0", "volume"] == 342
    assert total.loc[["draw_0", "draw_1", "draw_2"], "volume"].eq(total.loc["A+", "volume"]).all()
    assert not notes.loc[notes.policy == "A", "source_unannotated"].any()
    assert notes.loc[notes.policy == "A+", "source_unannotated"].any()
