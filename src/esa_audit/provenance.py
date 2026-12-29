"""SHA-256 provenance helpers and verification CLI for finished runs.

Usage:
    python -m esa_audit.provenance --run DIR --data DIR

Exit codes: 0 if every recorded file matches, 1 if anything changed, is missing or
there was nothing to check. Files without a recorded hash are listed but do not fail.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd

ORIGIN_NOT_RECORDED = "origin not recorded"


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file without loading it into memory."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_csv_hashed(path: Path) -> tuple[pd.DataFrame, str]:
    """Read a small CSV file once and return the table with its SHA-256."""
    raw = path.read_bytes()
    return pd.read_csv(io.BytesIO(raw)), hashlib.sha256(raw).hexdigest()


def read_smed_note(
    path: Path,
    mission: str,
    warmup_start: pd.Timestamp,
    start: pd.Timestamp,
    end: pd.Timestamp,
    *,
    allow_missing: bool = False,
) -> tuple[dict[str, Any], str]:
    """Check the mission and dates recorded by SMED. Older training notes omit some fields."""
    raw = path.read_bytes()
    note = json.loads(raw)
    if note.get("mission", mission if allow_missing else None) != mission:
        raise ValueError(f"{path} does not match in mission")
    dates = note.get("dates", {})
    expected = {"warmup_start": warmup_start, "score_start": start, "score_end": end}
    for key, time in expected.items():
        if allow_missing and key not in dates:
            continue
        if dates.get(key) != time.isoformat():
            raise ValueError(f"{path} does not match in {key}")
    return note, hashlib.sha256(raw).hexdigest()


def read_parquet_hashed(
    path: Path, *, filters: list[tuple[str, str, Any]] | None = None
) -> tuple[pd.DataFrame, str]:
    """Hash and read a Parquet file from the same open file handle."""
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
        file.seek(0)
        return pd.read_parquet(file, filters=filters), digest


def _check_entry(folder: Path, name: str, expected: str) -> tuple[str, str]:
    if expected == ORIGIN_NOT_RECORDED:
        return "unrecorded", ORIGIN_NOT_RECORDED
    if not name or name in (".", "..") or Path(name).name != name or "/" in name or "\\" in name:
        return "changed", "unsafe filename"
    target = folder / name
    if not target.is_file():
        return "missing", "file not found"
    actual = sha256_file(target)
    if actual != expected.lower():
        return "changed", f"expected {expected[:12]}..., got {actual[:12]}..."
    return "match", ""


def verify_run(run_dir: Path, data_dir: Path) -> list[tuple[str, str, str]]:
    """Recompute every SHA-256 recorded in run_dir/run.json against disk."""
    metadata = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    sections = (
        ("labels_sha256", data_dir, "labels"),
        ("channels_sha256", data_dir / "channels", "channels"),
        ("smed_sha256", data_dir / "smed", "smed"),
        ("smed_json_sha256", data_dir / "smed", "smed"),
        ("outputs_sha256", run_dir, "run"),
    )
    results: list[tuple[str, str, str]] = []
    for key, folder, prefix in sections:
        recorded = metadata.get(key)
        if recorded is None:
            results.append((key, "unrecorded", "not recorded in run.json"))
            continue
        for name, expected in recorded.items():
            status, detail = _check_entry(folder, name, expected)
            results.append((f"{prefix}/{name}", status, detail))
    return results


def main(argv: Sequence[str] | None = None) -> int:
    """Parse CLI options, verify the run directory and print the report."""
    parser = argparse.ArgumentParser(
        prog="python -m esa_audit.provenance",
        description="Recompute SHA-256 provenance hashes for a finished run.",
    )
    parser.add_argument("--run", dest="run_dir", type=Path, required=True, help="run folder")
    parser.add_argument("--data", dest="data_dir", type=Path, required=True, help="mission folder")
    args = parser.parse_args(argv)
    try:
        results = verify_run(args.run_dir, args.data_dir)
    except (OSError, ValueError) as exc:
        print(f"Cannot verify {args.run_dir}: {exc}", file=sys.stderr)
        return 1
    for label, status, detail in results:
        suffix = f" ({detail})" if detail else ""
        print(f"{status.upper():<10} {label}{suffix}")
    counts = {
        status: sum(found == status for _, found, _ in results)
        for status in ("match", "changed", "missing", "unrecorded")
    }
    print(
        f"\nSummary: {counts['match']} matched, {counts['changed']} changed, "
        f"{counts['missing']} missing, {counts['unrecorded']} unrecorded"
    )
    if counts["changed"] or counts["missing"]:
        return 1
    if not counts["match"]:
        print("Nothing could be checked", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
