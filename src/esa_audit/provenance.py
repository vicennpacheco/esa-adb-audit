"""Chunked SHA-256 provenance helpers and verification CLI for finished runs.

Usage:
    python -m esa_audit.provenance --run DIR [--data DIR]

Exit codes:
    0  All recorded digests match (unrecorded legacy provenance is reported).
    1  At least one file changed, or run.json / a SMED provenance JSON is invalid.
    2  Nothing changed, but at least one recorded file is missing on disk.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, BinaryIO, Literal

import pandas as pd

CHUNK_SIZE = 1024 * 1024  # 1 MiB
ORIGIN_NOT_RECORDED = "origin not recorded"

Status = Literal["match", "changed", "missing", "unrecorded"]


@dataclass(frozen=True)
class CheckResult:
    """Outcome of verifying one recorded provenance item."""

    label: str
    status: Status
    detail: str = ""


class _HashingReader(io.RawIOBase):
    """Forward bytes from a binary stream while updating a SHA-256 digest."""

    def __init__(self, stream: BinaryIO) -> None:
        self._stream = stream
        self._hasher = hashlib.sha256()

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        n = self._stream.readinto(buffer)
        if n:
            self._hasher.update(memoryview(buffer)[:n])
        return n

    def close(self) -> None:
        # Leave closing the underlying file to the caller's context manager.
        super().close()

    def hexdigest(self) -> str:
        while chunk := self._stream.read(CHUNK_SIZE):
            self._hasher.update(chunk)
        return self._hasher.hexdigest()


def sha256_stream(stream: BinaryIO) -> str:
    """Return the SHA-256 hex digest of a seekable binary stream, read in chunks."""
    stream.seek(0)
    hasher = hashlib.sha256()
    while chunk := stream.read(CHUNK_SIZE):
        hasher.update(chunk)
    return hasher.hexdigest()


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file, read in chunks."""
    with path.open("rb") as fh:
        return sha256_stream(fh)


def read_csv_hashed(path: Path) -> tuple[pd.DataFrame, str]:
    """Read a CSV file once in chunks and return the table with its SHA-256."""
    with path.open("rb") as fh:
        reader = _HashingReader(fh)
        buffered = io.BufferedReader(reader, buffer_size=CHUNK_SIZE)
        table = pd.read_csv(buffered)
        return table, reader.hexdigest()


def read_parquet_hashed(
    path: Path, *, filters: list[tuple[str, str, Any]] | None = None
) -> tuple[pd.DataFrame, str]:
    """Read a Parquet file from one open handle and verify its SHA-256 did not change."""
    with path.open("rb") as fh:
        before = sha256_stream(fh)
        fh.seek(0)
        table = pd.read_parquet(fh, filters=filters)
        after = sha256_stream(fh)
    if before != after:
        raise RuntimeError(f"File changed while reading: {path}")
    return table, before


def read_json_hashed(path: Path) -> tuple[Any, str]:
    """Read a JSON file once in chunks and return the parsed value with its SHA-256."""
    hasher = hashlib.sha256()
    chunks: list[bytes] = []
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK_SIZE):
            hasher.update(chunk)
            chunks.append(chunk)
    raw = b"".join(chunks)
    return json.loads(raw.decode("utf-8")), hasher.hexdigest()


def atomic_write_json(path: Path, data: Any) -> None:
    """Write a JSON document atomically via a temporary file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value.lower())
    )


def _safe_child(base: Path, name: object) -> Path | None:
    """Return base / name only when name is a single safe filename inside base."""
    if not isinstance(name, str) or name in ("", ".", ".."):
        return None
    if any(bad in name for bad in ("/", "\\", ":", "\x00")):
        return None
    if PurePosixPath(name).parts != (name,) or PureWindowsPath(name).parts != (name,):
        return None
    target = base / name
    if target.resolve().parent != base.resolve():
        return None
    return target


def _resolve_data_dir(metadata: dict[str, Any], override: Path | None) -> Path | None:
    if override is not None:
        return override
    saved = metadata.get("data_dir")
    if isinstance(saved, str) and saved:
        return Path(saved)
    params = metadata.get("parameters")
    if isinstance(params, dict) and isinstance(params.get("mission"), str):
        return Path("data") / params["mission"]
    return None


def _verify_smed_sidecar(
    target: Path,
    json_name: str,
    parquet_name: str,
    expected_json_sha: str,
    expected_parquet_sha: str | None,
    *,
    expected_mission: str | None,
    data: Path | None,
    recorded_labels: dict[str, str],
    recorded_channels: dict[str, str],
    check_file: Any,
) -> list[CheckResult]:
    """Verify that a SMED provenance JSON agrees with run.json and files on disk."""
    try:
        smed_meta, reread_digest = read_json_hashed(target)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [CheckResult(f"smed/{json_name} content", "changed", f"invalid JSON: {exc}")]
    if reread_digest != expected_json_sha:
        return [CheckResult(f"smed/{json_name} content", "changed", "changed during verification")]
    if not isinstance(smed_meta, dict):
        return [CheckResult(f"smed/{json_name} content", "changed", "expected JSON object")]

    extra: list[CheckResult] = []
    if expected_mission is not None and smed_meta.get("mission") != expected_mission:
        extra.append(
            CheckResult(
                f"smed/{json_name} mission",
                "changed",
                f"expected {expected_mission!r}, got {smed_meta.get('mission')!r}",
            )
        )
    out_map = smed_meta.get("output_sha256")
    if not isinstance(out_map, dict) or out_map.get(parquet_name) != expected_parquet_sha:
        extra.append(
            CheckResult(
                f"smed/{json_name} -> {parquet_name}",
                "changed",
                "output SHA-256 differs from run.json",
            )
        )

    channels_dir = None if data is None else data / "channels"
    for key, base, existing, prefix in (
        ("labels_sha256", data, recorded_labels, "labels/"),
        ("channels_sha256", channels_dir, recorded_channels, "channels/"),
    ):
        submap = smed_meta.get(key)
        if not isinstance(submap, dict):
            extra.append(CheckResult(f"smed/{json_name} {key}", "changed", f"invalid {key}"))
            continue
        for item_name, item_expected in submap.items():
            if (
                isinstance(item_name, str)
                and _is_sha256(item_expected)
                and existing.get(item_name) == item_expected.lower()
            ):
                continue
            extra.append(
                check_file(
                    f"smed/{json_name} -> {prefix}{item_name}", base, item_name, item_expected
                )
            )
    return extra


def verify_run(run_dir: Path, *, data_dir: Path | None = None) -> list[CheckResult]:
    """Recompute every SHA-256 recorded in run_dir/run.json and report its status."""
    run_json = run_dir / "run.json"
    if not run_json.is_file():
        raise FileNotFoundError(f"Missing run.json in {run_dir}")
    metadata = json.loads(run_json.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise TypeError(f"Expected a JSON object in {run_json}")

    data = _resolve_data_dir(metadata, data_dir)
    cache: dict[Path, str | None] = {}
    results: list[CheckResult] = []

    def file_digest(path: Path) -> str | None:
        key = path.resolve()
        if key not in cache:
            cache[key] = sha256_file(path) if path.is_file() else None
        return cache[key]

    def check_file(label: str, base: Path | None, name: object, expected: object) -> CheckResult:
        if not _is_sha256(expected):
            return CheckResult(label, "changed", "invalid recorded SHA-256")
        if base is None:
            return CheckResult(label, "missing", "data directory unknown")
        target = _safe_child(base, name)
        if target is None:
            return CheckResult(label, "changed", f"unsafe file path {name!r}")
        actual = file_digest(target)
        if actual is None:
            return CheckResult(label, "missing", "file not found")
        assert isinstance(expected, str)
        expected_norm = expected.lower()
        if actual != expected_norm:
            return CheckResult(
                label, "changed", f"expected {expected_norm[:12]}..., got {actual[:12]}..."
            )
        return CheckResult(label, "match")

    def check_section(section: str, base: Path | None, prefix: str) -> dict[str, str]:
        if section not in metadata:
            results.append(CheckResult(section, "unrecorded", "not recorded in run.json"))
            return {}
        mapping = metadata[section]
        if not isinstance(mapping, dict):
            results.append(CheckResult(section, "changed", f"invalid {section} entry"))
            return {}
        valid: dict[str, str] = {}
        for name, expected in mapping.items():
            results.append(check_file(f"{prefix}{name}", base, name, expected))
            if isinstance(name, str) and _is_sha256(expected):
                valid[name] = expected.lower()
        return valid

    recorded_labels = check_section("labels_sha256", data, "labels/")
    channels_dir = None if data is None else data / "channels"
    recorded_channels = check_section("channels_sha256", channels_dir, "channels/")

    params = metadata.get("parameters")
    if isinstance(metadata.get("channels_sha256"), dict) and isinstance(params, dict):
        listed = params.get("channels")
        if isinstance(listed, list):
            for ch in listed:
                if isinstance(ch, str) and f"{ch}.parquet" not in metadata["channels_sha256"]:
                    results.append(
                        CheckResult(f"channels/{ch}.parquet", "unrecorded", "missing hash")
                    )

    smed_dir = None if data is None else data / "smed"
    recorded_smed = check_section("smed_sha256", smed_dir, "smed/")

    if "smed_provenance" not in metadata:
        results.append(CheckResult("smed_provenance", "unrecorded", "not recorded in run.json"))
    elif not isinstance(metadata["smed_provenance"], dict):
        results.append(CheckResult("smed_provenance", "changed", "invalid smed_provenance entry"))
    else:
        smed_prov = metadata["smed_provenance"]
        for parquet_name, entry in smed_prov.items():
            label = f"smed/{parquet_name} provenance"
            if not isinstance(entry, dict):
                results.append(CheckResult(label, "changed", "invalid provenance entry"))
                continue
            status = entry.get("status")
            if status == ORIGIN_NOT_RECORDED:
                results.append(CheckResult(label, "unrecorded", ORIGIN_NOT_RECORDED))
                continue
            if status != "recorded":
                results.append(CheckResult(label, "changed", f"unknown status {status!r}"))
                continue
            json_name = entry.get("file")
            json_expected = entry.get("sha256")
            json_check = check_file(f"smed/{json_name}", smed_dir, json_name, json_expected)
            results.append(json_check)
            if json_check.status == "match" and smed_dir is not None:
                target = _safe_child(smed_dir, json_name)
                assert target is not None
                assert isinstance(json_name, str) and isinstance(json_expected, str)
                expected_mission = (
                    params.get("mission")
                    if isinstance(params, dict) and isinstance(params.get("mission"), str)
                    else None
                )
                results.extend(
                    _verify_smed_sidecar(
                        target,
                        json_name,
                        parquet_name,
                        json_expected.lower(),
                        recorded_smed.get(parquet_name),
                        expected_mission=expected_mission,
                        data=data,
                        recorded_labels=recorded_labels,
                        recorded_channels=recorded_channels,
                        check_file=check_file,
                    )
                )
        for parquet_name in recorded_smed:
            if parquet_name not in smed_prov:
                results.append(
                    CheckResult(
                        f"smed/{parquet_name} provenance",
                        "unrecorded",
                        "missing from smed_provenance",
                    )
                )

    check_section("outputs_sha256", run_dir, "run/")
    return results


def exit_code(results: Sequence[CheckResult]) -> int:
    """Return 1 if anything changed, 2 if a recorded file is missing, else 0."""
    if any(item.status == "changed" for item in results):
        return 1
    if any(item.status == "missing" for item in results):
        return 2
    return 0


def format_report(results: Sequence[CheckResult]) -> str:
    """Format verification results as a human-readable summary."""
    lines = []
    for item in results:
        suffix = f" ({item.detail})" if item.detail else ""
        lines.append(f"{item.status.upper():<10} {item.label}{suffix}")
    counts = {
        status: sum(item.status == status for item in results)
        for status in ("match", "changed", "missing", "unrecorded")
    }
    lines.append("")
    lines.append(
        f"Summary: {counts['match']} matched, {counts['changed']} changed, "
        f"{counts['missing']} missing, {counts['unrecorded']} unrecorded"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse CLI options, verify the run directory and print the report."""
    parser = argparse.ArgumentParser(
        prog="python -m esa_audit.provenance",
        description="Recompute SHA-256 provenance hashes for a finished run.",
    )
    parser.add_argument("--run", dest="run_dir", type=Path, required=True, help="run folder")
    parser.add_argument(
        "--data",
        dest="data_dir",
        type=Path,
        default=None,
        help="mission data folder (defaults to data_dir recorded in run.json)",
    )
    args = parser.parse_args(argv)
    try:
        results = verify_run(args.run_dir, data_dir=args.data_dir)
    except (OSError, TypeError, ValueError) as exc:
        print(f"Cannot verify {args.run_dir}: {exc}", file=sys.stderr)
        return 1
    print(format_report(results))
    return exit_code(results)


if __name__ == "__main__":
    raise SystemExit(main())
