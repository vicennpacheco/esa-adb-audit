"""Rehearse the controls of tspulse-mission2-protocolo.md without any telemetry.

It uses the labels and the SMED alarms of Mission2 training, and invented vectors. Without a limit
of distance, neither chance nor the most recent cases depend on the vectors, so their counts are
known before measuring.
"""

import argparse
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd
from diagnostico_parecido import Case

from esa_audit.memory import Example
from esa_audit.precedents import make_panels, past_cases, score_events
from esa_audit.training import MISSIONS


def rehearse(data: Path, *, seed: int = 0) -> pd.DataFrame:
    """Score the first alert of every event as if the descriptors were noise."""
    rng, tables = np.random.default_rng(seed), []
    for start, end in pairwise(MISSIONS["mission2"].boundaries):
        case = Case(data / "mission2", Path("unused"), "mission2", start, end)
        ids = case.window.notes.notification_id
        vectors = {i: rng.normal(size=8) for i in ids}
        archive = [Example(r.key, rng.normal(size=8), r.label) for r in case.moments.itertuples()]
        history = case.manifest.events.set_index("event_id")
        cases = past_cases(case.window, vectors, archive, history)
        panels = make_panels(cases, ids, np.inf)
        scored = score_events(case.first, cases, panels, np.inf).assign(window=case.name)
        # Beside the control of the protocol, the last three cases of any kind.
        latest = cases.sort_values(["known_since", "unit"]).groupby("notification_id").tail(3)
        latest = dict(iter(latest.groupby("notification_id")))
        for asked in scored.itertuples():
            shown = latest[asked.notification_id]
            hit = (shown.event_class == asked.event_class).any()
            scored.loc[asked.Index, ["any_hit", "any_only_normal"]] = hit, not shown.anomaly.any()
        tables.append(scored)
    return pd.concat(tables, ignore_index=True)


def main() -> None:
    """Print the counts quoted in the protocol."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    events = rehearse(parser.parse_args().data)
    rares = events[(events.category == "rare") & events.clear.astype(bool)]
    faults = events[events.category == "anomaly"]
    known = (events.category == "rare").sum()
    print(f"{len(rares)} of {known} rares can be scored, in {rares.window.nunique()} windows")
    groups = [("all", rares), ("all but class_19", rares[rares.event_class != "class_19"])]
    groups += [*rares.groupby("window"), *rares.groupby("event_class")]
    for name, own in groups:
        chance = float(sum(own.chance_hit, Fraction(0)))
        print(
            f"{name}: recent {own.recent_hit.sum()}/{len(own)}, any kind {own.any_hit.astype(bool).sum()}, chance {chance:.2f}"
        )
    chance = float(sum(faults.chance_only_normal, Fraction(0)))
    print(f"Only normal cases by chance: {chance:.2f}/{len(faults)}")
    print(f"Only normal cases, last three of any kind: {faults.any_only_normal.astype(bool).sum()}")
    print(faults.groupby("window").size().to_string())


if __name__ == "__main__":
    main()
