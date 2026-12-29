"""Measure training decision latency and SMED startup without running detectors."""

import argparse
from pathlib import Path

import pandas as pd

from esa_audit.training import MISSIONS, check_mission_folder, load_manifest

HERE = Path(__file__).parent
HOUR = pd.Timedelta("1h")


def latency(notes, faults):
    # The same baseline appears under several policies and random draws.
    decisions = notes.drop_duplicates().set_index("event_id").baseline
    if not decisions.index.is_unique:
        raise ValueError("Conflicting baseline decisions for the same fault")
    events = faults.loc[decisions.index]
    hours = (decisions - events.start) / HOUR
    if hours.isna().any() or (hours < 0).any():
        raise ValueError("Missing decision or decision before fault onset")
    return {
        "alerted": len(hours),
        "median_h": hours.median(),
        "max_h": hours.max(),
        "under_6h": (hours < 6).sum(),
        "over_24h": (hours > 24).sum(),
        "after_end": (decisions > events.end).sum(),
    }


def first_scores(times, edges):
    """SMED dates the first query at index 849 but requires another sample to list it."""
    if not times.is_monotonic_increasing:
        raise ValueError("Unsorted timestamps")
    offsets = times.searchsorted(edges)
    if (offsets[1:] - offsets[:-1] < 851).any():
        raise ValueError("Window too short for SMED")
    return times[offsets[:-1] + 750 + 100 - 1]


def unscored_ids(intervals, scores):
    windows = scores.index[scores.index.searchsorted(intervals.start, side="right") - 1]
    keys = pd.MultiIndex.from_arrays([windows, intervals.channel])
    before = intervals.end < scores.stack().loc[keys].to_numpy()
    entire = before.groupby(intervals.event_id).all()
    return entire.index[entire].tolist()


def analyze(folder, mission, notes):
    edges = pd.DatetimeIndex(mission.boundaries)
    if edges[-1] > mission.test_start:
        raise ValueError("Training windows extend into the test period")
    table = pd.read_csv(folder / "channels.csv", usecols=["Channel", "Target"])
    channels = table.loc[table.Target == "YES", "Channel"]
    check_mission_folder(folder, mission.name, channels=channels)
    manifest = load_manifest(folder, mission.name, before=edges[-1], channels=table)
    events = manifest.events
    faults = events[(events.category == "anomaly") & (events.start >= edges[0])].set_index(
        "event_id"
    )
    intervals = manifest.intervals[manifest.intervals.event_id.isin(faults.index)]

    scores = {}
    for channel in channels:
        frame = pd.read_parquet(
            folder / "channels" / f"{channel}.parquet",
            columns=["timestamp"],
            filters=[("timestamp", ">=", edges[0]), ("timestamp", "<", edges[-1])],
        )
        scores[channel] = first_scores(pd.DatetimeIndex(frame.timestamp), edges)
    scores = pd.DataFrame(scores, index=edges[:-1])
    hours = scores.sub(scores.index, axis=0).stack() / HOUR
    missed = unscored_ids(intervals, scores)

    for detector, group in notes.groupby("detector"):
        row = latency(group[["event_id", "baseline"]], faults)
        if detector == "smed":
            row.update(
                channel_windows=len(hours),
                startup_median_h=hours.median(),
                startup_max_h=hours.max(),
                faults=len(faults),
                entirely_unscored=len(missed),
                unscored_ids=" ".join(missed),
            )
        yield dict(mission=mission.name, detector=detector, **row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    notes = pd.read_csv(
        HERE / "retraso-eventos.csv", usecols=["mission", "detector", "event_id", "baseline"]
    )
    notes["baseline"] = pd.to_datetime(notes.baseline, format="mixed")
    rows = []
    for name, mission in MISSIONS.items():
        rows.extend(analyze(args.data / name, mission, notes[notes.mission == name]))
    pd.DataFrame(rows).convert_dtypes().to_csv(
        HERE / "latencia.csv", index=False, lineterminator="\n"
    )


if __name__ == "__main__":
    main()
