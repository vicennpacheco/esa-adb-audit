import sqlite3
from contextlib import closing
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from esa_audit.experiment import Config
from esa_audit.memory import Example, NearestMemory
from esa_audit.tool.__main__ import main
from esa_audit.tool.session import NotArrived, Session, distance
from esa_audit.tool.sources import Source

HOUR = pd.Timedelta("1h")
TIMES = pd.date_range("2000-01-01", periods=120, freq=HOUR)
CONFIG = Config(
    gap=HOUR,
    wait=HOUR,
    max_duration=5 * HOUR,
    window=2 * HOUR,
    reference=4 * HOUR,
    threshold=1.0,
    contrast=True,
)


def source(*levels):
    """Build a source whose alert descriptors are [level, 0, 0], one alert every ten hours."""
    decided = TIMES[10 : 10 * len(levels) + 1 : 10]
    return Source(
        name="Test signal",
        synthetic=True,
        attribution="",
        grid=pd.DataFrame({"x": np.arange(120.0)}, index=TIMES),
        notes=pd.DataFrame(
            {
                "notification_id": range(len(levels)),
                "episode_id": range(len(levels)),
                "window_start": decided - HOUR,
                "decision_time": decided,
            }
        ),
        vectors={i: np.array([level, 0.0, 0.0]) for i, level in enumerate(levels)},
        config=CONFIG,
        start=TIMES[0],
        end=TIMES[-1],
    )


@pytest.fixture
def db(tmp_path):
    return tmp_path / "answers.sqlite"


def held_back(session):
    return [alert["held_back"] for alert in session.state()["alerts"]]


@pytest.mark.parametrize(
    "edit",
    [
        "UPDATE answers SET label = 'anomaly' WHERE label = 'normal'",
        "UPDATE decisions SET emitted = 1 WHERE notification_id = 1",
        "DELETE FROM answers WHERE label = 'normal'",
        "DELETE FROM decisions WHERE notification_id = 1",
        "UPDATE answers SET answer_id = -answer_id",
    ],
)
def test_broken_history_stops_replay_and_fails_verification(db, capsys, edit):
    session = Session(source(0, 0), db)
    session.advance()
    session.answer(0, "normal")
    session.advance()
    session.answer(1, "anomaly")
    session.close()
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute(edit)
    with pytest.raises(ValueError, match="Broken chain in run 1"):
        Session(source(0, 0), db)
    assert main(["--verify", "--db", str(db)]) == 1
    assert "Broken chain in run 1" in capsys.readouterr().err


def test_each_run_has_its_own_last_hash(db, capsys):
    session = Session(source(0), db)
    session.advance()
    args = ["--verify", "--db", str(db)]
    assert main(args) == 0
    first = capsys.readouterr().out.strip()
    session.restart()
    session.advance()
    session.close()
    assert main(args) == 0
    previous, current = capsys.readouterr().out.splitlines()
    assert previous == first
    assert len(bytes.fromhex(first.split()[-1])) == 32
    assert first.split()[-1] != current.split()[-1]


def test_legacy_history_is_never_certified(db):
    with closing(sqlite3.connect(db)) as connection:
        connection.execute("CREATE TABLE answers (answer_id INTEGER PRIMARY KEY)")
    before = db.read_bytes()
    with pytest.raises(ValueError, match="new --db"):
        Session(source(0), db)
    assert db.read_bytes() == before


def test_an_answer_changes_later_decisions_only(db):
    session = Session(source(0, 0, 0), db)
    session.advance()
    session.advance()
    assert held_back(session) == [False, False]

    session.answer(0, "normal")
    assert held_back(session) == [False, False]

    session.advance()
    assert held_back(session) == [False, False, True]
    assert session.state()["alerts"][2]["case"] == 0


def test_a_fault_is_never_a_reason_to_hold_back(db):
    session = Session(source(0, 0), db)
    session.advance()
    session.answer(0, "anomaly")
    session.advance()
    assert held_back(session) == [False, False]


def test_restarting_rebuilds_the_memory_from_saved_answers(db):
    first = Session(source(0, 0, 0), db)
    first.advance()
    first.answer(0, "normal")
    first.advance()
    before = first.state()
    first.close()

    second = Session(source(0, 0, 0), db)
    assert second.state() == before
    second.advance()
    assert held_back(second) == [False, True, True]


def test_recovering_a_wrong_silence_shows_the_next_similar_alert(db):
    session = Session(source(0, 1.5, 1.5, 0), db)
    session.advance()
    session.answer(0, "normal")
    session.advance()
    assert held_back(session) == [False, True]

    session.answer(1, "anomaly")
    alert = session.state()["alerts"][1]
    assert alert["held_back"] and alert["answer"] == "anomaly"

    session.advance()
    session.advance()
    assert held_back(session) == [False, True, False, True]


def test_correcting_an_answer_keeps_the_history(db):
    session = Session(source(0, 0), db)
    session.advance()
    for label in ("normal", "anomaly", "withdrawn"):
        session.answer(0, label)

    detail = session.detail(0)
    assert [entry["label"] for entry in detail["history"]] == ["normal", "anomaly", "withdrawn"]
    assert detail["alert"]["answer"] is None
    session.advance()
    assert held_back(session) == [False, False]


def test_changing_the_case_behind_a_silence_flags_it_for_review(db):
    session = Session(source(0, 0), db)
    session.advance()
    session.answer(0, "normal")
    session.advance()
    assert not session.state()["alerts"][1]["review"]

    session.answer(0, "anomaly")
    alert = session.state()["alerts"][1]
    assert alert["held_back"]  # The past decision is not rewritten.
    assert alert["review"]


def test_starting_over_keeps_the_previous_run_on_disk(db):
    session = Session(source(0, 0), db)
    session.advance()
    session.answer(0, "normal")
    session.restart()
    assert session.state()["alerts"] == []
    session.advance()
    assert session.state()["alerts"][0]["answer"] is None
    session.close()
    connection = sqlite3.connect(db)
    assert connection.execute("SELECT count(*) FROM answers").fetchone() == (1,)
    connection.close()


def test_answers_are_not_reused_for_different_alerts(db):
    session = Session(source(0, 0), db)
    session.advance()
    session.answer(0, "normal")
    session.close()

    assert Session(source(5, 5), db).state()["alerts"] == []
    stricter = replace(source(0, 0), config=replace(CONFIG, threshold=0.1))
    assert Session(stricter, db).state()["alerts"] == []
    assert len(Session(source(0, 0), db).state()["alerts"]) == 1


def test_alerts_that_have_not_arrived_cannot_be_read_or_answered(db):
    session = Session(source(0, 0), db)
    with pytest.raises(NotArrived):
        session.detail(0)
    session.advance()
    with pytest.raises(NotArrived):
        session.detail(1)
    with pytest.raises(NotArrived):
        session.answer(1, "normal")
    assert len(session.state()["alerts"]) == 1


def last_time(points):
    return pd.Timestamp(points[-1][0], unit="ms")


def test_signals_stop_at_the_decision_and_later_data_at_the_clock(db):
    session = Session(source(0, 0), db)
    session.advance()
    signal = session.detail(0)["signals"][0]
    assert last_time(signal["points"]) == TIMES[10]
    assert signal["since"] == []  # Nothing later has been received yet.

    session.advance()
    signal = session.detail(0)["signals"][0]
    assert last_time(signal["points"]) == TIMES[10]
    assert pd.Timestamp(signal["since"][0][0], unit="ms") > TIMES[10]
    assert last_time(signal["since"]) <= TIMES[20]


def test_a_silence_is_shown_next_to_its_case(db):
    session = Session(source(0, 1.5), db)
    session.advance()
    assert session.detail(0)["comparison"] is None
    session.answer(0, "normal")
    session.advance()

    detail = session.detail(1)
    assert detail["evidence"]["normal"] == {"id": 0, "distance": pytest.approx(1.5 / 3**0.5)}
    assert detail["evidence"]["limit"] == 1.0
    comparison = detail["comparison"]
    assert comparison["id"] == 0
    # Both signals end at their own decision time and are measured from their own baseline.
    current, past = comparison["signals"][0]["current"], comparison["signals"][0]["past"]
    assert current[-1][0] == past[-1][0] == 0
    assert current[-1][1] == past[-1][1]


def test_missing_telemetry_is_shown_and_explained(db):
    session = Session(source(0, np.nan), db)
    session.advance()
    session.answer(0, "normal")
    session.advance()
    assert held_back(session) == [False, False]
    evidence = session.detail(1)["evidence"]
    assert evidence["comparable"] is False
    assert evidence["normal"] is None
    session.answer(1, "normal")  # It cannot teach the memory, but it must not break it.
    assert session.state()["cases"] == {"normal": 1, "anomaly": 0}


def test_time_moves_to_the_end_of_the_recording(db):
    session = Session(source(0), db)
    session.advance()
    assert not session.state()["finished"]
    session.advance()
    session.advance()
    state = session.state()
    assert state["finished"]
    assert pd.Timestamp(state["clock"], unit="ms") == TIMES[-1]
    assert len(state["alerts"]) == 1


def test_displayed_distance_matches_the_one_the_memory_uses():
    rng = np.random.default_rng(0)
    for _ in range(50):
        case, vector = rng.normal(size=(2, 9))
        shown = distance(vector, case)
        example = [Example("case", case, "normal")]
        for threshold, emitted in ((shown, False), (np.nextafter(shown, 0), True)):
            memory = NearestMemory(
                {0: vector}, threshold=threshold, contrast=True, examples=example
            )
            assert memory.decide(0, TIMES[0]).emit is emitted
