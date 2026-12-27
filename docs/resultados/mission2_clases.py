"""Reproduce the counts by class in mission2.md. Mission2 training data only.

uv run python docs/resultados/mission2_clases.py --data data/mission2 --runs data --out FILE.csv

It covers the main pair: SMED, gap 1 h, wait 6 h. It reads the saved decisions, the annotations
and the SMED alarms, never the telemetry. GlobalSTD is left out: its alarms were not saved.
"""

import argparse
from pathlib import Path

import pandas as pd

from esa_audit.experiment import prepare_window
from esa_audit.manifest import TEST_START
from esa_audit.training import MAIN_POLICY, configurations, load_manifest

RUNS = ["m2-a-transferida", "m2-f-transferida", "m2-a-elegida", "m2-f-elegida"]

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--data", type=Path, required=True)
parser.add_argument("--runs", type=Path, required=True)
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()

limit = TEST_START["mission2"]
manifest = load_manifest(args.data, "mission2", before=limit)
events = manifest.events.set_index("event_id")
# The threshold does not matter here: gap and wait decide the notifications.
config = configurations()["gap1h-wait6h-ref168h-t0.5-contrast"]


def name(event_id):
    """Write an event with its class and category."""
    return f"{event_id} ({events.event_class[event_id]}, {events.category[event_id]})"


windows = {}
for path in sorted((args.data / "smed").glob("*.parquet")):
    start, end = (pd.Timestamp(day) for day in path.stem.split("_"))
    windows[path.stem] = prepare_window(
        pd.read_parquet(path), manifest, config, start=start, end=end, test_start=limit
    )

tables = {}
for run in RUNS:
    saved = pd.read_csv(args.runs / run / "decisions.csv")
    saved = saved.query("policy == @MAIN_POLICY and pair == 'gap1h-wait6h' and detector == 'smed'")
    hidden = {"rare": set(), "anomaly": set()}
    nothing = 0
    for key, window in windows.items():
        own = saved[saved.window == key].set_index("notification_id")
        assert set(own.index) == set(window.notes.notification_id)
        report = window.report(set(own.index[own.emitted]))
        base = window.baseline
        hidden["rare"] |= base.alerted_known_rare_ids - report.alerted_known_rare_ids
        lost = base.alerted_anomaly_ids - report.alerted_anomaly_ids
        hidden["anomaly"] |= lost
        if "-f-" in run:  # Only F looks at the channels that stand out.
            nothing += (own.moved_channels[own.emitted] == 0).sum()
        covers = window.matches.event_id.map(name).groupby(window.matches.notification_id)
        covers = covers.agg(", ".join)
        for note in window.matches[window.matches.event_id.isin(lost)].itertuples():
            reason = own.reason[note.notification_id]
            if reason.startswith("notification:"):
                source = covers[int(reason.split(":")[1])]
            else:
                source = name(reason.split("@")[0])
            print(f"{run}: {name(note.event_id)} was silenced by {source}")
    if "-f-" in run:
        print(f"{run}: {nothing}/{saved.emitted.sum()} alerts shown because nothing stands out")
    tables[run] = hidden

rows = []
for category in ["rare", "anomaly"]:
    alerted = set()
    for window in windows.values():
        base = window.baseline
        alerted |= base.alerted_known_rare_ids if category == "rare" else base.alerted_anomaly_ids
    classes = events.loc[sorted(alerted), "event_class"]
    table = classes.value_counts().rename("alerted").to_frame()
    for run in RUNS:
        found = events.loc[sorted(tables[run][category]), "event_class"].value_counts()
        table[run] = found.reindex(table.index, fill_value=0)
    rows.append(table.rename_axis("event_class").reset_index().assign(category=category))
result = pd.concat(rows)[["category", "event_class", "alerted", *RUNS]]
result.to_csv(args.out, index=False, lineterminator="\n")
print(result.to_string(index=False))
print(result.groupby("category", sort=False)[["alerted", *RUNS]].sum())
