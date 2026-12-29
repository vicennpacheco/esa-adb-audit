"""Tests for the event manifest builder and helper functions."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest

from esa_audit.manifest import (
    LIGHT_CHANNELS,
    TEST_START,
    Manifest,
    build_manifest,
    known_rare_ids,
    rare_ids_overlapping_anomalies,
)

EVENTS_COLUMNS = ["event_id", "category", "event_class", "subclass", "start", "end", "split"]
INTERVALS_COLUMNS = ["event_id", "channel", "start", "end"]


def _make_channels(specs: list[tuple[str, str]]) -> pd.DataFrame:
    """Create a synthetic channels DataFrame from (channel, target) pairs."""
    return pd.DataFrame(
        [
            {
                "Channel": ch,
                "Subsystem": "subsystem_1",
                "Physical Unit": "unit_1",
                "Group": 1,
                "Target": target,
                "Categorical": "NO",
            }
            for ch, target in specs
        ]
    )


def _make_anomaly_types(rows: list[tuple[str, str, str, str]]) -> pd.DataFrame:
    """Create a synthetic anomaly_types DataFrame from (id, class, subclass, category)."""
    return pd.DataFrame(
        [
            {
                "ID": event_id,
                "Class": event_class,
                "Subclass": subclass,
                "Category": category,
                "Dimensionality": "Univariate",
                "Locality": "Local",
                "Length": "Subsequence",
            }
            for event_id, event_class, subclass, category in rows
        ]
    )


def _make_labels(rows: list[tuple[str, str, str, str]]) -> pd.DataFrame:
    """Create a synthetic labels DataFrame from (id, channel, start, end)."""
    return pd.DataFrame(
        [
            {
                "ID": event_id,
                "Channel": channel,
                "StartTime": start,
                "EndTime": end,
            }
            for event_id, channel, start, end in rows
        ]
    )


def test_constants_match_contract() -> None:
    assert TEST_START == {
        "mission1": pd.Timestamp("2007-01-01"),
        "mission2": pd.Timestamp("2001-10-01"),
    }
    assert LIGHT_CHANNELS == {
        "mission1": range(41, 47),
        "mission2": range(18, 29),
    }


def test_empty_tables() -> None:
    labels = pd.DataFrame(columns=["ID", "Channel", "StartTime", "EndTime"])
    anomaly_types = pd.DataFrame(
        columns=["ID", "Class", "Subclass", "Category", "Dimensionality", "Locality", "Length"]
    )
    channels = _make_channels([("channel_41", "YES")])

    manifest = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")

    assert isinstance(manifest, Manifest)
    assert list(manifest.events.columns) == EVENTS_COLUMNS
    assert list(manifest.intervals.columns) == INTERVALS_COLUMNS
    assert manifest.events.empty
    assert manifest.intervals.empty
    assert pd.api.types.is_datetime64_any_dtype(manifest.events["start"])
    assert pd.api.types.is_datetime64_any_dtype(manifest.events["end"])
    assert pd.api.types.is_datetime64_any_dtype(manifest.intervals["start"])
    assert pd.api.types.is_datetime64_any_dtype(manifest.intervals["end"])
    assert known_rare_ids(manifest.events) == set()
    assert rare_ids_overlapping_anomalies(manifest) == set()


def test_empty_after_subset_filtering() -> None:
    labels = _make_labels([("id_1", "channel_1", "2007-02-01T00:00:00Z", "2007-02-01T01:00:00Z")])
    anomaly_types = _make_anomaly_types([("id_1", "class_1", "sub_1", "Anomaly")])
    channels = _make_channels([("channel_1", "NO"), ("channel_41", "YES")])

    manifest = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="full")

    assert list(manifest.events.columns) == EVENTS_COLUMNS
    assert list(manifest.intervals.columns) == INTERVALS_COLUMNS
    assert manifest.events.empty
    assert manifest.intervals.empty


def test_all_categories_and_naive_utc_timestamps() -> None:
    labels = _make_labels(
        [
            ("id_1", "channel_41", "2006-01-01T00:00:00Z", "2006-01-01T01:00:00Z"),
            ("id_2", "channel_42", "2006-02-01T00:00:00Z", "2006-02-01T02:00:00Z"),
            ("id_3", "channel_43", "2007-03-01T00:00:00Z", "2007-03-01T03:00:00Z"),
            ("id_4", "channel_44", "2007-04-01T00:00:00Z", "2007-04-01T04:00:00Z"),
        ]
    )
    anomaly_types = _make_anomaly_types(
        [
            ("id_1", "class_1", "sub_1", "Anomaly"),
            ("id_2", "class_2", "sub_1", "Rare Event"),
            ("id_3", "class_3", "unknown", "Communication Gap"),
            ("id_4", "class_4", "unknown", "Invalid Segment"),
        ]
    )
    channels = _make_channels([(f"channel_{n}", "YES") for n in range(41, 47)])

    manifest = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")

    assert list(manifest.events.columns) == EVENTS_COLUMNS
    assert list(manifest.intervals.columns) == INTERVALS_COLUMNS
    categories = dict(zip(manifest.events["event_id"], manifest.events["category"], strict=True))
    assert categories == {
        "id_1": "anomaly",
        "id_2": "rare",
        "id_3": "gap",
        "id_4": "invalid",
    }
    for col in ("start", "end"):
        assert pd.api.types.is_datetime64_any_dtype(manifest.events[col])
        assert manifest.events[col].dt.tz is None
        assert pd.api.types.is_datetime64_any_dtype(manifest.intervals[col])
        assert manifest.intervals[col].dt.tz is None


def test_split_exact_boundary() -> None:
    labels = _make_labels(
        [
            ("id_before", "channel_41", "2006-12-31T23:59:59Z", "2007-01-02T00:00:00Z"),
            ("id_exact", "channel_41", "2007-01-01T00:00:00Z", "2007-01-01T01:00:00Z"),
            ("id_after", "channel_41", "2007-01-01T00:00:00.001Z", "2007-01-01T01:00:00Z"),
        ]
    )
    anomaly_types = _make_anomaly_types(
        [
            ("id_before", "class_1", "sub_1", "Anomaly"),
            ("id_exact", "class_1", "sub_1", "Anomaly"),
            ("id_after", "class_1", "sub_1", "Anomaly"),
        ]
    )
    channels = _make_channels([("channel_41", "YES")])

    manifest = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")
    splits = dict(zip(manifest.events["event_id"], manifest.events["split"], strict=True))

    assert splits == {
        "id_before": "train",
        "id_exact": "train",
        "id_after": "test",
    }


def test_same_id_in_multiple_channels_uses_subset_bounds() -> None:
    labels = _make_labels(
        [
            # Outside light subset: earlier start and later end must be ignored for light.
            ("id_1", "channel_10", "2006-12-31T00:00:00Z", "2007-01-10T00:00:00Z"),
            # Inside light subset on two channels.
            ("id_1", "channel_41", "2007-01-02T10:00:00Z", "2007-01-02T12:00:00Z"),
            ("id_1", "channel_42", "2007-01-02T09:00:00Z", "2007-01-02T14:00:00Z"),
        ]
    )
    anomaly_types = _make_anomaly_types([("id_1", "class_1", "sub_1", "Anomaly")])
    channels = _make_channels([("channel_10", "YES"), ("channel_41", "YES"), ("channel_42", "YES")])

    light = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")
    full = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="full")

    assert len(light.events) == 1
    assert len(light.intervals) == 2
    light_row = light.events.iloc[0]
    assert light_row["event_id"] == "id_1"
    assert light_row["start"] == pd.Timestamp("2007-01-02 09:00:00")
    assert light_row["end"] == pd.Timestamp("2007-01-02 14:00:00")
    assert light_row["split"] == "test"

    assert len(full.events) == 1
    assert len(full.intervals) == 3
    full_row = full.events.iloc[0]
    assert full_row["start"] == pd.Timestamp("2006-12-31 00:00:00")
    assert full_row["end"] == pd.Timestamp("2007-01-10 00:00:00")
    assert full_row["split"] == "train"


def test_instantaneous_event_counts_and_overlaps() -> None:
    labels = _make_labels(
        [
            ("id_anom", "channel_41", "2007-02-01T12:00:00Z", "2007-02-01T12:00:00Z"),
            ("id_rare_same", "channel_42", "2007-02-01T12:00:00Z", "2007-02-01T12:00:00Z"),
            ("id_rare_later", "channel_42", "2007-02-01T12:00:01Z", "2007-02-01T12:00:01Z"),
        ]
    )
    anomaly_types = _make_anomaly_types(
        [
            ("id_anom", "class_1", "sub_1", "Anomaly"),
            ("id_rare_same", "class_2", "sub_1", "Rare Event"),
            ("id_rare_later", "class_2", "sub_1", "Rare Event"),
        ]
    )
    channels = _make_channels([("channel_41", "YES"), ("channel_42", "YES")])

    manifest = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")

    assert len(manifest.events) == 3
    assert rare_ids_overlapping_anomalies(manifest) == {"id_rare_same"}
    assert known_rare_ids(manifest.events) == {"id_rare_later"}


def test_unknown_category_raises_value_error_naming_value() -> None:
    labels = _make_labels([("id_1", "channel_41", "2007-02-01T00:00:00Z", "2007-02-01T01:00:00Z")])
    anomaly_types = _make_anomaly_types([("id_1", "class_1", "sub_1", "Mystery Event")])
    channels = _make_channels([("channel_41", "YES")])

    with pytest.raises(ValueError, match="Mystery Event"):
        build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")


def test_missing_id_in_anomaly_types_raises_value_error_naming_id() -> None:
    labels = _make_labels(
        [("id_missing_99", "channel_41", "2007-02-01T00:00:00Z", "2007-02-01T01:00:00Z")]
    )
    anomaly_types = _make_anomaly_types([("id_other", "class_1", "sub_1", "Anomaly")])
    channels = _make_channels([("channel_41", "YES")])

    with pytest.raises(ValueError, match="id_missing_99"):
        build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")


def test_invalid_mission_or_subset_raises_value_error() -> None:
    labels = pd.DataFrame(columns=["ID", "Channel", "StartTime", "EndTime"])
    anomaly_types = pd.DataFrame(
        columns=["ID", "Class", "Subclass", "Category", "Dimensionality", "Locality", "Length"]
    )
    channels = _make_channels([("channel_41", "YES")])

    with pytest.raises(ValueError, match="mission3"):
        build_manifest(labels, anomaly_types, channels, mission="mission3", subset="light")

    with pytest.raises(ValueError, match="partial"):
        build_manifest(labels, anomaly_types, channels, mission="mission1", subset="partial")


def test_known_rare_ids_rules() -> None:
    events = pd.DataFrame(
        [
            # Class A: seen only as anomaly in train -> test rare is NOT known.
            ("a_anom", "anomaly", "class_A", "s1", "2006-01-01", "2006-01-02", "train"),
            ("a_rare", "rare", "class_A", "s1", "2007-02-01", "2007-02-02", "test"),
            # Class B: seen as rare in train -> test rare IS known.
            ("b_train", "rare", "class_B", "s1", "2006-05-01", "2006-05-02", "train"),
            ("b_test", "rare", "class_B", "s1", "2007-03-01", "2007-03-02", "test"),
            # Class C: first seen in test; second starts strictly after first ends -> known.
            ("c_first", "rare", "class_C", "s1", "2007-04-01", "2007-04-05", "test"),
            ("c_touch", "rare", "class_C", "s1", "2007-04-05", "2007-04-06", "test"),
            ("c_after", "rare", "class_C", "s1", "2007-04-05 00:00:01", "2007-04-07", "test"),
            # Class D: train rare ends AFTER test rare starts -> test rare is NOT known.
            ("d_train", "rare", "class_D", "s1", "2006-12-30", "2007-01-10", "train"),
            ("d_test", "rare", "class_D", "s1", "2007-01-05", "2007-01-06", "test"),
        ],
        columns=EVENTS_COLUMNS,
    )
    events["start"] = pd.to_datetime(events["start"], format="mixed").astype("datetime64[s]")
    events["end"] = pd.to_datetime(events["end"], format="mixed").astype("datetime64[s]")

    result = known_rare_ids(events)
    assert result == {"b_test", "c_after"}


def test_rare_ids_overlapping_anomalies_uses_intervals_not_event_span() -> None:
    labels = _make_labels(
        [
            # Rare with two disjoint intervals: [10:00, 11:00] and [14:00, 15:00].
            ("r_gap", "channel_41", "2007-02-01T10:00:00Z", "2007-02-01T11:00:00Z"),
            ("r_gap", "channel_42", "2007-02-01T14:00:00Z", "2007-02-01T15:00:00Z"),
            # Anomaly in the gap [12:00, 13:00] -> does NOT overlap r_gap's intervals.
            ("a_mid", "channel_43", "2007-02-01T12:00:00Z", "2007-02-01T13:00:00Z"),
            # Rare overlapping a_mid on a different channel.
            ("r_hit", "channel_44", "2007-02-01T12:30:00Z", "2007-02-01T12:45:00Z"),
            # Rare touching a_mid at exact boundary 13:00 (closed interval -> overlaps).
            ("r_touch", "channel_45", "2007-02-01T13:00:00Z", "2007-02-01T13:30:00Z"),
            # Gap overlapping a_mid -> not a rare event.
            ("g_hit", "channel_46", "2007-02-01T12:15:00Z", "2007-02-01T12:45:00Z"),
        ]
    )
    anomaly_types = _make_anomaly_types(
        [
            ("r_gap", "class_1", "s1", "Rare Event"),
            ("a_mid", "class_2", "s1", "Anomaly"),
            ("r_hit", "class_1", "s1", "Rare Event"),
            ("r_touch", "class_1", "s1", "Rare Event"),
            ("g_hit", "class_3", "s1", "Communication Gap"),
        ]
    )
    channels = _make_channels([(f"channel_{n}", "YES") for n in range(41, 47)])

    manifest = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")

    assert rare_ids_overlapping_anomalies(manifest) == {"r_hit", "r_touch"}


def test_inputs_are_not_mutated() -> None:
    labels = _make_labels(
        [
            ("id_1", "channel_41", "2006-01-01T00:00:00Z", "2006-01-01T01:00:00Z"),
            ("id_2", "channel_42", "2007-02-01T00:00:00Z", "2007-02-01T01:00:00Z"),
        ]
    )
    anomaly_types = _make_anomaly_types(
        [
            ("id_1", "class_1", "sub_1", "Rare Event"),
            ("id_2", "class_1", "sub_1", "Rare Event"),
        ]
    )
    channels = _make_channels([("channel_41", "YES"), ("channel_42", "YES")])

    labels_before = labels.copy(deep=True)
    types_before = anomaly_types.copy(deep=True)
    channels_before = channels.copy(deep=True)

    manifest = build_manifest(labels, anomaly_types, channels, mission="mission1", subset="light")
    events_before = manifest.events.copy(deep=True)
    intervals_before = manifest.intervals.copy(deep=True)

    known_rare_ids(manifest.events)
    rare_ids_overlapping_anomalies(manifest)

    pd.testing.assert_frame_equal(labels, labels_before)
    pd.testing.assert_frame_equal(anomaly_types, types_before)
    pd.testing.assert_frame_equal(channels, channels_before)
    pd.testing.assert_frame_equal(manifest.events, events_before)
    pd.testing.assert_frame_equal(manifest.intervals, intervals_before)


def _real_labels_dir() -> Path | None:
    raw = os.environ.get("ESA_LABELS_DIR")
    if not raw:
        return None
    path = Path(raw)
    required = [
        "M1_labels.csv",
        "M1_anomaly_types.csv",
        "M1_channels.csv",
        "M2_labels.csv",
        "M2_anomaly_types.csv",
        "M2_channels.csv",
    ]
    if not all((path / name).is_file() for name in required):
        return None
    return path


@pytest.mark.skipif(
    _real_labels_dir() is None,
    reason="ESA_LABELS_DIR is not set or missing mission label CSV files",
)
@pytest.mark.parametrize(
    ("mission", "prefix", "subset", "expected"),
    [
        ("mission1", "M1", "light", (29, 36, 34, 1, 33)),
        ("mission1", "M1", "full", (55, 36, 34, 6, 28)),
        ("mission2", "M2", "light", (1, 349, 342, 0, 342)),
        ("mission2", "M2", "full", (6, 356, 349, 1, 348)),
    ],
)
def test_real_esa_labels_counts(
    mission: str,
    prefix: str,
    subset: str,
    expected: tuple[int, int, int, int, int],
) -> None:
    labels_dir = _real_labels_dir()
    assert labels_dir is not None

    labels = pd.read_csv(labels_dir / f"{prefix}_labels.csv")
    anomaly_types = pd.read_csv(labels_dir / f"{prefix}_anomaly_types.csv")
    channels = pd.read_csv(labels_dir / f"{prefix}_channels.csv")

    manifest = build_manifest(labels, anomaly_types, channels, mission=mission, subset=subset)

    assert list(manifest.events.columns) == EVENTS_COLUMNS
    assert list(manifest.intervals.columns) == INTERVALS_COLUMNS
    assert manifest.events["event_id"].is_unique
    assert manifest.events["start"].dt.tz is None
    assert manifest.events["end"].dt.tz is None

    test_events = manifest.events[manifest.events["split"] == "test"]
    test_anomalies = set(test_events.loc[test_events["category"] == "anomaly", "event_id"])
    test_rares = set(test_events.loc[test_events["category"] == "rare", "event_id"])
    known = known_rare_ids(manifest.events)
    overlapping = rare_ids_overlapping_anomalies(manifest) & test_rares
    known_no_overlap = known - overlapping

    assert known.issubset(test_rares)
    counts = (
        len(test_anomalies),
        len(test_rares),
        len(known),
        len(overlapping),
        len(known_no_overlap),
    )
    assert counts == expected


def test_other_time_zones_become_utc_before_the_split() -> None:
    # 02:00 in UTC+2 is midnight in UTC, the last moment of training.
    labels = _make_labels(
        [("e1", "channel_41", "2007-01-01T02:00:00+02:00", "2007-01-01T03:00:00+02:00")]
    )
    types = _make_anomaly_types([("e1", "c1", "s1", "Anomaly")])
    channels = _make_channels([("channel_41", "YES")])
    events = build_manifest(labels, types, channels, mission="mission1", subset="light").events
    assert events.start.tolist() == [pd.Timestamp("2007-01-01")]
    assert events.split.tolist() == ["train"]
