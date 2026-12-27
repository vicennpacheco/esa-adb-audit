"""Guardrails that prevent accidental or unrecorded runs on the test split."""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.manifest import TEST_START

SUBSETS = frozenset({"light", "full"})
DESCRIPTORS = frozenset({"simple", "tspulse", "combined"})
PROTECTED_PATHS = ("src", "pyproject.toml", "uv.lock")

_RUN_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

TimestampLike = pd.Timestamp | datetime | date | np.datetime64 | str


@dataclass(frozen=True)
class FrozenProtocol:
    """Validated parameters frozen before running on the test period."""

    mission: str
    subset: str
    detector: str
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


REQUIRED_KEYS = frozenset(field.name for field in fields(FrozenProtocol))


@dataclass(frozen=True)
class RunAuthorization:
    """Result of checking a period and, for test runs, claiming the run record."""

    touches_test: bool
    protocol: FrozenProtocol | None = None
    commit: str | None = None
    protocol_hash: str | None = None
    claim_path: Path | None = None


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data: dict[str, object] = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"Duplicate protocol key: {key!r}")
        data[key] = value
    return data


def _parse_duration(value: object, name: str) -> pd.Timedelta:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a duration string like '1h', got {type(value).__name__}")
    text = value.strip()
    # Reject bare numbers like "100", which pandas silently treats as nanoseconds.
    if not text or not any(ch.isalpha() or ch == ":" for ch in text):
        raise ValueError(f"{name} must include a time unit like '1h', got {value!r}")
    try:
        duration = pd.Timedelta(text)
    except ValueError as exc:
        raise ValueError(f"Invalid duration for {name}: {value!r}") from exc
    if pd.isna(duration):
        raise ValueError(f"Invalid duration for {name}: {value!r}")
    return duration


def _to_utc_naive(value: object, name: str) -> pd.Timestamp:
    if value is pd.NaT:
        raise ValueError(f"{name} must not be NaT")
    if not isinstance(value, (date, np.datetime64, str)):
        raise TypeError(f"{name} must be a timestamp or date string, got {type(value).__name__}")
    if isinstance(value, str) and not value.strip():
        raise ValueError(f"{name} must not be empty")
    ts = pd.Timestamp(value)
    if pd.isna(ts):
        raise ValueError(f"{name} must not be NaT")
    if ts.tzinfo is not None:
        raise ValueError(f"{name} must be a timezone-naive UTC timestamp, got {value!r}")
    return ts


def _require_bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be a boolean, got {type(value).__name__}")
    return value


def _require_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer, got {type(value).__name__}")
    return value


def _run_git(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("git is required to verify a frozen protocol") from exc


def load_frozen(path: Path | str) -> FrozenProtocol:
    """Read and validate a frozen protocol JSON file, rejecting missing or extra keys."""
    text = Path(path).read_text(encoding="utf-8")
    raw = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    if not isinstance(raw, dict):
        raise TypeError("Frozen protocol must be a JSON object")

    keys = set(raw)
    missing = REQUIRED_KEYS - keys
    if missing:
        raise ValueError(f"Missing protocol keys: {sorted(missing)}")
    extra = keys - REQUIRED_KEYS
    if extra:
        raise ValueError(f"Unexpected protocol keys: {sorted(extra)}")

    mission = raw["mission"]
    if not isinstance(mission, str) or mission not in TEST_START:
        raise ValueError(f"Unknown mission: {mission!r}")

    subset = raw["subset"]
    if not isinstance(subset, str) or subset not in SUBSETS:
        raise ValueError(f"Unknown subset: {subset!r}")

    detector = raw["detector"]
    if not isinstance(detector, str) or not detector or detector != detector.strip():
        raise ValueError(f"detector must be a non-empty trimmed string, got {detector!r}")

    descriptor = raw["descriptor"]
    if not isinstance(descriptor, str) or descriptor not in DESCRIPTORS:
        raise ValueError(f"Unknown descriptor: {descriptor!r}")

    gap = _parse_duration(raw["gap"], "gap")
    wait = _parse_duration(raw["wait"], "wait")
    max_duration = _parse_duration(raw["max_duration"], "max_duration")
    window = _parse_duration(raw["window"], "window")
    reference = _parse_duration(raw["reference"], "reference")

    zero = pd.Timedelta(0)
    if gap < zero:
        raise ValueError(f"gap must be >= 0, got {gap}")
    if wait < zero:
        raise ValueError(f"wait must be >= 0, got {wait}")
    if max_duration <= wait:
        raise ValueError(f"max_duration must be > wait, got {max_duration} <= {wait}")
    if window <= zero:
        raise ValueError(f"window must be > 0, got {window}")
    if reference <= zero:
        raise ValueError(f"reference must be > 0, got {reference}")

    raw_threshold = raw["threshold"]
    if (
        isinstance(raw_threshold, bool)
        or not isinstance(raw_threshold, (int, float))
        or not math.isfinite(raw_threshold)
        or raw_threshold < 0
    ):
        raise ValueError(f"threshold must be a finite number >= 0, got {raw_threshold!r}")

    contrast = _require_bool(raw["contrast"], "contrast")
    seed = _require_int(raw["seed"], "seed")
    random_repeats = _require_int(raw["random_repeats"], "random_repeats")
    if random_repeats < 1:
        raise ValueError(f"random_repeats must be >= 1, got {random_repeats}")

    return FrozenProtocol(
        mission=mission,
        subset=subset,
        detector=detector,
        gap=gap,
        wait=wait,
        max_duration=max_duration,
        window=window,
        reference=reference,
        threshold=float(raw_threshold),
        contrast=contrast,
        descriptor=descriptor,
        seed=seed,
        random_repeats=random_repeats,
    )


def hash_protocol(path: Path | str) -> str:
    """Return the SHA-256 hex digest of a protocol file with normalized newlines."""
    text = Path(path).read_text(encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def require_frozen(path: Path | str) -> str:
    """Verify the protocol file and code are committed and clean in Git, returning HEAD."""
    file_path = Path(path).resolve()
    if not file_path.is_file():
        raise FileNotFoundError(f"Frozen protocol not found: {path}")

    top = _run_git(["rev-parse", "--show-toplevel"], cwd=file_path.parent)
    if top.returncode != 0:
        raise RuntimeError(f"Protocol file is not inside a Git repository: {file_path}")
    repo_root = Path(top.stdout.strip()).resolve()

    try:
        rel_path = file_path.relative_to(repo_root).as_posix()
    except ValueError as exc:
        raise RuntimeError(f"Protocol file is outside the Git repository: {file_path}") from exc

    head = _run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_root)
    if head.returncode != 0:
        raise RuntimeError("Git repository has no commits yet")
    commit = head.stdout.strip()

    in_head = _run_git(["cat-file", "-t", f"HEAD:{rel_path}"], cwd=repo_root)
    if in_head.returncode != 0 or in_head.stdout.strip() != "blob":
        raise RuntimeError(f"Protocol file is not committed in HEAD: {rel_path}")

    proto_status = _run_git(
        ["status", "--porcelain=v1", "--untracked-files=all", "--", rel_path],
        cwd=repo_root,
    )
    if proto_status.returncode != 0:
        raise RuntimeError(f"git status failed: {proto_status.stderr.strip()}")
    if proto_status.stdout.strip():
        raise RuntimeError(f"Protocol file has uncommitted changes relative to HEAD: {rel_path}")

    code_status = _run_git(
        ["status", "--porcelain=v1", "--untracked-files=all", "--", *PROTECTED_PATHS],
        cwd=repo_root,
    )
    if code_status.returncode != 0:
        raise RuntimeError(f"git status failed: {code_status.stderr.strip()}")
    if code_status.stdout.strip():
        raise RuntimeError(
            "Uncommitted changes in protected files (src/, pyproject.toml, uv.lock):\n"
            + code_status.stdout.rstrip()
        )

    return commit


def _write_claim(path: Path, record: dict[str, object]) -> Path:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")
    return path


def claim_run(
    results_dir: Path | str,
    run_name: str,
    protocol_hash: str,
    commit: str,
    *,
    retry_reason: str | None = None,
) -> Path:
    """Atomically record that a one-shot run has started, or log a numbered retry."""
    if isinstance(results_dir, str) and not results_dir.strip():
        raise ValueError("results_dir must not be empty")
    if not isinstance(run_name, str) or _RUN_NAME_RE.fullmatch(run_name) is None:
        raise ValueError(f"Invalid run_name: {run_name!r}")
    if not isinstance(protocol_hash, str) or not protocol_hash.strip():
        raise ValueError("protocol_hash must be a non-empty string")
    if not isinstance(commit, str) or not commit.strip():
        raise ValueError("commit must be a non-empty string")
    if retry_reason is not None and (not isinstance(retry_reason, str) or not retry_reason.strip()):
        raise ValueError("retry_reason must be a non-empty written explanation")

    results_path = Path(results_dir)
    results_path.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    first = results_path / f"{run_name}.json"

    if retry_reason is None:
        record = {
            "run_name": run_name,
            "attempt": 1,
            "started_at_utc": started_at,
            "protocol_hash": protocol_hash,
            "commit": commit,
            "retry_reason": None,
        }
        try:
            return _write_claim(first, record)
        except FileExistsError:
            raise FileExistsError(
                f"Run {run_name!r} was already claimed at {first}; "
                "pass retry_reason to record a retry after an error"
            ) from None

    if not first.exists():
        raise FileNotFoundError(
            f"Cannot retry {run_name!r}: no initial run record exists at {first}"
        )

    attempt = 2
    while True:
        candidate = results_path / f"{run_name}.attempt-{attempt}.json"
        record = {
            "run_name": run_name,
            "attempt": attempt,
            "started_at_utc": started_at,
            "protocol_hash": protocol_hash,
            "commit": commit,
            "retry_reason": retry_reason.strip(),
        }
        try:
            return _write_claim(candidate, record)
        except FileExistsError:
            attempt += 1


def check_period(
    start: TimestampLike,
    end: TimestampLike,
    mission: str,
    frozen: FrozenProtocol | None = None,
) -> bool:
    """Return whether inclusive [start, end] touches the test split; require frozen if so."""
    if mission not in TEST_START:
        raise ValueError(f"Unknown mission: {mission!r}")
    start_ts = _to_utc_naive(start, "start")
    end_ts = _to_utc_naive(end, "end")
    if start_ts > end_ts:
        raise ValueError(f"Expected start <= end, got {start_ts} > {end_ts}")

    if frozen is not None:
        if not isinstance(frozen, FrozenProtocol):
            raise TypeError("frozen must be a FrozenProtocol returned by load_frozen()")
        if frozen.mission != mission:
            raise ValueError(f"Frozen protocol is for {frozen.mission!r}, not {mission!r}")

    cutoff = TEST_START[mission]
    touches_test = end_ts >= cutoff
    if touches_test and frozen is None:
        raise ValueError(
            f"Period [{start_ts}, {end_ts}] touches {mission} test "
            f"(starts {cutoff}); a frozen protocol is required"
        )
    return touches_test


def authorize_run(
    *,
    start: TimestampLike,
    end: TimestampLike,
    mission: str,
    frozen_path: Path | str | None = None,
    results_dir: Path | str | None = None,
    run_name: str | None = None,
    retry_reason: str | None = None,
) -> RunAuthorization:
    """Single entry point that checks the period and enforces freeze and one-shot rules."""
    if frozen_path is None:
        check_period(start, end, mission, None)
        return RunAuthorization(touches_test=False)

    protocol = load_frozen(frozen_path)
    touches_test = check_period(start, end, mission, protocol)
    if not touches_test:
        return RunAuthorization(touches_test=False, protocol=protocol)

    commit = require_frozen(frozen_path)
    if results_dir is None or run_name is None:
        raise ValueError("results_dir and run_name are required when the period touches the test")
    digest = hash_protocol(frozen_path)
    claim_path = claim_run(
        results_dir,
        run_name,
        digest,
        commit,
        retry_reason=retry_reason,
    )
    return RunAuthorization(
        touches_test=True,
        protocol=protocol,
        commit=commit,
        protocol_hash=digest,
        claim_path=claim_path,
    )
