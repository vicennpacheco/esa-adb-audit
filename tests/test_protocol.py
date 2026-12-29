import errno
import hashlib
import json
import subprocess
from dataclasses import FrozenInstanceError
from pathlib import Path

import pandas as pd
import pytest

from esa_audit import protocol as protocol_mod
from esa_audit.manifest import TEST_START
from esa_audit.protocol import (
    FrozenProtocol,
    authorize_run,
    check_period,
    claim_run,
    load_frozen,
    require_frozen,
)

VALID_PROTOCOL = {
    "runs": [
        {"mission": "mission1", "subset": "full", "detector": "global_std"},
        {"mission": "mission2", "subset": "full", "detector": "smed"},
    ],
    "gap": "1h",
    "wait": "15min",
    "max_duration": "6h",
    "window": "1h",
    "reference": "24h",
    "threshold": 0.35,
    "contrast": True,
    "descriptor": "combined",
    "seed": 42,
    "random_repeats": 1000,
}


def write_protocol(path: Path, data: dict[str, object] | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(VALID_PROTOCOL if data is None else data, indent=2) + "\n", "utf-8")
    return path


def run_git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return res.stdout.strip()


def init_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, commit: bool = True
) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    run_git(repo, "init")
    run_git(repo, "config", "user.name", "Test User")
    run_git(repo, "config", "user.email", "test@example.com")

    for rel, body in (
        ("src/esa_audit/module.py", "VALUE = 1\n"),
        ("tools/smed/run_smed.py", "SMED = 1\n"),
        ("pyproject.toml", '[project]\nname = "esa-audit"\n'),
        ("uv.lock", "version = 1\n"),
    ):
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    protocol_path = write_protocol(repo / "protocol/frozen.json")
    monkeypatch.setattr(protocol_mod, "__file__", str(repo / "src/esa_audit/protocol.py"))

    if commit:
        run_git(repo, "add", "src", "tools", "pyproject.toml", "uv.lock", "protocol/frozen.json")
        run_git(repo, "commit", "-m", "Freeze protocol")
    return repo, protocol_path


def test_load_frozen_parses_shared_protocol_and_is_immutable(tmp_path: Path):
    protocol = load_frozen(write_protocol(tmp_path / "protocol/frozen.json"))

    assert protocol == FrozenProtocol(
        runs=(("mission1", "full", "global_std"), ("mission2", "full", "smed")),
        gap=pd.Timedelta("1h"),
        wait=pd.Timedelta("15min"),
        max_duration=pd.Timedelta("6h"),
        window=pd.Timedelta("1h"),
        reference=pd.Timedelta("24h"),
        threshold=0.35,
        contrast=True,
        descriptor="combined",
        seed=42,
        random_repeats=1000,
    )
    with pytest.raises(FrozenInstanceError):
        protocol.threshold = 0.99  # type: ignore[misc]


def test_load_frozen_rejects_missing_extra_and_bad_runs(tmp_path: Path):
    missing = {k: v for k, v in VALID_PROTOCOL.items() if k != "seed"}
    with pytest.raises(ValueError, match="Expected keys"):
        load_frozen(write_protocol(tmp_path / "missing.json", missing))

    with pytest.raises(ValueError, match="Expected keys"):
        load_frozen(write_protocol(tmp_path / "extra.json", {**VALID_PROTOCOL, "extra": 1}))

    bad_run = {**VALID_PROTOCOL, "runs": [{"mission": "mission1", "subset": "full"}]}
    with pytest.raises(ValueError, match="runs"):
        load_frozen(write_protocol(tmp_path / "bad_run.json", bad_run))

    dup_run = {**VALID_PROTOCOL, "runs": [VALID_PROTOCOL["runs"][0], VALID_PROTOCOL["runs"][0]]}
    with pytest.raises(ValueError, match="duplicate"):
        load_frozen(write_protocol(tmp_path / "dup_run.json", dup_run))


@pytest.mark.parametrize(
    "overrides",
    [
        {"runs": []},
        {"runs": [{"mission": "mission1", "subset": "full", "detector": "../evil"}]},
        {"gap": 60},
        {"gap": "100"},
        {"gap": "NaT"},
        {"wait": "2h", "max_duration": "2h"},
        {"wait": "0s"},
        {"window": "0s"},
        {"threshold": -0.1},
        {"threshold": float("nan")},
        {"threshold": float("inf")},
        {"threshold": True},
        {"contrast": "false"},
        {"descriptor": "unknown"},
        {"seed": True},
        {"random_repeats": 0},
    ],
)
def test_load_frozen_rejects_silent_bad_values(tmp_path: Path, overrides: dict[str, object]):
    path = write_protocol(tmp_path / "bad.json", {**VALID_PROTOCOL, **overrides})
    with pytest.raises((TypeError, ValueError)):
        load_frozen(path)


def test_require_frozen_accepts_committed_clean_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo, protocol_path = init_repo(tmp_path, monkeypatch)
    (repo / "notes.txt").write_text("unrelated\n", encoding="utf-8")
    assert require_frozen(protocol_path) == run_git(repo, "rev-parse", "HEAD")


def test_require_frozen_rejects_uncommitted_ignored_or_modified_protocol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    with pytest.raises(RuntimeError):
        require_frozen(write_protocol(tmp_path / "outside.json"))

    # Untracked, staged without commit, and gitignored files are not in HEAD.
    repo, protocol_path = init_repo(tmp_path / "uncommitted", monkeypatch, commit=False)
    with pytest.raises(RuntimeError):
        require_frozen(protocol_path)
    (repo / ".gitignore").write_text("protocol/\n", encoding="utf-8")
    run_git(repo, "add", "src", "tools", "pyproject.toml", "uv.lock", ".gitignore")
    run_git(repo, "commit", "-m", "Commit code without protocol")
    with pytest.raises(RuntimeError):
        require_frozen(protocol_path)
    run_git(repo, "add", "-f", "protocol/frozen.json")
    with pytest.raises(RuntimeError):
        require_frozen(protocol_path)

    # Unstaged edit, staged edit, or removal from index are all rejected.
    repo2, protocol_path2 = init_repo(tmp_path / "modified", monkeypatch)
    write_protocol(protocol_path2, {**VALID_PROTOCOL, "threshold": 0.9})
    with pytest.raises(RuntimeError, match="Uncommitted"):
        require_frozen(protocol_path2)
    run_git(repo2, "add", "protocol/frozen.json")
    with pytest.raises(RuntimeError, match="Uncommitted"):
        require_frozen(protocol_path2)
    run_git(repo2, "rm", "--cached", "protocol/frozen.json")
    with pytest.raises(RuntimeError, match="Uncommitted"):
        require_frozen(protocol_path2)


@pytest.mark.parametrize(
    "relative_path",
    [
        "src/esa_audit/module.py",
        "src/esa_audit/untracked.py",
        "tools/smed/run_smed.py",
        "tools/tspulse/extra.py",
        "pyproject.toml",
        "uv.lock",
    ],
)
def test_require_frozen_rejects_dirty_protected_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, relative_path: str
):
    repo, protocol_path = init_repo(tmp_path, monkeypatch)
    target = repo / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("CHANGED = True\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Uncommitted"):
        require_frozen(protocol_path)


def test_require_frozen_rejects_non_git_package_and_missing_protected_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo, protocol_path = init_repo(tmp_path, monkeypatch)

    # Package outside any Git repository must be rejected.
    outside_pkg = tmp_path / "site_packages" / "esa_audit"
    outside_pkg.mkdir(parents=True)
    monkeypatch.setattr(protocol_mod, "__file__", str(outside_pkg / "protocol.py"))
    with pytest.raises(RuntimeError):
        require_frozen(protocol_path)

    # Package installed inside .venv within the repo (outside src/) must be rejected.
    venv_pkg = repo / ".venv" / "site-packages" / "esa_audit"
    venv_pkg.mkdir(parents=True)
    monkeypatch.setattr(protocol_mod, "__file__", str(venv_pkg / "protocol.py"))
    with pytest.raises(RuntimeError):
        require_frozen(protocol_path)

    # Missing any PROTECTED_PATHS entry in HEAD must be rejected even in the same repo.
    monkeypatch.setattr(protocol_mod, "__file__", str(repo / "src/esa_audit/protocol.py"))
    run_git(repo, "rm", "uv.lock")
    run_git(repo, "commit", "-m", "Remove uv.lock")
    with pytest.raises(RuntimeError):
        require_frozen(protocol_path)


def test_require_frozen_rejects_gitignored_code_but_allows_standard_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo, protocol_path = init_repo(tmp_path, monkeypatch)
    (repo / ".gitignore").write_text(
        "__pycache__/\n.venv/\n.pytest_cache/\nsrc/esa_audit/secret.py\ntools/smed/extra.py\n",
        encoding="utf-8",
    )
    run_git(repo, "add", ".gitignore")
    run_git(repo, "commit", "-m", "Add gitignore")

    # Runtime caches inside src/ and tools/<tool>/ stay allowed.
    for cache_file in (
        "src/esa_audit/__pycache__/module.cpython-312.pyc",
        "tools/smed/.venv/pyvenv.cfg",
        "tools/smed/.pytest_cache/README.md",
    ):
        target = repo / cache_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("cache\n", encoding="utf-8")
    assert require_frozen(protocol_path) == run_git(repo, "rev-parse", "HEAD")

    # Gitignored Python files under src/ or tools/ must be rejected.
    for hidden in ("src/esa_audit/secret.py", "tools/smed/extra.py"):
        target = repo / hidden
        target.write_text("HIDDEN = True\n", encoding="utf-8")
        with pytest.raises(RuntimeError, match="Uncommitted"):
            require_frozen(protocol_path)
        target.unlink()


def test_claim_run_derives_name_rejects_duplicate_and_preserves_retries(tmp_path: Path):
    claims_dir = tmp_path / "claims"
    first = claim_run(claims_dir, "mission1", "full", "global_std", "hash1", "commit1")
    assert first == claims_dir / "mission1-full-global_std.json"

    with pytest.raises(FileExistsError):
        claim_run(claims_dir, "mission1", "full", "global_std", "hash1", "commit1")
    with pytest.raises(ValueError, match="retry_reason"):
        claim_run(claims_dir, "mission1", "full", "global_std", "h", "c", retry_reason="  ")
    with pytest.raises(FileNotFoundError):
        claim_run(claims_dir, "mission2", "full", "smed", "h", "c", retry_reason="No prior")

    first_text = first.read_text(encoding="utf-8")
    second = claim_run(
        claims_dir, "mission1", "full", "global_std", "hash1", "commit2", retry_reason="OOM"
    )
    third = claim_run(
        claims_dir, "mission1", "full", "global_std", "hash1", "commit3", retry_reason="Bugfix"
    )

    assert second == claims_dir / "mission1-full-global_std.attempt-2.json"
    assert third == claims_dir / "mission1-full-global_std.attempt-3.json"
    assert first.read_text(encoding="utf-8") == first_text
    assert json.loads(second.read_text(encoding="utf-8"))["attempt"] == 2
    assert json.loads(third.read_text(encoding="utf-8"))["retry_reason"] == "Bugfix"


def test_full_disk_does_not_publish_an_empty_claim_or_damage_an_earlier_one(tmp_path, monkeypatch):
    args = (tmp_path, "mission1", "full", "smed", "hash", "commit")
    first = claim_run(*args)
    original = first.read_bytes()

    def full_disk(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(json, "dumps", full_disk)
        with pytest.raises(OSError, match="No space.*retry"):
            claim_run(*args, retry_reason="Failed measurement")
    assert first.read_bytes() == original
    assert claim_run(*args, retry_reason="Failed measurement") == first.with_suffix(
        ".attempt-2.json"
    )


def authorize_mission1(path):
    return authorize_run(
        start=TEST_START["mission1"],
        end=TEST_START["mission1"],
        mission="mission1",
        subset="full",
        detector="global_std",
        frozen_path=path,
    )


def test_negative_seed_never_claims_an_attempt(tmp_path, monkeypatch):
    repo, path = init_repo(tmp_path, monkeypatch)
    write_protocol(path, VALID_PROTOCOL | {"seed": -1})
    run_git(repo, "commit", "-am", "Invalid seed")
    with pytest.raises(ValueError, match="seed"):
        authorize_mission1(path)
    assert not (repo / ".git/test-runs").exists()


@pytest.mark.parametrize("autocrlf", ["true", "false"])
def test_authorization_hashes_the_committed_bytes_with_one_read(tmp_path, monkeypatch, autocrlf):
    repo, path = init_repo(tmp_path, monkeypatch, commit=False)
    run_git(repo, "config", "core.autocrlf", autocrlf)
    path.write_bytes(json.dumps(VALID_PROTOCOL, indent=2).replace("\n", "\r\n").encode())
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-m", "Freeze protocol")
    blob = subprocess.check_output(["git", "show", "HEAD:protocol/frozen.json"], cwd=repo)
    opened = []
    original = Path.open

    def track(file, *args, **kwargs):
        if file == path:
            opened.append(file)
        return original(file, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track)
    result = authorize_mission1(path)
    assert result.protocol_hash == hashlib.sha256(blob).hexdigest()
    assert opened == [path]


def test_restoring_the_file_after_reading_cannot_authorize_other_bytes(tmp_path, monkeypatch):
    repo, path = init_repo(tmp_path, monkeypatch)
    original = path.read_bytes()
    write_protocol(path, VALID_PROTOCOL | {"threshold": 0.8})
    loads = json.loads

    def restore(contents):
        path.write_bytes(original)
        return loads(contents)

    monkeypatch.setattr(json, "loads", restore)
    with pytest.raises(RuntimeError, match="committed"):
        authorize_mission1(path)
    assert not (repo / ".git/test-runs").exists()


@pytest.mark.parametrize("mission", list(TEST_START))
def test_check_period_boundary(tmp_path: Path, mission: str):
    cutoff = TEST_START[mission]
    train_start = cutoff - pd.Timedelta("30D")
    frozen = load_frozen(write_protocol(tmp_path / "frozen.json"))

    assert check_period(train_start, cutoff - pd.Timedelta("1us"), mission, None) is False
    with pytest.raises(ValueError, match="touches"):
        check_period(train_start, cutoff, mission, None)
    assert check_period(train_start, cutoff, mission, frozen) is True


def test_check_period_rejects_invalid_dates_and_unlisted_mission(tmp_path: Path):
    m2_only = load_frozen(
        write_protocol(
            tmp_path / "m2.json",
            {
                **VALID_PROTOCOL,
                "runs": [{"mission": "mission2", "subset": "full", "detector": "smed"}],
            },
        )
    )
    with pytest.raises(ValueError, match="touches"):
        check_period(pd.Timestamp("2007-01-01"), pd.Timestamp("2007-02-01"), "mission1", m2_only)
    with pytest.raises(ValueError, match="start <= end"):
        check_period(pd.Timestamp("2008-01-01"), pd.Timestamp("2006-01-01"), "mission1", None)
    with pytest.raises(ValueError, match="non-NaT"):
        check_period(pd.Timestamp("2006-01-01"), pd.NaT, "mission1", None)
    with pytest.raises(ValueError, match="timezone-naive"):
        check_period(
            pd.Timestamp("2006-01-01"), pd.Timestamp("2006-02-01", tz="UTC"), "mission1", None
        )


def test_authorize_run_allows_training_and_blocks_unlisted_or_dirty_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo, protocol_path = init_repo(tmp_path, monkeypatch)
    claims_dir = repo / ".git/test-runs"

    # Training runs do not require a clean repo or frozen protocol.
    (repo / "src/esa_audit/module.py").write_text("DIRTY = True\n", encoding="utf-8")
    assert (
        authorize_run(
            start=pd.Timestamp("2006-01-01"),
            end=pd.Timestamp("2006-12-31 23:59:59"),
            mission="mission1",
            subset="light",
            detector="global_std",
        )
        is None
    )

    # Unlisted run and dirty repo both fail before creating any claim record.
    with pytest.raises(ValueError, match="not listed"):
        authorize_run(
            start=pd.Timestamp("2007-01-01"),
            end=pd.Timestamp("2007-06-01"),
            mission="mission1",
            subset="light",
            detector="global_std",
            frozen_path=protocol_path,
        )
    with pytest.raises(RuntimeError, match="Uncommitted"):
        authorize_run(
            start=pd.Timestamp("2007-01-01"),
            end=pd.Timestamp("2007-06-01"),
            mission="mission1",
            subset="full",
            detector="global_std",
            frozen_path=protocol_path,
        )
    assert not claims_dir.exists()


def test_authorize_run_blocks_rerun_after_threshold_change_commit_without_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo, protocol_path = init_repo(tmp_path, monkeypatch)
    first_commit = run_git(repo, "rev-parse", "HEAD")
    claims_dir = repo / ".git/test-runs"

    first = authorize_run(
        start=pd.Timestamp("2007-01-01"),
        end=pd.Timestamp("2007-06-01"),
        mission="mission1",
        subset="full",
        detector="global_std",
        frozen_path=protocol_path,
    )
    assert first is not None
    assert first.claim_path == claims_dir / "mission1-full-global_std.json"

    # A different planned run from the same protocol gets its own claim file.
    other = authorize_run(
        start=pd.Timestamp("2001-10-01"),
        end=pd.Timestamp("2001-12-01"),
        mission="mission2",
        subset="full",
        detector="smed",
        frozen_path=protocol_path,
    )
    assert other is not None
    assert other.claim_path == claims_dir / "mission2-full-smed.json"

    # Editing threshold and committing still cannot repeat the test without retry_reason.
    write_protocol(protocol_path, {**VALID_PROTOCOL, "threshold": 0.5})
    run_git(repo, "add", "protocol/frozen.json")
    run_git(repo, "commit", "-m", "Adjust threshold")
    second_commit = run_git(repo, "rev-parse", "HEAD")

    with pytest.raises(FileExistsError):
        authorize_run(
            start=pd.Timestamp("2007-01-01"),
            end=pd.Timestamp("2007-06-01"),
            mission="mission1",
            subset="full",
            detector="global_std",
            frozen_path=protocol_path,
        )

    retry = authorize_run(
        start=pd.Timestamp("2007-01-01"),
        end=pd.Timestamp("2007-06-01"),
        mission="mission1",
        subset="full",
        detector="global_std",
        frozen_path=protocol_path,
        retry_reason="Fixed bug after failed test run",
    )
    assert retry is not None
    assert retry.commit == second_commit
    assert retry.claim_path == claims_dir / "mission1-full-global_std.attempt-2.json"
    first_rec = json.loads(first.claim_path.read_text(encoding="utf-8"))
    retry_rec = json.loads(retry.claim_path.read_text(encoding="utf-8"))
    assert first_rec["commit"] == first_commit
    assert retry_rec["commit"] == second_commit
    assert first_rec["protocol_hash"] != retry_rec["protocol_hash"]


@pytest.mark.parametrize("linked_worktree", [False, True], ids=["subdirectory", "worktree"])
def test_authorize_run_shares_claim_across_working_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, linked_worktree: bool
):
    repo, protocol_path = init_repo(tmp_path, monkeypatch)
    monkeypatch.chdir(repo)

    def authorize(reason: str | None = None):
        return authorize_run(
            start=TEST_START["mission1"],
            end=TEST_START["mission1"],
            mission="mission1",
            subset="full",
            detector="global_std",
            frozen_path=protocol_path,
            retry_reason=reason,
        )

    first = authorize()
    assert first is not None
    original = first.claim_path.read_bytes()
    if linked_worktree:
        other = tmp_path / "linked"
        run_git(repo, "worktree", "add", "--detach", str(other))
        monkeypatch.setattr(protocol_mod, "__file__", str(other / "src/esa_audit/protocol.py"))
        protocol_path = other / "protocol/frozen.json"
        monkeypatch.chdir(other)
    else:
        monkeypatch.chdir(repo / "protocol")

    with pytest.raises(FileExistsError):
        authorize()
    retry = authorize("Fixed bug")
    assert retry is not None
    assert retry.claim_path == first.claim_path.with_suffix(".attempt-2.json")
    record = json.loads(retry.claim_path.read_bytes())
    assert record["attempt"] == 2
    assert record["retry_reason"] == "Fixed bug"
    assert first.claim_path.read_bytes() == original
