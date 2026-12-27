"""Reproduce the counts in descriptor-v2.md that the measurement does not save. Training only.

uv run python docs/resultados/descriptor_v2.py --data DIR --run DIR   (DIR of --focus)

It covers the main comparison: SMED, gap 1 h, wait 6 h.
"""

import argparse
from pathlib import Path

import pandas as pd

from esa_audit.episodes import match_notifications
from esa_audit.training import MAIN_POLICY, load_manifest

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--data", type=Path, required=True)
parser.add_argument("--run", type=Path, required=True)
args = parser.parse_args()

manifest = load_manifest(args.data, before=pd.Timestamp("2007-01-01"))
events = manifest.events.set_index("event_id")
notes = pd.read_csv(args.run / "decisions.csv", parse_dates=["window_start", "decision_time"])
notes = notes.query("policy == @MAIN_POLICY and pair == 'gap1h-wait6h' and detector == 'smed'")


def name(event_id):
    """Write an event with its class and category."""
    return f"{event_id} ({events.event_class[event_id]}, {events.category[event_id]})"


tables = []
for window, own in notes.groupby("window"):
    alarms = pd.read_parquet(args.data / "smed" / f"{window}.parquet")
    matches = match_notifications(own, alarms, manifest.intervals)[["notification_id", "event_id"]]
    covers = matches.event_id.map(name).groupby(matches.notification_id).agg(", ".join)
    table = matches.merge(own, on="notification_id")
    # The reason is a past event ("id_59@8h") or an answered alert ("notification:7").
    table["silenced_by"] = [
        None
        if emitted
        else covers[int(reason.split(":")[1])]
        if reason.startswith("notification:")
        else name(reason.split("@")[0])
        for emitted, reason in zip(table.emitted, table.reason, strict=True)
    ]
    tables.append(table)
table = pd.concat(tables)
table["category"] = table.event_id.map(events.category)

shown = notes[notes.emitted]
print(f"alerts shown because nothing stands out: {(shown.moved_channels == 0).sum()}/{len(shown)}")
for category in ["anomaly", "rare"]:
    own = table[table.category == category]
    seen = own.groupby("event_id").emitted.any()
    channels = own[own.emitted].groupby("event_id").moved_channels.max()
    print(f"{category}: {seen.sum()}/{len(seen)} alerted, {(channels == 0).sum()} of them only")
    print("  because nothing stands out:", ", ".join(channels.index[channels == 0]) or "none")
    hidden = own[own.event_id.isin(seen.index[~seen])]
    print(hidden[["event_id", "moved_channels", "silenced_by"]].to_string(index=False))
