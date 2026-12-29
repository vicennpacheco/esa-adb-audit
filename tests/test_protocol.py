import errno
import json
import subprocess
from dataclasses import FrozenInstanceError
from pathlib import Path

import pandas as pd
import pytest

from esa_audit import protocol as protocol_mod
from esa_audit.bench import MAIN
from esa_audit.final_test import config_of
from esa_audit.manifest import TEST_START
from esa_audit.protocol import (
    claims_folder,
    committed_protocol,
    open_claim,
    parse_frozen,
    read_claim,
    require_clean,
    save_claim,
    study_lock,
)
from esa_audit.rehearsal import SETTINGS
from esa_audit.training import configurations


def frozen_mission(name: str) -> dict[str, object]:
    files = ("labels.csv", "anomaly_types.csv", "channels.csv", "channels/channel_1.parquet")
    return {
        "history_start": "2000-01-01",
        "end": (TEST_START[name] + pd.Timedelta("30D")).isoformat(),
        "faults": 12,
        "rares": 12,
        "known_rares": 12,
        "files": dict.fromkeys(files, "0" * 64),
    }


VALID_PROTOCOL = SETTINGS | {"missions": {name: frozen_mission(name) for name in TEST_START}}

LATE_HISTORY = frozen_mission("mission2") | {"history_start": "2000-02-01"}


def require_frozen(path: Path) -> str:
    root, commit, _ = committed_protocol(path)
    require_clean(root, path, commit)
    return commit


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


def parse(**changes: object):
    return parse_frozen(json.dumps(VALID_PROTOCOL | changes).encode())


def test_protocol_is_parsed_and_cannot_change():
    protocol = parse()
    assert protocol.wait == pd.Timedelta("6h")
    assert protocol.cooldowns == tuple(pd.to_timedelta(["1D", "3D", "7D"]))
    assert protocol.missions["mission1"].channels == {"channel_1"}
    assert protocol.missions["mission2"].end == pd.Timestamp("2001-10-31")
    with pytest.raises(FrozenInstanceError):
        protocol.threshold = 0.99  # type: ignore[misc]


def test_the_real_test_uses_the_configuration_chosen_in_training():
    assert config_of(parse(invented=False)) == configurations()[MAIN]


@pytest.mark.parametrize(
    "change",
    [
        {"threshold": 5},
        {"gap": "6h"},
        {"contrast": False},
        {"random_repeats": 1},
        {"cooldowns": []},
        {"seed": 1},
        {"smed_max_gap": "2h"},
        {"missions": VALID_PROTOCOL["missions"] | {"mission2": LATE_HISTORY}},
    ],
)
def test_the_real_test_rejects_any_other_configuration(change: dict[str, object]):
    parse(**change)  # The rehearsals may use it.
    with pytest.raises(ValueError, match="chosen values"):
        parse(invented=False, **change)


def test_protocol_rejects_missing_and_extra_keys():
    with pytest.raises(ValueError, match="Expected keys"):
        parse(extra=1)
    without_seed = {key: value for key, value in VALID_PROTOCOL.items() if key != "seed"}
    with pytest.raises(ValueError, match="Expected keys"):
        parse_frozen(json.dumps(without_seed).encode())


@pytest.mark.parametrize(
    "change",
    [
        {"detector": "global_std"},
        {"subset": "light"},
        {"descriptor": "tspulse"},
        {"invented": 0},
        {"contrast": "false"},
        {"gap": 60},
        {"gap": "100"},
        {"gap": "NaT"},
        {"gap": "-1h"},
        {"smed_max_gap": "-1h"},
        {"wait": "24h"},
        {"wait": "0s"},
        {"window": "0s"},
        {"reference": "0s"},
        {"cooldowns": ["0s"]},
        {"cooldowns": ["1D", "24h"]},
        {"threshold": -0.1},
        {"threshold": float("nan")},
        {"threshold": float("inf")},
        {"threshold": True},
        {"seed": True},
        {"seed": -1},
        {"random_repeats": 0},
        {"random_repeats": 20.0},
        {"missions": {"mission1": frozen_mission("mission1")}},
    ],
)
def test_protocol_rejects_values_that_would_mislead(change: dict[str, object]):
    with pytest.raises(ValueError):
        parse(**change)


@pytest.mark.parametrize(
    "change",
    [
        {"end": "2007-01-01"},
        {"end": "2008-01-01T00:00:00Z"},
        {"end": "NaT"},
        {"history_start": "2007-01-01"},
        {"files": {}},
        {"files": {"labels.csv": "", "anomaly_types.csv": "", "channels.csv": ""}},
        {"files": VALID_PROTOCOL["missions"]["mission1"]["files"] | {"channels/a/b.parquet": ""}},
        {"files": VALID_PROTOCOL["missions"]["mission1"]["files"] | {"../x.parquet": ""}},
        {"step": "30s"},
        {"faults": 12.0},
        {"rares": -1},
        {"known_rares": "12"},
    ],
)
def test_protocol_rejects_bad_missions(change: dict[str, object]):
    missions = VALID_PROTOCOL["missions"]
    with pytest.raises(ValueError):
        parse(missions=missions | {"mission1": missions["mission1"] | change})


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
    write_protocol(protocol_path2, VALID_PROTOCOL | {"threshold": 0.9})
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


@pytest.mark.parametrize("autocrlf", ["true", "false"])
def test_protocol_is_read_once_and_as_committed(tmp_path, monkeypatch, autocrlf):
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
    assert committed_protocol(path)[2] == blob
    assert opened == [path]


def test_a_protocol_edited_after_the_commit_is_not_read(tmp_path, monkeypatch):
    _, path = init_repo(tmp_path, monkeypatch)
    write_protocol(path, VALID_PROTOCOL | {"threshold": 0.9})
    with pytest.raises(RuntimeError, match="Uncommitted changes in protocol"):
        committed_protocol(path)


PLAN = {"commit": "a", "protocol_sha256": "b", "invented": True, "out": "first", "smed": {}}


def test_only_one_run_can_be_claimed(tmp_path):
    claim = open_claim(tmp_path, PLAN)
    assert claim["state"] == "started"
    # Any difference is another run, even in the same commit.
    for change in ({"commit": "c"}, {"protocol_sha256": "c"}, {"out": "other"}, {"smed": {"x": 1}}):
        with pytest.raises(RuntimeError, match="already claimed"):
            open_claim(tmp_path, PLAN | change)
    assert read_claim(tmp_path) == claim


def test_the_same_run_continues_until_it_is_published(tmp_path):
    open_claim(tmp_path, PLAN)
    claim = open_claim(tmp_path, PLAN)
    assert len(claim["started_at_utc"]) == 2
    save_claim(tmp_path, claim | {"state": "measured"})
    assert open_claim(tmp_path, PLAN)["state"] == "measured"
    save_claim(tmp_path, claim | {"state": "published"})
    with pytest.raises(RuntimeError, match="already ran"):
        open_claim(tmp_path, PLAN)
    with pytest.raises(RuntimeError, match="already ran"):
        open_claim(tmp_path, PLAN, correction="Try again")


def test_a_correction_needs_a_reason_a_commit_and_an_output_and_keeps_the_first(tmp_path):
    with pytest.raises(RuntimeError, match="no earlier run"):
        open_claim(tmp_path, PLAN, correction="Bug")
    first = open_claim(tmp_path, PLAN)
    new = PLAN | {"commit": "c", "out": "second"}
    for plan, reason in [
        (new, " "),
        (new | {"commit": "a"}, "Bug"),
        (new | {"out": "first"}, "Bug"),
    ]:
        with pytest.raises(RuntimeError):
            open_claim(tmp_path, plan, correction=reason)
    claim = open_claim(tmp_path, new, correction="Bug")
    assert (claim["state"], claim["correction"]) == ("started", "Bug")
    assert json.loads((tmp_path / "final.run-1.json").read_text("utf8")) == first
    open_claim(tmp_path, PLAN | {"commit": "d", "out": "third"}, correction="Another bug")
    assert json.loads((tmp_path / "final.run-2.json").read_text("utf8")) == claim


def test_a_full_disk_keeps_the_claim(tmp_path, monkeypatch):
    claim = open_claim(tmp_path, PLAN)

    def full_disk(descriptor):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(protocol_mod.os, "fsync", full_disk)
    with pytest.raises(OSError, match="No space"):
        save_claim(tmp_path, claim | {"state": "published"})
    assert read_claim(tmp_path) == claim


def test_two_processes_cannot_run_at_once(tmp_path):
    with study_lock(tmp_path), pytest.raises(RuntimeError, match="running"), study_lock(tmp_path):
        pass
    with study_lock(tmp_path):  # Free again.
        pass


def test_every_worktree_shares_the_claim(tmp_path, monkeypatch):
    repo, _ = init_repo(tmp_path, monkeypatch)
    run_git(repo, "worktree", "add", str(tmp_path / "other"))
    assert claims_folder(repo).resolve() == claims_folder(tmp_path / "other").resolve()
