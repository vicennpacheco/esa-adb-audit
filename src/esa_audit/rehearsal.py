"""Rehearse the final test with two invented missions in a separate clone.

The clone has its own Git folder and no remotes, so it cannot use the real claim. The dates
are the real ones: the rehearsal goes through the same guards as the final test.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.manifest import TEST_START
from esa_audit.protocol import CHOSEN, git
from esa_audit.provenance import sha256_file

DAY = pd.Timedelta("1D")
EVENT_LENGTH = pd.Timedelta("5h")
CHANNELS = ["channel_1", "channel_2", "channel_3"]
HISTORY = ["rare", "fault", "rare", "fault"]
# What each mission contains, and therefore what the tables must say.
TEST_EVENTS = {
    "mission1": ["rare", "fault"] * 12,
    "mission2": ["rare", "fault"] * 6 + ["rare"] * 4,
}
SETTINGS = {"invented": True} | CHOSEN


def invent_mission(
    folder: Path,
    name: str,
    *,
    fault: tuple[float, float, float] = (0, 0, -8),
    first: pd.Timestamp | None = None,
) -> dict[str, object]:
    """Write one invented mission and return its entry in the protocol.

    Harmless events push two channels up. By default, faults push the third one down.
    """
    (folder / "channels").mkdir(parents=True)
    cut = TEST_START[name]
    kinds = HISTORY + TEST_EVENTS[name]
    starts = [cut + (3 * i - 11) * DAY for i in range(4)]
    # SMED needs 850 samples (71 h here) before its first alarm, so nothing happens until day 4.
    starts += [cut + (3 * i + 4) * DAY for i in range(len(TEST_EVENTS[name]))]
    first, end = first or cut - 60 * DAY, starts[-1] + 5 * DAY
    times = pd.date_range(first, end, freq="5min", inclusive="left")
    values = np.random.default_rng(0).normal(0, 0.1, (len(times), 3))
    values += np.sin(((times - first) / DAY).to_numpy() * 2 * np.pi)[:, None]
    labels, types = [], []
    for i, (kind, start) in enumerate(zip(kinds, starts, strict=True)):
        stop = start + EVENT_LENGTH
        values[(times >= start) & (times <= stop)] += (8, 8, 0) if kind == "rare" else fault
        category = "Rare Event" if kind == "rare" else "Anomaly"
        types.append((f"id_{i}", f"class_{kind}", "subclass_1", category))
        labels += [
            (f"id_{i}", c, f"{start.isoformat()}Z", f"{stop.isoformat()}Z") for c in CHANNELS
        ]
    tables = {
        "labels.csv": pd.DataFrame(labels, columns=["ID", "Channel", "StartTime", "EndTime"]),
        "anomaly_types.csv": pd.DataFrame(types, columns=["ID", "Class", "Subclass", "Category"]),
        "channels.csv": pd.DataFrame({"Channel": CHANNELS, "Target": "YES"}),
    }
    for file, table in tables.items():
        table.to_csv(folder / file, index=False)
    for i, channel in enumerate(CHANNELS):
        table = pd.DataFrame({"timestamp": times, "value": values[:, i].astype("float32")})
        table.to_parquet(folder / "channels" / f"{channel}.parquet", index=False)
    files = [folder / file for file in tables] + sorted((folder / "channels").iterdir())
    return {
        "history_start": first.isoformat(),
        "end": end.isoformat(),
        "faults": TEST_EVENTS[name].count("fault"),
        "rares": TEST_EVENTS[name].count("rare"),
        "known_rares": TEST_EVENTS[name].count("rare"),  # Two happened before the cut.
        "files": {path.relative_to(folder).as_posix(): sha256_file(path) for path in files},
    }


def rehearse(out: Path) -> None:
    """Clone HEAD, freeze an invented protocol there and run the real commands on it."""
    out = out.resolve()
    if out.exists():
        raise FileExistsError(f"Expected a new folder: {out}")
    source = Path(git(["rev-parse", "--show-toplevel"], Path(__file__).parent))
    if out.is_relative_to(source):
        raise ValueError("Rehearse outside the repository")
    out.mkdir(parents=True)
    clone, data = out / "repo", out / "data"
    git(["clone", "--quiet", "--no-hardlinks", str(source), str(clone)], out)
    git(["remote", "remove", "origin"], clone)
    missions = {name: invent_mission(data / name, name) for name in TEST_EVENTS}
    protocol = clone / "docs" / "protocol" / "rehearsal.json"
    protocol.write_text(json.dumps(SETTINGS | {"missions": missions}, indent=2), encoding="utf8")
    git(["add", str(protocol)], clone)
    author = ["-c", "user.name=Rehearsal", "-c", "user.email=rehearsal@example.com"]
    git([*author, "commit", "--quiet", "-m", "Freeze an invented protocol"], clone)
    options = ["--protocol", protocol, "--data", data, "--out", out / "result"]
    options += ["--commit", git(["rev-parse", "HEAD"], clone)]
    # The subprocess must run the code of the clone, not this one.
    environment = os.environ | {"PYTHONPATH": str(clone / "src")}
    for mode in (["check"], ["measure", "--authorized"]):
        command = [sys.executable, "-m", "esa_audit.final_test", *mode, *map(str, options)]
        subprocess.run(command, cwd=clone, env=environment, check=True)
    compare_with_invention(out / "result")


def compare_with_invention(result: Path) -> None:
    """Compare the tables with the events that were invented."""
    summary = pd.read_csv(result / "summary.csv").set_index(["mission", "policy"])
    for name, kinds in TEST_EVENTS.items():
        base, own = summary.loc[(name, "always_emit")], summary.loc[(name, "memory")]
        faults, repeats = kinds.count("fault"), kinds.count("rare")
        alerted = (int(base.alerted_anomalies), int(base.baseline_known_rares))
        avoided = int(own.baseline_known_rares - own.alerted_known_rares)
        lost = int(own.lost_anomalies)
        print(f"INVENTED {name}: {avoided}/{repeats} repeats avoided, {lost}/{faults} faults lost")
        # The invented faults look nothing like the harmless events: any miss is an error here.
        if alerted != (faults, repeats) or (avoided, lost) != (repeats, 0):
            raise RuntimeError(f"{name}: the tables do not match what was invented")
