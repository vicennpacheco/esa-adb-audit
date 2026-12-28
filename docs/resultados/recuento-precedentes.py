"""Independent count of the precedents, written before measuring. It never imports esa_audit.

It works from the labels, the SMED alarms and the saved vectors, with its own loops. The vectors
of A were already recomputed from the telemetry by recuento-tspulse.py.
"""

import argparse
import importlib.util
import json
import random
from itertools import combinations
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("recuento", HERE / "recuento-tspulse.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
events, classes, labels, HOUR = base.events, base.classes, base.labels, base.HOUR


def known_rares():
    """Rares of a class with an earlier rare already over, without any overlap with a fault."""
    rare = events[events["cat"] == "Rare Event"]
    first_end = rare.groupby(classes.reindex(rare.index)).e.min()
    return {
        i
        for i in rare.index
        if first_end.get(classes[i], pd.Timestamp.max) < rare.s[i]
        and not base.overlaps(i, base.faults)
    }


def episode_starts(active):
    """Start of each group of alarms with less than an hour of silence inside."""
    starts, last = [], None
    for span in active.sort_values(["start", "end"]).itertuples():
        if last is None or span.start - last > HOUR:
            starts.append(span.start)
        last = span.end if last is None else max(last, span.end)
    return starts


def touched(alert, active):
    """Events with an annotated instant under the alarms of an alert."""
    ids = set()
    for span in active.itertuples():
        start, end = max(span.start, alert.window_start), min(span.end, alert.decision_time)
        if start <= end:
            ids.update(labels.ID[(labels.s <= end) & (labels.e >= start)])
    return ids


def answer(ids, decision):
    """What the simulated operator says, when, and about which class of rares."""
    kinds = {events["cat"][i] for i in ids}
    when = max([decision, *(events.e[i] for i in ids)])
    if "Anomaly" in kinds:
        return "fault", when, None
    if "Rare Event" in kinds:
        own = {classes[i] for i in ids if events["cat"][i] == "Rare Event"}
        return "normal", when, own.pop() if len(own) == 1 else None
    return None


def count_window(window, folder, known, vectors_file):
    left, right = map(pd.Timestamp, window.split("_"))
    active = pd.read_parquet(base.MISSION / "smed" / f"{window}.parquet")
    with np.load(folder / "mission1" / window / vectors_file) as saved:
        origin = json.loads(str(saved["origin"]))
        alert_vectors, past = saved["alerts"].astype(float), saved["examples"].astype(float)
    alerts = pd.DataFrame(origin["alerts"], columns=["id", "window_start", "decision_time"])
    for column in ("window_start", "decision_time"):
        alerts[column] = pd.to_datetime(alerts[column])
    starts = episode_starts(active)
    alerts["episode"] = [sum(s <= t for s in starts) for t in alerts.window_start]

    # The archive: one place for each event.
    archive = {}
    for (key, _, label), vector in zip(origin["examples"], past, strict=True):
        if np.isfinite(vector).all():
            event = key.split("@")[0]
            kind = "fault" if label == "anomaly" else "normal"
            place = archive.setdefault(event, [kind, classes[event], [], events.e[event]])
            place[2].append(vector)
    first = [place[2][0] for place in archive.values()]
    gaps = [np.sqrt(np.mean((a - b) ** 2)) for a, b in combinations(first, 2)]
    half = np.median([gap for gap in gaps if gap > 0]) / 2

    ids = {a.id: touched(a, active) for a in alerts.itertuples()}
    answers = {a.id: answer(ids[a.id], a.decision_time) for a in alerts.itertuples()}
    rows = []
    asked = set()
    for alert in alerts.sort_values(["decision_time", "id"]).itertuples():
        vector = alert_vectors[alert.Index]
        usable = np.isfinite(vector).all()
        places = []
        if usable:
            for name, (kind, own, crops, since) in archive.items():
                near = min(np.sqrt(np.mean((crop - vector) ** 2)) for crop in crops)
                places.append((near, kind, own, since, name))
            episodes = {}
            for other in alerts.itertuples():
                told = answers[other.id]
                past_vector = alert_vectors[other.Index]
                if told and told[1] < alert.decision_time:
                    valid = np.isfinite(past_vector).all()
                    far = np.sqrt(np.mean((past_vector - vector) ** 2)) if valid else np.inf
                    episodes.setdefault(other.episode, []).append((far, *told))
            for episode, told in episodes.items():
                if min(t[0] for t in told) == np.inf:
                    continue  # Answered, but it cannot be compared.
                kind = "fault" if any(t[1] == "fault" for t in told) else "normal"
                own = {t[3] for t in told}
                own = own.pop() if len(own) == 1 else None
                since = max(t[2] for t in told)
                places.append((min(t[0] for t in told), kind, own, since, f"e{episode}"))
        # An anomaly goes first in a tie.
        places.sort(key=lambda p: (p[0] - (1e-9 if p[1] == "fault" else 0), p[1] == "normal"))
        rares = {classes[i] for i in ids[alert.id] if events["cat"][i] == "Rare Event"}
        scored = [
            i
            for i in ids[alert.id] - asked
            if left <= events.s[i] < right and (events["cat"][i] == "Anomaly" or i in known)
        ]
        asked.update(scored)
        rows.append((window, alert.id, places, scored, len(rares), sorted(ids[alert.id])))
    return half, rows


def is_right(place, event):
    """Tell whether a case is normal and of the class of the event."""
    return place[1] == "normal" and place[2] == classes[event]


def draws(rows, limits, repeats=2000):
    """Deal the answers again, with another generator, and count hits and failures each time."""
    rng = random.Random(1)
    hits, calm = [0] * repeats, [0] * repeats
    for window in base.WINDOWS:
        kinds, normals, asked = {}, {}, []
        for own, _, places, scored, rare_classes, _ in rows:
            if own != window:
                continue
            for _, kind, own_class, _, name in places:
                kinds[name] = kind
                if kind == "normal":
                    normals[name] = own_class
            shown = [p for p in places if p[0] <= limits[window]][:3]
            fault = [i for i in scored if events["cat"][i] == "Anomaly"]
            rare = [i for i in scored if i not in fault and rare_classes == 1]
            asked.append(([p[4] for p in shown], [p[4] for p in shown if p[1] == "normal"]))
            asked[-1] += (len(fault), [classes[i] for i in rare])
        for n in range(repeats):
            dealt = dict(zip(kinds, rng.sample(list(kinds.values()), len(kinds)), strict=True))
            named = dict(
                zip(normals, rng.sample(list(normals.values()), len(normals)), strict=True)
            )
            for shown, shown_normals, faults, rares in asked:
                if shown and faults and all(dealt[name] == "normal" for name in shown):
                    calm[n] += faults
                hits[n] += sum(any(named[name] == c for name in shown_normals) for c in rares)
    return hits, calm


def describe(rows, limits):
    """Count hits and failures. `limits` gives the limit of distance of each window."""
    total = {k: 0 for k in ("rares", "faults", "unannotated", "covered", "f_covered", "u_covered")}
    hits, hidden_faults, calm_faults, anywhere = [], [], [], set()
    chance_hit = chance_calm = chance_hidden = 0.0
    for window, _, places, scored, rare_classes, ids in rows:
        near = [p for p in places if p[0] <= limits[window]]
        shown = near[:3]
        calm = bool(shown) and all(p[1] == "normal" for p in shown)
        hidden = bool(near) and all(p[1] == "normal" for p in near)
        if not ids:
            total["unannotated"] += 1
            total["u_covered"] += bool(shown)
        if calm:
            anywhere.update(i for i in ids if events["cat"][i] == "Anomaly")
        for event in scored:
            if events["cat"][event] == "Anomaly":
                total["faults"] += 1
                total["f_covered"] += bool(shown)
                calm_faults += [event] * calm
                hidden_faults += [event] * hidden
                normals = sum(p[1] == "normal" for p in places)
                if near:
                    chance_calm += comb(normals, len(shown)) / comb(len(places), len(shown))
                    chance_hidden += comb(normals, len(near)) / comb(len(places), len(near))
            elif rare_classes == 1:
                total["rares"] += 1
                total["covered"] += bool(shown)
                hits += [event] * any(is_right(p, event) for p in shown)
                if shown:
                    wrong = sum(not is_right(p, event) for p in places)
                    chance_hit += 1 - comb(wrong, len(shown)) / comb(len(places), len(shown))
    return total | {
        "hits": sorted(hits),
        "only_normal": sorted(calm_faults),
        "only_normal_contrast": sorted(hidden_faults),
        "anywhere": sorted(i for i in anywhere if any(i in row[3] for row in rows)),
        "chance_hit": chance_hit,
        "chance_only_normal": chance_calm,
        "chance_only_normal_contrast": chance_hidden,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=base.FOLDER, help="folder of descriptors")
    args = parser.parse_args()
    known = known_rares()
    for variant, file in (("A", "A.npz"), ("3b", "tspulse.npz")):
        rows, half = [], {}
        for window in base.WINDOWS:
            half[window], own = count_window(window, args.folder, known, file)
            rows += own
        print(variant, "half", half)
        for name, limits in (("half", half), ("none", dict.fromkeys(half, np.inf))):
            found = describe(rows, limits)
            hits, calm = draws(rows, limits)
            found["hit_as_good"] = sum(n >= len(found["hits"]) for n in hits)
            found["only_normal_as_good"] = sum(n <= len(found["only_normal"]) for n in calm)
            print(variant, name, json.dumps(found), flush=True)


if __name__ == "__main__":
    main()
