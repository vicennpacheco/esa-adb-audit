"""Synthetic check of the diagnosis: one case for each way the distance can matter."""

import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from esa_audit.dilution import compare_distances, main
from esa_audit.experiment import Window
from esa_audit.memory import Example
from esa_audit.training import Case

TIMES = pd.date_range("2000-01-01", periods=4, freq="D")


def channels(*sizes):
    return np.repeat([float(size) for size in sizes], 3)


def synthetic_case():
    notes = pd.DataFrame({"notification_id": range(4), "decision_time": TIMES})
    names = ["quiet", "other", "far", "same"]
    events = pd.DataFrame(
        {
            "event_id": names,
            "category": "anomaly",
            "event_class": "A",
            "start": TIMES,
            "end": TIMES,
            "split": "test",
        }
    )
    matches = pd.DataFrame({"notification_id": range(4), "event_id": names})
    vectors = {0: channels(0.5, 0, 0), 1: channels(3, 0, 0), 2: channels(1.5, 0, 0)}
    vectors[3] = channels(3.7, 0, 0)
    examples = [
        Example("calm@0h", channels(0, 0, 0), "normal"),
        Example("x@0h", channels(3.7, 0, 0), "normal"),
        # Nearer to `other` than x, but only if its quiet channels do not count.
        Example("y@0h", channels(3.3, -0.9, -0.9), "normal"),
    ]
    window = Window(notes, matches, events, set(), set(), 1.0, 0.0)
    return Case("smed", "w", window, vectors, examples, usual=np.ones(3))


def test_each_way_the_distance_matters_is_told_apart():
    table = compare_distances(synthetic_case(), threshold=1).set_index("event_id")
    # Memory A silences the four of them.
    assert table.neighbor_a.to_dict() == {
        "quiet": "calm@0h",
        "other": "x@0h",
        "far": "calm@0h",
        "same": "x@0h",
    }
    assert table.outcome.to_dict() == {
        "quiet": "emitted: nothing stands out",
        "other": "still silenced",
        "far": "emitted: distance",
        "same": "still silenced",
    }
    assert table.neighbor_f["other"] == "y@0h"
    assert table.neighbor_changed.to_dict() == {
        "quiet": False,
        "other": True,
        "far": False,
        "same": False,
    }
    assert table.distance_f["far"] == pytest.approx(1.5)
    assert table.distance_f["other"] == pytest.approx(0.3)


def test_each_distance_comes_from_its_own_memory_and_label():
    case = synthetic_case()
    case.examples.append(Example("fault@0h", channels(5, 0, 0), "anomaly"))
    row = compare_distances(case, threshold=1).set_index("event_id").loc["far"]
    # A divides by the three channels and F only by the one that stands out.
    assert row.distance_a == pytest.approx(1.5 / np.sqrt(3))
    assert row.distance_f == pytest.approx(1.5)
    assert row.distance_f_to_anomaly == pytest.approx(3.5)


def test_f_learns_the_same_answers_as_a():
    case = synthetic_case()
    # Without archive, the second alert can only be compared with the first one.
    case = replace(case, examples=[], vectors=dict.fromkeys(range(4), channels(3, 0, 0)))
    case.window.events["category"] = "rare"
    table = compare_distances(case, threshold=1).set_index("event_id")
    assert "quiet" not in table.index  # Nothing was known yet, so A emitted it.
    assert table.outcome["other"] == "still silenced"
    assert table.distance_f["other"] == 0


def test_it_waits_for_the_measurement_of_f(tmp_path):
    for focus in (False, True):
        folder = tmp_path / f"focus_{focus}"
        folder.mkdir()
        parameters = json.dumps({"parameters": {"focus": focus}})
        (folder / "run.json").write_text(parameters, encoding="utf8")
    folders = [str(tmp_path / "focus_False")] * 2
    with pytest.raises(SystemExit):
        main(["--data", "x", "--run", folders[0], "--focus-run", folders[1], "--out", "x.csv"])


def test_dilution_rejects_wrong_mission_and_nonmonotonic_boundaries(tmp_path):
    run_a = tmp_path / "run_a"
    run_f = tmp_path / "run_f"
    run_a.mkdir()
    run_f.mkdir()
    (run_f / "run.json").write_text(json.dumps({"parameters": {"focus": True}}), encoding="utf8")

    # Wrong mission in run.json.
    meta_m2 = {
        "parameters": {
            "mission": "mission2",
            "focus": False,
            "history_start": "2000-01-01",
            "boundaries": ["2000-04-01", "2000-10-01"],
            "channels": ["channel_1"],
        },
        "chosen": {"gap1h-wait6h": "gap1h-wait6h-ref24h-t1-contrast"},
    }
    (run_a / "run.json").write_text(json.dumps(meta_m2), encoding="utf8")
    with pytest.raises(SystemExit):
        main(
            [
                "--data",
                str(tmp_path / "mission1"),
                "--run",
                str(run_a),
                "--focus-run",
                str(run_f),
                "--out",
                str(tmp_path / "out.csv"),
            ]
        )

    # Non-monotonic boundaries rejected before reading any files.
    meta_bad_dates = {
        **meta_m2,
        "parameters": {
            **meta_m2["parameters"],
            "mission": "mission1",
            "boundaries": ["2006-11-01", "2006-12-01", "2006-11-15"],
        },
    }
    (run_a / "run.json").write_text(json.dumps(meta_bad_dates), encoding="utf8")
    with pytest.raises(ValueError, match="increasing"):
        main(
            [
                "--data",
                str(tmp_path / "mission1"),
                "--run",
                str(run_a),
                "--focus-run",
                str(run_f),
                "--out",
                str(tmp_path / "out.csv"),
            ]
        )
