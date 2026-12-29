"""Guard against accidental or repeated runs on the test split.

The guard assumes cooperative users. It cannot stop someone who can read the data directly.
"""

import json
import math
import os
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import pandas as pd

from esa_audit.manifest import TEST_START

PROTECTED_PATHS = ("src", "tools", "pyproject.toml", "uv.lock")


FIXED = {"detector": "smed", "subset": "full", "descriptor": "simple"}
# The memory as it was transferred to Mission2 in training. The real test accepts nothing else.
CHOSEN = FIXED | {
    "smed_max_gap": "1h",
    "gap": "1h",
    "wait": "6h",
    "max_duration": "24h",
    "window": "9h",
    "reference": "168h",
    "threshold": 0.5,
    "contrast": True,
    "cooldowns": ["1D", "3D", "7D"],
    "seed": 0,
    "random_repeats": 2000,
}
HISTORY_START = pd.Timestamp("2000-01-01")
CSV_FILES = {"labels.csv", "anomaly_types.csv", "channels.csv"}


@dataclass(frozen=True)
class FrozenMission:
    """Dates and input files of one mission. The scored period starts at TEST_START."""

    history_start: pd.Timestamp
    end: pd.Timestamp  # Exclusive: the midnight after the last sample or annotation.
    faults: int  # In the test period, as counted in the design. `check` compares them.
    rares: int
    known_rares: int  # Class seen before and no fault at the same time: the possible repeats.
    files: dict[str, str]  # SHA-256 of every input, by its path inside the mission folder.

    @property
    def channels(self) -> set[str]:
        return {Path(name).stem for name in self.files if name not in CSV_FILES}


@dataclass(frozen=True)
class FrozenProtocol:
    """Everything the final test needs. Nothing scientific comes from the command line."""

    invented: bool
    detector: str
    subset: str
    descriptor: str
    smed_max_gap: pd.Timedelta
    gap: pd.Timedelta
    wait: pd.Timedelta
    max_duration: pd.Timedelta
    window: pd.Timedelta
    reference: pd.Timedelta
    threshold: float
    contrast: bool
    cooldowns: tuple[pd.Timedelta, ...]
    seed: int
    random_repeats: int
    missions: dict[str, FrozenMission]


def git(args: list[str], cwd: Path) -> str:
    res = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"git {' '.join(args)} failed")
    return res.stdout.rstrip("\r\n")


def _duration(name: str, value: object) -> pd.Timedelta:
    # Reject ints and bare numbers like "100", which pandas silently parses as nanoseconds.
    if not isinstance(value, str) or not any(c.isalpha() or c == ":" for c in value):
        raise ValueError(f"{name} must be a duration string with a unit like '1h', got {value!r}")
    duration = pd.Timedelta(value)
    if pd.isna(duration):
        raise ValueError(f"{name} must not be NaT")
    return duration


def _mission(name: str, raw: dict[str, Any]) -> FrozenMission:
    required = {f.name for f in fields(FrozenMission)}
    if raw.keys() != required:
        raise ValueError(f"{name}: expected {sorted(required)}")
    if any(type(raw[key]) is not int or raw[key] < 0 for key in ("faults", "rares", "known_rares")):
        raise ValueError(f"{name}: faults, rares and known_rares must be counts")
    start, end = pd.Timestamp(raw["history_start"]), pd.Timestamp(raw["end"])
    if start.tzinfo or end.tzinfo or not start < TEST_START[name] < end:
        raise ValueError(f"{name}: expected history_start < test start < end, without time zone")
    files = raw["files"]
    others = files.keys() - CSV_FILES
    if len(files) != len(others) + len(CSV_FILES) or not others:
        raise ValueError(f"{name}: files must list the three CSV files and the channels")
    if any(name != f"channels/{Path(name).stem}.parquet" for name in others):
        raise ValueError(f"{name}: channels must be channels/NAME.parquet")
    return FrozenMission(**raw | {"history_start": start, "end": end})


def parse_frozen(contents: bytes) -> FrozenProtocol:
    """Read and validate a frozen protocol, rejecting missing or extra keys."""
    raw = json.loads(contents)
    required = {f.name for f in fields(FrozenProtocol)}
    if raw.keys() != required:
        raise ValueError(f"Expected keys {sorted(required)}, got {sorted(raw.keys())}")
    if any(raw[key] != value for key, value in FIXED.items()):
        raise ValueError(f"The final test only runs {FIXED}")
    if any(not isinstance(raw[key], bool) for key in ("invented", "contrast")):
        raise ValueError("invented and contrast must be booleans")

    names = ("gap", "wait", "max_duration", "window", "reference", "smed_max_gap")
    durations = {name: _duration(name, raw[name]) for name in names}
    gap, wait, longest, window, reference, max_gap = durations.values()
    zero = pd.Timedelta(0)
    if not (min(gap, max_gap) >= zero and longest > wait > zero and min(window, reference) > zero):
        raise ValueError("Expected gaps >= 0, max_duration > wait > 0 and window, reference > 0")
    cooldowns = tuple(_duration("cooldowns", value) for value in raw["cooldowns"])
    if len(set(cooldowns)) != len(cooldowns) or any(value <= zero for value in cooldowns):
        raise ValueError("cooldowns must be positive and different")

    threshold = raw["threshold"]
    if isinstance(threshold, bool) or not (math.isfinite(threshold) and threshold >= 0):
        raise ValueError(f"threshold must be finite and >= 0, got {threshold!r}")
    if type(raw["seed"]) is not int or raw["seed"] < 0:
        raise ValueError(f"seed must be a non-negative integer, got {raw['seed']!r}")
    if type(raw["random_repeats"]) is not int or raw["random_repeats"] < 1:
        raise ValueError("random_repeats must be a positive integer")
    if raw["missions"].keys() != TEST_START.keys():
        raise ValueError(f"missions must be {sorted(TEST_START)}")
    missions = {name: _mission(name, value) for name, value in raw["missions"].items()}
    if not raw["invented"]:
        wrong = [key for key, value in CHOSEN.items() if raw[key] != value]
        starts = {pd.Timestamp(value["history_start"]) for value in raw["missions"].values()}
        if wrong or starts != {HISTORY_START}:
            raise ValueError(f"The real test only accepts the chosen values: {wrong or starts}")
    changed = {"cooldowns": cooldowns, "threshold": float(threshold), "missions": missions}
    return FrozenProtocol(**raw | durations | changed)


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


def committed_protocol(path: Path | str) -> tuple[Path, str, bytes]:
    """Return the repository, HEAD and the protocol exactly as committed there."""
    file_path = Path(path).resolve()
    if not file_path.is_file():
        raise FileNotFoundError(f"Frozen protocol not found: {path}")
    pkg_file = Path(__file__).resolve()
    pkg_root = Path(git(["rev-parse", "--show-toplevel"], pkg_file.parent)).resolve()
    if not pkg_file.is_relative_to(pkg_root / "src"):
        raise RuntimeError(f"Package is not running from {pkg_root / 'src'}: {pkg_file}")
    root = Path(git(["rev-parse", "--show-toplevel"], file_path.parent)).resolve()
    if root != pkg_root:
        raise RuntimeError(f"Protocol file is outside the running repository: {file_path}")
    rel = file_path.relative_to(root).as_posix()
    commit = git(["rev-parse", "--verify", "HEAD"], root)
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


def require_clean(root: Path, path: Path | str, commit: str) -> None:
    """Require that the protocol and the code match the commit."""
    rel = Path(path).resolve().relative_to(root).as_posix()
    for protected in PROTECTED_PATHS:
        if git(["cat-file", "-t", f"{commit}:{protected}"], root) not in ("blob", "tree"):
            raise RuntimeError(f"Protected path is missing from HEAD: {protected}")
    status = git(
        ["status", "--porcelain=v1", "--ignored=matching", "-uall", "--", rel, *PROTECTED_PATHS],
        root,
    )
    dirty = "\n".join(line for line in status.splitlines() if not _is_allowed_ignored(line))
    if dirty:
        raise RuntimeError(f"Uncommitted changes in protocol or protected files:\n{dirty}")
    if git(["rev-parse", "HEAD"], root) != commit:
        raise RuntimeError("HEAD changed while checking the frozen protocol")


def claims_folder(root: Path) -> Path:
    """Return the folder of claims, shared by every worktree of this clone."""
    return Path(git(["rev-parse", "--path-format=absolute", "--git-common-dir"], root), "test-runs")


@contextmanager
def study_lock(folder: Path) -> Iterator[None]:
    """Allow one process at a time. The lock disappears if the process dies."""
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "final.lock", timeout=0, isolation_level=None)) as lock:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            raise RuntimeError("Another final test may be running") from error
        yield


def read_claim(folder: Path) -> dict[str, Any] | None:
    """Return the only claim of the study, if any."""
    path = folder / "final.json"
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else None


def save_claim(folder: Path, claim: dict[str, Any]) -> None:
    """Replace the claim with a complete file, never a partial one."""
    with NamedTemporaryFile("w", encoding="utf8", dir=folder, delete=False) as file:
        json.dump(claim, file, indent=2)
        file.flush()
        os.fsync(file.fileno())
    Path(file.name).replace(folder / "final.json")


def open_claim(
    folder: Path, plan: dict[str, Any], *, correction: str | None = None
) -> dict[str, Any]:
    """Claim the only run of the study, continue an interrupted one or register a correction.

    `plan` says what will run: commit, protocol hash, output and what SMED may read. The same
    plan can continue until it is published. A different one needs a new commit, a new output
    and a written reason, and the earlier claim is kept.
    """
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    old = read_claim(folder)
    if old is not None and all(old[key] == value for key, value in plan.items()):
        if old["state"] == "published":
            raise RuntimeError("The final test already ran and its result is published")
        claim = old | {"started_at_utc": [*old["started_at_utc"], now]}
    else:
        reason = (correction or "").strip()
        if old is None and reason:
            raise RuntimeError("There is no earlier run to correct")
        if old is not None:
            if not reason:
                raise RuntimeError("The final test was already claimed by a different run")
            if old["commit"] == plan["commit"] or old["out"] == plan["out"]:
                raise RuntimeError("A correction needs a new commit and a new output folder")
            number = len(list(folder.glob("final.run-*.json"))) + 1
            # Keep a copy first: a crash here must not leave the study without its claim.
            with (folder / f"final.run-{number}.json").open("x", encoding="utf8") as file:
                json.dump(old, file, indent=2)
        claim = plan | {"state": "started", "correction": reason, "started_at_utc": [now]}
    save_claim(folder, claim)
    return claim
