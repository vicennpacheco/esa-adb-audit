"""Reproduce the diagnosis in entrenamiento.md. Training data only.

uv run python docs/resultados/diagnostico.py --data DIR --run DIR   (DIR of esa_audit.training)
"""

import argparse
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.episodes import match_notifications
from esa_audit.experiment import HOUR, TICK, event_examples
from esa_audit.global_std import detect, fit_global_std
from esa_audit.grid import STEP, annotated_mask
from esa_audit.training import DAY, MAIN_POLICY, load_manifest, run_global_std

FLAT = ["channel_64", "channel_65"]
START, LIMIT = pd.Timestamp("2000-01-01"), pd.Timestamp("2007-01-01")


def alarm_channels(grid, intervals, start, end):
    """Count the GlobalSTD alarm runs outside annotations, by channel."""
    runs = {}
    for name in grid:
        past, now = grid.loc[: start - TICK, [name]], grid.loc[start : end - TICK, [name]]
        model = fit_global_std(past, annotated_mask(intervals, past.index, [name]))
        flags = detect(model, now, tol=5.0) & ~annotated_mask(intervals, now.index, [name])
        runs[name] = int((np.diff(flags[name].astype(int), prepend=0) == 1).sum())
    runs = pd.Series(runs)
    print(f"{start:%Y}-{end:%Y}: channels 64+65 {runs[FLAT].sum()}/{runs.sum()}")


def silences(run, data, manifest, active):
    """Say whether each annotated silence was justified by a case of the same class."""
    events = manifest.events.set_index("event_id")
    notes = pd.read_csv(run / "decisions.csv", parse_dates=["window_start", "decision_time"])
    notes = notes[notes.policy == MAIN_POLICY]
    for (pair, detector), group in notes.groupby(["pair", "detector"]):
        rows = []
        for window, own in group.groupby("window"):
            matches = match_notifications(own, active(detector, window), manifest.intervals)
            matches = matches[matches.event_id.map(events.category).isin(["anomaly", "rare"])]
            classes = matches.event_id.map(events.event_class).groupby(matches.notification_id)
            classes = classes.agg(set)
            kinds = matches.event_id.map(events.category).groupby(matches.notification_id).agg(set)
            for note in own[~own.emitted].itertuples():
                if note.notification_id not in classes:
                    rows.append(("unannotated", "-"))
                    continue
                source, case = "", note.reason
                if case.startswith("notification:"):
                    source = classes.get(int(case.split(":")[1]), set())
                else:
                    source = {events.event_class[case.split("@")[0]]}
                same = "same class" if source & classes[note.notification_id] else "other class"
                kind = "anomaly" if "anomaly" in kinds[note.notification_id] else "rare"
                rows.append((kind, same))
        print(pair, detector, pd.Series(rows).value_counts().to_dict())


def size(vectors):
    """Root mean square: the distance of a descriptor from "nothing changed"."""
    return np.sqrt(np.mean(np.square(vectors), axis=-1))


def lost_anomalies(run, manifest, grid, scales):
    """Compare each lost anomaly with the past case that silenced it (gap 1 h, wait 6 h).

    If channels 64 and 65 caused the loss, leaving them out would increase the distance.
    """
    events = manifest.events.set_index("event_id")
    notes = pd.read_csv(run / "decisions.csv", parse_dates=["window_start", "decision_time"])
    summary = pd.read_csv(run / "summary.csv")
    chosen = "policy == @MAIN_POLICY and pair == 'gap1h-wait6h'"
    notes, summary = notes.query(chosen), summary.query(chosen)
    flat = grid.columns.isin(FLAT)

    rows = []
    for row in summary.dropna(subset="lost_ids").itertuples():
        for event in (item.split(":")[0] for item in row.lost_ids.split()):
            span = events.loc[event]
            near = (notes.window_start <= span.end) & (notes.decision_time >= span.start)
            own = manifest.intervals.loc[manifest.intervals.event_id == event, "channel"]
            own = grid.columns.isin(own)
            for note in notes[
                near & (notes.detector == row.detector) & ~notes.emitted
            ].itertuples():
                if "@" not in note.reason:
                    continue  # Learned during the window, not a past case.
                case, offset = note.reason.split("@")
                lost, source = (
                    simple_descriptor(
                        grid,
                        time,
                        window=9 * HOUR,
                        reference=7 * DAY,
                        scale=scales[note.window[:10]],
                    ).reshape(-1, 3)
                    for time in (note.decision_time, events.start[case] + pd.Timedelta(offset))
                )
                squares = np.square(lost - source)
                rows.append(
                    {
                        "detector": row.detector,
                        "lost": f"{event} ({span.event_class})",
                        "silenced by": f"{case} ({events.event_class[case]})",
                        "distance": np.sqrt(squares.mean()),
                        "without 64+65": np.sqrt(squares[~flat].mean()),
                        "share of 64+65": squares[flat].sum() / squares.sum(),
                        "size without 64+65": size(lost[~flat].ravel()),
                        "own channels": own.sum(),
                        "their share of size": np.square(lost[own]).sum()
                        / np.square(lost[~flat]).sum(),
                    }
                )
    print(pd.DataFrame(rows).round(3).to_string(index=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    manifest = load_manifest(args.data, "mission1", before=LIMIT)
    table = pd.read_csv(args.data / "channels.csv")
    channels = table.loc[table.Target == "YES", "Channel"].tolist()
    index = pd.date_range(START, LIMIT, freq=STEP, inclusive="left")
    values = np.load(args.run / "grid.npy", mmap_mode="r")
    grid = pd.DataFrame(values, index=index, columns=channels, copy=False)

    windows = [
        tuple(map(pd.Timestamp, w))
        for w in [
            ("2000-07-01", "2001-01-01"),
            ("2001-01-01", "2003-01-01"),
            ("2003-01-01", "2005-01-01"),
            ("2005-01-01", "2007-01-01"),
        ]
    ]
    print("GlobalSTD alarm runs outside annotations")
    for start, end in windows:
        alarm_channels(grid, manifest.intervals, start, end)

    alarms, scales = {}, {}
    for start, end in windows:
        alarms[f"{start:%Y-%m-%d}"], scale = run_global_std(
            grid, manifest.intervals, start=start, end=end
        )
        scales[f"{start:%Y-%m-%d}"] = scale
        if start.year == 2003:
            for name in FLAT:
                seen = np.unique(grid[name].loc["2004-03"])
                print(
                    name,
                    "values in 2004-03:",
                    len(seen),
                    "| step in deviations:",
                    round(float(np.diff(seen).min() / scale[name]), 1),
                )

    def active(detector, window):
        if detector == "smed":
            return pd.read_parquet(args.data / "smed" / f"{window}.parquet")
        return alarms[window[:10]]

    print("Why the main memory silenced")
    silences(args.run, args.data, manifest, active)

    print("Lost anomalies against the case that silenced them")
    lost_anomalies(args.run, manifest, grid, scales)

    # The descriptor of a real event against that of any instant without annotations.
    describe = partial(simple_descriptor, grid, window=9 * HOUR, reference=7 * DAY, scale=scale)
    examples = event_examples(manifest, describe, before=LIMIT, offsets=[8 * HOUR], window=9 * HOUR)
    rng, quiet = np.random.default_rng(0), []
    while len(quiet) < 100:
        time = index[rng.integers(30 * 2880, len(index))]
        near = (manifest.intervals.start <= time) & (manifest.intervals.end >= time - 9 * HOUR)
        if not near.any():
            quiet.append(describe(time))
    keep = np.repeat(~grid.columns.isin(FLAT), 3)
    events, quiet = np.array([e.vector for e in examples]), np.array(quiet)
    pairs = np.triu_indices(len(quiet), 1)
    for name, columns in [("all channels", slice(None)), ("without 64+65", keep)]:
        between = size(quiet[pairs[0]][:, columns] - quiet[pairs[1]][:, columns])
        print(f"{name}, quartiles")
        for label, sizes in [
            (f"size of {len(events)} events", size(events[:, columns])),
            (f"size of {len(quiet)} quiet instants", size(quiet[:, columns])),
            ("distance between two quiet instants", between),
        ]:
            print(f"  {label}:", np.percentile(sizes, [25, 50, 75]).round(2))
    share = np.square(quiet[:, ~keep]).sum() / np.square(quiet).sum()
    print("share of 64+65 in the squared size of quiet instants:", share.round(2))


main()
