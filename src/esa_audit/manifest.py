"""Event manifest construction and rare-event classification helpers."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

TEST_START: dict[str, pd.Timestamp] = {
    "mission1": pd.Timestamp("2007-01-01"),
    "mission2": pd.Timestamp("2001-10-01"),
}

LIGHT_CHANNELS: dict[str, range] = {
    "mission1": range(41, 47),
    "mission2": range(18, 29),
}

_CATEGORY_MAP: dict[str, str] = {
    "Anomaly": "anomaly",
    "Rare Event": "rare",
    "Communication Gap": "gap",
    "Invalid Segment": "invalid",
}

_EVENTS_COLUMNS: tuple[str, ...] = (
    "event_id",
    "category",
    "event_class",
    "subclass",
    "start",
    "end",
    "split",
)

_INTERVALS_COLUMNS: tuple[str, ...] = (
    "event_id",
    "channel",
    "start",
    "end",
)


@dataclass(frozen=True)
class Manifest:
    """Canonical event and channel-interval tables for a mission subset."""

    events: pd.DataFrame
    intervals: pd.DataFrame


def _empty_events() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "event_id": pd.Series(dtype="object"),
            "category": pd.Series(dtype="object"),
            "event_class": pd.Series(dtype="object"),
            "subclass": pd.Series(dtype="object"),
            "start": pd.Series(dtype="datetime64[us]"),
            "end": pd.Series(dtype="datetime64[us]"),
            "split": pd.Series(dtype="object"),
        }
    )


def _empty_intervals() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "event_id": pd.Series(dtype="object"),
            "channel": pd.Series(dtype="object"),
            "start": pd.Series(dtype="datetime64[us]"),
            "end": pd.Series(dtype="datetime64[us]"),
        }
    )


def _to_naive_utc(series: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(series):
        if series.dt.tz is not None:
            return series.dt.tz_convert("UTC").dt.tz_localize(None)
        return series.copy()
    return pd.to_datetime(series, format="mixed", utc=True).dt.tz_localize(None)


def build_manifest(
    labels: pd.DataFrame,
    anomaly_types: pd.DataFrame,
    channels: pd.DataFrame,
    *,
    mission: str,
    subset: str,
) -> Manifest:
    """Build normalized events and intervals tables for a mission and channel subset."""
    if mission not in TEST_START:
        raise ValueError(f"Unknown mission: {mission!r}")
    if subset not in ("light", "full"):
        raise ValueError(f"Unknown subset: {subset!r}")

    if not anomaly_types.empty:
        invalid_mask = ~anomaly_types["Category"].isin(_CATEGORY_MAP)
        if invalid_mask.any():
            unknown_category = anomaly_types.loc[invalid_mask, "Category"].iloc[0]
            raise ValueError(f"Unknown event category: {unknown_category!r}")
        duplicated_ids = anomaly_types.loc[anomaly_types["ID"].duplicated(), "ID"]
        if not duplicated_ids.empty:
            raise ValueError(f"Duplicate event ID in anomaly_types: {duplicated_ids.iloc[0]!r}")

    if subset == "light":
        selected_channels = {f"channel_{n}" for n in LIGHT_CHANNELS[mission]}
    else:
        selected_channels = set(channels.loc[channels["Target"] == "YES", "Channel"])

    filtered = labels.loc[labels["Channel"].isin(selected_channels)]
    if filtered.empty:
        return Manifest(events=_empty_events(), intervals=_empty_intervals())

    known_type_ids = set(anomaly_types["ID"])
    missing_ids = [
        event_id for event_id in filtered["ID"].unique() if event_id not in known_type_ids
    ]
    if missing_ids:
        raise ValueError(f"Event ID missing from anomaly_types: {missing_ids[0]!r}")

    intervals = pd.DataFrame(
        {
            "event_id": filtered["ID"].reset_index(drop=True),
            "channel": filtered["Channel"].reset_index(drop=True),
            "start": _to_naive_utc(filtered["StartTime"]).reset_index(drop=True),
            "end": _to_naive_utc(filtered["EndTime"]).reset_index(drop=True),
        }
    )

    spans = intervals.groupby("event_id", sort=False, as_index=False).agg(
        start=("start", "min"),
        end=("end", "max"),
    )

    type_meta = anomaly_types.loc[:, ["ID", "Category", "Class", "Subclass"]].rename(
        columns={
            "ID": "event_id",
            "Category": "category",
            "Class": "event_class",
            "Subclass": "subclass",
        }
    )
    type_meta["category"] = type_meta["category"].map(_CATEGORY_MAP)

    events = spans.merge(type_meta, on="event_id", how="left", validate="one_to_one")
    events["split"] = np.where(events["start"] > TEST_START[mission], "test", "train")
    events = events.loc[:, list(_EVENTS_COLUMNS)]

    return Manifest(events=events, intervals=intervals.loc[:, list(_INTERVALS_COLUMNS)])


def known_rare_ids(events: pd.DataFrame) -> set[str]:
    """Return test rare event IDs whose class had an earlier rare event ending before start."""
    if events.empty:
        return set()

    rares = events.loc[events["category"] == "rare"]
    if rares.empty:
        return set()

    earliest_end_by_class = rares.groupby("event_class", dropna=True)["end"].min()
    test_rares = rares.loc[rares["split"] == "test"]
    if test_rares.empty:
        return set()

    prior_end = test_rares["event_class"].map(earliest_end_by_class)
    is_known = prior_end.notna() & (prior_end < test_rares["start"])
    return set(test_rares.loc[is_known, "event_id"])


def rare_ids_overlapping_anomalies(manifest: Manifest) -> set[str]:
    """Return rare event IDs with any interval overlapping an anomaly interval on any channel."""
    if manifest.events.empty or manifest.intervals.empty:
        return set()

    rare_ids = set(manifest.events.loc[manifest.events["category"] == "rare", "event_id"])
    anomaly_ids = set(manifest.events.loc[manifest.events["category"] == "anomaly", "event_id"])
    if not rare_ids or not anomaly_ids:
        return set()

    anomaly_intervals = manifest.intervals.loc[
        manifest.intervals["event_id"].isin(anomaly_ids), ["start", "end"]
    ]
    rare_intervals = manifest.intervals.loc[
        manifest.intervals["event_id"].isin(rare_ids), ["event_id", "start", "end"]
    ]
    if anomaly_intervals.empty or rare_intervals.empty:
        return set()

    a_starts = anomaly_intervals["start"].to_numpy()
    a_ends = anomaly_intervals["end"].to_numpy()
    order = np.argsort(a_starts, kind="mergesort")
    a_starts = a_starts[order]
    a_ends = a_ends[order]

    merged_starts = [a_starts[0]]
    merged_ends = [a_ends[0]]
    for start, end in zip(a_starts[1:], a_ends[1:], strict=True):
        if start <= merged_ends[-1]:
            merged_ends[-1] = max(merged_ends[-1], end)
        else:
            merged_starts.append(start)
            merged_ends.append(end)

    m_starts = np.asarray(merged_starts)
    m_ends = np.asarray(merged_ends)

    r_starts = rare_intervals["start"].to_numpy()
    r_ends = rare_intervals["end"].to_numpy()
    idx = np.searchsorted(m_ends, r_starts, side="left")
    safe_idx = np.minimum(idx, len(m_starts) - 1)
    overlaps = (idx < len(m_starts)) & (m_starts[safe_idx] <= r_ends)
    return set(rare_intervals.loc[overlaps, "event_id"])
