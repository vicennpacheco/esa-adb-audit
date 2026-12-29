import json
import sqlite3
from contextlib import closing
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from esa_audit.experiment import Config
from esa_audit.memory import Example, NearestMemory
from esa_audit.tool.__main__ import main
from esa_audit.tool.session import (
    BrokenChain,
    NotArrived,
    Session,
    _digest,
    distance,
    fingerprint,
    read_tips,
    tips_path,
)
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
    # The clock is at hour 20, but only three windows after the decision are shown.
    assert last_time(signal["since"]) == TIMES[16]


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


def test_recommend_mode_never_holds_back_and_shows_closest_case(db):
    session = Session(source(0, 0, 5, 5), db, recommend=True)
    assert session.state()["recommend"] is True

    session.advance()
    assert session.detail(0)["comparison"] is None
    assert session.state()["alerts"][0]["would_hold"] is False
    session.answer(0, "normal")

    session.advance()
    alert1 = session.state()["alerts"][1]
    assert alert1["held_back"] is False
    assert alert1["would_hold"] is True
    assert alert1["case"] == 0
    assert alert1["case_label"] == "normal"
    detail1 = session.detail(1)
    assert detail1["comparison"]["id"] == 0
    assert detail1["comparison"]["label_then"] == "normal"

    session.advance()
    alert2 = session.state()["alerts"][2]
    assert alert2["held_back"] is False
    assert alert2["would_hold"] is False
    assert alert2["case"] == 0
    assert alert2["case_label"] == "normal"
    session.answer(2, "anomaly")

    session.advance()
    alert3 = session.state()["alerts"][3]
    assert alert3["held_back"] is False
    assert alert3["would_hold"] is False
    assert alert3["case"] == 2
    assert alert3["case_label"] == "anomaly"
    detail3 = session.detail(3)
    assert detail3["comparison"]["id"] == 2
    assert detail3["comparison"]["label_then"] == "anomaly"

    # Changing a past answer later keeps what the operator answered at decision time.
    session.answer(0, "anomaly")
    updated = session.detail(1)["comparison"]
    assert updated["label_then"] == "normal"
    assert updated["label"] == "anomaly"
    session.close()


def test_recommend_mode_matches_silence_mode_memory_decisions(tmp_path):
    silence = Session(source(0, 1.5, 1.5, 0), tmp_path / "silence.sqlite")
    recommend = Session(source(0, 1.5, 1.5, 0), tmp_path / "recommend.sqlite", recommend=True)
    for step, label in enumerate(["normal", "anomaly", None, None]):
        silence.advance()
        recommend.advance()
        if label:
            silence.answer(step, label)
            recommend.answer(step, label)
    silence_held = [a["held_back"] for a in silence.state()["alerts"]]
    recommend_held = [a["held_back"] for a in recommend.state()["alerts"]]
    recommend_would = [a["would_hold"] for a in recommend.state()["alerts"]]
    assert silence_held == [False, True, False, True]
    assert recommend_held == [False, False, False, False]
    assert recommend_would == silence_held
    silence.close()
    recommend.close()


def test_tampering_with_would_hold_breaks_the_chain(db, capsys):
    session = Session(source(0, 0), db, recommend=True)
    session.advance()
    session.answer(0, "normal")
    session.advance()
    session.close()

    with closing(sqlite3.connect(db)) as connection, connection:
        raw = connection.execute(
            "SELECT evidence FROM decisions WHERE notification_id = 1"
        ).fetchone()[0]
        evidence = json.loads(raw)
        assert evidence["would_hold"] is True
        evidence["would_hold"] = False
        connection.execute(
            "UPDATE decisions SET evidence = ? WHERE notification_id = 1",
            (json.dumps(evidence),),
        )
    with pytest.raises(ValueError, match="Broken chain in run 1"):
        Session(source(0, 0), db, recommend=True)
    assert main(["--verify", "--db", str(db)]) == 1
    assert "Broken chain in run 1" in capsys.readouterr().err


def test_recommend_and_default_modes_use_separate_runs(db, capsys):
    default = Session(source(0, 0), db)
    default.advance()
    default.answer(0, "normal")
    default.close()

    rec = Session(source(0, 0), db, recommend=True)
    assert rec.state()["alerts"] == []
    rec.advance()
    rec.close()

    resumed = Session(source(0, 0), db)
    assert len(resumed.state()["alerts"]) == 1
    resumed.close()

    assert main(["--verify", "--db", str(db)]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 2


def test_older_chain_without_would_hold_still_verifies_and_resumes(db, capsys):
    src = source(0, 0)
    fp = fingerprint(src)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE runs (
                run_id INTEGER PRIMARY KEY, source TEXT NOT NULL, clock TEXT NOT NULL
            );
            CREATE TABLE decisions (
                run_id INTEGER NOT NULL, notification_id INTEGER NOT NULL,
                emitted INTEGER NOT NULL, evidence TEXT NOT NULL,
                position INTEGER NOT NULL, digest TEXT NOT NULL,
                PRIMARY KEY (run_id, notification_id)
            );
            CREATE TABLE answers (
                run_id INTEGER NOT NULL, notification_id INTEGER NOT NULL,
                label TEXT NOT NULL CHECK (label IN ('normal', 'anomaly', 'withdrawn')),
                clock TEXT NOT NULL, saved_at TEXT NOT NULL,
                answer_id INTEGER NOT NULL, digest TEXT NOT NULL,
                PRIMARY KEY (run_id, answer_id)
            );
            """
        )
        conn.execute("INSERT INTO runs VALUES (1, ?, ?)", (fp, TIMES[20].isoformat()))
        prev = _digest(1, fp)
        ev0 = json.dumps({"comparable": True, "limit": 1.0, "normal": None, "anomaly": None})
        d1 = _digest(prev, 1, "decision", 0, 1, ev0, None)
        conn.execute("INSERT INTO decisions VALUES (1, 0, 1, ?, 1, ?)", (ev0, d1))
        d2 = _digest(d1, 2, "answer", 0, "normal", TIMES[10].isoformat(), "2026-01-01 00:00:00")
        conn.execute(
            "INSERT INTO answers VALUES (1, 0, 'normal', ?, '2026-01-01 00:00:00', 2, ?)",
            (TIMES[10].isoformat(), d2),
        )
        ev1 = json.dumps(
            {
                "comparable": True,
                "limit": 1.0,
                "normal": {"id": 0, "distance": 0.0},
                "anomaly": None,
            }
        )
        d3 = _digest(d2, 3, "decision", 1, 0, ev1, None)
        conn.execute("INSERT INTO decisions VALUES (1, 1, 0, ?, 3, ?)", (ev1, d3))

    assert main(["--verify", "--db", str(db)]) == 0
    assert "Run 1, 3 entries" in capsys.readouterr().out

    resumed = Session(src, db)
    alerts = resumed.state()["alerts"]
    assert [a["held_back"] for a in alerts] == [False, True]
    assert [a["would_hold"] for a in alerts] == [False, True]
    assert resumed.detail(1)["comparison"]["label_then"] == "normal"
    resumed.close()


def edit_database(db, *statements):
    with closing(sqlite3.connect(db)) as connection, connection:
        for statement in statements:
            connection.execute(statement)


def saved_session(db):
    """Save three entries: a decision, its answer and a second decision."""
    session = Session(source(0, 0, 0), db)
    session.advance()
    session.answer(0, "normal")
    session.advance()
    return session


@pytest.mark.parametrize(
    "edits",
    [
        ["DELETE FROM decisions WHERE position = 3"],
        ["DELETE FROM decisions WHERE position = 3", "DELETE FROM answers"],
        ["DELETE FROM decisions", "DELETE FROM answers"],
        ["DELETE FROM decisions", "DELETE FROM answers", "DELETE FROM runs"],
    ],
)
def test_losing_the_last_entries_is_detected(db, capsys, edits):
    saved_session(db).close()
    edit_database(db, *edits)
    with pytest.raises(BrokenChain, match="run 1"):
        Session(source(0, 0, 0), db)
    assert main(["--verify", "--db", str(db)]) == 1
    assert "Broken chain in run 1" in capsys.readouterr().err


def test_losing_the_last_answer_is_detected_while_running(db):
    session = saved_session(db)
    session.answer(1, "anomaly")
    edit_database(db, "DELETE FROM answers WHERE answer_id = 4")
    for action in (session.advance, session.restart, session.state, lambda: session.detail(1)):
        with pytest.raises(BrokenChain, match="run 1"):
            action()
    session.close()


def test_a_rewritten_ending_with_valid_hashes_is_detected(db):
    session = saved_session(db)
    session.answer(1, "anomaly")
    session.close()
    with closing(sqlite3.connect(db)) as connection, connection:
        previous = connection.execute("SELECT digest FROM decisions WHERE position = 3")
        clock, saved = connection.execute(
            "SELECT clock, saved_at FROM answers WHERE answer_id = 4"
        ).fetchone()
        digest = _digest(previous.fetchone()[0], 4, "answer", 1, "normal", clock, saved)
        connection.execute(
            "UPDATE answers SET label = 'normal', digest = ? WHERE answer_id = 4", (digest,)
        )
    with pytest.raises(BrokenChain, match="run 1"):
        Session(source(0, 0, 0), db)


def test_a_database_ahead_of_the_remembered_entry_is_valid(db, capsys):
    session = saved_session(db)
    before = tips_path(db).read_bytes()
    session.answer(1, "anomaly")
    session.answer(1, "normal")
    session.close()
    after = tips_path(db).read_bytes()
    tips_path(db).write_bytes(before)  # As if both writes of the file had failed.

    assert main(["--verify", "--db", str(db)]) == 0
    assert "5 entries" in capsys.readouterr().out
    assert tips_path(db).read_bytes() == before  # Verifying only reads.
    Session(source(0, 0, 0), db).close()
    assert tips_path(db).read_bytes() == after


def test_a_power_cut_while_starting_over_leaves_a_valid_database(db, capsys):
    """An empty run added by hand looks exactly the same, so --verify can only warn."""
    session = saved_session(db)
    before = tips_path(db).read_bytes()
    session.restart()
    session.close()
    tips_path(db).write_bytes(before)  # The new run was saved, but not yet remembered.

    assert main(["--verify", "--db", str(db)]) == 0
    output = capsys.readouterr()
    assert "Run 1, 3 entries" in output.out
    assert "Run 2, 0 entries" in output.out
    assert "run 2" in output.err
    session = Session(source(0, 0, 0), db)
    assert session.state()["alerts"] == []
    session.close()


def test_a_failed_write_does_not_make_the_operator_repeat_an_answer(db, monkeypatch, capsys):
    session = saved_session(db)
    before = tips_path(db).read_bytes()

    def fail(*_):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr("esa_audit.tool.session.os.replace", fail)
        session.answer(1, "anomaly")
    assert "disk full" in capsys.readouterr().err
    assert tips_path(db).read_bytes() == before
    assert len(session.detail(1)["history"]) == 1
    session.answer(1, "normal")  # The next entry brings the file up to date.
    assert read_tips(db)[1][0] == 5
    session.close()


def test_two_sessions_never_move_the_remembered_entry_back(db, monkeypatch):
    first, second = saved_session(db), Session(source(0, 0, 0), db)
    remember = first._remember

    def late():
        second.answer(1, "normal")  # Saved while the first session was about to write the file.
        remember()

    monkeypatch.setattr(first, "_remember", late)
    first.answer(1, "anomaly")
    assert read_tips(db)[1][0] == 5
    edit_database(db, "DELETE FROM answers WHERE answer_id = 5")
    with pytest.raises(BrokenChain, match="run 1"):
        second.state()
    first.close()
    second.close()


@pytest.mark.parametrize("content", [None, "{}"])
def test_losing_the_tips_file_while_running_is_detected(db, content):
    session = saved_session(db)
    if content is None:
        tips_path(db).unlink()
    else:
        tips_path(db).write_text(content, encoding="utf-8")
    edit_database(db, "DELETE FROM decisions WHERE notification_id = 1")
    for action in (session.advance, session.restart, session.state, lambda: session.detail(0)):
        with pytest.raises(BrokenChain, match="no longer mentions run 1"):
            action()
    session.close()
    session = Session(source(0, 0, 0), db)
    assert session.unchecked == [1]
    session.close()


def test_an_older_database_opens_but_says_its_ending_is_unchecked(db, capsys):
    session = saved_session(db)
    assert session.unchecked == []
    session.close()
    tips_path(db).unlink()

    assert main(["--verify", "--db", str(db)]) == 0
    assert "cannot tell whether the last entries of run 1" in capsys.readouterr().err
    assert not tips_path(db).exists()
    session = Session(source(0, 0, 0), db)
    assert session.unchecked == [1]
    session.close()
    session = Session(source(0, 0, 0), db)  # The first opening created the file.
    assert session.unchecked == []
    session.close()


@pytest.mark.parametrize("content", ["", "[]", '{"1": 3}', '{"x": [1, "a"]}'])
def test_an_unreadable_tips_file_is_not_ignored(db, content):
    saved_session(db).close()
    tips_path(db).write_text(content, encoding="utf-8")
    with pytest.raises(BrokenChain, match="tips.json"):
        Session(source(0, 0, 0), db)


def test_changing_the_saved_clock_reveals_nothing(db):
    session = saved_session(db)
    before, detail = session.state(), session.detail(1)
    assert detail["signals"][0]["since"] == []
    edit_database(db, f"UPDATE runs SET clock = '{TIMES[-1].isoformat()}'")
    assert session.state() == before
    assert session.detail(1) == detail
    session.close()

    session = Session(source(0, 0, 0), db)
    assert session.state() == before
    session.answer(1, "normal")
    assert pd.Timestamp(session.detail(1)["history"][0]["clock"], unit="ms") == TIMES[20]
    session.close()


def test_the_end_of_the_recording_is_kept_after_closing(db):
    session = Session(source(0), db)
    session.advance()
    session.advance()
    session.close()
    session = Session(source(0), db)
    assert session.state()["finished"]
    session.close()


def test_altered_records_are_never_shown(db):
    session = saved_session(db)
    edit_database(db, "UPDATE answers SET label = 'anomaly'")
    for action in (session.state, lambda: session.detail(0)):
        with pytest.raises(BrokenChain, match="run 1"):
            action()
    session.close()
