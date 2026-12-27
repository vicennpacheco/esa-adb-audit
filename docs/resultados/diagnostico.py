"""Reproduce the diagnosis in entrenamiento.md. Training data only.

uv run python docs/resultados/diagnostico.py --data DIR --run DIR   (DIR of esa_audit.training)
"""

import argparse
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.experiment import HOUR, TICK, event_examples
from esa_audit.global_std import detect, fit_global_std
from esa_audit.grid import STEP, annotated_mask
from esa_audit.training import DAY, MAIN_POLICY, load_manifest, run_global_std
from esa_audit.episodes import match_notifications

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
    print(
        f"{start:%Y}-{end:%Y}: channels 64+65 {runs[['channel_64', 'channel_65']].sum()}/{runs.sum()}"
    )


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


def lost_anomalies(run, manifest, grid, scales):
    """Compare each lost anomaly with the past case that silenced it (gap 1 h, wait 6 h)."""
    events = manifest.events.set_index("event_id")
    notes = pd.read_csv(run / "decisions.csv", parse_dates=["window_start", "decision_time"])
    summary = pd.read_csv(run / "summary.csv")
    chosen = "policy == @MAIN_POLICY and pair == 'gap1h-wait6h'"
    notes, summary = notes.query(chosen), summary.query(chosen)

    def show(role, event, time, scale):
        vector = simple_descriptor(grid, time, window=9 * HOUR, reference=7 * DAY, scale=scale)
        peaks = pd.Series(np.expm1(np.abs(vector[1::3])), index=grid.columns).round(1)
        own = manifest.intervals.loc[manifest.intervals.event_id == event, "channel"].unique()
        blinking = peaks[["channel_64", "channel_65"]].tolist()
        print(f"  {role} {event} ({events.event_class[event]}): own channels", end=" ")
        print(peaks[own].rename(lambda name: name[8:]).to_dict(), "| 64 and 65:", blinking)

    for row in summary.dropna(subset="lost_ids").itertuples():
        for event in (item.split(":")[0] for item in row.lost_ids.split()):
            span = events.loc[event]
            near = (notes.window_start <= span.end) & (notes.decision_time >= span.start)
            note = notes[near & (notes.detector == row.detector) & ~notes.emitted].iloc[0]
            case, offset = note.reason.split("@")
            print(row.detector)
            show("lost", event, note.decision_time, scales[note.window[:10]])
            time = events.start[case] + pd.Timedelta(offset)
            show("silenced by", case, time, scales[note.window[:10]])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    manifest = load_manifest(args.data, before=LIMIT)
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
            for name in ("channel_64", "channel_65"):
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

    print("Peaks in training deviations")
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
    size = lambda vectors: np.percentile(np.sqrt(np.mean(np.square(vectors), axis=1)), [25, 50, 75])
    print("size of", len(examples), "events:", size([e.vector for e in examples]).round(2))
    print("size of 100 quiet instants:", size(quiet).round(2))
    flat = [
        i
        for n in ("channel_64", "channel_65")
        for i in range(3 * channels.index(n), 3 * channels.index(n) + 3)
    ]
    share = np.square(quiet)[:, flat].sum() / np.square(quiet).sum()
    print(
        "share of the squared size due to channels 64+65 when quiet:",
        round(share, 2),
        "with 6 of",
        len(quiet[0]),
        "numbers",
    )


main()
