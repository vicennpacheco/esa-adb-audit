"""Say what each saved vector describes, so that it is never used for another alert.

The vectors are saved by position: the first row belongs to the first alert. Each file also
carries its origin, a list of everything that decides those rows. Whoever reads the file works out
the origin again from the current data and compares both, field by field.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from esa_audit.bench import CONFIG
from esa_audit.provenance import sha256_file

Origin = dict[str, Any]
# How SMED was run the first time.
WARMUP_START = pd.Timestamp("2000-01-01")
MAX_GAP = pd.Timedelta("1h")


def origin_of(
    case: Any,
    *,
    mission: str,
    channels: Sequence[str],
    grid: str,
    smed: str,
    annotations: Mapping[str, str],
) -> Origin:
    """List what decides the vectors of a window. The hashes are those of the files."""
    events = case.manifest.events.to_csv(index=False) + case.manifest.intervals.to_csv(index=False)
    notes, moments = case.window.notes, case.moments
    alerts = zip(notes.notification_id, notes.window_start, notes.decision_time, strict=True)
    examples = zip(moments.key, moments.opening, moments.label, strict=True)
    return {
        "mission": mission,
        "window": case.name,
        "configuration": {name: str(value) for name, value in vars(CONFIG).items()},
        "channels": list(channels),
        "grid": grid,
        "smed": smed,
        # The events too: the same files read by another version could give other events.
        "annotations": {**annotations, "events": hashlib.sha256(events.encode()).hexdigest()},
        "alerts": [[int(i), str(opening), str(decision)] for i, opening, decision in alerts],
        "examples": [[key, str(opening), label] for key, opening, label in examples],
    }


def vectors_sha256(arrays: Mapping[str, np.ndarray]) -> str:
    """Return the hash that tools/tspulse/encode.py saves of its vectors, rows in order."""
    rows = arrays["alerts"].tobytes() + arrays["examples"].tobytes()
    return hashlib.sha256(rows).hexdigest()


def save_checked(path: Path, origin: Origin, **arrays: Any) -> None:
    """Save the arrays with their origin. Rename at the end: a file that exists is complete."""
    partial = path.with_name("partial")
    with partial.open("wb") as file:
        np.savez(file, origin=json.dumps(origin), **arrays)
    partial.replace(path)


def load_checked(path: Path, origin: Origin, size: tuple[int, ...]) -> dict[str, np.ndarray]:
    """Read the arrays if they have this origin and one row of this size for each alert."""
    with np.load(path) as file:
        saved = dict(file)
    if "origin" not in saved:
        raise ValueError(f"{path} does not say where it comes from")
    found = json.loads(str(saved["origin"]))
    changed = [name for name in {**origin, **found} if origin.get(name) != found.get(name)]
    if changed:
        raise ValueError(f"{path} was made with other {', '.join(changed)}")
    for name in ("alerts", "examples"):
        expected = (len(origin[name]), *size)
        if saved[name].shape != expected:
            raise ValueError(f"{path}: {name} has shape {saved[name].shape}, not {expected}")
    return saved


def check_smed(
    path: Path,
    mission: str,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    channels: Sequence[str],
    labels_sha256: str,
) -> dict[str, Any]:
    """Return the note that run_smed.py left beside its alarms, if they are the expected ones.

    Any commit is valid if it had no other changes: the code that measures may be newer.
    """
    sidecar = path.with_suffix(".json")
    if not sidecar.is_file():
        raise ValueError(f"{path} has no JSON that says where it comes from")
    note = json.loads(sidecar.read_text(encoding="utf8"))
    dates = note.get("dates", {})
    found = {
        "uncommitted_changes": note.get("uncommitted_changes"),
        "output_sha256": note.get("output_sha256"),
        "mission": note.get("mission"),
        "warmup_start": dates.get("warmup_start"),
        "score_start": dates.get("score_start"),
        "score_end": dates.get("score_end"),
        "channels": sorted(note.get("channels", [])),  # Their order does not change the alarms.
        "max_gap": note.get("parameters", {}).get("max_gap"),
        "labels_sha256": note.get("labels_sha256"),
    }
    expected = {
        "uncommitted_changes": False,
        "output_sha256": {path.name: sha256_file(path)},
        "mission": mission,
        "warmup_start": WARMUP_START.isoformat(),
        "score_start": start.isoformat(),
        "score_end": end.isoformat(),
        "channels": sorted(channels),
        "max_gap": str(MAX_GAP),
        "labels_sha256": {"labels.csv": labels_sha256},
    }
    changed = [name for name in expected if found[name] != expected[name]]
    if changed:
        raise ValueError(f"{sidecar} does not match in {', '.join(changed)}")
    return note
