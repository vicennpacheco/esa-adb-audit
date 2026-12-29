"""Synthetic checks that a saved vector is only used for the alert that it describes."""

import json
import subprocess
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_shape import ShapedCase, load_script
from test_training import CHANNELS, START, write_dataset

from esa_audit import training
from esa_audit.experiment import HOUR
from esa_audit.origin import check_smed, load_checked, origin_of, save_checked, vectors_sha256
from esa_audit.provenance import sha256_file


def edges_from(start: pd.Timestamp) -> list[pd.Timestamp]:
    """Return the edges of two windows of one month, after a month of history."""
    return [start + pd.DateOffset(months=n) for n in (1, 2, 3)]


EDGES = edges_from(START)
TSPULSE = Path(__file__).parents[1] / "tools" / "tspulse"


def describe(case, **changes) -> dict:
    known = {"mission": "mission1", "channels": ["a"], "grid": "g", "smed": "s"}
    return origin_of(case, **(known | {"annotations": {"labels.csv": "l"}} | changes))


# The origin of a file.


@pytest.fixture
def case(tmp_path):
    made = ShapedCase(40, 80, 1.0, "clear")
    made.folder = tmp_path / made.name
    made.folder.mkdir()
    return made


def write_all(script, case) -> None:
    """Save the cells and the shape of each alert, in the order of the notifications."""
    origin = describe(case)
    alerts, examples = case.shape_vectors()
    alerts = np.stack([alerts[i] for i in case.window.notes.notification_id])
    examples = np.stack([example.vector for example in examples])
    ones = {"alerts": np.ones((len(alerts), 512, 1)), "examples": np.ones((len(examples), 512, 1))}
    save_checked(case.folder / "cells.npz", origin, **ones)
    cells = sha256_file(case.folder / "cells.npz")
    extra = {"cells_sha256": cells, "revision": script.REVISION, "checked": True}
    extra["vectors_sha256"] = vectors_sha256({"alerts": alerts, "examples": examples})
    save_checked(case.folder / "tspulse.npz", origin, alerts=alerts, examples=examples, **extra)


def test_the_right_vectors_are_read_in_order(case):
    script = load_script()
    write_all(script, case)
    alerts, examples = script.saved_vectors(case, describe(case))
    expected, archive = case.shape_vectors()
    assert list(alerts) == case.window.notes.notification_id.tolist()
    assert all(np.array_equal(alerts[i], expected[i]) for i in alerts)
    assert [example.key for example in examples] == [example.key for example in archive]


def test_the_same_alerts_in_another_order_are_refused(case):
    # Found in review: with valid files, R of 3b fell from 10/10 to 0/10 without any error.
    script = load_script()
    write_all(script, case)
    case.window = replace(case.window, notes=case.window.notes.iloc[::-1])
    with pytest.raises(ValueError, match="alerts"):
        script.saved_vectors(case, describe(case))


def test_the_same_examples_in_another_order_are_refused(case):
    script = load_script()
    write_all(script, case)
    case.moments = case.moments.iloc[::-1]
    with pytest.raises(ValueError, match="examples"):
        script.saved_vectors(case, describe(case))


@pytest.mark.parametrize("field", list(describe(ShapedCase(40, 80, 1.0, "clear"))))
def test_a_change_in_any_field_is_named(case, field):
    origin = describe(case)
    rows = {"alerts": np.ones((len(origin["alerts"]), 3))}
    rows["examples"] = np.ones((len(origin["examples"]), 3))
    save_checked(case.folder / "A.npz", origin, **rows)
    assert set(load_checked(case.folder / "A.npz", origin, (3,))) >= {"alerts", "examples"}
    with pytest.raises(ValueError, match=f"other {field}$"):
        load_checked(case.folder / "A.npz", origin | {field: "changed"}, (3,))
    missing = {name: value for name, value in origin.items() if name != field}
    save_checked(case.folder / "A.npz", missing, **rows)
    with pytest.raises(ValueError, match=f"other {field}$"):
        load_checked(case.folder / "A.npz", origin, (3,))


def test_the_annotations_include_the_events_that_were_used(case):
    before = describe(case)
    case.manifest.events.loc[0, "end"] += pd.Timedelta("1h")  # The files are still the same.
    after = describe(case)
    assert [name for name in before if before[name] != after[name]] == ["annotations"]


def test_the_annotations_include_the_channels_of_each_event(case):
    before = describe(case)
    case.manifest.intervals.loc[0, "channel"] = "b"  # The dates of the event are still the same.
    after = describe(case)
    assert [name for name in before if before[name] != after[name]] == ["annotations"]


@pytest.mark.parametrize("wrong", [{"size": (4,)}, {"alerts": 1}, {"examples": 1}])
def test_the_sizes_must_be_exact(case, wrong):
    origin = describe(case)
    rows = {
        name: np.ones((len(origin[name]) + wrong.get(name, 0), 3))
        for name in ("alerts", "examples")
    }
    save_checked(case.folder / "A.npz", origin, **rows)
    with pytest.raises(ValueError, match="shape"):
        load_checked(case.folder / "A.npz", origin, wrong.get("size", (3,)))


def test_a_file_without_origin_is_refused(case):
    np.savez(case.folder / "A.npz", alerts=np.ones((1, 3)), examples=np.ones((1, 3)))
    with pytest.raises(ValueError, match="does not say"):
        load_checked(case.folder / "A.npz", describe(case), (3,))


@pytest.mark.parametrize(
    "wrong", ["cells", "checked", "revision", "one value", "a whole row", "order"]
)
def test_the_shape_must_be_complete_and_checked(case, wrong):
    script = load_script()
    write_all(script, case)
    path = case.folder / "tspulse.npz"
    saved = dict(np.load(path))
    if wrong == "one value":
        saved["alerts"][0, 5] = np.nan
    elif wrong == "a whole row":  # Its cells are not empty, so the vector cannot be missing.
        saved["alerts"][0] = np.nan
    elif wrong == "order":  # Found in review: only the rows change, not the notes.
        saved["alerts"] = saved["alerts"][::-1]
    else:
        saved |= {"cells": {"cells_sha256": "x"}, "checked": {"checked": False}}.get(
            wrong, {"revision": "x"}
        )
    np.savez(path, **saved)
    with pytest.raises(ValueError, match="Extract"):
        script.saved_vectors(case, describe(case))


# The alarms of SMED.


def add_sidecars(data: Path, mission: str = "mission1", edges=EDGES) -> None:
    """Write beside each window of alarms what run_smed.py writes."""
    channels = {f"{c}.parquet": sha256_file(data / "channels" / f"{c}.parquet") for c in CHANNELS}
    for start, end in pairwise(edges):
        path = data / "smed" / f"{training.window_name(start, end)}.parquet"
        note = {
            "commit": "abc",
            "uncommitted_changes": False,
            "mission": mission,
            "dates": {
                "warmup_start": "2000-01-01T00:00:00",
                "score_start": start.isoformat(),
                "score_end": end.isoformat(),
            },
            "channels": CHANNELS,
            "parameters": {"max_gap": "0 days 01:00:00"},
            "labels_sha256": {"labels.csv": sha256_file(data / "labels.csv")},
            "channels_sha256": channels,
            "output_sha256": {path.name: sha256_file(path)},
        }
        path.with_suffix(".json").write_text(json.dumps(note), encoding="utf8")


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    data = write_dataset(tmp_path_factory.mktemp("origin") / "mission1")
    # Each window alerts of one rare and of one fault.
    for (start, end), days in zip(pairwise(EDGES), [(35, 45), (65, 75)], strict=True):
        alarms = START + pd.to_timedelta(days, unit="D")
        path = data / "smed" / f"{training.window_name(start, end)}.parquet"
        pd.DataFrame({"start": alarms, "end": alarms + HOUR}).to_parquet(path)
    add_sidecars(data)
    return data


def ask_smed(data: Path) -> dict:
    path = data / "smed" / f"{training.window_name(*EDGES[:2])}.parquet"
    labels = sha256_file(data / "labels.csv")
    return check_smed(path, "mission1", *EDGES[:2], channels=CHANNELS, labels_sha256=labels)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        (None, None),
        ("uncommitted_changes", True),
        ("output_sha256", {}),
        ("mission", "mission2"),
        ("score_start", "2006-02-01T00:00:00"),
        ("score_end", "2007-02-01T00:00:00"),
        ("warmup_start", "2000-02-01T00:00:00"),
        ("channels", CHANNELS[:1]),
        ("max_gap", "0 days 00:10:00"),
        ("labels_sha256", {"labels.csv": "x"}),
    ],
)
def test_the_alarms_must_say_where_they_come_from(dataset, monkeypatch, field, value):
    note = ask_smed(dataset)
    assert note["commit"] == "abc"
    changed = {field: value}
    if field == "max_gap":
        changed = {"parameters": changed}
    elif field in ("score_start", "score_end", "warmup_start"):
        changed = {"dates": note["dates"] | changed}
    if field is None:
        monkeypatch.setattr(Path, "is_file", lambda self: self.suffix != ".json")
    else:
        monkeypatch.setattr(json, "loads", lambda text: note | changed)
    with pytest.raises(ValueError, match=field or "no JSON"):
        ask_smed(dataset)


# Every step, one after another, with a made-up model.


@pytest.fixture
def steps(tmp_path, dataset, monkeypatch):
    """Return a function that runs each step on two made-up windows."""
    small = replace(training.MISSIONS["mission1"], boundaries=tuple(EDGES))
    monkeypatch.setitem(training.MISSIONS, "mission1", small)
    monkeypatch.syspath_prepend(str(TSPULSE))
    import encode

    def fake(count, threads, offline):
        return lambda values, mask: np.repeat(values.std(axis=0), 240)

    monkeypatch.setattr(encode, "load_encoder", fake)
    script = load_script()
    monkeypatch.setattr(script, "CHANNELS", 2)
    monkeypatch.setattr(script, "HISTORY_START", START)
    monkeypatch.setattr(script, "git", lambda *words: "" if words[0] == "status" else "HEAD")
    folder = tmp_path / "new"

    def go(step: str, *options: str) -> None:
        if step == "encode":
            encode.main(["--folder", str(folder / "mission1"), *options])
            return
        script.main(["--data", str(dataset.parent), "--folder", str(folder), step, *options])

    return go, folder


def previous(tmp_path) -> Path:
    columns = ["bench", "window", "event_id", "category", "clear", "hit", "confused"]
    rows = [
        ("A", "w", "rare_2", "rare", True, True, False),
        ("A", "w", "old", "anomaly", False, False, True),
    ]
    pd.DataFrame(rows, columns=columns).to_csv(tmp_path / "before.csv", index=False)
    return tmp_path / "before.csv"


def test_every_step_runs_in_order_and_refuses_what_changed(steps, tmp_path, dataset):
    go, folder = steps
    measure = ["medir", "--previous", str(previous(tmp_path)), "--out"]
    go("preparar")
    made = {path: path.read_bytes() for path in folder.rglob("*.np?")}
    assert len(made) == 5  # The grid, and A and the cells of two windows.
    go("preparar")  # Everything is there: it only checks.
    assert all(path.read_bytes() == content for path, content in made.items())
    go("encode")
    with pytest.raises(ValueError, match="Extract"):
        go(*measure, str(tmp_path / "early"))
    assert not (tmp_path / "early").exists()
    go("encode", "--check")
    go(*measure, str(tmp_path / "out"))
    tables = {path.stem: pd.read_csv(path) for path in (tmp_path / "out").glob("*.csv")}
    assert set(tables["resumen"].bench) == {"A", "3a", "3b"}
    changes = tables["antecedentes"].set_index("what")
    assert changes.loc["anomalies"].tolist() == [1, 2, "old", "fault_2 fault_3"]
    assert changes.loc["rares"].tolist()[:2] == [1, 2]
    note = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf8"))
    window = training.window_name(*EDGES[:2])
    assert note["files"][window]["A"] == sha256_file(folder / "mission1" / window / "A.npz")
    assert note["origins"][window]["smed_note"]["commit"] == "abc"

    # The grid is the last thing that changes, so nothing else needs to be made again.
    grid = folder / "rejilla" / "grid.npy"
    content = bytearray(grid.read_bytes())
    content[-1] ^= 1
    grid.write_bytes(content)
    for step in (["preparar"], [*measure, str(tmp_path / "late")]):
        with pytest.raises(ValueError, match="grid"):
            go(*step)


def test_the_alarms_and_the_grid_must_come_from_the_same_channels(steps, dataset, monkeypatch):
    go, folder = steps
    path = dataset / "smed" / f"{training.window_name(*EDGES[1:])}.json"
    content = path.read_text(encoding="utf8")
    note = json.loads(content)
    note["channels_sha256"]["channel_1.parquet"] = "other"
    path.write_text(json.dumps(note), encoding="utf8")
    try:
        with pytest.raises(ValueError, match="channels_sha256"):
            go("preparar")
    finally:
        path.write_text(content, encoding="utf8")
    assert not list(folder.rglob("A.npz"))


def test_the_alarms_may_come_from_another_clean_commit(steps, dataset):
    go, _ = steps  # The commit of the measurement is "HEAD" and that of the alarms, "abc".
    assert ask_smed(dataset)["commit"] == "abc"
    go("preparar")


def test_the_alarms_must_be_newer_than_the_fix_of_smed():
    script = load_script()
    for commit in ("51983b1", "0" * 40):  # Before the fix, and unknown.
        with pytest.raises(ValueError, match="without the fix"):
            script.check_smed_commit(commit)


@pytest.mark.parametrize("known", ["edcdb89", "ae1db1e"])
def test_the_fix_counts_in_its_branch_and_in_main(monkeypatch, known):
    script = load_script()

    def git(*words):
        assert words[:2] == ("merge-base", "--is-ancestor") and words[3] == "abc"
        if words[2] != known:
            raise subprocess.CalledProcessError(1, "git")

    monkeypatch.setattr(script, "git", git)
    script.check_smed_commit("abc")


@pytest.mark.parametrize("field", ["channels", "history_start"])
def test_a_grid_with_other_columns_or_dates_is_refused(steps, field):
    go, folder = steps
    go("preparar")
    path = folder / "rejilla" / "run.json"
    note = json.loads(path.read_text(encoding="utf8"))
    changed = {"channels": note["parameters"]["channels"][::-1], "history_start": "2001-01-01"}
    note["parameters"][field] = changed[field]
    path.write_text(json.dumps(note), encoding="utf8")
    with pytest.raises(ValueError, match="other channels or dates"):
        go("preparar")


def test_the_earlier_counts_leave_mission2_out(tmp_path):
    script = load_script()
    before = pd.read_csv(previous(tmp_path)).assign(mission="mission1")
    both = pd.concat([before, before.assign(mission="mission2", event_id=["x", "y"])])
    found = script.differences(both, before).set_index("what")
    assert found.loc["rares", ["before", "gone"]].fillna("").tolist() == [1, ""]


def test_a_link_to_another_folder_is_refused(steps, dataset, monkeypatch):
    go, folder = steps
    resolve = Path.resolve

    def linked(self, strict=False):
        found = resolve(self, strict)
        return found.parents[1] / "mission2" / "smed" if found.name == "smed" else found

    monkeypatch.setattr(Path, "resolve", linked)
    with pytest.raises(ValueError, match="resolves outside the mission1 folder"):
        go("preparar")
    assert not folder.exists()


def test_the_folder_has_no_default(steps, capsys):
    script = load_script()
    with pytest.raises(SystemExit):
        script.main(["--data", "x", "preparar"])
    assert "--folder" in capsys.readouterr().err
