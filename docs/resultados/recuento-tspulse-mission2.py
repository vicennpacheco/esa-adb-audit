"""Independent count for tspulse-mission2-protocolo.md, written before measuring.

It never imports esa_audit. It works from the labels, the SMED alarms and the saved vectors, with
its own loops: it also works out which alerts and past crops those vectors must describe. With
--grid it cuts every crop again and compares it with the saved one. Before the measurement it only
checks; it counts TSPulse once `tspulse_mission2.py medir` has left its mark.
"""

import argparse
import hashlib
import json
from itertools import pairwise
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

HOUR, STEP = pd.Timedelta("1h"), pd.Timedelta("18s")
START, END = pd.Timestamp("2000-01-01"), pd.Timestamp("2001-10-01")
EDGES = ["2000-04-01", "2000-10-01", "2001-04-01", "2001-10-01"]
WINDOWS = [f"{left}_{right}" for left, right in pairwise(EDGES)]
MAIN = "class_19"
LAGS = [6, 8, 30, 78, 174]  # Hours from the start of a past event to the end of each crop.
# The table of the protocol: rares, calendar, any kind and chance.
CONTROLS = {
    "all": (160, 117, 114, 79.75),
    "rest": (66, 32, 30, 25.54),
    "class_19": (94, 85, 84, 54.21),
    "class_30": (27, 8, 6, 6.2),
    "class_20": (22, 18, 18, 13.05),
    "class_18": (9, 4, 4, 6.05),
    "other": (8, 2, 2, 0.24),
    "faults": (13, 13, 6, 10.22),
}


class Labels:
    """The annotated events before the test, on the target channels."""

    def __init__(self, mission):
        channels = pd.read_csv(mission / "channels.csv")
        self.targets = channels.loc[channels.Target == "YES", "Channel"].tolist()
        types = pd.read_csv(mission / "anomaly_types.csv").set_index("ID")
        spans = pd.read_csv(mission / "labels.csv")
        for source, name in (("StartTime", "s"), ("EndTime", "e")):
            times = pd.to_datetime(spans[source], format="mixed", utc=True)
            spans[name] = times.dt.tz_localize(None)
        self.spans = spans[(spans.s < END) & spans.Channel.isin(self.targets)]
        self.start = self.spans.groupby("ID").s.min()
        self.end = self.spans.groupby("ID").e.max()
        self.kind = {i: types.Category[i] for i in self.start.index}
        self.name = {i: types.Class[i] for i in self.start.index}

    def known(self):
        """Rares of a class with an earlier rare already over, without overlap with a fault."""
        rares = [i for i in self.kind if self.kind[i] == "Rare Event"]
        faults = self.spans[self.spans.ID.map(self.kind) == "Anomaly"]
        result = set()
        for i in rares:
            earlier = any(
                self.name[j] == self.name[i] and self.end[j] < self.start[i] for j in rares
            )
            own = self.spans[self.spans.ID == i]
            mixed = any(((faults.s <= r.e) & (faults.e >= r.s)).any() for r in own.itertuples())
            if earlier and not mixed:
                result.add(i)
        return result


def cut_alerts(active):
    """Return the episode, the opening and the decision of each alert, from the alarms.

    An alert waits 6 hours. While its episode goes on, there is another one 24 hours later, or as
    soon as an alarm is active again after that.
    """
    episodes = []
    for span in active.itertuples():
        if not episodes or span.start - max(end for _, end in episodes[-1]) > HOUR:
            episodes.append([])
        episodes[-1].append((span.start, span.end))
    alerts = []
    for number, spans in enumerate(episodes):
        opening = spans[0][0]
        while opening is not None:
            alerts.append((number, opening, opening + 6 * HOUR))
            later = opening + 24 * HOUR
            opening = min((max(start, later) for start, end in spans if end > later), default=None)
    return alerts


def past_crops(labels, before):
    """Return the crops of the events already over: each one sees 9 hours, some of them annotated.

    A rare that overlaps a fault is left out.
    """
    past = [i for i in labels.start.index if labels.end[i] < before]
    faults = labels.spans[labels.spans.ID.isin([i for i in past if labels.kind[i] == "Anomaly"])]
    crops = []
    for i in past:
        own = labels.spans[labels.spans.ID == i]
        fault = labels.kind[i] == "Anomaly"
        mixed = any(((faults.s <= r.e) & (faults.e >= r.s)).any() for r in own.itertuples())
        if not fault and (labels.kind[i] != "Rare Event" or mixed):
            continue
        for lag in LAGS:
            time = labels.start[i] + lag * HOUR
            if time < before and ((own.s <= time) & (own.e > time - 9 * HOUR)).any():
                crops.append((f"{i}@{lag}h", time - 6 * HOUR, "anomaly" if fault else "normal"))
    return crops


def read_window(mission, folder, window, labels):
    """Return the alerts, with what they touch and what the operator answers, and the archive."""
    active = pd.read_parquet(mission / "smed" / f"{window}.parquet").sort_values(["start", "end"])
    with np.load(folder / window / "tspulse.npz") as saved:
        origin = json.loads(str(saved["origin"]))
        vectors, past = saved["alerts"].astype(float), saved["examples"].astype(float)
    cut = cut_alerts(active)
    said = [(pd.Timestamp(opening), pd.Timestamp(end)) for _, opening, end in origin["alerts"]]
    if [number for number, *_ in origin["alerts"]] != list(range(len(cut))):
        raise SystemExit(f"{window}: the alerts are not in order")
    if said != [(opening, decision) for _, opening, decision in cut]:
        raise SystemExit(f"{window}: the vectors describe other alerts")
    saved_crops = [(key, pd.Timestamp(time), label) for key, time, label in origin["examples"]]
    if sorted(saved_crops) != sorted(past_crops(labels, pd.Timestamp(window.split("_")[0]))):
        raise SystemExit(f"{window}: the vectors describe other past events")

    alerts = []
    for number, ((episode, opening, decision), vector) in enumerate(zip(cut, vectors, strict=True)):
        touched = set()
        for span in active.itertuples():
            left, right = max(span.start, opening), min(span.end, decision)
            if left <= right:
                touched.update(
                    labels.spans.ID[(labels.spans.s <= right) & (labels.spans.e >= left)]
                )
        rare = {labels.name[i] for i in touched if labels.kind[i] == "Rare Event"}
        fault = any(labels.kind[i] == "Anomaly" for i in touched)
        alerts.append(
            {
                "id": number,
                "decision": decision,
                "vector": vector if np.isfinite(vector).all() else None,
                "episode": f"episode:{episode}",
                "touched": touched,
                "rare": rare,
                "answered": max([decision, *(labels.end[i] for i in touched)]) if touched else None,
                "fault": fault,
                "class": next(iter(rare)) if len(rare) == 1 and not fault else None,
            }
        )
    archive = {}
    for (key, _, label), vector in zip(origin["examples"], past, strict=True):
        event = key.split("@")[0]
        normal = label != "anomaly"
        place = {"fault": not normal, "class": labels.name[event] if normal else None}
        archive.setdefault(event, place | {"since": labels.end[event], "vectors": []})
        if np.isfinite(vector).all():
            archive[event]["vectors"].append(vector)
    return sorted(alerts, key=lambda a: (a["decision"], a["id"])), archive


def cases_at(alert, alerts, archive):
    """Return every case known just before a decision, in the order they entered the memory."""
    cases = {name: dict(place) for name, place in archive.items()}
    known = [a for a in alerts if a["answered"] is not None and a["answered"] < alert["decision"]]
    for other in sorted(known, key=lambda a: (a["answered"], a["id"])):
        name = other["episode"]
        case = cases.setdefault(
            name,
            {"fault": False, "class": other["class"], "since": other["answered"], "vectors": []},
        )
        case["fault"] |= other["fault"]
        if case["fault"] or case["class"] != other["class"]:
            case["class"] = None
        case["since"] = max(case["since"], other["answered"])
        if other["vector"] is not None:
            if not case["vectors"]:  # An episode enters with its first vector.
                cases[name] = cases.pop(name)
            case["vectors"] = [*case["vectors"], other["vector"]]
    return cases


def choose(alert, cases, *, measured):
    """Return the three cases of each way of choosing them. Without measurement, no distances.

    "normals" are the three normal cases that TSPulse finds most alike.
    """
    latest = sorted(cases, key=lambda name: (cases[name]["since"], name), reverse=True)
    chosen = {
        "calendar": [name for name in latest if not cases[name]["fault"]][:3],
        "any": latest[:3],
        "tspulse": [],
        "normals": [],
    }
    if measured and alert["vector"] is not None:
        far = {
            name: min(np.sqrt(np.mean((v - alert["vector"]) ** 2)) for v in case["vectors"])
            for name, case in cases.items()
            if case["vectors"]
        }
        # A fault goes first in a tie.
        order = sorted(
            far, key=lambda n: (far[n] - 1e-9 * cases[n]["fault"], not cases[n]["fault"])
        )
        chosen["tspulse"] = order[:3]
        chosen["normals"] = [name for name in order if not cases[name]["fault"]][:3]
    return chosen


def chance_all(good, total):
    """Return the chance that all the cases shown are good, if they were drawn. Zero without any."""
    drawn = min(3, total)
    return comb(good, drawn) / comb(total, drawn) if drawn else 0.0


def count(mission, folder, *, measured):
    """Score the first alert of every event, one row for each event."""
    labels, rows = Labels(mission), []
    known = labels.known()
    for window in WINDOWS:
        left, right = map(pd.Timestamp, window.split("_"))
        alerts, archive = read_window(mission, folder, window, labels)
        seen = set()
        for alert in alerts:
            cases = cases_at(alert, alerts, archive)
            chosen = choose(alert, cases, measured=measured)
            normals = sum(not case["fault"] for case in cases.values())
            for event in sorted(alert["touched"] - seen):
                seen.add(event)
                fault = labels.kind[event] == "Anomaly"
                scored = left <= labels.start[event] < right and (fault or event in known)
                if not scored or (not fault and len(alert["rare"]) > 1):
                    continue
                row = {"window": window, "alert": alert["id"], "event": event, "fault": fault}
                row["class"] = labels.name[event]
                row["known_faults"] = len(cases) - normals
                dates = sorted((c["since"] for c in cases.values() if not c["fault"]), reverse=True)
                row["tied"] = len(dates) > 3 and dates[2] == dates[3]
                for way, names in chosen.items():
                    own = [cases[name] for name in names]
                    row[way] = " ".join(names)
                    row[f"{way}_hit"] = any(c["class"] == row["class"] for c in own) and not fault
                    row[f"{way}_calm"] = bool(own) and not any(c["fault"] for c in own)
                wrong = sum(case["class"] != row["class"] for case in cases.values())
                row["chance_hit"] = 1 - chance_all(wrong, len(cases)) if cases else 0.0
                row["chance_calm"] = chance_all(normals, len(cases))
                rows.append(row)
    return pd.DataFrame(rows)


def check_crops(mission, folder, grid):
    """Cut the nine hours of every alert and example again and compare them with the saved ones."""
    values = np.load(grid, mmap_mode="r")
    times = pd.date_range(START, END, freq=STEP, inclusive="left")
    assert values.shape == (len(times), len(Labels(mission).targets))
    worst = 0.0
    for window in WINDOWS:
        with np.load(folder / window / "cells.npz") as saved:
            origin = json.loads(str(saved["origin"]))
            for name in ("alerts", "examples"):
                for (_, opening, _), crop in zip(origin[name], saved[name], strict=True):
                    left = pd.Timestamp(opening) - 3 * HOUR
                    first, last = times.searchsorted([left, left + 9 * HOUR], "right")
                    place = np.ceil((times[first:last] - left) / (9 * HOUR / 512)).astype(int) - 1
                    table = pd.DataFrame(np.asarray(values[first:last], float)).groupby(place)
                    mine = table.mean().reindex(range(512)).to_numpy()
                    assert (np.isfinite(mine) == np.isfinite(crop)).all()
                    size = np.nanmax(abs(mine), axis=0) + 1e-300
                    worst = max(worst, float(np.nanmax(abs(mine - crop) / size)))
    print(f"Crops: largest difference, as a part of each channel: {worst:.2e}")
    assert worst < 1e-6


def check_controls(table):
    """Stop unless every figure that does not depend on TSPulse is the one of the protocol."""
    rares, faults = table[~table.fault], table[table.fault]
    named = rares["class"].where(rares["class"].isin(list(CONTROLS)), "other")
    found = {
        name: (len(own), int(own.calendar_hit.sum()), int(own.any_hit.sum()), own.chance_hit.sum())
        for name, own in [
            ("all", rares),
            ("rest", rares[rares["class"] != MAIN]),
            *rares.groupby(named),
        ]
    }
    calm = int(faults.calendar_calm.sum()), int(faults.any_calm.sum()), faults.chance_calm.sum()
    found["faults"] = (len(faults), *calm)
    found = {name: (*row[:3], round(float(row[3]), 2)) for name, row in found.items()}
    for name, row in found.items():
        print(f"{name}: {row[0]} events, calendar {row[1]}, any kind {row[2]}, chance {row[3]}")
    alerts = len(rares.drop_duplicates(["window", "alert"]))
    print("Alerts with rares:", alerts)
    tied = rares[rares.tied].drop_duplicates(["window", "alert"])
    print("Alerts with rares where the identifier decides the calendar:", len(tied))
    print("Faults known before each fault:", faults.known_faults.tolist())
    if found != CONTROLS or alerts != 157:
        raise SystemExit("These are not the controls of the protocol. TSPulse is not counted")


def check_mark(folder):
    """Stop unless the only measurement was finished, and with these same files."""
    mark = folder.parent / "medida.json"
    note = json.loads(mark.read_text("utf8")) if mark.exists() else {}
    if note.get("finished") is not True:
        raise SystemExit("All right so far. TSPulse is not counted before the measurement")
    now = {
        window: {
            name: hashlib.sha256((folder / window / f"{name}.npz").read_bytes()).hexdigest()
            for name in ("A", "cells", "tspulse")
        }
        for window in WINDOWS
    }
    if note["inputs"]["files"] != now or note["inputs"]["invented"] is not False:
        raise SystemExit("The measurement was made with other vectors. TSPulse is not counted")


def conditions(hits, calm, empty):
    """Return whether each condition of the protocol passes. A fault with no cases fails too."""
    return hits >= 133, calm + empty <= 1


def main():
    """Print the controls first, and TSPulse only if they are right and it was measured."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission", type=Path, required=True, help="data/mission2")
    parser.add_argument("--folder", type=Path, required=True, help="folder with the three windows")
    parser.add_argument("--grid", type=Path, help="grid.npy, to cut the crops again")
    parser.add_argument("--out", type=Path, help="CSV with one row for each event")
    args = parser.parse_args()
    note = json.loads((args.folder.parent / "rejilla" / "run.json").read_text("utf8"))
    invented = note["invented"]
    if not isinstance(invented, bool):
        raise SystemExit("The grid does not say whether it is real")
    print("REHEARSAL: these vectors are invented" if invented else "Real vectors")
    if args.grid:
        check_crops(args.mission, args.folder, args.grid)
    check_controls(count(args.mission, args.folder, measured=False))
    if not invented:
        check_mark(args.folder)
    table = count(args.mission, args.folder, measured=True).assign(invented=invented)
    if args.out:
        table.to_csv(args.out, index=False)

    rares, faults = table[~table.fault], table[table.fault]
    rest = rares[rares["class"] != MAIN]
    hits, calm = int(rares.tspulse_hit.sum()), int(faults.tspulse_calm.sum())
    empty = int((faults.tspulse == "").sum())
    pairs = rares.drop_duplicates(["window", "alert"])
    for way, name in (("tspulse", "TSPulse"), ("normals", "Only described, TSPulse among normals")):
        found, calendar = pairs[f"{way}_hit"], pairs.calendar_hit
        won, lost = int((found & ~calendar).sum()), int((~found & calendar).sum())
        p = sum(comb(won + lost, k) for k in range(won, won + lost + 1)) / 2 ** (won + lost)
        total, others = int(rares[f"{way}_hit"].sum()), int(rest[f"{way}_hit"].sum())
        print(f"{name}: {total}/160, {others}/66 without the main class")
        print(f"By alerts: {won} won, {lost} lost, p = {p:.5f}")
    print(
        f"TSPulse, faults with only normals: {calm}/13", sorted(faults.event[faults.tspulse_calm])
    )
    print(f"TSPulse, faults that show nothing: {empty}/13")
    first, second = conditions(hits, calm, empty)
    print("Condition a:", first, "| condition b:", second)


if __name__ == "__main__":
    main()
