"""Turn the cells that docs/resultados/tspulse.py saved into frozen TSPulse vectors.

It opens no telemetry. Run it once, and then again with --check in another process: a window can
only be measured if both runs give exactly the same numbers.
"""

import argparse
import hashlib
import os
from pathlib import Path

import numpy as np
from embed import REVISION, WIDTH, load_encoder

THREADS = 2


def describe(encoder, crops):
    """Encode the crops one at a time. A crop with an empty channel has no vector: it stays NaN."""
    vectors = np.full((len(crops), crops.shape[2] * WIDTH), np.nan, dtype=np.float32)
    for vector, values in zip(vectors, crops, strict=True):
        known = np.isfinite(values)
        if known.any(axis=0).all():
            found = encoder(np.where(known, values, np.float32(0)), known)
            if found.shape != vector.shape or not np.isfinite(found).all():
                raise SystemExit(f"Expected {vector.size} finite numbers from a valid crop")
            vector[:] = found
    return vectors


def save(folder, **arrays):
    """Rename at the end: a file that exists is always complete."""
    with (folder / "partial").open("wb") as file:
        np.savez(file, **arrays)
    (folder / "partial").replace(folder / "tspulse.npz")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path, help="holds <window>/cells.npz")
    parser.add_argument("--check", action="store_true", help="repeat and compare every number")
    args = parser.parse_args(argv)
    # Set it before the libraries of the model are imported, inside `load_encoder`.
    os.environ["HF_HUB_OFFLINE"] = "1"

    for path in sorted(args.folder.glob("*/cells.npz")):
        folder, digest = path.parent, hashlib.sha256(path.read_bytes()).hexdigest()
        saved = {}
        if (folder / "tspulse.npz").exists():
            with np.load(folder / "tspulse.npz") as file:
                saved = dict(file)
        current = bool(saved) and saved["cells_sha256"] == digest and saved["revision"] == REVISION
        if saved and not current:
            raise SystemExit(f"{folder.name}: tspulse.npz was made with other cells or model")
        if args.check and not saved:
            raise SystemExit(f"{folder.name}: extract these cells before checking them")
        if current and (saved["checked"] or not args.check):
            continue  # Nothing left to do in this window.
        with np.load(path) as cells:
            encoder = load_encoder(cells["alerts"].shape[2], threads=THREADS, offline=True)
            vectors = {name: describe(encoder, cells[name]) for name in ("alerts", "examples")}
            origin = cells["origin"]
        if args.check:
            for name, repeated in vectors.items():
                if not np.array_equal(repeated, saved[name], equal_nan=True):
                    raise SystemExit(f"{folder.name}: the two runs differ. Do not measure")
        rows = vectors["alerts"].tobytes() + vectors["examples"].tobytes()
        notes = {"cells_sha256": digest, "revision": REVISION, "checked": args.check}
        notes["vectors_sha256"] = hashlib.sha256(rows).hexdigest()
        save(folder, origin=origin, **vectors, **notes)
        print(f"{folder.name}: {len(vectors['alerts'])} + {len(vectors['examples'])}", flush=True)


if __name__ == "__main__":
    main()
