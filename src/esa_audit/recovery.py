"""Measure how much GlobalSTD gains when lost annotated samples are put back on the grid.

The official preparation of ESA-ADB does it on purpose, in training and test, and the paper says
so (appendix C.3, step 3): resampling to 30 s must not erase any point anomaly. A detector in
operation does not know which samples are annotated, so it would not have that help.

This is a separate measurement on Mission1 training data. The evaluation of the memory never
uses it. The rules were written before measuring: docs/resultados/recuperacion-protocolo.md.

The recovery follows lines 124-142 of Mission1_semisupervised_prep_from_raw.py in
https://github.com/kplabs-pl/ESA-ADB, commit c0b6b7273e3700c22a2fc02187bf2ae293e7027d (MIT).
"""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.global_std import GlobalStdModel, detect, fit_global_std
from esa_audit.grid import STEP, flags_to_active, resample_channel
from esa_audit.manifest import LIGHT_CHANNELS, TEST_START, build_manifest
from esa_audit.selection import temporal_windows
from esa_audit.training import check_mission_folder, confirmed_before, labels_starting_before

NORMAL, ANOMALY, RARE, OTHER = 0, 1, 2, 3
CODES = {"anomaly": ANOMALY, "rare": RARE}  # Any other category is OTHER.
TOLERANCE = 5.0
HISTORY_START = pd.Timestamp("2000-01-01")
BOUNDARIES = pd.to_datetime(["2000-07-01", "2001-01-01", "2003-01-01", "2005-01-01", "2007-01-01"])
# Whether each variant recovers samples when fitting and when scoring.
VARIANTS = {"none": (False, False), "scoring": (False, True), "official": (True, True)}


def label_samples(times: pd.Series, intervals: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Return the label and the event number of each sample; the last interval wins."""
    label = np.zeros(len(times), dtype="uint8")
    event = np.full(len(times), -1, dtype="int16")
    for row in intervals.itertuples():
        first = times.searchsorted(row.start, side="left")
        after_last = times.searchsorted(row.end, side="right")
        label[first:after_last] = row.label
        event[first:after_last] = row.event
    return label, event


def to_grid(samples: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Repeat the last value, label and event at each grid instant."""
    times = samples["timestamp"]
    label, event = (
        resample_channel(pd.DataFrame({"timestamp": times, "value": samples[name]}), index)
        for name in ["label", "event"]
    )
    return pd.DataFrame(
        {
            "value": resample_channel(samples, index),
            "label": label.fillna(NORMAL).astype("uint8"),
            "event": event.fillna(-1).astype("int16"),
        }
    )


def recover(samples: pd.DataFrame, *, step: pd.Timedelta = STEP) -> pd.DataFrame:
    """Return the annotated samples that the official code puts back, by grid instant.

    It looks at each interval of the grid. If its last sample is normal but an earlier one is an
    anomaly or a rare event, the last of those goes to the end of the interval.
    """
    if not samples["timestamp"].is_monotonic_increasing:
        raise ValueError("Samples must be sorted")
    begins = samples["timestamp"].dt.floor(step)
    is_last = ~begins.duplicated(keep="last")
    ends_normal = begins[is_last & (samples["label"] == NORMAL)]
    annotated = samples["label"].isin([ANOMALY, RARE]) & begins.isin(ends_normal)
    found = samples[annotated].assign(timestamp=begins[annotated] + step)
    return found.drop_duplicates("timestamp", keep="last").set_index("timestamp")


def add_recovered(grid: pd.DataFrame, found: pd.DataFrame) -> pd.DataFrame:
    """Return the grid with the recovered samples; instants outside it are ignored."""
    found = found[found.index.isin(grid.index)]
    helped = grid.copy()
    helped.loc[found.index, ["value", "label", "event"]] = found[["value", "label", "event"]]
    return helped


def touches(spans: pd.DataFrame, others: pd.DataFrame) -> np.ndarray:
    """Say which closed spans share at least one instant with any of the others."""
    begun = np.sort(others["start"].to_numpy()).searchsorted(spans["end"].to_numpy(), "right")
    over = np.sort(others["end"].to_numpy()).searchsorted(spans["start"].to_numpy(), "left")
    return begun > over


@dataclass(frozen=True)
class Result:
    """One row per event, per channel and per variant."""

    events: pd.DataFrame
    channels: pd.DataFrame
    summary: pd.DataFrame


def fit(grid: pd.DataFrame) -> GlobalStdModel:
    """Learn the mean and deviation of one channel from its cells without annotations."""
    return fit_global_std(grid[["value"]], (grid["label"] != NORMAL).to_frame("value"))


def read_labels(data: Path, limit: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the events and channel intervals that start before the limit."""
    check_mission_folder(data, "mission1")
    labels = pd.read_csv(data / "labels.csv")
    types = pd.read_csv(data / "anomaly_types.csv")
    channels = pd.read_csv(data / "channels.csv")
    manifest = build_manifest(
        labels_starting_before(labels, limit, channels=channels),
        types,
        channels,
        mission="mission1",
        subset="full",
    )
    events = manifest.events.assign(
        label=manifest.events["category"].map(CODES).fillna(OTHER).astype("uint8"),
        length=manifest.events["event_id"].map(types.set_index("ID")["Length"]),
        event=range(len(manifest.events)),
    )
    return events, manifest.intervals.merge(events[["event_id", "label", "event"]], on="event_id")


def measure(data: Path, boundaries: Sequence[pd.Timestamp] = BOUNDARIES) -> Result:
    """Run GlobalSTD on every window with and without recovered samples."""
    windows = temporal_windows(boundaries, test_start=TEST_START["mission1"])
    check_mission_folder(data, "mission1")
    first, limit = windows[0][0], windows[-1][1]
    targets = pd.read_csv(data / "channels.csv").query("Target == 'YES'")["Channel"].tolist()
    check_mission_folder(data, "mission1", channels=targets)
    events, intervals = read_labels(data, limit)
    light = [f"channel_{number}" for number in LIGHT_CHANNELS["mission1"]]
    groups = {"full": targets, "light": [name for name in targets if name in light]}

    index = pd.date_range(HISTORY_START, limit, freq=STEP, inclusive="left")
    scored = index[index >= first]
    # For each group and variant: instants with an alarm, and events with a flagged cell.
    alarms = {(g, v): np.zeros(len(scored), dtype=bool) for g in groups for v in VARIANTS}
    flagged = {key: set() for key in alarms}
    has_cells = {key: set() for key in alarms}
    rows = []
    for name in targets:  # One channel at a time, to keep memory low.
        # The filter drops later rows while reading, so they never reach this program.
        samples = pd.read_parquet(
            data / "channels" / f"{name}.parquet", filters=[("timestamp", "<", limit)]
        )
        samples["value"] = samples["value"].astype("float32")  # As in the official code.
        own = intervals[intervals["channel"] == name]
        samples["label"], samples["event"] = label_samples(samples["timestamp"], own)
        plain = to_grid(samples, index)
        found = recover(samples)
        grids = {False: plain, True: add_recovered(plain, found)}

        flags = {variant: [] for variant in VARIANTS}
        shift = 0.0
        for start, end in windows:
            past_index = index[index < start]
            now = (index >= start) & (index < end)
            confirmed = confirmed_before(intervals, start)
            own_confirmed = confirmed[confirmed["channel"] == name]
            past_samples = samples[samples["timestamp"] < start].copy()
            past_samples["label"], past_samples["event"] = label_samples(
                past_samples["timestamp"], own_confirmed
            )
            past_plain = to_grid(past_samples, past_index)
            past_grids = {
                False: past_plain,
                True: add_recovered(past_plain, recover(past_samples)),
            }
            models = {helped: fit(grid) for helped, grid in past_grids.items()}
            before, after = (models[helped] for helped in [False, True])
            moved = max(abs(after.mean - before.mean).item(), abs(after.std - before.std).item())
            shift = max(shift, moved / before.std.item())
            for variant, (fit_helped, score_helped) in VARIANTS.items():
                cells = grids[score_helped].loc[now, ["value"]]
                found_now = detect(models[fit_helped], cells, tol=TOLERANCE)
                flags[variant].append(found_now["value"].to_numpy())
        del samples

        flags = {variant: np.concatenate(parts) for variant, parts in flags.items()}
        for variant, (_, score_helped) in VARIANTS.items():
            event = grids[score_helped]["event"].to_numpy()[index >= first]
            for group, members in groups.items():
                if name in members:
                    alarms[group, variant] |= flags[variant]
                    flagged[group, variant] |= set(event[flags[variant]])
                    has_cells[group, variant] |= set(event)

        found = found[(found.index >= first) & (found.index < limit)]
        rows.append(
            {
                "channel": name,
                "recovered_anomaly": (found["label"] == ANOMALY).sum(),
                "recovered_rare": (found["label"] == RARE).sum(),
                "already_annotated": (plain.loc[found.index - STEP, "label"] != NORMAL).sum(),
                "alarm_cells_none": flags["none"].sum(),
                "changed_scoring": (flags["scoring"] != flags["none"]).sum(),
                "changed_official": (flags["official"] != flags["none"]).sum(),
                "largest_shift": shift,  # Of the mean or the deviation, in deviations.
            }
        )

    tables, summary = [], []
    for (group, variant), alarm in alarms.items():
        own = intervals[intervals["channel"].isin(groups[group])]
        spans = flags_to_active(pd.DataFrame({"alarm": alarm}, index=scored))
        detected = set(own.loc[touches(own, spans), "event"])
        chosen = events[events["event"].isin(own["event"]) & (events["start"] >= first)]
        tables.append(
            chosen[["event_id", "category", "event_class", "length"]].assign(
                channels=group,
                variant=variant,
                official=chosen["event"].isin(detected),
                on_grid=chosen["event"].isin(flagged[group, variant]),
                has_cells=chosen["event"].isin(has_cells[group, variant]),
            )
        )
        summary.append(
            {
                "channels": group,
                "variant": variant,
                "alarms": len(spans),
                "unannotated_alarms": (~touches(spans, own)).sum(),
            }
        )
    return Result(pd.concat(tables), pd.DataFrame(rows), pd.DataFrame(summary))


def count_events(events: pd.DataFrame) -> pd.DataFrame:
    """Count detected events per group of channels, variant, category and length."""
    kinds = events[events["category"].isin(["anomaly", "rare"])]
    columns = ["official", "on_grid", "has_cells"]
    grouped = kinds.groupby(["channels", "category", "length", "variant"], sort=False)[columns]
    return grouped.sum().assign(total=grouped.size()).reset_index()


def main(argv: Sequence[str] | None = None) -> None:
    """Measure Mission1 training data and save the tables."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    result = measure(args.data)
    result.events.to_csv(args.out / "events.csv", index=False)
    result.channels.to_csv(args.out / "channels.csv", index=False)
    summary = result.summary
    summary.to_csv(args.out / "alarms.csv", index=False)
    print(count_events(result.events).to_string(index=False))
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
