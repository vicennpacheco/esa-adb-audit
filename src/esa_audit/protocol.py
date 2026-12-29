"""Guard against accidental test runs in one clone. These checks assume cooperative users."""

import hashlib
import json
import math
import re
import subprocess
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

from esa_audit.manifest import TEST_START

PROTECTED_PATHS = ("src", "tools", "pyproject.toml", "uv.lock")


@dataclass(frozen=True)
class FrozenProtocol:
    """Single frozen configuration shared across all planned test runs."""

    runs: tuple[tuple[str, str, str], ...]
    gap: pd.Timedelta
    wait: pd.Timedelta
    max_duration: pd.Timedelta
    window: pd.Timedelta
    reference: pd.Timedelta
    threshold: float
    contrast: bool
    descriptor: str
    seed: int
    random_repeats: int


@dataclass(frozen=True)
class RunAuthorization:
    """Provenance and claim record returned for an authorized test run."""

    protocol: FrozenProtocol
    commit: str
    protocol_hash: str
    claim_path: Path


def _validate_run(mission: str, subset: str, detector: str) -> tuple[str, str, str]:
    if mission not in TEST_START or subset not in ("light", "full"):
        raise ValueError(f"Unknown mission/subset: {mission!r}, {subset!r}")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", detector):
        raise ValueError(f"Invalid detector name: {detector!r}")
    return (mission, subset, detector)


def _git(args: list[str], cwd: Path) -> str:
    res = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"git {' '.join(args)} failed")
    return res.stdout.rstrip("\r\n")


def load_frozen(path: Path | str) -> FrozenProtocol:
    """Read and validate a frozen protocol JSON file, rejecting missing or extra keys."""
    return _parse_frozen(Path(path).read_bytes())


def _parse_frozen(contents: bytes) -> FrozenProtocol:
    raw = json.loads(contents)
    required = {f.name for f in fields(FrozenProtocol)}
    if raw.keys() != required:
        raise ValueError(f"Expected keys {sorted(required)}, got {sorted(raw.keys())}")

    run_keys = {"mission", "subset", "detector"}
    if not raw["runs"] or any(set(r) != run_keys for r in raw["runs"]):
        raise ValueError(f"runs must be non-empty entries with keys {sorted(run_keys)}")
    runs = tuple(_validate_run(r["mission"], r["subset"], r["detector"]) for r in raw["runs"])
    if len(set(runs)) != len(runs):
        raise ValueError("runs contains duplicate entries")

    dur: dict[str, pd.Timedelta] = {}
    for key in ("gap", "wait", "max_duration", "window", "reference"):
        val = raw[key]
        # Reject ints and bare numbers like "100", which pandas silently parses as nanoseconds.
        if not isinstance(val, str) or not any(c.isalpha() or c == ":" for c in val):
            raise ValueError(f"{key} must be a duration string with a unit like '1h', got {val!r}")
        dur[key] = pd.Timedelta(val)
    zero = pd.Timedelta(0)
    gap, wait, max_dur, window, ref = dur.values()
    if not (gap >= zero and wait > zero and max_dur > wait and window > zero and ref > zero):
        raise ValueError("Durations must satisfy gap>=0, wait>0, max_duration>wait, window/ref>0")

    threshold = raw["threshold"]
    if isinstance(threshold, bool) or not (math.isfinite(threshold) and threshold >= 0):
        raise ValueError(f"threshold must be finite and >= 0, got {threshold!r}")
    if not isinstance(raw["contrast"], bool):
        raise TypeError(f"contrast must be a boolean, got {raw['contrast']!r}")
    if raw["descriptor"] not in ("simple", "tspulse", "combined"):
        raise ValueError(f"Unknown descriptor: {raw['descriptor']!r}")
    seed, repeats = raw["seed"], raw["random_repeats"]
    if type(seed) is not int or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    if type(repeats) is not int or repeats < 1:
        raise ValueError(f"random_repeats must be a positive integer, got {repeats!r}")

    return FrozenProtocol(**{**raw, "runs": runs, **dur, "threshold": float(threshold)})


def _is_allowed_ignored(line: str) -> bool:
    """Allow standard Python, uv, and pytest cache directories ignored by Git."""
    if not line.startswith("!! "):
        return False
    raw = line[3:]
    parts = Path(raw).parts
    if raw.endswith("/") and parts[-1] == "__pycache__":
        return True
    if "__pycache__" in parts[:-1] and parts[-1].endswith((".pyc", ".pyo")):
        return True
    return (
        raw.endswith("/")
        and len(parts) == 3
        and parts[0] == "tools"
        and parts[2] in {".venv", ".pytest_cache", ".ruff_cache"}
    )


def _committed_protocol(path: Path | str) -> tuple[Path, str, bytes]:
    file_path = Path(path).resolve()
    if not file_path.is_file():
        raise FileNotFoundError(f"Frozen protocol not found: {path}")
    pkg_file = Path(__file__).resolve()
    pkg_root = Path(_git(["rev-parse", "--show-toplevel"], pkg_file.parent)).resolve()
    if not pkg_file.is_relative_to(pkg_root / "src"):
        raise RuntimeError(f"Package is not running from {pkg_root / 'src'}: {pkg_file}")
    root = Path(_git(["rev-parse", "--show-toplevel"], file_path.parent)).resolve()
    if root != pkg_root:
        raise RuntimeError(f"Protocol file is outside the running repository: {file_path}")
    rel = file_path.relative_to(root).as_posix()
    commit = _git(["rev-parse", "--verify", "HEAD"], root)
    blob = subprocess.run(
        ["git", "cat-file", "blob", f"{commit}:{rel}"], cwd=root, capture_output=True, check=False
    )
    if blob.returncode:
        raise RuntimeError(f"Protocol file is not committed in HEAD: {rel}")
    # Git may expand LF to CRLF on checkout. Always parse and hash the original blob.
    local = file_path.read_bytes()
    if local != blob.stdout and local.replace(b"\r\n", b"\n") != blob.stdout:
        raise RuntimeError(f"Uncommitted changes in protocol: {rel}")
    return root, commit, blob.stdout


def _require_clean(root: Path, path: Path | str, commit: str) -> None:
    rel = Path(path).resolve().relative_to(root).as_posix()
    for protected in PROTECTED_PATHS:
        if _git(["cat-file", "-t", f"{commit}:{protected}"], root) not in ("blob", "tree"):
            raise RuntimeError(f"Protected path is missing from HEAD: {protected}")
    status = _git(
        ["status", "--porcelain=v1", "--ignored=matching", "-uall", "--", rel, *PROTECTED_PATHS],
        root,
    )
    dirty = "\n".join(line for line in status.splitlines() if not _is_allowed_ignored(line))
    if dirty:
        raise RuntimeError(f"Uncommitted changes in protocol or protected files:\n{dirty}")
    if _git(["rev-parse", "HEAD"], root) != commit:
        raise RuntimeError("HEAD changed while checking the frozen protocol")


def require_frozen(path: Path | str) -> str:
    """Verify the protocol file and protected paths are committed and clean, returning HEAD."""
    root, commit, _ = _committed_protocol(path)
    _require_clean(root, path, commit)
    return commit


def claim_run(
    claims_dir: Path | str,
    mission: str,
    subset: str,
    detector: str,
    protocol_hash: str,
    commit: str,
    *,
    retry_reason: str | None = None,
) -> Path:
    """Atomically record a one-shot run, or log a numbered retry with a written reason."""
    _validate_run(mission, subset, detector)
    reason = None if retry_reason is None else retry_reason.strip()
    if reason == "":
        raise ValueError("retry_reason must be a non-empty written explanation")
    name = f"{mission}-{subset}-{detector}"
    first = Path(claims_dir) / f"{name}.json"
    if reason is not None and not first.exists():
        raise FileNotFoundError(f"Cannot retry {name!r}: {first} does not exist")
    first.parent.mkdir(parents=True, exist_ok=True)
    attempt = 1 if reason is None else 2
    while True:
        path = first if attempt == 1 else first.with_name(f"{name}.attempt-{attempt}.json")
        record = {
            "run_name": name,
            "attempt": attempt,
            "protocol_hash": protocol_hash,
            "commit": commit,
            "started_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "retry_reason": reason,
        }
        try:
            # Publish a complete file exclusively. A hard link never replaces an existing claim.
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=first.parent, delete_on_close=False
            ) as fh:
                fh.write(json.dumps(record, indent=2) + "\n")
                fh.close()
                path.hardlink_to(fh.name)
            return path
        except FileExistsError:
            if reason is None:
                raise
            attempt += 1
        except OSError as error:
            raise OSError(
                f"Could not record claim {path}: {error}. Check disk space and existing claims "
                "before you retry. Preserve any existing records."
            ) from error


def check_period(
    start: pd.Timestamp, end: pd.Timestamp, mission: str, frozen: FrozenProtocol | None = None
) -> bool:
    """Return whether inclusive [start, end] touches the test split; require frozen if so."""
    if mission not in TEST_START:
        raise ValueError(f"Unknown mission: {mission!r}")
    if pd.isna(start) or pd.isna(end) or start.tzinfo is not None or end.tzinfo is not None:
        raise ValueError("start and end must be timezone-naive non-NaT UTC timestamps")
    if start > end:
        raise ValueError(f"Expected start <= end, got {start} > {end}")
    if end < TEST_START[mission]:
        return False
    if not isinstance(frozen, FrozenProtocol) or not any(m == mission for m, _, _ in frozen.runs):
        raise ValueError(f"Period [{start}, {end}] touches {mission} test; valid frozen required")
    return True


def authorize_run(
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    mission: str,
    subset: str,
    detector: str,
    frozen_path: Path | str | None = None,
    retry_reason: str | None = None,
) -> RunAuthorization | None:
    """Single entry point enforcing period cutoff, planned runs, Git freeze, and one-shot claims."""
    run = _validate_run(mission, subset, detector)
    if frozen_path is None or (end.tzinfo is None and end < TEST_START[mission]):
        check_period(start, end, mission)
        return None
    root, commit, contents = _committed_protocol(frozen_path)
    protocol = _parse_frozen(contents)
    check_period(start, end, mission, protocol)
    if run not in protocol.runs:
        raise ValueError(f"Run {mission}-{subset}-{detector} is not listed in frozen protocol")
    _require_clean(root, frozen_path, commit)
    digest = hashlib.sha256(contents).hexdigest()
    common_dir = Path(_git(["rev-parse", "--path-format=absolute", "--git-common-dir"], root))
    claim = claim_run(common_dir / "test-runs", *run, digest, commit, retry_reason=retry_reason)
    return RunAuthorization(protocol, commit, digest, claim)
