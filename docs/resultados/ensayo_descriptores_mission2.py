"""Invent the descriptors of Mission2, to rehearse `tspulse_mission2.py medir` from end to end.

It uses the labels and the SMED alarms of training, but no telemetry: the grid is a stub and the
vectors are noise. The folder says so, and then the results of the rehearsal say it too.
"""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from tspulse import REVISION, WIDTH, grid_parameters, load_inputs

from esa_audit.origin import Origin, save_checked, vectors_sha256
from esa_audit.provenance import sha256_file
from esa_audit.shape import CELLS
from esa_audit.training import MISSIONS, window_name


def stub_grid(source: Path, folder: Path) -> None:
    """Write the note of a grid that was never built, with the channels that SMED used."""
    folder.mkdir(parents=True)
    np.save(folder / "grid.npy", np.zeros(1))
    table = pd.read_csv(source / "channels.csv")
    channels = table.loc[table["Target"] == "YES", "Channel"].tolist()
    first = window_name(*MISSIONS["mission2"].boundaries[:2])
    alarms = json.loads((source / "smed" / f"{first}.json").read_text(encoding="utf8"))
    note = {"parameters": grid_parameters(channels, "mission2"), "invented": True}
    note |= {"channels_sha256": alarms["channels_sha256"]}
    note |= {"grid_sha256": sha256_file(folder / "grid.npy")}
    (folder / "run.json").write_text(json.dumps(note, indent=2), encoding="utf8")


def invent(folder: Path, origin: Origin, rng: np.random.Generator, *, missing: int) -> None:
    """Save noise as the three files of a window. Some rows lack a channel, so they have no vector."""
    folder.mkdir(parents=True)
    width = len(origin["channels"])
    files = {"A": {}, "cells": {}, "tspulse": {}}
    for name in ("alerts", "examples"):
        count = len(origin[name])
        lost = rng.choice(count, size=min(missing, count), replace=False)
        files["A"][name] = rng.normal(size=(count, 3 * width))
        files["A"][name][lost] = np.nan
        files["cells"][name] = np.ones((count, CELLS, width), dtype="float32")
        files["cells"][name][lost, :, 0] = np.nan
        files["tspulse"][name] = rng.normal(size=(count, WIDTH * width)).astype("float32")
        files["tspulse"][name][lost] = np.nan
    save_checked(folder / "A.npz", origin, **files["A"])
    save_checked(folder / "cells.npz", origin, **files["cells"])
    notes = {"cells_sha256": sha256_file(folder / "cells.npz"), "revision": REVISION}
    notes |= {"checked": True, "vectors_sha256": vectors_sha256(files["tspulse"])}
    save_checked(folder / "tspulse.npz", origin, **files["tspulse"], **notes)


def main(argv: Sequence[str] | None = None) -> None:
    """Write a whole folder of invented descriptors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    parser.add_argument("--folder", type=Path, required=True, help="new folder of descriptors")
    parser.add_argument("--missing", type=int, default=0, help="rows without vector, of each kind")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    stub_grid(args.data / "mission2", args.folder / "rejilla")  # It fails if it already exists.
    cases, origins, _ = load_inputs(args.data, args.folder, build=False, mission="mission2")
    rng = np.random.default_rng(args.seed)
    for case, origin in zip(cases, origins, strict=True):
        invent(case.folder, origin, rng, missing=args.missing)


if __name__ == "__main__":
    main()
