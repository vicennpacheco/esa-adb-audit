"""Independent Mission1 training check. Run from the repository root."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path("data")
MISSION = DATA / "mission1"
FOLDER = DATA / "tspulse-descriptores"
HOUR = pd.Timedelta("1h")
DAY = pd.Timedelta("1D")
END = pd.Timestamp("2007-01-01")
WINDOWS = [
    "2000-07-01_2001-01-01",
    "2001-01-01_2003-01-01",
    "2003-01-01_2005-01-01",
    "2005-01-01_2007-01-01",
]

channels = pd.read_csv(MISSION / "channels.csv")
targets = channels.loc[channels.Target == "YES", "Channel"].tolist()
types = pd.read_csv(MISSION / "anomaly_types.csv").set_index("ID")
classes = types.Class
labels = pd.read_csv(MISSION / "labels.csv")
for source, dest in (("StartTime", "s"), ("EndTime", "e")):
    labels[dest] = pd.to_datetime(labels[source], format="mixed", utc=True).dt.tz_localize(None)
labels = labels[(labels.s < END) & labels.Channel.isin(targets)]
events = labels.groupby("ID").agg(s=("s", "min"), e=("e", "max"))
events["cat"] = events.index.map(types.Category)
faults = labels[labels.ID.map(events.cat) == "Anomaly"]
times = pd.date_range("2000-01-01", END, freq="30s", inclusive="left")
grid = np.load(FOLDER / "rejilla/grid.npy", mmap_mode="r")
assert len(grid) == len(times)


def alerts_by_window():
    file = DATA / "entrenamiento-f2/decisions.csv"
    old = pd.DataFrame(columns=["window", "window_start"])
    if file.exists():
        old = pd.read_csv(file, parse_dates=["window_start", "decision_time"])
        old = old[
            (old.detector == "smed") & (old.pair == "gap1h-wait6h") & (old.policy == "always_emit")
        ]
    result = {}
    for window in WINDOWS:
        with np.load(FOLDER / "mission1" / window / "tspulse.npz") as vectors:
            rows = json.loads(str(vectors["origin"]))["alerts"]
        frame = pd.DataFrame(rows, columns=["notification_id", "window_start", "decision_time"])
        for column in ("window_start", "decision_time"):
            frame[column] = pd.to_datetime(frame[column])
        earlier = old[old.window == window]
        now = set(frame.window_start.astype(str))
        before = set(earlier.window_start.astype(str))
        print(
            window,
            "avisos",
            len(frame),
            "antes",
            len(earlier),
            "nuevos",
            sorted(now - before),
            "quitados",
            sorted(before - now),
        )
        result[window] = frame
    return result


def after(t):
    return times.searchsorted(t, "right")


def cells(start):
    left = start - 3 * HOUR
    p, q = after(left), after(start + 6 * HOUR)
    values = np.asarray(grid[p:q], float)
    bins = np.ceil((times[p:q] - left) / (9 * HOUR / 512)).astype(int) - 1
    result = np.full((512, len(targets)), np.nan)
    for cell in np.unique(bins):
        samples = values[bins == cell]
        valid = np.isfinite(samples)
        with np.errstate(invalid="ignore", divide="ignore"):
            result[cell] = np.where(valid.any(0), np.nansum(samples, 0) / valid.sum(0), np.nan)
    return result


def scale(cutoff):
    stop = times.searchsorted(cutoff)
    scales = []
    for j, channel in enumerate(targets):
        values = np.array(grid[:stop, j])
        keep = np.ones(stop, bool)
        for span in labels[(labels.Channel == channel) & (labels.s < cutoff)].itertuples():
            keep[times.searchsorted(span.s) : after(span.e)] = False
        scales.append(np.nanstd(values[keep], dtype=float))
    return np.array(scales)


def simple(start, units):
    left = start - 3 * HOUR
    past = np.asarray(grid[after(left - 7 * DAY) : after(left)], float)
    current = np.asarray(grid[after(left) : after(start + 6 * HOUR)], float)
    delta = current - np.nanmean(past, 0)
    peak = delta[np.nanargmax(abs(delta), 0), np.arange(len(units))]
    changes = np.stack([np.nanmean(delta, 0), peak]) / units
    mean, peak = np.sign(changes) * np.log1p(abs(changes))
    spread = np.log((np.nanstd(current, 0) + 0.01 * units) / (np.nanstd(past, 0) + 0.01 * units))
    return np.stack([mean, peak, spread], 1)


def overlaps(event, pool):
    return any(
        ((pool.s <= row.e) & (pool.e >= row.s)).any()
        for row in labels[labels.ID == event].itertuples()
    )


def history(cutoff):
    past = events[events.e < cutoff]
    past_faults = faults[faults.ID.isin(past.index)]
    archive = []
    for event, row in past.iterrows():
        rare = row["cat"] == "Rare Event"
        if row["cat"] not in ("Anomaly", "Rare Event") or (rare and overlaps(event, past_faults)):
            continue
        spans = labels[labels.ID == event]
        for offset in (0, 2, 24, 72, 168):
            start = row.s + offset * HOUR
            end = start + 6 * HOUR
            if end < cutoff and ((spans.s <= end) & (spans.e > end - 9 * HOUR)).any():
                archive.append((event, start, rare))
    return archive


def queries(window, alerts, known):
    left, right = map(pd.Timestamp, window.split("_"))
    active = pd.read_parquet(MISSION / "smed" / f"{window}.parquet")
    first = {}
    for alert in alerts.sort_values(["decision_time", "notification_id"]).itertuples():
        spans = active[(active.start <= alert.decision_time) & (active.end >= alert.window_start)]
        ids = set()
        for span in spans.itertuples():
            start = max(span.start, alert.window_start)
            end = min(span.end, alert.decision_time)
            ids.update(labels.ID[(labels.s <= end) & (labels.e >= start)])
        rare_classes = {classes[i] for i in ids if events.cat[i] == "Rare Event"}
        for event in ids:
            if left <= events.s[event] < right and (
                events.cat[event] == "Anomaly" or event in known
            ):
                first.setdefault(event, (alert.window_start, len(rare_classes)))
    return first


def distance(x, y):
    return np.sqrt(((x - y) ** 2).reshape(len(x), -1).mean(1))


def median(examples, indices):
    positive = []
    for n in range(len(indices) - 1):
        distances = distance(examples[indices[n + 1 :]], examples[indices[n]])
        positive.extend(distances[distances > 0])
    return np.median(positive) if positive else None


def check_window(window, alerts, known, results):
    cutoff = pd.Timestamp(window.split("_")[0])
    units = scale(cutoff)
    archive = history(cutoff)
    base = np.stack([simple(s, units) for _, s, _ in archive])
    folder = FOLDER / "mission1" / window
    with np.load(folder / "tspulse.npz") as vectors:
        keys = [tuple(e[:2]) for e in json.loads(str(vectors["origin"]))["examples"]]
        positions = {(key.split("@")[0], pd.Timestamp(s)): n for n, (key, s) in enumerate(keys)}
        order = [positions[event, s] for event, s, _ in archive]
        shape = vectors["examples"][order].astype(float)
        alert_vectors = vectors["alerts"].astype(float)
    mine = [(f"{i}@{int((s - events.s[i]) / HOUR)}h", str(s)) for i, s, _ in archive]
    if window == WINDOWS[0]:
        print("claves de ejemplo", keys[:2], mine[:2])
    print(
        "  ejemplos",
        len(mine),
        len(keys),
        "mismas aperturas",
        {m[1] for m in mine} == {str(pd.Timestamp(e[1])) for e in keys},
    )
    with np.load(folder / "A.npz") as saved:
        diff = np.nanmax(
            abs(base.reshape(len(base), -1) - saved["examples"][order].reshape(len(base), -1))
        )
        print("  A propio frente a oficial, max dif", diff)
    sample = np.linspace(0, len(alerts) - 1, 6).astype(int)
    with np.load(folder / "cells.npz") as saved:
        original = saved["alerts"]
        print(
            "  celdas propias, max dif",
            max(np.nanmax(abs(cells(alerts.window_start[k]) - original[k])) for k in sample),
        )
    valid = np.isfinite(shape).all(1) & np.isfinite(base).all((1, 2))
    first = {}
    for n, (event, _, _) in enumerate(archive):
        if valid[n]:
            first.setdefault(event, n)
    indices = list(first.values())
    ma, ms = median(base, indices), median(shape, indices)
    print("  escalas", ma, ms, "ejemplos validos", valid.sum(), "/", len(archive))
    rows = {start: n for n, start in enumerate(alerts.window_start)}
    for event, (start, count) in queries(window, alerts, known).items():
        da = distance(base, simple(start, units))
        ds = distance(shape, alert_vectors[rows[start]])
        combined = np.sqrt(((da / ma) ** 2 + (ds / ms) ** 2) / 2) if ma and ms else None
        for name, values in (("A", da), ("3b", ds), ("3a", combined)):
            winner = None
            if values is not None and np.isfinite(values[valid]).all():
                candidates = np.isfinite(values) if name == "A" else valid
                _, j = min(
                    (values[n] + (1e-9 if archive[n][2] else 0), n)
                    for n in np.flatnonzero(candidates)
                )
                winner = archive[j][0], archive[j][2]
            results[name][event] = winner
        results["counts"][event] = count


def main():
    rare = events[events.cat == "Rare Event"]
    earliest = rare.groupby(classes.reindex(rare.index)).e.min()
    known = {
        i
        for i in rare.index
        if earliest.get(classes[i], pd.Timestamp.max) < rare.s[i] and not overlaps(i, faults)
    }
    results = {name: {} for name in ("A", "3a", "3b", "counts")}
    for window, alerts in alerts_by_window().items():
        check_window(window, alerts, known, results)
    for name in ("A", "3a", "3b"):
        winners = results[name]
        clear = [i for i in winners if events.cat[i] == "Rare Event" and results["counts"][i] == 1]
        anomalies = [i for i in winners if events.cat[i] == "Anomaly"]
        hits = sorted(
            i
            for i in clear
            if winners[i] and winners[i][1] and classes[winners[i][0]] == classes[i]
        )
        confused = sorted(i for i in anomalies if winners[i] and winners[i][1])
        print(
            name,
            f"R {len(hits)}/{len(clear)} C {len(confused)}/{len(anomalies)}",
            hits,
            confused,
            flush=True,
        )


if __name__ == "__main__":
    main()
