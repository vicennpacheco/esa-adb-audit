"""The final test, end to end, with invented missions and a false SMED.

The real SMED needs its own environment: `rehearse` and the CI run it.
"""

import json
import os
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from esa_audit import final_test, protocol
from esa_audit.manifest import TEST_START
from esa_audit.protocol import claims_folder, git, parse_frozen, read_claim
from esa_audit.provenance import sha256_file
from esa_audit.rehearsal import DAY, SETTINGS, TEST_EVENTS, invent_mission

SHORT = SETTINGS | {"random_repeats": 200}
FILES = ["summary.csv", "decisions.csv", "events.csv", "matches.csv", "verdict.md", "verdict.svg"]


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


# Counted by hand. The events come every 3 days: fault and repeat in turns, 12 pairs in Mission1,
# and 6 pairs and 4 repeats in Mission2. The memory and the perfect one know the class from
# before. Three days are enough for the cooldown of 3 days to warn again. The one of 7 days warns
# in one of every three events: numbers 0, 3, 6... that alternate repeat and fault, until the last
# four of Mission2, which are all repeats.
BY_HAND = {  # Policy: (faults lost, repeats that still warn) in each mission.
    "always_emit": [(0, 12), (0, 10)],
    "memory": [(0, 0), (0, 0)],
    "cooldown_1d": [(0, 12), (0, 10)],
    "cooldown_3d": [(0, 12), (0, 10)],
    "cooldown_7d": [(8, 4), (4, 4)],
    "oracle_class": [(0, 0), (0, 0)],
}


def test_known_events_give_the_result_counted_by_hand(published):
    repo, out = published
    summary = pd.read_csv(out / "summary.csv").set_index(["policy", "mission"])
    for policy, expected in BY_HAND.items():
        for (name, kinds), (lost, warned) in zip(TEST_EVENTS.items(), expected, strict=True):
            row = summary.loc[(policy, name)]
            assert (row.lost_anomalies, row.alerted_known_rares) == (lost, warned), (policy, name)
            totals = (kinds.count("fault"), kinds.count("rare"))
            assert (row.alerted_anomalies, row.baseline_known_rares) == totals
    # Silencing at random 12 of 24 warnings, or 10 of 16, hits each kind in proportion.
    for name, lost, avoided in (("mission1", 6, 6), ("mission2", 3.75, 6.25)):
        row = summary.loc[("random_mean", name)]
        assert row.lost_anomalies == pytest.approx(lost, abs=0.4)
        assert row.baseline_known_rares - row.alerted_known_rares == pytest.approx(avoided, abs=0.4)
    assert read_claim(claims_folder(repo))["state"] == "published"


def test_every_event_is_listed_with_its_warnings_and_delay(published):
    _, out = published
    events = pd.read_csv(out / "events.csv")
    faults, repeats = (events[events.category == kind] for kind in ("anomaly", "rare"))
    assert (len(faults), len(repeats)) == (12 + 6, 12 + 10)
    assert faults["delay_hours"].eq(0).all()
    assert repeats["with_memory"].isna().all()
    matches = pd.read_csv(out / "matches.csv")
    assert len(matches) == 24 + 16
    assert matches["notification_id"].notna().all()
    assert matches["known_rare"].equals(matches["category"] == "rare")


def test_delays_missed_events_and_events_without_class(tmp_path, invented):
    """A fault silenced once and shown later, one that the detector missed and one unclassified."""
    data, frozen = invented
    name, folder = "mission1", tmp_path / "mission1"
    shutil.copytree(data / name, folder)
    types = pd.read_csv(folder / "anomaly_types.csv")
    types.loc[types.ID == "id_7", "Class"] = None
    types.to_csv(folder / "anomaly_types.csv", index=False)
    rules, active = with_new_hashes(frozen, name, folder), alarms_of(folder, name)
    active = active.drop(index=3).reset_index(drop=True)  # The detector misses id_7.
    case = final_test.prepare_mission(name, rules, folder, active, tmp_path / "grid.npy")
    matches = final_test.score(name, case, rules)[0]["matches"].set_index("event_id")
    assert matches.index[matches.notification_id.isna()].tolist() == ["id_7"]

    case = final_test.prepare_mission(
        name, rules, folder, alarms_of(folder, name), tmp_path / "grid.npy"
    )
    # id_5 also belongs to the next warning, two days later, and the first one looks harmless.
    extra = pd.DataFrame({"notification_id": [2], "event_id": ["id_5"]})
    window = replace(case.window, matches=pd.concat([case.window.matches, extra]))
    vectors = case.vectors | {1: case.vectors[0], 2: case.vectors[1]}
    events = final_test.score(name, replace(case, window=window, vectors=vectors), rules)[0][
        "events"
    ].set_index("event_id")
    assert "id_7" in events.index
    assert events.loc["id_5", "delay_hours"] == 72


def test_the_memory_learns_during_the_test(tmp_path, invented):
    data, frozen = invented
    name = "mission1"
    rules, active = parse_frozen(json.dumps(frozen).encode()), alarms_of(data / name, name)
    case = final_test.prepare_mission(name, rules, data / name, active, tmp_path / "grid.npy")
    summary = final_test.score(name, replace(case, examples=()), rules)[0]["summary"]
    # Without examples from before, only the first of the 12 repeats has to be shown.
    assert summary.set_index("policy").loc["memory", "alerted_known_rares"] == 1


def test_only_mission1_is_judged_and_everything_says_it_is_invented(published):
    _, out = published
    record = json.loads((out / "run.json").read_text("utf8"))
    assert record["verdict"]["mission1"] == "useful"
    assert "descriptive" in record["verdict"]["mission2"]
    for name in ("summary", "decisions", "events", "matches"):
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


def with_new_hashes(frozen: dict, name: str, folder: Path) -> protocol.FrozenProtocol:
    entry = frozen["missions"][name]
    entry = entry | {"files": {file: sha256_file(folder / file) for file in entry["files"]}}
    return parse_frozen(
        json.dumps(frozen | {"missions": frozen["missions"] | {name: entry}}).encode()
    )


def alarms_of(folder: Path, name: str) -> pd.DataFrame:
    starts = pd.to_datetime(pd.read_csv(folder / "labels.csv").StartTime).drop_duplicates()
    active = pd.DataFrame({"start": starts.dt.tz_localize(None)})
    active["end"] = active.start + pd.Timedelta("5h")
    return active[active.start >= TEST_START[name]].reset_index(drop=True)


@pytest.mark.parametrize("days", [0, 30])
def test_the_future_does_not_change_the_past(tmp_path, invented, days):
    data, frozen = invented
    name, now = "mission1", TEST_START["mission1"] + days * DAY
    folder = tmp_path / name
    shutil.copytree(data / name, folder)
    for path in (folder / "channels").iterdir():
        table = pd.read_parquet(path)
        table.loc[table.timestamp > now, "value"] *= 50
        table.to_parquet(path, index=False)
    types = pd.read_csv(folder / "anomaly_types.csv")
    labels = pd.read_csv(folder / "labels.csv")
    late = labels.loc[pd.to_datetime(labels.StartTime).dt.tz_localize(None) > now, "ID"]
    types.loc[types.ID.isin(late), ["Class", "Category"]] = ["class_new", "Anomaly"]
    types.to_csv(folder / "anomaly_types.csv", index=False)

    seen = []
    for source in (data / name, folder):
        rules = with_new_hashes(frozen, name, source)
        active = alarms_of(source, name)
        case = final_test.prepare_mission(name, rules, source, active, tmp_path / "grid.npy")
        decisions = final_test.score(name, case, rules)[0]["decisions"]
        past = decisions[decisions.decision_time <= now].reset_index(drop=True)
        vectors = {example.key: example.vector for example in case.examples}
        vectors |= {key: case.vectors[key] for key in past.notification_id}
        seen.append((past, pd.DataFrame(vectors)))
    assert len(seen[0][0]) == (0 if days == 0 else 9 * 6)  # Nine warnings and six policies.
    pd.testing.assert_frame_equal(seen[0][0], seen[1][0])
    pd.testing.assert_frame_equal(seen[0][1], seen[1][1])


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


def test_a_real_protocol_must_be_in_the_main_branch(tmp_path, monkeypatch):
    data = tmp_path / "data"
    first = pd.Timestamp("2000-01-01")
    missions = {name: invent_mission(data / name, name, first=first) for name in TEST_START}
    repo = make_repo(tmp_path / "repo", SETTINGS | {"invented": False, "missions": missions})
    study = use_repo(monkeypatch, repo, data, tmp_path / "out")
    git(["update-ref", "refs/remotes/origin/main", "HEAD"], repo)
    plan = final_test.check(**study)[2]
    assert plan["invented"] is False
    assert plan["smed"]["mission1"]["warmup_start"] == "2000-01-01T00:00:00"
    commit_all(repo)  # This commit was never merged.
    study["commit"] = git(["rev-parse", "HEAD"], repo)
    with pytest.raises(RuntimeError):
        final_test.check(**study)


def check_changed(tmp_path, monkeypatch, invented, change, **dates) -> None:
    """Freeze the invented data after `change(folder of mission1)` and check it."""
    data = tmp_path / "data"
    shutil.copytree(invented[0], data)
    change(data / "mission1")
    missions = json.loads(json.dumps(invented[1]["missions"]))
    files = missions["mission1"]["files"]
    missions["mission1"] |= dates | {
        "files": {file: sha256_file(data / "mission1" / file) for file in files}
    }
    repo = make_repo(tmp_path / "repo", SHORT | {"missions": missions})
    final_test.check(**use_repo(monkeypatch, repo, data, tmp_path / "out"))


@pytest.mark.parametrize("end", ["2007-02-05", "2007-03-19T23:55:00", "2007-03-21T00:00:00"])
def test_the_end_must_be_the_end_of_the_data(tmp_path, monkeypatch, invented, end):
    assert invented[1]["missions"]["mission1"]["end"] == "2007-03-20T00:00:00"
    with pytest.raises(ValueError, match="end must be the midnight"):
        check_changed(tmp_path, monkeypatch, invented, lambda folder: None, end=end)


def edit_channel(edit):
    def change(folder: Path) -> None:
        path = folder / "channels" / "channel_2.parquet"
        edit(pd.read_parquet(path)).to_parquet(path, index=False)

    return change


CUT = TEST_START["mission1"]


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda t: t[t.timestamp < CUT + pd.Timedelta("850min") * 5], "851 samples"),
        (lambda t: t[t.timestamp >= CUT - pd.Timedelta("850min") * 5], "851 samples"),
        (lambda t: t.assign(value=t.value.where(t.index != 9)), "not finite"),
        (lambda t: t.iloc[::-1], "unsorted"),
    ],
)
def test_a_channel_that_would_stop_smed_is_found_before(
    tmp_path, monkeypatch, invented, edit, message
):
    with pytest.raises(ValueError, match=message):
        check_changed(tmp_path, monkeypatch, invented, edit_channel(edit))


@pytest.mark.parametrize("end", ["2007-01-01T00:00:00Z", "2007-01-01T01:00:00Z"])
def test_an_event_across_the_cut_stops_without_naming_it(tmp_path, monkeypatch, invented, end):
    def change(folder: Path) -> None:
        labels = pd.read_csv(folder / "labels.csv")
        labels.loc[labels.ID == "id_3", "EndTime"] = end
        labels.to_csv(folder / "labels.csv", index=False)

    with pytest.raises(ValueError, match="crosses") as error:
        check_changed(tmp_path, monkeypatch, invented, change)
    assert "id_" not in str(error.value)


def edit_table(file: str, edit):
    def change(folder: Path) -> None:
        edit(pd.read_csv(folder / file)).to_csv(folder / file, index=False)

    return change


@pytest.mark.parametrize(
    ("file", "edit", "message"),
    [
        ("labels.csv", lambda t: t[t.ID != "id_5"], "number of events"),
        # Without the two old repeats, the first one of the test would no longer be known.
        ("labels.csv", lambda t: t[~t.ID.isin(["id_0", "id_2"])], "number of events"),
        (
            "labels.csv",
            lambda t: t.assign(StartTime=t.StartTime.where(t.ID != "id_5")),
            "not valid",
        ),
        ("labels.csv", lambda t: t.assign(EndTime=t.StartTime.where(t.ID != "id_1")), "not valid"),
        ("anomaly_types.csv", lambda t: t[t.ID != "id_5"], "not valid"),
        (
            "labels.csv",
            lambda t: t.assign(EndTime=t.EndTime.where(t.ID != "id_5", "2007-01-07T00:00:00Z")),
            "ends before it starts",
        ),
    ],
)
def test_wrong_labels_stop_the_check_without_naming_an_event(
    tmp_path, monkeypatch, invented, file, edit, message
):
    with pytest.raises(ValueError, match=message) as error:
        check_changed(tmp_path, monkeypatch, invented, edit_table(file, edit))
    assert "id_" not in str(error.value)


def test_a_repeat_at_the_same_time_as_a_fault_is_counted_apart(tmp_path, invented):
    folder = tmp_path / "mission1"
    shutil.copytree(invented[0] / "mission1", folder)
    path = folder / "labels.csv"
    labels, dates = pd.read_csv(path), ["StartTime", "EndTime"]
    labels.loc[labels.ID == "id_5", dates] = labels.loc[labels.ID == "id_4", dates].to_numpy()
    labels.to_csv(path, index=False)
    manifest = final_test.read_labels(folder, "mission1")
    assert final_test.count_test_events(manifest, CUT) == (12, 12, 11)


def test_the_result_of_another_run_is_never_published(study, monkeypatch, published):
    def cut(path, target):
        raise OSError("cut")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", cut)
        with pytest.raises(OSError, match="cut"):
            final_test.run(**study, smed=FalseSmed())
    shutil.copytree(published[1], study["out"])
    with pytest.raises(ValueError, match="changed before it was published"):
        final_test.run(**study, smed=FalseSmed())
    shutil.rmtree(study["out"])  # Without the foreign folder, the own result is published.
    final_test.run(**study, smed=FalseSmed())
    assert read_claim(claims_folder(study["protocol_path"].parent))["state"] == "published"


def test_alarms_changed_after_scoring_are_rejected(study):
    def smed(root: Path, plan: dict, folder: Path, out: Path) -> None:
        FalseSmed()(root, plan, folder, out)
        if plan["mission"] == "mission2":
            first = out.with_name("smed-mission1.parquet")
            pd.read_parquet(first).iloc[:0].to_parquet(first, index=False)

    with pytest.raises(ValueError, match="not the ones that were scored"):
        final_test.run(**study, smed=smed)
    assert not study["out"].exists()


def test_alarms_changed_together_with_their_note_are_rejected(study):
    """The last hashes must be compared with what was scored, not with the files of now."""

    def smed(root: Path, plan: dict, folder: Path, out: Path) -> None:
        FalseSmed()(root, plan, folder, out)
        if plan["mission"] == "mission2":
            empty = FalseSmed(silent=True)
            first = out.with_name("smed-mission1.parquet")
            own = read_claim(claims_folder(root))["smed"]["mission1"]
            empty(root, own, folder.with_name("mission1"), first)

    with pytest.raises(ValueError, match="not the ones that were scored"):
        final_test.run(**study, smed=smed)
    assert not study["out"].exists()


def cover_history(first: str, last: str):
    """Make one old fault of channel_2 last from `first` to `last`."""

    def change(folder: Path) -> None:
        labels = pd.read_csv(folder / "labels.csv")
        row = (labels.ID == "id_1") & (labels.Channel == "channel_2")
        labels.loc[row, ["StartTime", "EndTime"]] = [first, last]
        labels.to_csv(folder / "labels.csv", index=False)

    return change


def test_a_channel_without_clean_history_is_found_before(tmp_path, monkeypatch, invented):
    # The history starts on 2006-11-02. SMED looks at windows from sample 750, 62.5 h later.
    everything = cover_history("2006-11-02T00:00:00Z", "2006-12-31T23:50:00Z")
    with pytest.raises(ValueError, match="channel_2: annotations cover everything"):
        check_changed(tmp_path, monkeypatch, invented, everything)


def test_an_event_still_open_in_another_channel_does_not_block(tmp_path, monkeypatch, invented):
    """SMED ignores an event that is not over everywhere, so it still has clean windows."""

    def change(folder: Path) -> None:
        cover_history("2006-11-02T00:00:00Z", "2006-12-31T23:50:00Z")(folder)
        labels = pd.read_csv(folder / "labels.csv")
        other = ["id_1", "channel_9", "2006-12-31T00:00:00Z", "2007-01-01T00:00:00Z"]
        labels.loc[len(labels)] = other
        labels.to_csv(folder / "labels.csv", index=False)
        channels = pd.read_csv(folder / "channels.csv")
        channels.loc[len(channels)] = ["channel_9", "NO"]
        channels.to_csv(folder / "channels.csv", index=False)

    check_changed(tmp_path, monkeypatch, invented, change)


def test_one_clean_window_is_enough(tmp_path, monkeypatch, invented):
    # The first window goes from 2006-11-04 14:30 to 22:45.
    almost = cover_history("2006-11-04T22:46:00Z", "2006-12-31T23:50:00Z")
    check_changed(tmp_path, monkeypatch, invented, almost)


def test_relative_folders_work_from_anywhere(study, monkeypatch):
    monkeypatch.chdir(study["out"].parent)
    data = Path(os.path.relpath(study["data"]))
    seen = []

    def smed(root: Path, plan: dict, folder: Path, out: Path) -> None:
        seen.extend([folder.is_absolute(), out.is_absolute()])
        FalseSmed()(root, plan, folder, out)

    final_test.run(**study | {"data": data, "out": Path("out")}, smed=smed)
    assert seen == [True] * 4
    assert (study["out"] / "summary.csv").exists()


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
