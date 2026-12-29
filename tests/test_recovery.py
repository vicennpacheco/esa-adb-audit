"""Tests of the recovery of annotated samples. All telemetry here is synthetic."""

import numpy as np
import pandas as pd
import pytest

from esa_audit.recovery import (
    ANOMALY,
    NORMAL,
    OTHER,
    RARE,
    add_recovered,
    label_samples,
    measure,
    recover,
    to_grid,
    touches,
)
from esa_audit.replica import prepare_official_channel

STEP = pd.Timedelta("30s")
DAY = "2000-01-01"


def samples(rows, day=DAY):
    """Build labelled samples from (time, value, label)."""
    times, values, labels = zip(*rows, strict=True)
    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime([f"{day} {time}" for time in times]),
            "value": np.array(values, dtype="float32"),
            "label": np.array(labels, dtype="uint8"),
            "event": np.where(np.array(labels) == NORMAL, -1, 0).astype("int16"),
        }
    )


def recovered(rows):
    """Return the recovered samples as {time: value}."""
    found = recover(samples(rows), step=STEP)
    return {f"{time:%H:%M:%S}": value for time, value in found.value.items()}


def test_channel_1_of_figure_16():
    # The paper does not print the time of the red point between 8:10:42 and 8:10:47.
    blue, red, green, grey = 1, 9, 3, 0
    step = pd.Timedelta("10s")
    channel = samples(
        [
            ("08:10:14", blue, NORMAL),
            ("08:10:16", red, NORMAL),
            ("08:10:32", green, NORMAL),
            ("08:10:42", grey, NORMAL),
            ("08:10:45", red, ANOMALY),
            ("08:10:47", grey, NORMAL),
        ]
    )
    index = pd.date_range(f"{DAY} 08:10:20", f"{DAY} 08:10:50", freq=step)

    plain = to_grid(channel, index)
    helped = add_recovered(plain, recover(channel, step=step))

    assert plain.value.tolist() == [red, red, green, grey]
    assert helped.value.tolist() == [red, red, green, red]
    assert helped.label.tolist() == [NORMAL, NORMAL, NORMAL, ANOMALY]


def test_only_the_next_grid_instant_changes():
    channel = samples([("00:00:05", 9, ANOMALY), ("00:00:10", 1, NORMAL)])
    index = pd.date_range(DAY, periods=4, freq=STEP)
    helped = add_recovered(to_grid(channel, index), recover(channel, step=STEP))
    assert helped.value[1:].tolist() == [9, 1, 1]
    assert helped.event[1:].tolist() == [0, -1, -1]


@pytest.mark.parametrize("label", [ANOMALY, RARE])
def test_the_last_annotated_sample_is_recovered(label):
    rows = [("00:00:05", 7, label), ("00:00:10", 8, label), ("00:00:20", 1, NORMAL)]
    assert recovered(rows) == {"00:00:30": 8}


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([("00:00:05", 1, NORMAL), ("00:00:10", 8, ANOMALY)], id="last is annotated"),
        pytest.param([("00:00:05", 8, ANOMALY), ("00:00:10", 1, OTHER)], id="last is a gap"),
        pytest.param([("00:00:05", 8, OTHER), ("00:00:10", 1, NORMAL)], id="gap"),
        pytest.param([("00:00:05", 8, ANOMALY), ("00:00:30", 1, NORMAL)], id="next interval"),
    ],
)
def test_nothing_is_recovered(rows):
    assert recovered(rows) == {}


def test_the_code_also_acts_when_the_grid_already_showed_the_anomaly():
    # The paper asks for two unannotated grid instants around the sample. The code does not.
    assert recovered([("00:00:00", 8, ANOMALY), ("00:00:10", 1, NORMAL)]) == {"00:00:30": 8}


def test_unsorted_samples_are_rejected():
    with pytest.raises(ValueError, match="sorted"):
        recover(samples([("00:00:10", 1, NORMAL), ("00:00:05", 8, ANOMALY)]), step=STEP)


def official_loop(channel, step):
    """Follow lines 124-142 of the official preparation (MIT License) as they are written."""
    param = channel.set_index("timestamp")[["value", "label"]]
    index = pd.date_range(param.index[0].floor(step), param.index[-1].ceil(step), freq=step)
    result = param.reindex(index, method="ffill")
    result.iloc[0] = param.iloc[0]
    for timestamp, group in param.groupby(pd.Grouper(freq=step)).indices.items():
        if len(group) <= 1:
            continue
        elements = param.iloc[group]
        if elements.label.values[-1] != 0:
            continue
        annotated = (elements.label == 1) | (elements.label == 2)
        if annotated.any():
            result.loc[timestamp + step] = elements[annotated].iloc[-1]
    return result


@pytest.mark.parametrize("seed", range(20))
def test_random_channels_match_the_official_preparation(seed):
    rng = np.random.default_rng(seed)
    seconds = np.sort(rng.choice(3000, size=400, replace=False))
    label = np.repeat(rng.choice(4, size=100, p=[0.5, 0.2, 0.2, 0.1]), 4).astype("uint8")
    channel = pd.DataFrame(
        {
            "timestamp": pd.Timestamp(DAY) + pd.to_timedelta(seconds, unit="s"),
            "value": rng.normal(size=400).astype("float32"),
            "label": label,
            "event": np.where(label == NORMAL, -1, 0).astype("int16"),
        }
    )
    expected = official_loop(channel, STEP)
    found = recover(channel, step=STEP)
    # The first instant comes before any sample: only the official code fills it.
    ours = add_recovered(to_grid(channel, expected.index), found)[1:]
    assert len(found) > 5
    np.testing.assert_array_equal(ours.value, expected.value[1:])
    np.testing.assert_array_equal(ours.label, expected.label[1:])

    # The replica of the project was written by someone else.
    names = {ANOMALY: "Anomaly", RARE: "Rare Event", OTHER: "Communication Gap"}
    marked = channel[channel.label != NORMAL]
    labels = pd.DataFrame(
        {
            "StartTime": marked.timestamp,
            "EndTime": marked.timestamp,
            "Category": marked.label.map(names),
        }
    )
    values, codes = prepare_official_channel(
        channel, labels, split="train", cutoff=pd.Timestamp("2001-01-01")
    )
    np.testing.assert_array_equal(ours.value, values[1:])
    np.testing.assert_array_equal(ours.label, codes[1:])


def test_later_annotations_replace_earlier_ones():
    times = pd.Series(pd.date_range(DAY, periods=4, freq="10s"))
    intervals = pd.DataFrame({"start": [times[0], times[1]], "end": [times[2], times[1]]})
    label, event = label_samples(times, intervals.assign(label=[ANOMALY, OTHER], event=[5, 6]))
    assert label.tolist() == [ANOMALY, OTHER, ANOMALY, NORMAL]
    assert event.tolist() == [5, 6, 5, -1]


def test_touching_includes_both_ends():
    spans = pd.DataFrame({"start": [10, 20], "end": [12, 25]})
    others = pd.DataFrame({"start": [12, 13, 26, 0], "end": [12, 19, 30, 40]})
    assert touches(spans, others[:1]).tolist() == [True, False]
    assert touches(spans, others[1:3]).tolist() == [False, False]
    assert touches(spans, others[3:]).tolist() == [True, True]


@pytest.fixture
def mission(tmp_path):
    """Write two channels sampled every 10 s, with spikes that the grid does not see.

    id_1 lasts one sample of channel_41. id_2 is the same, but channel_12 stays annotated for
    a while. id_3 is an ordinary long anomaly. From 2000-01-03 on, everything is absurd.
    """
    times = pd.Series(pd.date_range("2000-01-01", "2000-01-04", freq="10s"))
    noise = np.random.default_rng(0).normal(size=(2, len(times)))
    light = pd.Series(noise[0], index=times)
    other = pd.Series(noise[1], index=times)
    light["2000-01-02 06:00:10"] = light["2000-01-02 08:00:10"] = 100
    light["2000-01-02 10:00:00":"2000-01-02 10:05:00"] = 100
    light["2000-01-03":] = 1e6
    root = tmp_path / "mission1"
    folder = root / "channels"
    folder.mkdir(parents=True)
    for name, values in [("channel_41", light), ("channel_12", other)]:
        table = pd.DataFrame({"timestamp": times, "value": values.to_numpy()})
        table.to_parquet(folder / f"{name}.parquet")
    rows = [
        ("id_1", "channel_41", "2000-01-02 06:00:10", "2000-01-02 06:00:10"),
        ("id_2", "channel_41", "2000-01-02 08:00:10", "2000-01-02 08:00:10"),
        ("id_2", "channel_12", "2000-01-02 08:00:00", "2000-01-02 08:10:00"),
        ("id_3", "channel_41", "2000-01-02 10:00:00", "2000-01-02 10:05:00"),
        ("id_4", "channel_41", "2000-01-03 06:00:00", "2000-01-03 06:00:00"),
    ]
    labels = pd.DataFrame(rows, columns=["ID", "Channel", "StartTime", "EndTime"])
    labels.to_csv(root / "labels.csv", index=False)
    types = pd.DataFrame({"ID": ["id_1", "id_2", "id_3", "id_4"], "Category": "Anomaly"})
    types = types.assign(Class="class_1", Subclass="", Length=["Point"] * 2 + ["Subsequence"] * 2)
    types.to_csv(root / "anomaly_types.csv", index=False)
    channels = pd.DataFrame({"Channel": ["channel_12", "channel_41"], "Target": "YES"})
    channels.to_csv(root / "channels.csv", index=False)
    return root


def test_measurement_tells_both_ways_of_detecting_apart(mission):
    limits = pd.to_datetime(["2000-01-02", "2000-01-03"])
    result = measure(mission, limits)

    found = result.events[result.events.channels == "full"].set_index(["variant", "event_id"])
    assert found.official["none"].to_dict() == {"id_1": False, "id_2": False, "id_3": True}
    assert found.on_grid["none"].to_dict() == {"id_1": False, "id_2": False, "id_3": True}
    for variant in ["scoring", "official"]:
        # At the recovered instant only the annotation of channel_12 is still open.
        assert found.official[variant].to_dict() == {"id_1": False, "id_2": True, "id_3": True}
        assert found.on_grid[variant].to_dict() == {"id_1": True, "id_2": True, "id_3": True}

    # In light, channel_12 does not count, so the second spike is not found either.
    light = result.events[result.events.channels == "light"].set_index(["variant", "event_id"])
    assert not light.official["official"]["id_2"]

    totals = result.summary.set_index(["channels", "variant"])
    assert totals.unannotated_alarms["full"].to_dict() == {"none": 0, "scoring": 1, "official": 1}
    assert totals.unannotated_alarms["light"].to_dict() == {"none": 0, "scoring": 2, "official": 2}

    # The long anomaly ends on a grid instant, so the code repeats a value already seen.
    row = result.channels.set_index("channel").loc["channel_41"]
    assert (row.recovered_anomaly, row.recovered_rare, row.already_annotated) == (3, 0, 1)
    assert row.changed_scoring == 2 + 1


def test_events_without_any_annotated_cell(mission):
    result = measure(mission, pd.to_datetime(["2000-01-02", "2000-01-03"]))
    light = result.events[result.events.channels == "light"].set_index(["variant", "event_id"])
    assert light.has_cells["none"].to_dict() == {"id_1": False, "id_2": False, "id_3": True}
    assert light.has_cells["official"].all()


def test_the_test_period_cannot_be_measured(mission):
    with pytest.raises(ValueError, match="test"):
        measure(mission, pd.to_datetime(["2000-01-02", "2007-01-02"]))


def test_only_the_official_variant_recovers_samples_when_fitting(tmp_path):
    """Ten cells of history, 2 and -2 in turns, and four spikes that the grid does not see."""
    root = tmp_path / "mission1"
    (root / "channels").mkdir(parents=True)
    grid = pd.date_range(DAY, periods=20, freq=STEP)
    values = pd.Series(np.resize([2.0, -2.0], 20), index=grid)
    values[grid[14]] = -8
    spikes = grid[[0, 2, 4, 6]] + pd.Timedelta("10s")
    normal = pd.Series(2.0, index=spikes + pd.Timedelta("10s"))
    values = pd.concat([values, pd.Series(50.0, index=spikes), normal]).sort_index()
    table = pd.DataFrame({"timestamp": values.index, "value": values.to_numpy()})
    table.to_parquet(root / "channels" / "channel_41.parquet")
    starts = [*spikes, grid[10]]  # The last event starts with the window.
    names = [f"id_{i}" for i in range(5)]
    labels = pd.DataFrame({"ID": names, "Channel": "channel_41", "StartTime": starts})
    labels.assign(EndTime=starts).to_csv(root / "labels.csv", index=False)
    types = pd.DataFrame({"ID": names, "Category": "Anomaly", "Class": "class_1"})
    types.assign(Subclass="", Length="Point").to_csv(root / "anomaly_types.csv", index=False)
    channels = pd.DataFrame({"Channel": ["channel_41"], "Target": "YES"})
    channels.to_csv(root / "channels.csv", index=False)

    result = measure(root, [grid[10], grid[-1] + STEP])
    [row] = result.channels.itertuples()
    # The spikes take the place of four cells with -2. The mean goes from 0 to 4/3 and the
    # deviation, from 2 to 1.49: -8 was 4 deviations away and now it is more than 5.
    assert row.largest_shift == pytest.approx(4 / 3 / 2)
    assert (row.changed_scoring, row.changed_official) == (0, 1)
    assert set(result.events.event_id) == {"id_4"}
