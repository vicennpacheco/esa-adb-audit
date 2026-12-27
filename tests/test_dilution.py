"""Synthetic check of the diagnosis: one case for each way the distance can matter."""

import json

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


def test_it_waits_for_the_measurement_of_f(tmp_path):
    for focus in (False, True):
        folder = tmp_path / f"focus_{focus}"
        folder.mkdir()
        parameters = json.dumps({"parameters": {"focus": focus}})
        (folder / "run.json").write_text(parameters, encoding="utf8")
    folders = [str(tmp_path / "focus_False")] * 2
    with pytest.raises(SystemExit):
        main(["--data", "x", "--run", folders[0], "--focus-run", folders[1], "--out", "x.csv"])
