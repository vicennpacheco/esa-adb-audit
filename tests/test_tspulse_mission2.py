"""Synthetic checks of the last test of TSPulse. Expected numbers were worked out by hand."""

import importlib.util
import json
import sys
from dataclasses import replace
from fractions import Fraction
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from test_origin import TSPULSE, add_sidecars, edges_from
from test_precedents import START, small_window
from test_shape import RESULTS
from test_training import CHANNELS, START_2, write_dataset

from esa_audit import training
from esa_audit.bench import first_alerts
from esa_audit.experiment import HOUR
from esa_audit.memory import Example, NearestMemory
from esa_audit.precedents import Shelf, chance_all
from esa_audit.provenance import sha256_file


def load_script(name: str = "tspulse_mission2"):
    sys.path.insert(0, str(RESULTS))
    try:
        spec = importlib.util.spec_from_file_location(name, RESULTS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


script = load_script()


class SmallCase:
    """A window made of (event, category, class, first hour, last hour).

    The events that end before hour 0 are its archive.
    """

    def __init__(self, *rows: tuple[str, str, str, float, float], name: str = "w") -> None:
        self.name, self.window = name, small_window(*rows)
        self.first = first_alerts(self.window)
        events = self.window.events
        self.manifest = SimpleNamespace(events=events)
        past = events[events.end < START]
        labels = np.where(past.category == "anomaly", "anomaly", "normal")
        self.moments = pd.DataFrame({"key": past.event_id + "@6h", "label": labels})

    def alert(self, event_id: str) -> int:
        """Return the first alert of an event."""
        return self.first.set_index("event_id").notification_id[event_id]

    def signal(self, **values: float) -> tuple[dict[int, np.ndarray], list[Example]]:
        """Describe each event with one number, zero by default. NaN means without descriptor."""
        alerts = {i: np.zeros(1) for i in self.window.notes.notification_id}
        for event_id in set(values) & set(self.first.event_id):
            alerts[self.alert(event_id)] = np.array([values[event_id]])
        rows = [
            (r.key, values.get(r.key.split("@")[0], 0.0), r.label)
            for r in self.moments.itertuples()
        ]
        return alerts, [Example(k, np.array([v]), label) for k, v, label in rows if np.isfinite(v)]


def measure(case: SmallCase, **values: float) -> dict[str, pd.DataFrame]:
    """Measure one window. The figures of its controls are taken as the expected ones."""
    expected = script.known_figures(script.controls(case))
    return script.run(
        [case], lambda case, variant: case.signal(**values), expected=expected, repeats=50
    )


def tspulse(table: pd.DataFrame, key: str = "event_id") -> pd.DataFrame:
    return table[table.variant == "TSPulse"].set_index(key)


# The controls.


def test_the_controls_do_not_need_descriptors():
    case = SmallCase(
        ("old", "rare", "x", -50, -49), ("f", "anomaly", "y", -30, -29), ("r", "rare", "x", 1, 2)
    )
    whole = tspulse(measure(case)["eventos"]).loc["r"]
    assert whole.hit and whole.recent_hit and whole.any_hit
    without_alert = tspulse(measure(case, r=np.nan)["eventos"]).loc["r"]
    assert (without_alert.shown, without_alert.hit, without_alert.shown_units) == (0, False, "")
    without_case = tspulse(measure(case, old=np.nan)["eventos"]).loc["r"]
    assert (without_case.shown_units, without_case.hit) == ("f", False)
    for row in (whole, without_alert, without_case):
        assert row.recent_hit and row.any_hit and row.chance_hit == 1
        assert (row.known, row.recent_units, row.any_units) == (2, "old", "f old")
    # Chance with only the cases that TSPulse could show.
    found = [r.chance_hit_available for r in (whole, without_alert, without_case)]
    assert found == [1, 0, 0]


def test_a_fault_without_descriptor_is_told_apart_but_fails_too():
    case = SmallCase(("old", "rare", "x", -50, -49), ("f", "anomaly", "y", 1, 2))
    [row] = tspulse(measure(case)["resumen"], "variant").itertuples()
    assert (row.only_normal, row.faults, row.faults_covered) == (1, 1, 1)
    assert row.only_normal_ids == "f" and row.only_normal_upper == 1
    [row] = tspulse(measure(case, f=np.nan)["resumen"], "variant").itertuples()
    assert (row.only_normal, row.faults, row.faults_covered) == (0, 1, 0)
    assert (row.alerts, row.alerts_without_descriptor) == (1, 1)
    assert (row.chance_only_normal, row.chance_only_normal_available) == (1, 0)
    # The verdict does count it, so a missing descriptor never helps.
    for value in (0.0, np.nan):
        verdict = measure(case, f=value)["criterios"].set_index("criterion")
        assert verdict["count"]["b"] == 1
    [row] = tspulse(measure(case, old=np.nan)["resumen"], "variant").itertuples()
    assert (row.examples, row.examples_without_descriptor) == (1, 1)


def test_the_last_identifier_is_the_most_recent_of_a_tie():
    rows = [(name, "rare", "y", -50, -49) for name in "bcd"]
    case = SmallCase(("a", "rare", "x", -50, -49), *rows, ("r", "rare", "x", 1, 2))
    row = script.controls(case).set_index("event_id").loc["r"]
    assert row.recent_units == row.any_units == "d c b"
    assert not row.recent_hit and not row.any_hit


def test_the_calendar_shows_normals_and_the_other_control_any_case():
    faults = [(f"f{n}", "anomaly", "y", -40 + 5 * n, -39 + 5 * n) for n in range(3)]
    case = SmallCase(
        ("old", "rare", "x", -90, -89),
        *faults,
        ("r", "rare", "x", 1, 2),
        ("g", "anomaly", "y", 40, 41),
    )
    table = script.controls(case).set_index("event_id")
    assert table.recent_units["r"] == "old" and table.any_units["r"] == "f2 f1 f0"
    assert table.recent_hit["r"] and not table.any_hit["r"]
    assert table.recent_only_normal["g"] and not table.any_only_normal["g"]
    assert table.chance_hit["r"] == Fraction(3, 4)  # One right case of four, three draws.


def test_an_episode_that_becomes_a_fault_leaves_the_calendar():
    # One episode: its first alert is answered "normal" at hour 20 and its second one, "anomaly".
    case = SmallCase(
        ("old", "rare", "x", -50, -49),
        ("r1", "rare", "x", 1, 20),
        ("f", "anomaly", "y", 20.5, 40),
        ("r2", "rare", "x", 100, 101),
    )
    assert case.window.notes.episode_id.tolist() == [1, 1, 2]  # Episode 0 is that of `old`.
    table = script.controls(case).set_index("event_id")
    assert table.recent_units["f"] == table.any_units["f"] == "episode:1 old"
    assert table.recent_units["r2"] == "old" and table.any_units["r2"] == "episode:1 old"
    panel = tspulse(measure(case, r2=0.0, f=np.nan)["eventos"]).loc["r2"]
    # The anomaly wins the tie of distance, although its own alert has no descriptor.
    assert panel.shown_units == "episode:1 old"


# TSPulse beside them.


def test_equal_distances_put_the_fault_first_and_then_the_first_one_known():
    case = SmallCase(
        ("n2", "rare", "x", -50, -49),
        ("n1", "rare", "x", -40, -39),
        ("f", "anomaly", "y", -30, -29),
        ("r", "rare", "x", 1, 2),
    )
    panel = tspulse(measure(case, n1=1, n2=1, f=1 + 5e-10)["eventos"]).loc["r"]
    assert panel.shown_units == "f n2 n1"


def shared_alert() -> SmallCase:
    """One alert with two rares of a class and a fault, and another one with a rare."""
    return SmallCase(
        ("old", "rare", "x", -90, -89),
        *[(f"n{n}", "rare", "z", -50 + n, -49.5 + n) for n in range(3)],
        ("r1", "rare", "x", 1, 1.5),
        ("r2", "rare", "x", 2, 2.5),
        ("g", "anomaly", "y", 3, 4),
        ("r3", "rare", "z", 40, 41),
    )


def test_a_rare_and_a_fault_of_the_same_alert_count_each_on_its_side():
    case = shared_alert()
    assert case.alert("r1") == case.alert("r2") == case.alert("g")
    tables = measure(case, n0=5, n1=5, n2=5)
    events = tspulse(tables["eventos"])
    assert events.hit[["r1", "r2"]].all() and not events.recent_hit[["r1", "r2"]].any()
    assert events.only_normal["g"] and not events.only_normal["r1"]
    row = tspulse(tables["resumen"], "variant").iloc[0]
    assert (row.rares, row.faults, row.only_normal) == (3, 1, 1)


def test_the_sign_test_counts_each_alert_once():
    tables = measure(shared_alert(), n0=5, n1=5, n2=5)
    row = tspulse(tables["signos"], "variant").iloc[0]
    assert (row.alerts, row.won, row.lost, row.both, row.neither) == (2, 1, 0, 1, 0)
    assert row.p_value == 0.5
    [change] = tspulse(tables["diferencias"], "variant").itertuples()
    assert (change.event_ids, change.event_class, change.only) == ("r1 r2", "x", "descriptor")


def test_the_overlap_counts_each_alert_once():
    # The shared alert shows old, n0 and n1. Only the two last ones are among the most recent.
    row = tspulse(measure(shared_alert(), n0=5, n1=5, n2=5)["resumen"], "variant").iloc[0]
    later = tspulse(measure(shared_alert(), n0=5, n1=5, n2=5)["eventos"]).loc["r3"]
    assert row.shown == 3 + later.shown
    assert row.also_recent == 2 + later.also_recent


@pytest.mark.parametrize(
    ("won", "lost", "p_value"), [(42, 27, 0.04559), (3, 0, 0.125), (1, 1, 0.75), (0, 0, 1)]
)
def test_the_exact_sign_test_has_one_tail(won, lost, p_value):
    assert script.sign_test(won, lost) == pytest.approx(p_value, abs=5e-6)


def test_the_groups_add_up_and_leave_the_main_class_out():
    rows = [("a", "rare", "class_19", -50, -49), ("b", "rare", "x", -40, -39)]
    rows += [("r1", "rare", "class_19", 1, 2), ("r2", "rare", "x", 40, 41)]
    table = tspulse(measure(SmallCase(*rows))["grupos"], "group")
    assert table.rares.to_dict() == {"all": 2, "all but class_19": 1, "w": 2, "class_19": 1, "x": 1}
    for name in ("hit", "recent_hit", "any_hit", "chance_hit"):
        own = table[name]
        assert own["all"] == own["w"] == own["class_19"] + own["x"]
        assert own["all but class_19"] == own["x"]


def test_among_normals_alone_the_faults_take_no_place():
    case = SmallCase(
        ("old", "rare", "x", -90, -89),
        *[(f"n{n}", "rare", "z", -70 + n, -69.5 + n) for n in range(3)],
        *[(f"f{n}", "anomaly", "y", -50 + n, -49.5 + n) for n in range(3)],
        ("r", "rare", "x", 1, 2),
    )
    # The three faults are the nearest cases, and then `old`.
    tables = measure(case, old=1, n0=2, n1=3, n2=4)
    events = tables["eventos"].set_index("variant")
    assert events.shown_units["TSPulse"] == "f0 f1 f2"
    assert events.shown_units["TSPulse, only normals"] == "old n0 n1"
    assert events.recent_units.unique().tolist() == ["n2 n1 n0"]
    assert events.hit.tolist() == [False, True, False]
    # Chance draws three of the four normals there.
    assert events.chance_hit_available["TSPulse, only normals"] == Fraction(3, 4)
    signs = tables["signos"].set_index("variant")
    assert signs.won.to_dict() == {"TSPulse": 0, "TSPulse, only normals": 1, "A": 0}
    assert tables["criterios"]["count"].tolist() == [0, 0]  # It cannot change the verdict.


def test_it_says_how_many_faults_were_known_and_where_the_cases_come_from():
    case = SmallCase(
        ("old", "rare", "x", -50, -49),
        ("f", "anomaly", "y", -30, -29),
        ("r1", "rare", "x", 1, 2),
        ("g", "anomaly", "y", 40, 41),
        ("r2", "rare", "x", 80, 81),
    )
    tables = measure(case, old=5)
    events = tspulse(tables["eventos"])
    assert events.known_faults.to_dict() == {"r1": 1, "g": 1, "r2": 2}
    assert events.known_episodes.to_dict() == {"r1": 0, "g": 1, "r2": 2}
    assert events.shown_units["r2"].split() == ["f", "episode:3", "episode:2"]
    assert events.shown_episodes.to_dict() == {"r1": 0, "g": 1, "r2": 2}
    row = tspulse(tables["resumen"], "variant").iloc[0]
    assert row.shown_episodes == 3
    assert row.chance_episodes == pytest.approx(0 + 3 * 1 / 3 + 3 * 2 / 4)


@pytest.mark.parametrize(("end", "tied"), [(-49, True), (-48, False)])
def test_it_says_when_the_identifier_decides_the_third_place(end, tied):
    rows = [(name, "rare", "y", -50, end) for name in "bcd"]
    case = SmallCase(("a", "rare", "x", -50, -49), *rows, ("r", "rare", "x", 1, 2))
    assert script.controls(case).recent_tied.tolist() == [tied]


# The two conditions, and when to stop.


@pytest.mark.parametrize(
    ("hit", "only_normal", "covered", "passes"),
    [
        (133, 1, 13, [True, True]),
        (132, 1, 13, [False, True]),
        (133, 2, 13, [True, False]),
        # An anomaly that shows nothing fails like one that shows only normals.
        (133, 0, 12, [True, True]),
        (133, 1, 12, [True, False]),
        (133, 0, 11, [True, False]),
    ],
)
def test_each_condition_has_its_own_limit(hit, only_normal, covered, passes):
    row = {"hit": hit, "rares": 160, "only_normal": only_normal, "faults": 13}
    table = script.judge(row | {"faults_covered": covered})
    assert table.passes.tolist() == passes
    assert table[["count", "total", "limit"]].to_numpy().tolist() == [
        [hit, 160, 133],
        [only_normal + 13 - covered, 13, 1],
    ]


def test_the_verdict_is_that_of_tspulse_and_not_that_of_a():
    case = SmallCase(
        ("old", "rare", "x", -90, -89),
        *[(f"n{n}", "rare", "z", -50 + n, -49.5 + n) for n in range(3)],
        ("f", "anomaly", "y", -20, -19),
        ("r", "rare", "x", 1, 2),
        ("g", "anomaly", "y", 40, 41),
    )
    # Only TSPulse finds `old`, and only A finds `f`.
    signals = {
        "TSPulse": case.signal(n0=5, n1=5, n2=6, f=9),
        "A": case.signal(old=9, n0=5, n1=5, n2=6),
    }
    expected = script.known_figures(script.controls(case))
    tables = script.run(
        [case], lambda case, variant: signals[variant], expected=expected, repeats=1
    )
    rows = tables["resumen"].set_index("variant")[["hit", "only_normal"]]
    assert rows.loc[["TSPulse", "A"]].to_numpy().tolist() == [[1, 1], [0, 0]]
    assert tables["criterios"]["count"].tolist() == rows.loc["TSPulse"].tolist()


def test_the_known_figures_are_those_of_the_table_of_the_protocol():
    text = (RESULTS / "tspulse-mission2-protocolo.md").read_text("utf8")
    names = {"**Todos**": "all", "Otras 7 clases": "other"}
    names |= {f"Clase {n}": f"class_{n}" for n in (19, 30, 20, 18)}
    names["Todos menos la clase 19"] = "all but class_19"
    seen = {}
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if line.startswith("|") and cells[0] in names and len(cells) == 4:
            values = [cell.strip("*").replace(",", ".").split("/") for cell in cells[1:]]
            hits = [float(value) for value, _ in values]
            seen[names[cells[0]]] = [int(values[0][1]), *hits]
    assert seen == {name: script.EXPECTED[name] for name in names.values()}
    assert "| **Averías con solo casos normales** | 13/13 | 6/13 | 10,22/13 |" in text
    ends = ["faults", "recent_only_normal", "any_only_normal", "chance_only_normal"]
    assert [script.EXPECTED[name] for name in ends] == [13, 13, 6, 10.22]
    assert (script.EXPECTED["rares"], script.EXPECTED["rare_alerts"]) == (160, 157)


NAMES = ["rares", "rare_alerts", "faults", "recent_only_normal", "any_only_normal"]


@pytest.mark.parametrize("name", [*NAMES, "chance_only_normal", "all", "other"])
def test_a_control_that_does_not_match_stops_before_looking_at_tspulse(name, capsys):
    case = shared_alert()
    expected = script.known_figures(script.controls(case))
    assert expected["rare_alerts"] == 2 and expected["rares"] == 3
    assert expected["all"][:3] == expected["other"][:3]
    if name in ("all", "other"):
        expected[name][1] += 1
    else:
        expected[name] += 1

    def forbidden(*_):
        pytest.fail("It looked at the vectors")

    with pytest.raises(ValueError, match=f"{name}: "):
        script.run([case], forbidden, expected=expected, reserve=forbidden, repeats=1)
    assert capsys.readouterr().out == ""


def test_the_measurement_is_reserved_before_looking_at_the_vectors():
    case = shared_alert()

    def reserve():
        raise FileExistsError

    with pytest.raises(FileExistsError):
        script.run(
            [case],
            lambda *_: pytest.fail("It looked at the vectors"),
            expected=script.known_figures(script.controls(case)),
            reserve=reserve,
            repeats=1,
        )


# Every step of Mission2, one after another, with a made-up model.

EDGES = edges_from(START_2)


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    data = write_dataset(tmp_path_factory.mktemp("last") / "mission2", start=START_2)
    for (start, end), days in zip([EDGES[:2], EDGES[1:]], [(35, 45), (65, 75)], strict=True):
        alarms = START_2 + pd.to_timedelta(days, unit="D")
        path = data / "smed" / f"{training.window_name(start, end)}.parquet"
        pd.DataFrame({"start": alarms, "end": alarms + HOUR}).to_parquet(path)
    add_sidecars(data, "mission2", EDGES)
    return data


FIGURES = {"rares": 2, "rare_alerts": 2, "faults": 2, "any_only_normal": 0}


@pytest.fixture
def steps(tmp_path, dataset, monkeypatch):
    """Return a function that runs each step on two made-up windows of Mission2."""
    small = replace(training.MISSIONS["mission2"], boundaries=tuple(EDGES))
    monkeypatch.setitem(training.MISSIONS, "mission2", small)
    monkeypatch.syspath_prepend(str(TSPULSE))
    import encode

    def fake(count, threads, offline):
        assert count == 2
        return lambda values, mask: np.repeat(values.std(axis=0), 240)

    monkeypatch.setattr(encode, "load_encoder", fake)
    shared = sys.modules["tspulse"]  # The steps of Mission1, which this script reuses.
    monkeypatch.setattr(shared, "CHANNELS_2", 2)
    monkeypatch.setattr(shared, "HISTORY_START", START_2)
    for module in (shared, script):
        monkeypatch.setattr(module, "git", lambda *words: "" if words[0] == "status" else "HEAD")
    monkeypatch.setattr(script, "EXPECTED", FIGURES)
    folder = tmp_path / "new"

    def go(step: str, *options: str) -> None:
        if step == "encode":
            encode.main(["--folder", str(folder / "mission2"), *options])
            return
        script.main(["--data", str(dataset.parent), "--folder", str(folder), step, *options])

    return go, folder


def test_every_step_runs_in_order(steps, tmp_path, monkeypatch, capsys):
    go, folder = steps
    out = tmp_path / "out"
    go("preparar")
    parameters = json.loads((folder / "rejilla" / "run.json").read_text("utf8"))["parameters"]
    assert parameters["mission"] == "mission2" and parameters["channels"] == CHANNELS
    window = training.window_name(*EDGES[:2])
    cells = np.load(folder / "mission2" / window / "cells.npz")
    assert cells["alerts"].shape[1:] == (512, 2)
    assert np.load(folder / "rejilla" / "grid.npy").shape == (92 * 4800, 2)  # Every 18 seconds.
    go("encode")
    with pytest.raises(ValueError, match="Extract"):
        go("medir", "--out", str(out))
    go("encode", "--check")

    capsys.readouterr()
    with monkeypatch.context() as patch:
        patch.setattr(script, "EXPECTED", FIGURES | {"any_only_normal": 1})
        with pytest.raises(ValueError, match="any_only_normal"):
            go("medir", "--out", str(out))
    assert not (folder / "medida.json").exists()  # Nothing was seen: it can be measured.
    assert capsys.readouterr().out == ""
    assert not list(tmp_path.glob("out*"))

    go("medir", "--out", str(out))
    assert not list(tmp_path.glob("*.partial"))
    summary = pd.read_csv(out / "resumen.csv").set_index("variant")
    assert summary.index.tolist() == ["TSPulse", "TSPulse, only normals", "A"]
    assert (summary[["rares", "faults", "recent_hit", "any_hit"]] == 2).all(axis=None)
    assert set(pd.read_csv(out / "criterios.csv").criterion) == {"a", "b"}
    note = json.loads((out / "run.json").read_text("utf8"))
    assert note["commit"] == "HEAD" and not note["invented"] and note["known_figures"] == FIGURES
    assert note["boundaries"] == [str(edge.date()) for edge in EDGES]
    for name in ("A", "cells", "tspulse"):
        saved = folder / "mission2" / window / f"{name}.npz"
        assert note["files"][window][name] == sha256_file(saved)
    assert note["origins"][window]["smed_note"]["commit"] == "abc"

    before = {path: path.read_bytes() for path in out.iterdir()}
    for name in ("out", "another"):  # Another name does not give a second chance.
        with pytest.raises(SystemExit):
            go("medir", "--out", str(tmp_path / name))
        assert "already measured" in capsys.readouterr().err
    assert not (tmp_path / "another").exists()
    assert "invented" not in pd.read_csv(out / "eventos.csv")
    assert {path: path.read_bytes() for path in out.iterdir()} == before


def test_it_refuses_uncommitted_changes_and_half_written_results(
    steps, tmp_path, monkeypatch, capsys
):
    go, _ = steps
    (tmp_path / "out.partial").mkdir()
    with pytest.raises(SystemExit):
        go("medir", "--out", str(tmp_path / "out"))
    assert "already" in capsys.readouterr().err
    monkeypatch.setattr(script, "git", lambda *words: " M file")
    for step in (["preparar"], ["medir", "--out", str(tmp_path / "other")]):
        with pytest.raises(SystemExit):
            go(*step)
        assert "Commit every change" in capsys.readouterr().err


def test_the_rehearsal_runs_without_telemetry_and_says_so(steps, tmp_path, dataset, capsys):
    go, folder = steps
    invent = load_script("ensayo_descriptores_mission2")
    data = ["--data", str(dataset.parent), "--folder", str(folder)]
    invent.main([*data, "--missing", "1"])
    go("medir", "--out", str(tmp_path / "out"))
    assert capsys.readouterr().out.startswith("REHEARSAL")
    assert json.loads((tmp_path / "out" / "run.json").read_text("utf8"))["invented"]
    assert all(pd.read_csv(path).invented.all() for path in (tmp_path / "out").glob("*.csv"))
    summary = pd.read_csv(tmp_path / "out" / "resumen.csv").set_index("variant")
    # One alert and one example of each window. The controls do not notice.
    lost = summary[["alerts_without_descriptor", "examples_without_descriptor"]]
    assert (lost == 2).all(axis=None)
    assert (summary[["recent_hit", "any_hit"]] == 2).all(axis=None)


def test_a_measurement_cut_short_can_only_be_repeated_as_it_was(steps, tmp_path, monkeypatch):
    go, folder = steps
    for step in (["preparar"], ["encode"], ["encode", "--check"]):
        go(*step)
    mark = folder / "medida.json"

    def broken(*_, **__):
        assert json.loads(mark.read_text("utf8"))["finished"] is False
        raise MemoryError

    with monkeypatch.context() as patch:
        patch.setattr(script, "permutations", broken)
        with pytest.raises(MemoryError):
            go("medir", "--out", str(tmp_path / "out"))
    with monkeypatch.context() as patch:  # Another commit is another measurement.
        patch.setattr(script, "git", lambda *words: "" if words[0] == "status" else "OTHER")
        with pytest.raises(ValueError, match="other inputs"):
            go("medir", "--out", str(tmp_path / "out"))
    assert not list(tmp_path.glob("out*"))
    go("medir", "--out", str(tmp_path / "out"))
    assert json.loads(mark.read_text("utf8"))["finished"] is True
    with pytest.raises(SystemExit):
        go("medir", "--out", str(tmp_path / "again"))


@pytest.mark.parametrize("value", ["missing", None, 0])
def test_a_grid_that_does_not_say_whether_it_is_real_is_refused(steps, tmp_path, value):
    go, folder = steps
    go("preparar")
    go("encode")
    go("encode", "--check")
    path = folder / "rejilla" / "run.json"
    note = json.loads(path.read_text("utf8"))
    assert note.pop("invented") is False
    if value != "missing":
        note["invented"] = value
    path.write_text(json.dumps(note), "utf8")
    with pytest.raises(ValueError, match="whether it is real"):
        go("medir", "--out", str(tmp_path / "out"))


def test_the_grid_of_the_other_mission_is_refused(steps):
    go, folder = steps
    go("preparar")
    path = folder / "rejilla" / "run.json"
    note = json.loads(path.read_text("utf8"))
    note["parameters"]["mission"] = "mission1"
    path.write_text(json.dumps(note), "utf8")
    with pytest.raises(ValueError, match="other channels or dates"):
        go("preparar")


def test_each_mission_keeps_its_own_grid_and_channels():
    shared = sys.modules["tspulse"]
    assert (shared.CHANNELS, shared.CHANNELS_2) == (58, 47)
    # Exactly what the grids of Mission1 already say.
    assert shared.grid_parameters(["a"]) == {
        "mission": "mission1",
        "boundaries": ["2000-07-01", "2001-01-01", "2003-01-01", "2005-01-01", "2007-01-01"],
        "history_start": "2000-01-01 00:00:00",
        "channels": ["a"],
    }
    assert shared.grid_parameters(["a"], "mission2") == {
        "mission": "mission2",
        "boundaries": ["2000-04-01", "2000-10-01", "2001-04-01", "2001-10-01"],
        "history_start": "2000-01-01 00:00:00",
        "channels": ["a"],
    }


@pytest.mark.parametrize("broken", [None, "missing", "half", "text", "other vectors", "invented"])
def test_the_count_needs_the_mark_of_these_same_vectors(tmp_path, broken):
    recount = load_script("recuento-tspulse-mission2")
    files = {}
    for window in recount.WINDOWS:
        (tmp_path / "mission2" / window).mkdir(parents=True)
        for name in ("A", "cells", "tspulse"):
            path = tmp_path / "mission2" / window / f"{name}.npz"
            path.write_text(window + name, "utf8")
            files.setdefault(window, {})[name] = sha256_file(path)
    note = {"finished": True, "inputs": {"files": files, "invented": broken == "invented"}}
    if broken in ("half", "text"):
        note["finished"] = {"half": False, "text": "false"}[broken]
    if broken != "missing":
        (tmp_path / "medida.json").write_text(json.dumps(note), "utf8")
    if broken == "other vectors":
        path.write_text("changed", "utf8")
    if broken is None:
        recount.check_mark(tmp_path / "mission2")
        return
    with pytest.raises(SystemExit, match="not counted"):
        recount.check_mark(tmp_path / "mission2")


# The independent count, which must agree with the program.


def answered_alert(number: int, episode: int, decision: float, answered: float, **more) -> dict:
    """Return an alert as the count reads it. Hours, and a distance of 1 to the next question."""
    alert = {"id": number, "episode": f"episode:{episode}", "vector": np.ones(1), "fault": False}
    times = {"decision": START + decision * HOUR, "answered": START + answered * HOUR}
    return alert | times | {"class": "y"} | more


@pytest.mark.parametrize("late", ["the answer", "the descriptor"])
def test_the_count_puts_first_the_case_that_entered_the_memory_first(late):
    recount = load_script("recuento-tspulse-mission2")
    if late == "the answer":  # Episode 0 is decided first and answered last.
        alerts = [answered_alert(0, 0, 7, 23), answered_alert(1, 1, 16, 16)]
    else:  # The first alert of episode 0 cannot be compared, so it does not enter with it.
        alerts = [
            answered_alert(0, 0, 7, 7, vector=None),
            answered_alert(1, 1, 16, 16),
            answered_alert(2, 0, 31, 31),
        ]
    question = answered_alert(3, 2, 37, 38, vector=np.zeros(1))
    cases = recount.cases_at(question, [*alerts, question], {})
    shown = recount.choose(question, cases, measured=True)["tspulse"]

    notes = {alert["id"]: (int(alert["episode"][-1]), "y") for alert in [*alerts, question]}
    vectors = {
        alert["id"]: np.full(1, np.nan) if alert["vector"] is None else alert["vector"]
        for alert in [*alerts, question]
    }
    shelf = Shelf(NearestMemory(vectors, threshold=np.inf, contrast=True), {}, {}, notes)
    for alert in sorted(alerts, key=lambda alert: alert["answered"]):
        shelf.learn(alert["id"], "normal", alert["answered"])
    shelf.decide(3, question["decision"])
    assert shown == shelf.tables[0].unit.tolist() == ["episode:1", "episode:0"]


@pytest.mark.parametrize("hits", [132, 133])
@pytest.mark.parametrize("calm", [0, 1, 2])
@pytest.mark.parametrize("empty", [0, 1, 2])
def test_the_count_and_the_program_apply_the_same_conditions(hits, calm, empty):
    recount = load_script("recuento-tspulse-mission2")
    row = {"hit": hits, "rares": 160, "only_normal": calm, "faults": 13}
    row["faults_covered"] = 13 - empty
    assert list(recount.conditions(hits, calm, empty)) == script.judge(row).passes.tolist()


@pytest.mark.parametrize("total", range(5))
def test_the_count_and_the_program_draw_the_same_cases_by_chance(total):
    recount = load_script("recuento-tspulse-mission2")
    for good in range(total + 1):
        own = recount.chance_all(good, total)
        assert own == pytest.approx(float(chance_all(good, total, min(3, total))))


def test_the_count_also_chooses_among_normals_alone():
    recount = load_script("recuento-tspulse-mission2")
    places = {
        "n1": (1, False),
        "f1": (0, True),
        "n2": (3, False),
        "f2": (0, True),
        "n3": (2, False),
    }
    cases = {
        name: {"fault": fault, "class": None, "since": START, "vectors": [np.full(1, float(far))]}
        for name, (far, fault) in places.items()
    }
    chosen = recount.choose({"vector": np.zeros(1)}, cases, measured=True)
    assert chosen["tspulse"] == ["f1", "f2", "n1"] and chosen["normals"] == ["n1", "n3", "n2"]
    for way in ("tspulse", "normals"):  # Without measurement there are no distances.
        assert recount.choose({"vector": np.zeros(1)}, cases, measured=False)[way] == []
        assert recount.choose({"vector": None}, cases, measured=True)[way] == []
