"""Recount the published training runs from SMED intervals, labels and raw Parquets."""

import argparse
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

H = pd.Timedelta("1h")
START = pd.Timestamp("2000-01-01")
CUTS = {
    "mission1": ["2000-07-01", "2001-01-01", "2003-01-01", "2005-01-01", "2007-01-01"],
    "mission2": ["2000-04-01", "2000-10-01", "2001-04-01", "2001-10-01"],
}
FAULT, RARE = "Anomaly", "Rare Event"


def alerts(active, spans, stop):
    """Map decisions to IDs with a real three-way intersection."""
    active = active.sort_values("start")
    groups = (active.start - active.end.cummax().shift() >= H).cumsum()
    hits = {}
    for _, episode in active.groupby(groups):
        opening = episode.start.min()
        while opening <= episode.end.max() and opening + 6 * H < stop:
            decision = opening + 6 * H
            hits[decision] = set()
            for a, b in active[["start", "end"]].itertuples(index=False):
                left, right = max(a, opening), min(b, decision)
                if left <= right:
                    hits[decision].update(spans.ID[(spans.start <= right) & (spans.end >= left)])
            due = opening + 24 * H
            remaining = episode[episode.end >= due]
            if remaining.empty:
                break
            opening = max(due, remaining.start.min())
    return hits


def overlaps(events, spans):
    """IDs touching any annotated fault interval, without bridging gaps."""
    faults = events.index[events.Category == FAULT]
    touched = set()
    for row in spans[spans.ID.isin(faults)].drop_duplicates(["start", "end"]).itertuples():
        touched.update(spans.ID[(spans.start <= row.end) & (spans.end >= row.start)])
    return touched


def categories(events, spans):
    rare = events[events.Category == RARE]
    first = rare.groupby("Class").end.min()
    known = set(events.index[events.Class.map(first) < events.start])
    return known, known.intersection(rare.index) - overlaps(events, spans)


def controls(hits, known):
    results = {
        "always_emit": [True] * len(hits),
        "perfect_class": [not ids or not ids <= known for ids in hits.values()],
    }
    for days in (1, 3, 7):
        next_time = START
        emitted = []
        for t in hits:
            emitted.append(t >= next_time)
            if t >= next_time:
                next_time = t + days * 24 * H
        results[f"cooldown_{days}d"] = emitted
    return results


def archive(events, spans, cut):
    """Past examples and the evenly spaced, unannotated decisions for F."""
    past = events[events.end < cut]
    touched = overlaps(past, spans)
    history = {}
    for event in past[past.Category.isin([FAULT, RARE])].itertuples():
        if event.Category == RARE and event.Index in touched:
            continue
        rows = spans[spans.ID == event.Index]
        for lag in (0, 2, 24, 72, 168):
            t = event.start + (lag + 6) * H
            if t < cut and ((rows.start <= t) & (rows.end > t - 9 * H)).any():
                history[t] = event.Category == FAULT
    quiet = pd.date_range(START + 177 * H, cut, periods=301)[:-1]
    for row in spans[spans.ID.isin(past.index)].itertuples():
        quiet = quiet[(quiet < row.start) | (quiet >= row.end + 9 * H)]
    if len(quiet) < 100:
        raise ValueError("Too few quiet times")
    return history, quiet


def descriptor(before, current, scale):
    """Three features of one channel at one decision time."""
    before = before[np.isfinite(before)]
    current = current[np.isfinite(current)]
    if not len(before) or not len(current):
        return (np.nan,) * 3
    change = (current - before.mean()) / scale
    peak = change[np.abs(change).argmax()]
    ratio = (current.std() + 0.01 * scale) / (before.std() + 0.01 * scale)
    mean = change.mean()
    return np.sign(mean) * np.log1p(abs(mean)), np.sign(peak) * np.log1p(abs(peak)), np.log(ratio)


def features(folder, channels, spans, events, times):
    """Keep only the small descriptor tables between channels."""
    end = pd.Timestamp(CUTS[folder.name][-1])
    step = "30s" if folder.name == "mission1" else "18s"
    grid = pd.date_range(START, end, freq=step, inclusive="left")
    vectors = {cut: {t: np.empty((len(channels), 3)) for t in ts} for cut, ts in times.items()}
    bounds = {
        t: grid.searchsorted([t - 177 * H, t - 9 * H, t], side="right")
        for t in set.union(*times.values())
    }
    for j, channel in enumerate(channels):
        raw = pd.read_parquet(
            folder / "channels" / f"{channel}.parquet",
            filters=[("timestamp", "<", end)],
            use_threads=False,
        )
        signal = raw.drop_duplicates("timestamp", keep="last").set_index("timestamp").value
        x = signal.reindex(grid, method="ffill").to_numpy(dtype=float)
        del signal, raw
        for cut, table in vectors.items():
            clean = x[: grid.searchsorted(cut)].copy()
            mask = (spans.Channel == channel) & spans.ID.isin(events.index[events.end < cut])
            for row in spans[mask].itertuples():
                clean[grid.searchsorted(row.start) : grid.searchsorted(row.end, "right")] = np.nan
            scale = np.nanstd(clean) or 1.0
            del clean
            for t, vector in table.items():
                a, b, c = bounds[t]
                vector[j] = descriptor(x[a:b], x[b:c], scale)
        del x
    return vectors


def memory(hits, events, history, vectors, threshold, limits=None):
    """A stored value is True for a fault, False for a normal example."""
    bank = {t: fault for t, fault in history.items() if np.isfinite(vectors[t]).all()}
    pending = []
    emitted = []
    for t, ids in hits.items():
        while pending and pending[0][0] < t:
            _, earlier, fault = pending.pop(0)
            bank[earlier] = fault
        x = vectors[t]
        send = True
        if bank and np.isfinite(x).all() and (limits is None or (size(x) > limits + 1e-9).any()):
            examples = np.stack([vectors[k] for k in bank])
            squared = ((examples - x) ** 2).mean(axis=2)
            if limits is not None:
                use = np.maximum(size(examples), size(x)) > limits + 1e-9
                distances = np.sqrt(squared.mean(axis=1, where=use))
            else:
                distances = np.sqrt(squared.mean(axis=1))
            fault = np.array(list(bank.values()))
            normal = distances[~fault].min(initial=np.inf)
            danger = distances[fault].min(initial=np.inf)
            send = not (normal <= threshold and normal + 1e-9 < danger)
        emitted.append(send)
        if send and ids and np.isfinite(x).all():
            rows = events.loc[list(ids)]
            if rows.Category.isin([FAULT, RARE]).any():
                pending.append((max(t, rows.end.max()), t, FAULT in rows.Category.values))
                pending.sort()
    return emitted


def size(x):
    return np.sqrt(np.mean(x**2, axis=-1))


def labels(folder):
    mission = folder.name
    edges = pd.to_datetime(CUTS[mission])
    channels = pd.read_csv(folder / "channels.csv").query("Target == 'YES'").Channel
    spans = pd.read_csv(folder / "labels.csv")
    spans = spans[(spans.StartTime < CUTS[mission][-1]) & spans.Channel.isin(channels)]
    for col in ("Start", "End"):
        spans[col.lower()] = pd.to_datetime(
            spans[col + "Time"], format="ISO8601", utc=True
        ).dt.tz_localize(None)
    if (spans.end >= edges[-1]).any():
        raise ValueError("Annotation crosses the training boundary")
    types = pd.read_csv(folder / "anomaly_types.csv", index_col="ID")
    events = spans.groupby("ID").agg(start=("start", "min"), end=("end", "max")).join(types)
    if events.Category.isna().any():
        raise ValueError("Missing event type")
    return channels, spans, events


def count(folder):
    """Rebuild the timeline without consulting any saved decisions."""
    mission = folder.name
    edges = pd.to_datetime(CUTS[mission])
    channels, spans, events = labels(folder)
    known, repeats = categories(events, spans)
    relevant = set(events.index[events.Category.isin([FAULT, RARE])])
    targets = events[events.start >= edges[0]]
    faults = set(targets.index[targets.Category == FAULT])
    repeats &= set(targets.index)
    windows, times = {}, {}
    for cut, stop in pairwise(edges):
        name = f"{cut.date()}_{stop.date()}"
        path = folder.parent / "smed-corregido" / mission / f"{name}.parquet"
        active = pd.read_parquet(path, filters=[("start", ">=", cut), ("end", "<", stop)])
        hits = alerts(active, spans, stop)
        history, quiet = archive(events, spans, cut)
        windows[cut] = name, hits, history, quiet
        times[cut] = set(history).union(quiet, hits)
    vectors = features(folder, channels, spans, events, times)
    notes = {}
    for cut, (name, hits, history, quiet) in windows.items():
        table = vectors[cut]
        limits = np.quantile(size(np.stack([table[t] for t in quiet])), 0.99, axis=0)
        policies = controls({t: ids & relevant for t, ids in hits.items()}, known)
        policies["A"] = memory(hits, events, history, table, 0.5)
        threshold = 1 if mission == "mission1" else 0.5
        policies["F"] = memory(hits, events, history, table, threshold, limits)
        for i, (t, ids) in enumerate(hits.items()):
            sent = {p: flags[i] for p, flags in policies.items()}
            notes[name, i] = t, ids & (faults | repeats), sent
    return notes, faults, repeats, events


def check_decisions(directory, mission, notes):
    """Only compare like with like. Mission2-F on disk is the transferred F."""
    for kind in ["A", "F"] if mission == "mission1" else ["A"]:
        folder = directory / f"{mission}-{kind}"
        saved = pd.read_csv(folder / "decisions.csv").query("detector == 'smed'")
        links = pd.read_csv(folder / "matches.csv").query("detector == 'smed'")
        keys = ["window", "notification_id"]
        ids = links.groupby(keys).event_id.agg(set).to_dict()
        for policy in ["history+learning+contrast", "cooldown_1d"]:
            column = kind if policy == "history+learning+contrast" else policy
            expected = {}
            for row in saved[saved.policy == policy].itertuples():
                key = row.window, row.notification_id
                expected[key] = pd.Timestamp(row.decision_time), ids.get(key, set()), row.emitted
            actual = {k: (t, touched, sent[column]) for k, (t, touched, sent) in notes.items()}
            for key in expected.keys() | actual.keys():
                if expected.get(key) != actual.get(key):
                    raise ValueError((column, key, expected.get(key), actual.get(key)))
            print(folder.name, column, len(actual), "decisions and scored IDs agree")


def report(folder, directory):
    """Count distinct events, then consult the published files."""
    notes, faults, repeats, events = count(folder)
    base = set().union(*(ids for _, ids, _ in notes.values()))
    print(
        folder.name,
        "baseline faults",
        f"{len(base & faults)}/{len(faults)}",
        "repeats",
        f"{len(base & repeats)}/{len(repeats)}",
    )
    print("policy, faults lost, repeats avoided, silences, lost IDs")
    for policy in next(iter(notes.values()))[2]:
        sent = [ids for _, ids, flags in notes.values() if flags[policy]]
        missed = base - set().union(*sent)
        print(
            policy,
            f"{len(missed & faults)}/{len(base & faults)}",
            f"{len(missed & repeats)}/{len(base & repeats)}",
            f"{len(notes) - len(sent)}/{len(notes)}",
            sorted(missed & faults),
        )
        if folder.name == "mission2" and policy == "F":
            print(
                "F avoided by class",
                events.loc[sorted(missed & repeats)].Class.value_counts().to_dict(),
            )
    check_decisions(directory, folder.name, notes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    args = parser.parse_args()
    for mission in CUTS:
        report(args.data / mission, args.decisions)
