"""Independent count for tspulse-mission2-protocolo.md, written before measuring.

It never imports esa_audit. It works from the labels, the SMED alarms and the saved vectors, with
its own loops. With --grid it also cuts every crop again and compares it with the saved one.
"""

import argparse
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


def read_window(mission, folder, window, labels):
    """Return the alerts, with what they touch and what the operator answers, and the archive."""
    active = pd.read_parquet(mission / "smed" / f"{window}.parquet").sort_values(["start", "end"])
    starts, last = [], None
    for span in active.itertuples():
        if last is None or span.start - last > HOUR:
            starts.append(span.start)
        last = span.end if last is None else max(last, span.end)

    with np.load(folder / window / "tspulse.npz") as saved:
        origin = json.loads(str(saved["origin"]))
        vectors, past = saved["alerts"].astype(float), saved["examples"].astype(float)
    alerts = []
    for (number, opening, decision), vector in zip(origin["alerts"], vectors, strict=True):
        opening, decision = pd.Timestamp(opening), pd.Timestamp(decision)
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
                "episode": f"episode:{sum(s <= opening for s in starts) - 1}",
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
    """Return every case known just before a decision, by its identifier."""
    cases = {name: dict(place) for name, place in archive.items()}
    for other in alerts:
        if other["answered"] is None or not other["answered"] < alert["decision"]:
            continue
        case = cases.setdefault(
            other["episode"],
            {"fault": False, "class": other["class"], "since": other["answered"], "vectors": []},
        )
        case["fault"] |= other["fault"]
        if case["fault"] or case["class"] != other["class"]:
            case["class"] = None
        case["since"] = max(case["since"], other["answered"])
        if other["vector"] is not None:
            case["vectors"] = [*case["vectors"], other["vector"]]
    return cases


def choose(alert, cases):
    """Return the three cases of each way of choosing them."""
    latest = sorted(cases, key=lambda name: (cases[name]["since"], name), reverse=True)
    chosen = {
        "calendar": [name for name in latest if not cases[name]["fault"]][:3],
        "any": latest[:3],
        "tspulse": [],
    }
    if alert["vector"] is not None:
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
    return chosen


def count(mission, folder):
    """Score the first alert of every event, one row for each event."""
    labels, rows = Labels(mission), []
    known = labels.known()
    for window in WINDOWS:
        left, right = map(pd.Timestamp, window.split("_"))
        alerts, archive = read_window(mission, folder, window, labels)
        seen = set()
        for alert in alerts:
            cases = cases_at(alert, alerts, archive)
            chosen = choose(alert, cases)
            normals = sum(not case["fault"] for case in cases.values())
            for event in sorted(alert["touched"] - seen):
                seen.add(event)
                fault = labels.kind[event] == "Anomaly"
                scored = left <= labels.start[event] < right and (fault or event in known)
                if not scored or (not fault and len(alert["rare"]) > 1):
                    continue
                row = {"window": window, "alert": alert["id"], "event": event, "fault": fault}
                row["class"] = labels.name[event]
                for way, names in chosen.items():
                    own = [cases[name] for name in names]
                    row[way] = " ".join(names)
                    row[f"{way}_hit"] = any(c["class"] == row["class"] for c in own) and not fault
                    row[f"{way}_calm"] = bool(own) and not any(c["fault"] for c in own)
                wrong = sum(case["class"] != row["class"] for case in cases.values())
                row["chance_hit"] = 1 - comb(wrong, 3) / comb(len(cases), 3)
                row["chance_calm"] = comb(normals, 3) / comb(len(cases), 3)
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


def main():
    """Print the controls first, and TSPulse only if they are the ones of the protocol."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission", type=Path, required=True, help="data/mission2")
    parser.add_argument("--folder", type=Path, required=True, help="folder with the three windows")
    parser.add_argument("--grid", type=Path, help="grid.npy, to cut the crops again")
    parser.add_argument("--out", type=Path, help="CSV with one row for each event")
    args = parser.parse_args()
    if args.grid:
        check_crops(args.mission, args.folder, args.grid)
    table = count(args.mission, args.folder)
    rares, faults = table[~table.fault], table[table.fault]
    rest = rares[rares["class"] != MAIN]
    sizes = [len(rares), rares.groupby("window").alert.nunique().sum(), len(rest), len(faults)]
    controls = [int(t[f"{way}_hit"].sum()) for t in (rares, rest) for way in ("calendar", "any")]
    print("Rares, alerts, rares without the main class, faults:", sizes)
    print("Calendar and any kind, all and without the main class:", controls)
    print("Faults with only normals, any kind:", int(faults.any_calm.sum()))
    print(f"Chance: {rares.chance_hit.sum():.4f} hits, {faults.chance_calm.sum():.4f} only normals")
    if sizes != [160, 157, 66, 13] or controls != [117, 114, 32, 30]:
        raise SystemExit("These are not the controls of the protocol. TSPulse is not counted")
    if args.out:
        table.to_csv(args.out, index=False)

    hits, calm = int(rares.tspulse_hit.sum()), int(faults.tspulse_calm.sum())
    pairs = rares.drop_duplicates(["window", "alert"])
    won = int((pairs.tspulse_hit & ~pairs.calendar_hit).sum())
    lost = int((~pairs.tspulse_hit & pairs.calendar_hit).sum())
    p = sum(comb(won + lost, k) for k in range(won, won + lost + 1)) / 2 ** (won + lost)
    print(f"TSPulse: {hits}/160, {int(rest.tspulse_hit.sum())}/66 without the main class")
    print(f"By alerts: {won} won, {lost} lost, p = {p:.5f}")
    print(
        f"TSPulse, faults with only normals: {calm}/13", sorted(faults.event[faults.tspulse_calm])
    )
    print("Condition a:", hits >= 133, "| condition b:", calm <= 1)


if __name__ == "__main__":
    main()
