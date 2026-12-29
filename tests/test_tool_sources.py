import numpy as np
import pandas as pd
import pytest

from esa_audit.manifest import TEST_START
from esa_audit.tool import sources
from esa_audit.tool.session import Session
from esa_audit.tool.sources import demo_grid, demo_source, mission1_source, prepare

TEST = TEST_START["mission1"]


@pytest.fixture(scope="module")
def demo():
    return demo_source()


def test_the_demo_is_reproducible_and_marked_as_synthetic(demo):
    pd.testing.assert_frame_equal(demo_grid(), demo_grid())
    assert demo.synthetic
    assert "synthetic" in demo.name.lower()
    assert "do not come from any satellite" in demo.attribution


def test_the_demo_tells_its_story(demo, tmp_path):
    session = Session(demo, tmp_path / "demo.sqlite")
    held = {}
    for step, label in enumerate(["normal", None, "anomaly", None, "anomaly", "anomaly", None]):
        session.advance()
        held[step] = session.state()["alerts"][step]["held_back"]
        if label:
            session.answer(step, label)
    # A manoeuvre, its repeat, a look-alike fault, a repeat, a fault wrongly held back,
    # that same fault shown after the correction, and a manoeuvre still held back.
    assert list(held.values()) == [False, True, False, True, True, False, True]
    session.advance()
    assert session.state()["finished"]
    assert set(demo.guide) == set(held)
    session.close()


def test_the_demo_in_recommend_mode_shows_all_seven_and_records_would_hold(demo, tmp_path):
    session = Session(demo, tmp_path / "demo_recommend.sqlite", recommend=True)
    held, would_hold = [], []
    for step, label in enumerate(["normal", None, "anomaly", None, "anomaly", "anomaly", None]):
        session.advance()
        alert = session.state()["alerts"][step]
        held.append(alert["held_back"])
        would_hold.append(alert["would_hold"])
        if label:
            session.answer(step, label)
    assert held == [False] * 7
    assert would_hold == [False, True, False, True, True, False, True]

    # Step 5 (stuck valve): would have been held back beside Alert 1 (marked normal then).
    valve = session.detail(4)
    assert valve["comparison"]["id"] == 0
    assert valve["comparison"]["label_then"] == "normal"

    # Step 6 (stuck valve again): closest to Alert 5 (marked fault then).
    repeat_valve = session.detail(5)
    assert repeat_valve["comparison"]["id"] == 4
    assert repeat_valve["comparison"]["label_then"] == "anomaly"

    session.advance()
    assert session.state()["finished"]
    session.close()


def test_changing_the_future_does_not_change_past_alerts():
    grid = demo_grid()
    start = grid.index[0] + sources.DEMO_HISTORY
    cut = start + pd.Timedelta("3D")
    changed = grid.copy()
    changed.loc[changed.index > cut] += 1000.0

    first, second = (prepare(g, start=start, name="x", synthetic=True) for g in (grid, changed))
    past = first.notes[first.notes.decision_time <= cut]
    assert len(past) >= 2
    pd.testing.assert_frame_equal(past, second.notes[second.notes.decision_time <= cut])
    for i in past.notification_id:
        np.testing.assert_array_equal(first.vectors[i], second.vectors[i])


@pytest.fixture
def mission(tmp_path):
    """Write a small dataset with the official layout that also reaches the test period."""
    (tmp_path / "channels").mkdir()
    times = pd.date_range("2006-12-01", "2007-01-10", freq="10min")
    values = np.sin(np.arange(len(times)) / 20)
    values[(times >= "2006-12-20") & (times < "2006-12-20 03:00")] = 50.0
    values[times >= TEST] = 1e6
    names = [f"channel_{n}" for n in range(41, 47)]
    for name in names:
        frame = pd.DataFrame({"timestamp": times, "value": values})
        frame.to_parquet(tmp_path / "channels" / f"{name}.parquet")
    pd.DataFrame({"Channel": names, "Target": "YES"}).to_csv(tmp_path / "channels.csv", index=False)
    write_labels(tmp_path, "2008-01-01T00:00:00Z")
    pd.DataFrame(
        {"ID": ["id_1"], "Class": "class_1", "Subclass": "subclass_1", "Category": "Anomaly"}
    ).to_csv(tmp_path / "anomaly_types.csv", index=False)
    return tmp_path


def write_labels(folder, time):
    row = {"ID": ["id_1"], "Channel": "channel_41", "StartTime": time, "EndTime": time}
    pd.DataFrame(row).to_csv(folder / "labels.csv", index=False)


def test_training_data_opens_without_reading_the_test_period(mission):
    source = mission1_source(mission, start=pd.Timestamp("2006-12-15"), end=TEST)
    assert not source.synthetic
    assert "10.5281/zenodo.15237121" in source.attribution
    assert source.grid.index.max() < TEST
    assert source.grid.max().max() == 50.0
    assert source.notes.decision_time.tolist() == [pd.Timestamp("2006-12-20 01:00")]


@pytest.mark.parametrize("end", [TEST + pd.Timedelta("1us"), pd.Timestamp("2010-01-01")])
def test_the_test_period_is_refused_before_any_file_is_read(tmp_path, end):
    with pytest.raises(ValueError, match="2007-01-01"):
        mission1_source(tmp_path / "missing", start=pd.Timestamp("2006-01-01"), end=end)


def test_another_mission_is_refused(mission):
    # Mission2 ends in 2003 and its test period starts in 2001, so this guard protects it.
    write_labels(mission, "2003-01-01T00:00:00Z")
    with pytest.raises(ValueError, match="Mission1"):
        mission1_source(mission, start=pd.Timestamp("2006-12-15"), end=TEST)


def test_a_folder_without_the_dataset_is_explained(tmp_path):
    with pytest.raises(FileNotFoundError, match="labels.csv"):
        mission1_source(tmp_path, start=pd.Timestamp("2006-12-15"), end=TEST)
