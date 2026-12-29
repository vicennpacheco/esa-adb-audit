"""The final test, end to end, with invented missions and a false SMED.

The real SMED needs its own environment: `rehearse` and the CI run it.
"""

import json
import re
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

from esa_audit import final_test, protocol
from esa_audit.bench import MAIN
from esa_audit.manifest import TEST_START
from esa_audit.protocol import claims_folder, git, parse_frozen, read_claim
from esa_audit.provenance import sha256_file
from esa_audit.rehearsal import DAY, SETTINGS, TEST_EVENTS, invent_mission
from esa_audit.training import configurations

SHORT = SETTINGS | {"random_repeats": 200}
FILES = ["summary.csv", "decisions.csv", "events.csv", "verdict.md", "verdict.svg"]


def make_repo(folder: Path, frozen: dict) -> Path:
    """A repository with a frozen protocol, no remotes and its own claims."""
    folder.mkdir()
    for name in ("src/esa_audit/module.py", "tools/x.py", "pyproject.toml", "uv.lock"):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf8")
    (folder / "frozen.json").write_text(json.dumps(frozen), encoding="utf8")
    git(["init", "--quiet"], folder)
    git(["config", "user.name", "Test"], folder)
    git(["config", "user.email", "test@example.com"], folder)
    commit_all(folder)
    return folder


def commit_all(repo: Path) -> None:
    git(["add", "."], repo)
    git(["commit", "--quiet", "--allow-empty", "-m", "Freeze"], repo)


class FalseSmed:
    """Raise one alarm per event, taken from the labels, and write the note of the real one."""

    def __init__(
        self, *, fail_on: str = "", changes: dict | None = None, silent: bool = False
    ) -> None:
        self.calls: list[str] = []
        self.fail_on, self.changes, self.silent = fail_on, changes or {}, silent

    def __call__(self, root: Path, plan: dict, folder: Path, out: Path) -> None:
        self.calls.append(plan["mission"])
        assert read_claim(claims_folder(root))["state"] == "started"
        if plan["mission"] == self.fail_on:
            raise RuntimeError("SMED was interrupted")
        labels = pd.read_csv(folder / "labels.csv").drop_duplicates("ID")
        spans = labels[["StartTime", "EndTime"]].apply(
            lambda c: pd.to_datetime(c).dt.tz_localize(None)
        )
        spans.columns = ["start", "end"]
        spans = spans[(spans.start >= pd.Timestamp(plan["score_start"])) & (not self.silent)]
        spans.to_parquet(out, index=False)
        note = {
            "commit": git(["rev-parse", "HEAD"], root),
            "uncommitted_changes": False,
            "mission": plan["mission"],
            "dates": {key: plan[key] for key in ("warmup_start", "score_start", "score_end")},
            "channels": plan["channels"],
            "parameters": {"max_gap": plan["max_gap"]},
            "labels_sha256": {"labels.csv": sha256_file(folder / "labels.csv")},
            "channels_sha256": {
                f"{name}.parquet": sha256_file(folder / "channels" / f"{name}.parquet")
                for name in plan["channels"]
            },
            "output_sha256": {out.name: sha256_file(out)},
        }
        out.with_suffix(".json").write_text(json.dumps(note | self.changes), encoding="utf8")


@pytest.fixture(scope="module")
def invented(tmp_path_factory) -> tuple[Path, dict]:
    data = tmp_path_factory.mktemp("invented") / "data"
    return data, SHORT | {
        "missions": {name: invent_mission(data / name, name) for name in TEST_START}
    }


@pytest.fixture
def study(tmp_path, monkeypatch, invented):
    """Return the arguments of a run in a new repository."""
    data, frozen = invented
    return use_repo(monkeypatch, make_repo(tmp_path / "repo", frozen), data, tmp_path / "out")


def use_repo(monkeypatch, repo: Path, data: Path, out: Path) -> dict:
    monkeypatch.setattr(protocol, "__file__", str(repo / "src/esa_audit/protocol.py"))
    monkeypatch.setattr(final_test, "smed_command", lambda root: [sys.executable, "-c", "pass"])
    commit = git(["rev-parse", "HEAD"], repo)
    return {"protocol_path": repo / "frozen.json", "data": data, "commit": commit, "out": out}


@pytest.fixture(scope="module")
def published(tmp_path_factory, invented) -> tuple[Path, Path]:
    folder = tmp_path_factory.mktemp("published")
    data, frozen = invented
    with pytest.MonkeyPatch.context() as patch:
        study = use_repo(patch, make_repo(folder / "repo", frozen), data, folder / "out")
        final_test.run(**study, smed=FalseSmed())
    return folder / "repo", folder / "out"


def test_known_events_give_the_known_result(published):
    repo, out = published
    summary = pd.read_csv(out / "summary.csv").set_index(["mission", "policy"])
    for name, kinds in TEST_EVENTS.items():
        base, own = summary.loc[(name, "always_emit")], summary.loc[(name, "memory")]
        assert (base.alerted_anomalies, base.lost_anomalies) == (kinds.count("fault"), 0)
        assert base.baseline_known_rares == base.alerted_known_rares == kinds.count("rare")
        # The memory silences every repeated event and no fault.
        assert (own.alerted_known_rares, own.lost_anomalies) == (0, 0)
        assert summary.loc[(name, "random_mean")].lost_anomalies > 0
    events = pd.read_csv(out / "events.csv")
    assert events.loc[events.category == "Anomaly", "delay_hours"].eq(0).all()
    assert events.loc[events.category == "Rare Event", "with_memory"].isna().all()
    assert read_claim(claims_folder(repo))["state"] == "published"


def test_only_mission1_is_judged_and_everything_says_it_is_invented(published):
    _, out = published
    record = json.loads((out / "run.json").read_text("utf8"))
    assert record["verdict"]["mission1"] == "useful"
    assert "descriptive" in record["verdict"]["mission2"]
    for name in ("summary", "decisions", "events"):
        assert pd.read_csv(out / f"{name}.csv")["invented"].all()
    for name in ("verdict.md", "verdict.svg"):
        text = (out / name).read_text("utf8")
        assert "INVENTED DATA" in text
        assert "mission2" not in text


def test_the_output_shows_no_folder_of_this_computer(published):
    repo, out = published
    for path in out.iterdir():
        if path.suffix != ".parquet":
            text = path.read_text("utf8").replace("\\\\", "/").replace("\\", "/")
            assert repo.parent.as_posix() not in text
            assert not re.search(r"[A-Z]:/|/home/|/Users/", text), path.name


def test_a_memory_that_hides_faults_is_published_as_not_useful(tmp_path, monkeypatch):
    # Here a fault looks exactly like the harmless event.
    data = tmp_path / "data"
    missions = {name: invent_mission(data / name, name, fault=(8, 8, 0)) for name in TEST_START}
    repo = make_repo(tmp_path / "repo", SHORT | {"contrast": False, "missions": missions})
    study = use_repo(monkeypatch, repo, data, tmp_path / "out")
    final_test.run(**study, smed=FalseSmed())
    record = json.loads((study["out"] / "run.json").read_text("utf8"))
    assert record["verdict"]["mission1"] == "not_useful"
    summary = pd.read_csv(study["out"] / "summary.csv").set_index(["mission", "policy"])
    assert summary.loc[("mission1", "memory")].lost_anomalies == 12


def test_a_detector_without_alarms_is_also_a_result(study):
    final_test.run(**study, smed=FalseSmed(silent=True))
    summary = pd.read_csv(study["out"] / "summary.csv").set_index(["mission", "policy"])
    assert summary.loc[("mission1", "always_emit")].alerted_anomalies == 0
    record = json.loads((study["out"] / "run.json").read_text("utf8"))
    assert record["verdict"]["mission1"] != "useful"


def test_the_future_does_not_change_the_past(tmp_path, invented):
    data, frozen = invented
    name, now = "mission1", TEST_START["mission1"] + 30 * DAY
    folder = tmp_path / name
    shutil.copytree(data / name, folder)
    for path in (folder / "channels").iterdir():
        table = pd.read_parquet(path)
        table.loc[table.timestamp > now, "value"] = 50.0
        table.to_parquet(path, index=False)
    types = pd.read_csv(folder / "anomaly_types.csv")
    labels = pd.read_csv(folder / "labels.csv")
    late = labels.loc[pd.to_datetime(labels.StartTime).dt.tz_localize(None) > now, "ID"]
    types.loc[types.ID.isin(late), ["Class", "Category"]] = ["class_new", "Anomaly"]
    types.to_csv(folder / "anomaly_types.csv", index=False)
    entry = frozen["missions"][name]
    changed = entry | {"files": {file: sha256_file(folder / file) for file in entry["files"]}}
    assert changed != entry

    seen = []
    for source, mission in ((data / name, entry), (folder, changed)):
        missions = frozen["missions"] | {name: mission}
        rules = parse_frozen(json.dumps(frozen | {"missions": missions}).encode())
        starts = pd.to_datetime(pd.read_csv(source / "labels.csv").StartTime).drop_duplicates()
        active = pd.DataFrame({"start": starts.dt.tz_localize(None)})
        active["end"] = active.start + pd.Timedelta("5h")
        active = active[active.start >= TEST_START[name]].reset_index(drop=True)
        case = final_test.prepare_mission(name, rules, source, active, tmp_path / "grid.npy")
        _, decisions, _, _ = final_test.score(name, case, rules)
        past = decisions[pd.to_datetime(decisions.decision_time) <= now].reset_index(drop=True)
        vectors = {key: case.vectors[key] for key in past.notification_id}
        seen.append((past, pd.DataFrame(vectors)))
    assert len(seen[0][0]) > 0
    pd.testing.assert_frame_equal(seen[0][0], seen[1][0])
    pd.testing.assert_frame_equal(seen[0][1], seen[1][1])


def test_the_configuration_comes_from_the_protocol(invented):
    rules = parse_frozen(json.dumps(invented[1]).encode())
    assert final_test.config_of(rules) == configurations()[MAIN]


def test_the_random_control_uses_the_frozen_seed(tmp_path, monkeypatch, invented):
    data, frozen = invented
    repo = make_repo(tmp_path / "repo", frozen | {"seed": 7})
    study, used = use_repo(monkeypatch, repo, data, tmp_path / "out"), []
    judge = final_test.judge

    def note(*args, **options):
        used.append(options)
        return judge(*args, **options)

    monkeypatch.setattr(final_test, "judge", note)
    final_test.run(**study, smed=FalseSmed())
    assert used == [{"repeats": 200, "seed": 7}] * 2


@pytest.mark.parametrize(
    "file", ["labels.csv", "anomaly_types.csv", "channels.csv", "channels/channel_2.parquet"]
)
def test_check_rejects_any_changed_input(study, tmp_path, file):
    data = tmp_path / "data"
    shutil.copytree(study["data"], data)
    with (data / "mission2" / file).open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError, match="mission2"):
        final_test.run(**study | {"data": data}, smed=FalseSmed())
    assert read_claim(claims_folder(study["protocol_path"].parent)) is None


def test_an_input_changed_after_the_check_is_rejected(study, tmp_path):
    data = tmp_path / "data"
    shutil.copytree(study["data"], data)

    def smed(root: Path, plan: dict, folder: Path, out: Path) -> None:
        FalseSmed()(root, plan, folder, out)
        path = folder / "anomaly_types.csv"
        path.write_text(path.read_text("utf8").replace("class_fault", "class_rare"), "utf8")

    with pytest.raises(ValueError, match="changed after the check"):
        final_test.run(**study | {"data": data}, smed=smed)
    assert not study["out"].exists()


def test_check_rejects_swapped_missions(study, tmp_path):
    data = tmp_path / "data"
    shutil.copytree(study["data"] / "mission1", data / "mission2")
    shutil.copytree(study["data"] / "mission2", data / "mission1")
    with pytest.raises(ValueError, match="mission1"):
        final_test.check(**study | {"data": data})


def test_check_rejects_the_wrong_repository(study):
    repo = study["protocol_path"].parent
    with pytest.raises(RuntimeError, match="not the approved commit"):
        final_test.check(**study | {"commit": "0" * 40})
    with pytest.raises(ValueError, match="outside the repository"):
        final_test.check(**study | {"out": repo / "out"})
    (repo / "notes.txt").write_text("x", encoding="utf8")
    with pytest.raises(RuntimeError, match="untracked"):
        final_test.check(**study)
    (repo / "notes.txt").unlink()
    git(["remote", "add", "origin", "https://example.com/x.git"], repo)
    with pytest.raises(RuntimeError, match="without remotes"):
        final_test.check(**study)


def test_a_real_protocol_must_be_in_the_main_branch(tmp_path, monkeypatch, invented):
    data, frozen = invented
    repo = make_repo(tmp_path / "repo", frozen | {"invented": False})
    study = use_repo(monkeypatch, repo, data, tmp_path / "out")
    git(["update-ref", "refs/remotes/origin/main", "HEAD"], repo)
    assert final_test.check(**study)[2]["invented"] is False
    commit_all(repo)  # This commit was never merged.
    study["commit"] = git(["rev-parse", "HEAD"], repo)
    with pytest.raises(RuntimeError):
        final_test.check(**study)


def test_an_event_across_the_cut_stops_without_naming_it(tmp_path, monkeypatch, invented):
    data = tmp_path / "data"
    shutil.copytree(invented[0], data)
    path = data / "mission1" / "labels.csv"
    labels = pd.read_csv(path)
    labels.loc[labels.ID == "id_3", "EndTime"] = "2007-01-01T01:00:00Z"
    labels.to_csv(path, index=False)
    missions = json.loads(json.dumps(invented[1]["missions"]))
    missions["mission1"]["files"]["labels.csv"] = sha256_file(path)
    repo = make_repo(tmp_path / "repo", SHORT | {"missions": missions})
    with pytest.raises(ValueError, match="crosses") as error:
        final_test.check(**use_repo(monkeypatch, repo, data, tmp_path / "out"))
    assert "id_" not in str(error.value)


def test_check_claims_nothing(study):
    final_test.check(**study)
    assert not claims_folder(study["protocol_path"].parent).exists()
    assert not study["out"].exists()


def test_an_interrupted_run_continues_and_gives_the_same(study, published):
    broken = FalseSmed(fail_on="mission2")
    with pytest.raises(RuntimeError, match="interrupted"):
        final_test.run(**study, smed=broken)
    assert not study["out"].exists()
    again = FalseSmed()
    final_test.run(**study, smed=again)
    assert again.calls == ["mission2"]  # Mission1 is not run twice.
    for name in FILES:
        assert (study["out"] / name).read_bytes() == (published[1] / name).read_bytes(), name


def test_a_measured_run_is_published_without_measuring_again(study, monkeypatch):
    rename = Path.rename

    def cut(path, target):
        raise OSError("cut")

    monkeypatch.setattr(Path, "rename", cut)
    with pytest.raises(OSError, match="cut"):
        final_test.run(**study, smed=FalseSmed())
    monkeypatch.setattr(Path, "rename", rename)
    again = FalseSmed()
    final_test.run(**study, smed=again)
    assert again.calls == []
    assert (study["out"] / "summary.csv").exists()


def test_an_output_changed_before_publishing_is_rejected(study, monkeypatch):
    rename = Path.rename

    def change(path, target):
        (path / "summary.csv").write_text("better numbers", encoding="utf8")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", change)
    with pytest.raises(ValueError, match="changed"):
        final_test.run(**study, smed=FalseSmed())


def test_the_second_run_is_rejected_here_and_in_another_worktree(tmp_path, monkeypatch, invented):
    data, frozen = invented
    repo = make_repo(tmp_path / "repo", frozen)
    study = use_repo(monkeypatch, repo, data, tmp_path / "out")
    with pytest.raises(RuntimeError, match="interrupted"):
        final_test.run(**study, smed=FalseSmed(fail_on="mission1"))
    git(["worktree", "add", "--quiet", str(tmp_path / "other")], repo)
    other = use_repo(monkeypatch, tmp_path / "other", data, tmp_path / "out-2")
    smed = FalseSmed()
    with pytest.raises(RuntimeError, match="already claimed"):
        final_test.run(**other, smed=smed)
    assert smed.calls == []


def test_an_existing_output_is_never_overwritten(study):
    study["out"].mkdir()
    with pytest.raises(FileExistsError):
        final_test.run(**study, smed=FalseSmed())
    assert read_claim(claims_folder(study["protocol_path"].parent)) is None


@pytest.mark.parametrize(
    "change",
    [
        {"commit": "0" * 40},
        {"uncommitted_changes": True},
        {"channels": ["channel_1"]},
        {"parameters": {"max_gap": "0 days 02:00:00"}},
        {"labels_sha256": {"labels.csv": "0"}},
        {"channels_sha256": {}},
        {"output_sha256": {}},
        {"dates": {}},
    ],
)
def test_alarms_with_a_different_note_are_rejected(study, change):
    with pytest.raises(ValueError, match="SMED alarms"):
        final_test.run(**study, smed=FalseSmed(changes=change))
    assert not study["out"].exists()


def test_the_command_line_needs_explicit_authorization(study, capsys):
    options = ["--protocol", study["protocol_path"], "--data", study["data"]]
    options += ["--commit", study["commit"], "--out", study["out"]]
    words = [str(option) for option in options]
    for arguments in (["measure", *words], ["measure", *words[:4]], ["rehearse", *words]):
        with pytest.raises(SystemExit):
            final_test.main(arguments)
    assert "--authorized" in capsys.readouterr().err
    assert not claims_folder(study["protocol_path"].parent).exists()
