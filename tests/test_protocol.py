import json
import subprocess
from dataclasses import FrozenInstanceError
from pathlib import Path

import pandas as pd
import pytest

from esa_audit.manifest import TEST_START
from esa_audit.protocol import (
    FrozenProtocol,
    authorize_run,
    check_period,
    claim_run,
    hash_protocol,
    load_frozen,
    require_frozen,
)

VALID_PROTOCOL = {
    "mission": "mission1",
    "subset": "full",
    "detector": "global_std",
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
    payload = VALID_PROTOCOL if data is None else data
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return result.stdout.strip()


def init_repo(
    tmp_path: Path, *, commit: bool = True, protocol_data: dict[str, object] | None = None
) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    repo.mkdir()
    run_git(repo, "init")
    run_git(repo, "config", "user.name", "Test User")
    run_git(repo, "config", "user.email", "test@example.com")

    (repo / "src" / "esa_audit").mkdir(parents=True)
    (repo / "src" / "esa_audit" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text('[project]\nname = "esa-audit"\n', encoding="utf-8")
    (repo / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    protocol_path = write_protocol(repo / "protocol" / "frozen.json", protocol_data)

    if commit:
        run_git(repo, "add", "src", "pyproject.toml", "uv.lock", "protocol/frozen.json")
        run_git(repo, "commit", "-m", "Freeze protocol")
    return repo, protocol_path


def test_load_frozen_parses_all_fields_and_is_immutable(tmp_path: Path):
    path = write_protocol(tmp_path / "protocol" / "frozen.json")
    protocol = load_frozen(path)

    assert protocol == FrozenProtocol(
        mission="mission1",
        subset="full",
        detector="global_std",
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


def test_load_frozen_allows_zero_gap_and_zero_wait(tmp_path: Path):
    data = {**VALID_PROTOCOL, "gap": "0s", "wait": "0s", "threshold": 0}
    protocol = load_frozen(write_protocol(tmp_path / "frozen.json", data))
    assert protocol.gap == pd.Timedelta(0)
    assert protocol.wait == pd.Timedelta(0)
    assert protocol.threshold == 0.0


def test_load_frozen_rejects_missing_or_extra_keys(tmp_path: Path):
    missing = dict(VALID_PROTOCOL)
    del missing["seed"]
    with pytest.raises(ValueError, match="Missing"):
        load_frozen(write_protocol(tmp_path / "missing.json", missing))

    extra = {**VALID_PROTOCOL, "notes": "adjusted later"}
    with pytest.raises(ValueError, match="Unexpected"):
        load_frozen(write_protocol(tmp_path / "extra.json", extra))


def test_load_frozen_rejects_duplicate_keys_and_non_object(tmp_path: Path):
    dup = tmp_path / "dup.json"
    body = json.dumps(VALID_PROTOCOL)[:-1] + ', "threshold": 0.9}'
    dup.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        load_frozen(dup)

    array = tmp_path / "array.json"
    array.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(TypeError, match="JSON object"):
        load_frozen(array)


@pytest.mark.parametrize(
    "overrides",
    [
        {"mission": "mission3"},
        {"mission": "Mission1"},
        {"subset": "partial"},
        {"detector": ""},
        {"detector": " global_std "},
        {"descriptor": "unknown"},
        {"gap": 60},
        {"gap": "100"},
        {"gap": "NaT"},
        {"gap": "-1h"},
        {"wait": "-5min"},
        {"wait": "2h", "max_duration": "2h"},
        {"window": "0s"},
        {"reference": "0s"},
        {"threshold": -0.1},
        {"threshold": float("nan")},
        {"threshold": float("inf")},
        {"threshold": True},
        {"contrast": "true"},
        {"contrast": 1},
        {"seed": True},
        {"seed": 1.5},
        {"random_repeats": 0},
        {"random_repeats": -10},
        {"random_repeats": True},
    ],
)
def test_load_frozen_rejects_invalid_values(tmp_path: Path, overrides: dict[str, object]):
    path = write_protocol(tmp_path / "bad.json", {**VALID_PROTOCOL, **overrides})
    with pytest.raises((TypeError, ValueError)):
        load_frozen(path)


def test_hash_protocol_ignores_line_ending_differences(tmp_path: Path):
    lf = tmp_path / "lf.json"
    crlf = tmp_path / "crlf.json"
    text = json.dumps(VALID_PROTOCOL, indent=2) + "\n"
    lf.write_bytes(text.encode("utf-8"))
    crlf.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    assert hash_protocol(lf) == hash_protocol(crlf)


def test_require_frozen_accepts_committed_clean_repo_and_ignores_unrelated_files(tmp_path: Path):
    repo, protocol_path = init_repo(tmp_path)
    expected_commit = run_git(repo, "rev-parse", "HEAD")

    # Output directories or notes outside src/pyproject.toml/uv.lock do not block the run.
    (repo / "notes.txt").write_text("scratch\n", encoding="utf-8")

    assert require_frozen(protocol_path) == expected_commit


def test_require_frozen_rejects_missing_or_non_git_file(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        require_frozen(tmp_path / "missing.json")

    outside = write_protocol(tmp_path / "frozen.json")
    with pytest.raises(RuntimeError, match="Git repository"):
        require_frozen(outside)


def test_require_frozen_rejects_uncommitted_protocol_file(tmp_path: Path):
    repo, protocol_path = init_repo(tmp_path, commit=False)
    # Repo with no commits yet
    with pytest.raises(RuntimeError, match="no commits"):
        require_frozen(protocol_path)

    # Commit code only, leave protocol file untracked
    run_git(repo, "add", "src", "pyproject.toml", "uv.lock")
    run_git(repo, "commit", "-m", "Add code only")
    with pytest.raises(RuntimeError, match="not committed"):
        require_frozen(protocol_path)

    # Stage protocol file without committing
    run_git(repo, "add", "protocol/frozen.json")
    with pytest.raises(RuntimeError, match="not committed"):
        require_frozen(protocol_path)


def test_require_frozen_rejects_gitignored_uncommitted_protocol_file(tmp_path: Path):
    repo, protocol_path = init_repo(tmp_path, commit=False)
    (repo / ".gitignore").write_text("protocol/\n", encoding="utf-8")
    run_git(repo, "add", "src", "pyproject.toml", "uv.lock", ".gitignore")
    run_git(repo, "commit", "-m", "Ignore protocol dir")

    with pytest.raises(RuntimeError, match="not committed"):
        require_frozen(protocol_path)


def test_require_frozen_rejects_modified_protocol_file(tmp_path: Path):
    repo, protocol_path = init_repo(tmp_path)
    write_protocol(protocol_path, {**VALID_PROTOCOL, "threshold": 0.9})

    with pytest.raises(RuntimeError, match="uncommitted changes"):
        require_frozen(protocol_path)

    # Staging the modification still fails until committed.
    run_git(repo, "add", "protocol/frozen.json")
    with pytest.raises(RuntimeError, match="uncommitted changes"):
        require_frozen(protocol_path)

    # Removing from the index while leaving the file on disk still fails.
    run_git(repo, "rm", "--cached", "protocol/frozen.json")
    with pytest.raises(RuntimeError, match="uncommitted changes"):
        require_frozen(protocol_path)


@pytest.mark.parametrize(
    ("relative_path", "content"),
    [
        ("src/esa_audit/module.py", "VALUE = 2\n"),
        ("src/esa_audit/untracked.py", "EXTRA = True\n"),
        ("pyproject.toml", '[project]\nname = "changed"\n'),
        ("uv.lock", "version = 2\n"),
    ],
    ids=["modified_src", "untracked_src", "modified_pyproject", "modified_uv_lock"],
)
def test_require_frozen_rejects_dirty_code_or_dependencies(
    tmp_path: Path, relative_path: str, content: str
):
    repo, protocol_path = init_repo(tmp_path)
    (repo / relative_path).write_text(content, encoding="utf-8")

    with pytest.raises(RuntimeError, match="protected"):
        require_frozen(protocol_path)


def test_claim_run_creates_record_once_and_rejects_duplicate(tmp_path: Path):
    results_dir = tmp_path / "results"
    first = claim_run(results_dir, "m1_full_global_std", "abc123", "deadbeef")

    assert first == results_dir / "m1_full_global_std.json"
    record = json.loads(first.read_text(encoding="utf-8"))
    assert record["run_name"] == "m1_full_global_std"
    assert record["attempt"] == 1
    assert record["protocol_hash"] == "abc123"
    assert record["commit"] == "deadbeef"
    assert record["retry_reason"] is None
    assert record["started_at_utc"].endswith("Z")

    with pytest.raises(FileExistsError, match="already claimed"):
        claim_run(results_dir, "m1_full_global_std", "abc123", "deadbeef")

    # Original claim remains unchanged.
    assert json.loads(first.read_text(encoding="utf-8")) == record


def test_claim_run_retry_creates_numbered_records_and_preserves_history(tmp_path: Path):
    results_dir = tmp_path / "results"
    first = claim_run(results_dir, "m1_full", "hash1", "commit1")
    first_content = first.read_text(encoding="utf-8")

    second = claim_run(
        results_dir,
        "m1_full",
        "hash1",
        "commit2",
        retry_reason="Out of memory while reading channel_42",
    )
    third = claim_run(
        results_dir,
        "m1_full",
        "hash1",
        "commit3",
        retry_reason="Fixed chunk size bug",
    )

    assert second == results_dir / "m1_full.attempt-2.json"
    assert third == results_dir / "m1_full.attempt-3.json"
    assert first.read_text(encoding="utf-8") == first_content

    second_data = json.loads(second.read_text(encoding="utf-8"))
    third_data = json.loads(third.read_text(encoding="utf-8"))
    assert second_data["attempt"] == 2
    assert second_data["commit"] == "commit2"
    assert second_data["retry_reason"] == "Out of memory while reading channel_42"
    assert third_data["attempt"] == 3
    assert third_data["commit"] == "commit3"
    assert third_data["retry_reason"] == "Fixed chunk size bug"


def test_claim_run_rejects_invalid_retry_or_run_name(tmp_path: Path):
    results_dir = tmp_path / "results"

    with pytest.raises(FileNotFoundError, match="initial run"):
        claim_run(results_dir, "missing_run", "hash1", "commit1", retry_reason="No prior run")

    claim_run(results_dir, "m1_full", "hash1", "commit1")
    with pytest.raises(ValueError, match="retry_reason"):
        claim_run(results_dir, "m1_full", "hash1", "commit1", retry_reason="   ")

    for bad_name in ("", "../escape", "dir/run", "bad:name"):
        with pytest.raises(ValueError, match="run_name"):
            claim_run(results_dir, bad_name, "hash1", "commit1")

    with pytest.raises(ValueError, match="results_dir"):
        claim_run("   ", "valid_run", "hash1", "commit1")

    with pytest.raises(ValueError, match="protocol_hash"):
        claim_run(results_dir, "valid_run", "  ", "commit1")

    with pytest.raises(ValueError, match="commit"):
        claim_run(results_dir, "valid_run", "hash1", "")


@pytest.mark.parametrize("mission", list(TEST_START))
def test_check_period_boundary_behavior(tmp_path: Path, mission: str):
    cutoff = TEST_START[mission]
    just_before = cutoff - pd.Timedelta("1us")
    train_start = cutoff - pd.Timedelta("30D")
    frozen = load_frozen(
        write_protocol(tmp_path / "frozen.json", {**VALID_PROTOCOL, "mission": mission})
    )

    # Strictly before test start: no frozen protocol needed.
    assert check_period(train_start, just_before, mission, None) is False

    # Touching test right on the boundary (inclusive endpoint == TEST_START): requires frozen.
    with pytest.raises(ValueError, match="touches"):
        check_period(train_start, cutoff, mission, None)
    with pytest.raises(ValueError, match="touches"):
        check_period(cutoff, cutoff, mission, None)

    assert check_period(train_start, cutoff, mission, frozen) is True
    assert check_period(cutoff, cutoff + pd.Timedelta("10D"), mission, frozen) is True


def test_check_period_rejects_mismatched_mission_and_invalid_inputs(tmp_path: Path):
    m2_frozen = load_frozen(
        write_protocol(tmp_path / "m2.json", {**VALID_PROTOCOL, "mission": "mission2"})
    )
    with pytest.raises(ValueError, match="mission2"):
        check_period("2007-01-01", "2007-02-01", "mission1", m2_frozen)

    with pytest.raises(ValueError, match="Unknown mission"):
        check_period("2006-01-01", "2006-02-01", "mission3", None)

    with pytest.raises(ValueError, match="start <= end"):
        check_period("2008-01-01", "2006-01-01", "mission1", None)

    with pytest.raises(ValueError, match="NaT"):
        check_period("2006-01-01", pd.NaT, "mission1", None)

    with pytest.raises(ValueError, match="timezone-naive"):
        check_period("2006-01-01", pd.Timestamp("2006-02-01", tz="UTC"), "mission1", None)

    with pytest.raises(TypeError, match="FrozenProtocol"):
        check_period("2007-01-01", "2007-02-01", "mission1", True)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="timestamp"):
        check_period("2006-01-01", 0, "mission1", None)  # type: ignore[arg-type]


def test_authorize_run_allows_training_without_git_or_claim(tmp_path: Path):
    repo, _ = init_repo(tmp_path)
    (repo / "src" / "esa_audit" / "module.py").write_text("DIRTY = True\n", encoding="utf-8")

    auth = authorize_run(start="2006-01-01", end="2006-12-31 23:59:59", mission="mission1")
    assert auth.touches_test is False
    assert auth.protocol is None
    assert auth.commit is None
    assert auth.claim_path is None


def test_authorize_run_blocks_test_before_claiming_when_checks_fail(tmp_path: Path):
    repo, protocol_path = init_repo(tmp_path)
    results_dir = tmp_path / "results"

    # Missing frozen_path at exact boundary.
    with pytest.raises(ValueError, match="frozen protocol"):
        authorize_run(
            start="2006-06-01",
            end="2007-01-01",
            mission="mission1",
            results_dir=results_dir,
            run_name="m1_test",
        )

    # Missing results_dir or run_name on test period fails cleanly.
    with pytest.raises(ValueError, match="results_dir"):
        authorize_run(
            start="2007-01-01",
            end="2007-06-01",
            mission="mission1",
            frozen_path=protocol_path,
        )

    # Dirty src/ fails without burning the claim file.
    (repo / "src" / "esa_audit" / "module.py").write_text("CHANGED = True\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="protected"):
        authorize_run(
            start="2007-01-01",
            end="2007-06-01",
            mission="mission1",
            frozen_path=protocol_path,
            results_dir=results_dir,
            run_name="m1_test",
        )
    assert not (results_dir / "m1_test.json").exists()


def test_authorize_run_end_to_end_test_claim_and_retry(tmp_path: Path):
    repo, protocol_path = init_repo(tmp_path)
    first_commit = run_git(repo, "rev-parse", "HEAD")
    results_dir = repo / "results"

    auth = authorize_run(
        start="2007-01-01",
        end="2007-06-01",
        mission="mission1",
        frozen_path=protocol_path,
        results_dir=results_dir,
        run_name="m1_full_global_std",
    )
    assert auth.touches_test is True
    assert auth.commit == first_commit
    assert auth.protocol_hash == hash_protocol(protocol_path)
    assert auth.protocol == load_frozen(protocol_path)
    assert auth.claim_path == results_dir / "m1_full_global_std.json"

    # Second run without retry_reason is refused.
    with pytest.raises(FileExistsError, match="already claimed"):
        authorize_run(
            start="2007-01-01",
            end="2007-06-01",
            mission="mission1",
            frozen_path=protocol_path,
            results_dir=results_dir,
            run_name="m1_full_global_std",
        )

    # Fix a bug in src/, commit it, and retry with a written reason.
    (repo / "src" / "esa_audit" / "module.py").write_text("VALUE = 2  # bugfix\n", encoding="utf-8")
    run_git(repo, "add", "src/esa_audit/module.py")
    run_git(repo, "commit", "-m", "Fix bug in module")
    second_commit = run_git(repo, "rev-parse", "HEAD")

    retry = authorize_run(
        start="2007-01-01",
        end="2007-06-01",
        mission="mission1",
        frozen_path=protocol_path,
        results_dir=results_dir,
        run_name="m1_full_global_std",
        retry_reason="Fixed bug in module after crash",
    )
    assert retry.commit == second_commit
    assert retry.claim_path == results_dir / "m1_full_global_std.attempt-2.json"

    first_record = json.loads((results_dir / "m1_full_global_std.json").read_text(encoding="utf-8"))
    second_record = json.loads(retry.claim_path.read_text(encoding="utf-8"))
    assert first_record["commit"] == first_commit
    assert second_record["commit"] == second_commit
    assert second_record["retry_reason"] == "Fixed bug in module after crash"
