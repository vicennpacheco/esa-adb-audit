"""Ask whether the memory recognizes what it has seen, before any threshold or learning.

Each event that the detector alerted of is compared once with an archive frozen when its
window starts. The rules are in docs/resultados/diagnostico-parecido-protocolo.md.

Run as a program, it only describes the alerts and the archive and saves the vectors. This is
the slow part. It uses training data and skips what is already saved.
"""

import argparse
import json
from collections.abc import Mapping, Sequence
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.experiment import HOUR, TICK, Window, event_examples, prepare_window
from esa_audit.manifest import Manifest
from esa_audit.memory import TIE, NearestMemory, stands_out
from esa_audit.replay import Decision, FeedbackLabel, replay
from esa_audit.selection import temporal_windows
from esa_audit.training import (
    DAY,
    LAGS,
    LOOK_BACK,
    MISSIONS,
    configurations,
    load_manifest,
    run_global_std,
    usual_sizes,
    window_name,
)

MAIN = "gap1h-wait6h-ref168h-t0.5-contrast"
CONFIG = configurations()[MAIN]
HALF = HOUR / 2
# Only Mission1 may help to design a descriptor. The archive has no detector, so it lacks U.
VARIANTS = {"mission1": ["A", "A24", "H", "O", "U"], "mission2": ["A"]}


# Descriptions of an alert that opens at `opening` and is decided six hours later.


def crop_descriptor(
    grid: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    reference_end: pd.Timestamp,
    reference: pd.Timedelta,
    scale: pd.Series,
) -> np.ndarray:
    """Describe (start, end] as usual, with a reference that may end before the crop starts.

    The crop is moved next to its reference, so the usual descriptor does all the work.
    """
    past = grid.loc[reference_end - reference + TICK : reference_end]
    crop = grid.loc[start + TICK : end]
    moved = crop.set_axis(crop.index - (start - reference_end))
    length = end - start
    return simple_descriptor(
        pd.concat([past, moved]),
        reference_end + length,
        window=length,
        reference=reference,
        scale=scale,
    )


def vector_for(
    name: str,
    grid: pd.DataFrame,
    opening: pd.Timestamp,
    *,
    scale: pd.Series,
    last: pd.Timestamp | None = None,
) -> np.ndarray:
    """Describe an alert with one of the variants of the protocol. Only U needs `last`."""
    if name in ("A", "A24"):
        reference = CONFIG.reference if name == "A" else DAY
        time = opening + CONFIG.wait
        return simple_descriptor(grid, time, window=CONFIG.window, reference=reference, scale=scale)
    crop = partial(
        crop_descriptor,
        grid,
        reference_end=opening - LOOK_BACK,
        reference=CONFIG.reference,
        scale=scale,
    )
    if name == "H":
        return crop(opening, opening + HOUR)
    if name == "U":
        return crop(last - HOUR, last)
    if name == "O":  # The change of mean of each half, side by side for each channel.
        halves = crop(opening, opening + HALF), crop(opening + HALF, opening + HOUR)
        return np.column_stack([half[::3] for half in halves]).ravel()
    raise ValueError(f"Unknown variant: {name}")


def unordered(vectors: np.ndarray) -> np.ndarray:
    """Sort the two halves of each channel by value, to forget which one came first."""
    return np.sort(vectors.reshape(*vectors.shape[:-1], -1, 2), axis=-1).reshape(vectors.shape)


def last_active(active: pd.DataFrame, time: pd.Timestamp) -> pd.Timestamp:
    """Return the last instant with a known alarm, without looking past `time`."""
    return min(active.loc[active.start <= time, "end"].max(), time)


# Who asks and who is in the archive.


def sees(spans: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> bool:
    """Tell whether (start, end] contains any annotated instant."""
    return bool(((spans.start <= end) & (spans.end > start)).any())


def has_sample(
    spans: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, step: pd.Timedelta
) -> bool:
    """Tell whether some grid sample in (start, end] is annotated. It is stricter than `sees`.

    A short annotation may fall between two samples. Both grids start at midnight.
    """
    first = spans.start.clip(lower=start + TICK).dt.ceil(step)
    return bool((first <= spans.end.clip(upper=end)).any())


def archive_moments(manifest: Manifest, before: pd.Timestamp) -> pd.DataFrame:
    """List the simulated openings of past events that the memory uses as examples."""
    examples = event_examples(
        manifest,
        lambda time: np.zeros(1),  # Only the keys and labels matter here.
        before=before,
        offsets=[CONFIG.wait + lag for lag in LAGS],
        window=CONFIG.window,
    )
    events = manifest.events.set_index("event_id")
    spans = dict(iter(manifest.intervals.groupby("event_id")))
    rows = []
    for example in examples:
        event_id, offset = example.key.split("@")
        opening = events.start[event_id] + pd.Timedelta(offset) - CONFIG.wait
        rows.append(
            {
                "key": example.key,
                "event_id": event_id,
                "label": example.label,
                "event_class": events.event_class[event_id],
                "opening": opening,
                "first_hour_sees": sees(spans[event_id], opening, opening + HOUR),
            }
        )
    return pd.DataFrame(rows)


def first_alerts(window: Window) -> pd.DataFrame:
    """Return each scored event with its first alert. No other alert of it gets a vote.

    `clear` is false if the class is missing or the alert covers rare events of several classes.
    """
    pairs = window.matches.merge(window.notes, on="notification_id").merge(
        window.events, on="event_id"
    )
    rares = pairs[pairs.category == "rare"].groupby("notification_id")["event_class"]
    classes = rares.nunique(dropna=False).rename("rare_classes")
    faults = pairs[pairs.category == "anomaly"].groupby("notification_id")["event_id"]
    linked = faults.agg(" ".join).rename("linked_anomalies")
    wanted = window.baseline.alerted_known_rare_ids | window.baseline.alerted_anomaly_ids
    first = (
        pairs[pairs.event_id.isin(wanted)]
        .sort_values(["decision_time", "notification_id"])
        .drop_duplicates("event_id")
        .join(classes, on="notification_id")
        .join(linked, on="notification_id")
    )
    first["clear"] = first.event_class.notna() & (first.rare_classes == 1)
    return first.reset_index(drop=True)


def coverage(window: Window, first: pd.DataFrame) -> dict[str, int]:
    """Count what the bench scores and what it leaves out."""
    rares = first[first.category == "rare"]
    base = window.baseline
    return {
        "alerted_anomalies": int((first.category == "anomaly").sum()),
        "alerted_known_rares": len(rares),
        "several_rare_classes": int((rares.rare_classes > 1).sum()),
        "first_alert_shared_with_anomaly": int(rares.linked_anomalies.notna().sum()),
        "alerted_overlapping_rares": base.overlapping_rare_alerted.hits,
        "alerted_rares_of_unknown_class": base.novel_rare_alerted.hits,
    }


# The bench.


def ranking(memory: NearestMemory, vector: np.ndarray) -> pd.DataFrame:
    """Return the events of the archive, nearest first, each one with its closest crop.

    It is empty when the memory could not compare anything. A normal event only comes before
    an anomaly if the memory would let it silence the alert.
    """
    examples = list(memory._examples.values())
    usual = memory._usual
    calm = usual is not None and not stands_out(vector, usual).any()
    if not examples or calm or not np.isfinite(vector).all():
        return pd.DataFrame(columns=["key", "event_id", "label", "distance", "crops"])
    table = pd.DataFrame(
        {
            "key": [example.key for example in examples],
            "event_id": [example.key.split("@")[0] for example in examples],
            "label": [example.label for example in examples],
            "distance": memory._distances(vector),
        }
    )
    by_event = table.groupby("event_id", sort=False)["distance"]
    table["crops"] = by_event.transform("size")
    table = table.loc[by_event.idxmin()]
    normal = table.label == "normal"
    # An anomaly wins a tie. Normal events keep the order in which they were added.
    table = table.assign(order=table.distance - TIE * ~normal, normal=normal)
    return table.sort_values(["order", "normal"], kind="stable", ignore_index=True)


def run_bench(
    first: pd.DataFrame,
    vectors: Mapping[int, np.ndarray],
    memory: NearestMemory,
    classes: pd.Series,
) -> pd.DataFrame:
    """Compare each first alert with the archive. `classes` gives the class of each event."""
    labels = {key.split("@")[0]: example.label for key, example in memory._examples.items()}
    normals = [event_id for event_id, label in labels.items() if label == "normal"]
    rows = []
    for query in first.itertuples():
        table = ranking(memory, vectors[query.notification_id])
        own = sum(classes[event_id] == query.event_class for event_id in normals)
        row = {
            "own_class": own,
            "normals": len(normals),
            "anomalies": len(labels) - len(normals),
            "abstained": table.empty,
        }
        if not table.empty:
            normal = table.label == "normal"
            right = normal & (table.event_id.map(classes) == query.event_class)
            row |= {
                "winner": table.key[0],
                "winner_label": table.label[0],
                "winner_class": classes[table.event_id[0]],
                "winner_crops": table.crops[0],
                "distance": table.distance[0],
                "to_normal": table.distance[normal].min(),
                "to_anomaly": table.distance[~normal].min(),
                "nearest_right": table.key[right.idxmax()] if right.any() else None,
                "hit": bool(right[0]),
                "confused": bool(normal[0]),
                "reciprocal_rank": 1 / (right.idxmax() + 1) if right.any() else 0,
                "chance_hit": own / len(table),
                "chance_confused": len(normals) / len(table),
            }
        rows.append(row)
    empty = {
        "winner": None,
        "winner_label": None,
        "hit": False,
        "confused": False,
        "reciprocal_rank": 0.0,
        "chance_hit": 0.0,
        "chance_confused": 0.0,
    }
    found = pd.DataFrame([empty | row for row in rows], index=first.index)
    table = first.join(found)
    # Hits are about known rares and confusions about anomalies.
    rare = table.category == "rare"
    table.loc[~rare, ["hit", "reciprocal_rank", "chance_hit"]] = [False, 0.0, 0.0]
    table.loc[rare, ["confused", "chance_confused"]] = [False, 0.0]
    return table


def permuted_hits(
    windows: Sequence[tuple[pd.DataFrame, pd.Series]], *, repeats: int, seed: int
) -> np.ndarray:
    """Count the hits after shuffling the classes of the rare events of each archive.

    Each window brings its bench and the classes of the rare events in its archive.
    """
    rng = np.random.default_rng(seed)
    hits = np.zeros(repeats, dtype=int)
    for table, classes in windows:
        asked = table[(table.category == "rare") & table.clear & (table.winner_label == "normal")]
        winners = classes.index.get_indexer(asked.winner.str.split("@").str[0])
        for i in range(repeats):
            hits[i] += (rng.permutation(classes)[winners] == asked.event_class).sum()
    return hits


def channel_shares(vector: np.ndarray, other: np.ndarray, usual: np.ndarray) -> dict[str, float]:
    """Say how much of the squared distance comes from the channels that stand out."""
    squares = np.square(vector - other).reshape(-1, 3).sum(axis=1)
    moved = stands_out(vector, usual) | stands_out(other, usual)
    total = squares.sum()
    largest = np.sort(squares)[::-1].cumsum()
    return {
        "moved": int(moved.sum()),
        "moved_share": squares[moved].sum() / total,
        "channels_for_half": int(np.searchsorted(largest, total / 2)) + 1,
    }


# Viability.


class Answers:
    """Emit everything and note which normal answers had arrived at each decision."""

    def __init__(self, vectors: Mapping[int, np.ndarray]) -> None:
        self.usable = {i for i, vector in vectors.items() if np.isfinite(vector).all()}
        self.normal: set[int] = set()
        self.known: dict[int, set[int]] = {}

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Emit and remember what was known."""
        self.known[notification_id] = set(self.normal)
        return Decision(True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Keep the normal answers whose alert has a usable vector."""
        if label == "normal" and notification_id in self.usable:
            self.normal.add(notification_id)


def viability(
    window: Window, vectors: Mapping[int, np.ndarray], archive_classes: set[str]
) -> pd.DataFrame:
    """Tell which known rare events have a normal precedent in every one of their alerts.

    `archive_classes` are the classes of the rare events in the archive. This is a best case:
    every alert is emitted, so every possible answer arrives.
    """
    answers = Answers(vectors)
    replay(window.notes, window.matches, window.events, answers)
    pairs = window.matches.merge(window.events, on="event_id")
    rares = pairs[pairs.category == "rare"]
    classes = rares.groupby("notification_id")["event_class"].agg(set).to_dict()
    notes = pairs.groupby("event_id")["notification_id"].agg(set)
    faults = set(pairs.loc[pairs.category == "anomaly", "notification_id"])
    alerted_faults = sorted(window.baseline.alerted_anomaly_ids)
    rows = []
    for event_id in sorted(window.baseline.alerted_known_rare_ids):
        own = rares.loc[rares.event_id == event_id, "event_class"].iloc[0]
        known = {
            i: archive_classes.union(*(classes[answer] for answer in answers.known[i]))
            for i in notes[event_id]
        }
        usable = notes[event_id] <= answers.usable
        rows.append(
            {
                "event_id": event_id,
                "event_class": own,
                "alerts": len(notes[event_id]),
                "any_normal": usable and all(known.values()),
                "own_class": usable and all(own in found for found in known.values()),
                "shares_anomaly": not notes[event_id].isdisjoint(faults),
                "would_lose": " ".join(f for f in alerted_faults if notes[f] <= notes[event_id]),
            }
        )
    return pd.DataFrame(rows)


def lost_together(window: Window, event_ids: set[str]) -> set[str]:
    """Return the anomalies left without alerts if every alert of these events is silenced."""
    silenced = window.matches.loc[window.matches.event_id.isin(event_ids), "notification_id"]
    report = window.report(set(window.notes["notification_id"]) - set(silenced))
    return set(window.baseline.alerted_anomaly_ids - report.alerted_anomaly_ids)


# Extraction.


def open_grid(folder: Path, mission: str) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Open the telemetry that an earlier run left on disk, after checking what it holds."""
    found = json.loads((folder / "run.json").read_text(encoding="utf8"))["parameters"]
    boundaries = MISSIONS[mission].boundaries
    # The first runs only knew Mission1 and did not save its name.
    same_mission = found.get("mission", "mission1") == mission
    if not same_mission or tuple(pd.to_datetime(found["boundaries"])) != boundaries:
        raise ValueError(f"The run in {folder} does not match {mission}")
    start = pd.Timestamp(found["history_start"])
    index = pd.date_range(start, boundaries[-1], freq=MISSIONS[mission].step, inclusive="left")
    values = np.load(folder / "grid.npy", mmap_mode="r")
    # With another grid step the number of rows would differ and this would fail.
    return pd.DataFrame(values, index=index, columns=found["channels"], copy=False), start


def main(argv: Sequence[str] | None = None) -> None:
    """Describe every alert and every example with each variant and save the vectors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mission", choices=MISSIONS, required=True)
    parser.add_argument("--data", type=Path, required=True, help="folder of the mission")
    parser.add_argument("--run", type=Path, required=True, help="earlier run with its grid.npy")
    parser.add_argument("--out", type=Path, default=Path("data/diagnostico-parecido"))
    args = parser.parse_args(argv)
    mission = MISSIONS[args.mission]
    if args.data.resolve().name != mission.name:
        parser.error(f"Expected a folder called {mission.name}, found {args.data}")
    grid, first = open_grid(args.run, mission.name)
    manifest = load_manifest(args.data, mission.name, before=mission.boundaries[-1])

    for start, end in temporal_windows(list(mission.boundaries), test_start=mission.test_start):
        folder = args.out / mission.name / window_name(start, end)
        folder.mkdir(parents=True, exist_ok=True)

        def save(name: str, **arrays: np.ndarray) -> None:
            # Rename at the end: a file that exists is always complete.
            with (folder / "partial").open("wb") as file:  # noqa: B023
                np.savez(file, **arrays)
            (folder / "partial").replace(folder / f"{name}.npz")  # noqa: B023

        active = pd.read_parquet(args.data / "smed" / f"{window_name(start, end)}.parquet")
        window = prepare_window(
            active, manifest, CONFIG, start=start, end=end, test_start=mission.test_start
        )
        moments = archive_moments(manifest, start)
        if not (folder / "scale.npz").exists():
            _, scale = run_global_std(grid, manifest.intervals, start=start, end=end)
            save("scale", scale=scale[grid.columns].to_numpy())
        scale = pd.Series(np.load(folder / "scale.npz")["scale"], index=grid.columns)

        for name in VARIANTS[mission.name]:
            if (folder / f"{name}.npz").exists():
                continue
            describe = partial(vector_for, name, grid, scale=scale)
            alerts = [
                describe(row.window_start, last=last_active(active, row.decision_time))
                for row in window.notes.itertuples()
            ]
            examples = [] if name == "U" else [describe(opening) for opening in moments.opening]
            save(name, alerts=np.array(alerts), examples=np.array(examples))
            print(f"{folder.name} {name}: {len(alerts)} + {len(examples)}", flush=True)

        if mission.name == "mission1" and not (folder / "usual.npz").exists():
            usual, quiet = usual_sizes(
                lambda time, s=scale: vector_for("A", grid, time - CONFIG.wait, scale=s),
                manifest.intervals,
                first=first + CONFIG.window + CONFIG.reference,
                start=start,
                window=CONFIG.window,
            )
            save("usual", usual=usual, quiet=np.array(quiet))
            print(f"{folder.name} usual sizes from {quiet} quiet instants", flush=True)


if __name__ == "__main__":
    main()
