"""Run the final test once, with everything taken from a frozen protocol.

    python -m esa_audit.final_test rehearse --out DIR
    python -m esa_audit.final_test check --protocol JSON --data DIR --commit SHA --out DIR
    python -m esa_audit.final_test measure ... --authorized

`rehearse` does everything with invented signals in a separate clone. `check` finds what could
fail before the only attempt is used. `measure` claims it, runs and publishes any result.
See docs/superpowers/plans/2026-12-29-ejecutor-prueba-final.md.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import fields
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from esa_audit.descriptors import simple_descriptor
from esa_audit.experiment import Config
from esa_audit.figure import render_svg
from esa_audit.global_std import fit_global_std
from esa_audit.grid import annotated_mask
from esa_audit.manifest import (
    TEST_START,
    Manifest,
    known_rare_ids,
    rare_ids_overlapping_anomalies,
)
from esa_audit.protocol import (
    FrozenProtocol,
    claims_folder,
    committed_protocol,
    git,
    open_claim,
    parse_frozen,
    read_claim,
    require_clean,
    save_claim,
    study_lock,
)
from esa_audit.provenance import read_csv_hashed, read_parquet_hashed, sha256_file
from esa_audit.replay import AlwaysEmit, Cooldown
from esa_audit.training import (
    DAY,
    MISSIONS,
    TICK,
    Case,
    Period,
    check_mission_folder,
    confirmed_before,
    decision_table,
    judge,
    load_manifest,
    measure,
    memory,
    open_telemetry,
    peak_memory_mb,
    perfect_class,
    prepare,
    scored_matches,
)
from esa_audit.verdict import Verdict, format_markdown

MAIN_MISSION = "mission1"  # Mission2 has 6 faults in the test: it is described, never judged.
SMED_SAMPLES = 851  # 750 of reference, 100 of its window and one more. With fewer it stops.
SmedRunner = Callable[[Path, dict[str, Any], Path, Path], None]


def smed_plan(name: str, protocol: FrozenProtocol, data: Path) -> dict[str, Any]:
    """Say exactly what SMED may read. The claim stores it and SMED compares it."""
    table = pd.read_csv(data / name / "channels.csv")
    mission = protocol.missions[name]
    return {
        "mission": name,
        "warmup_start": mission.history_start.isoformat(),
        "score_start": TEST_START[name].isoformat(),
        "score_end": mission.end.isoformat(),
        "channels": table.loc[table["Target"] == "YES", "Channel"].tolist(),
        "max_gap": str(protocol.smed_max_gap),
    }


def smed_command(root: Path) -> list[str]:
    tool = root / "tools" / "smed"
    return ["uv", "run", "--locked", "--project", str(tool), "python", str(tool / "run_smed.py")]


def run_smed(root: Path, plan: dict[str, Any], folder: Path, out: Path) -> None:
    """Run SMED in its own environment with the claim that allows the test period."""
    options = {
        "--channels-dir": folder / "channels",
        "--labels": folder / "labels.csv",
        "--mission": plan["mission"],
        "--warmup-start": plan["warmup_start"],
        "--score-start": plan["score_start"],
        "--score-end": plan["score_end"],
        "--max-gap": plan["max_gap"],
        "--out": out,
        "--claim": claims_folder(root) / "final.json",
    }
    words = [str(word) for option in options.items() for word in option]
    clean = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    command = [*smed_command(root), *words, "--channels", *plan["channels"]]
    subprocess.run(command, cwd=root, env=clean, check=True)


def smed_alarms(
    path: Path, plan: dict[str, Any], commit: str, files: dict[str, str]
) -> tuple[pd.DataFrame, str]:
    """Read the alarms and their hash, if their note proves the same commit, plan and inputs."""
    note = json.loads(path.with_suffix(".json").read_text(encoding="utf8"))
    active, digest = read_parquet_hashed(path)
    dates = {key: plan[key] for key in ("warmup_start", "score_start", "score_end")}
    expected = {
        "commit": commit,
        "uncommitted_changes": False,
        "mission": plan["mission"],
        "dates": dates,
        "channels": plan["channels"],
        "labels_sha256": {"labels.csv": files["labels.csv"]},
        "channels_sha256": {
            f"{name}.parquet": files[f"channels/{name}.parquet"] for name in plan["channels"]
        },
        "output_sha256": {path.name: digest},
    }
    wrong = [key for key, value in expected.items() if note.get(key) != value]
    if wrong or note["parameters"]["max_gap"] != plan["max_gap"]:
        raise ValueError(f"SMED alarms of {plan['mission']} differ in {wrong or 'max_gap'}")
    return active, digest


def config_of(protocol: FrozenProtocol) -> Config:
    return Config(**{field.name: getattr(protocol, field.name) for field in fields(Config)})


def last_sample(
    path: Path, first: pd.Timestamp, cut: pd.Timestamp, known: pd.DataFrame
) -> pd.Timestamp:
    """Return when a channel ends, after rejecting what would stop SMED halfway."""
    table = pd.read_parquet(path, columns=["timestamp", "value"])
    time, values = table["timestamp"], table["value"].to_numpy("float32", na_value=np.nan)
    if not time.is_monotonic_increasing or not np.isfinite(values).all():
        raise ValueError(f"{path.stem}: unsorted times or values that are not finite")
    before = time[time.between(first, cut, inclusive="left")].to_numpy()
    if min(len(before), (time >= cut).sum()) < SMED_SAMPLES:
        raise ValueError(f"{path.stem}: SMED needs {SMED_SAMPLES} samples on each side of the cut")
    # SMED learns its threshold from windows of 100 samples, one every 5, without annotations.
    windows = np.arange(750, len(before) - 100, 5)
    for event in known[known["channel"] == path.stem].itertuples():
        windows = windows[(before[windows] > event.end) | (before[windows + 99] < event.start)]
    if len(windows) == 0:
        raise ValueError(f"{path.stem}: annotations cover everything SMED could learn from")
    return time.iloc[-1]


def read_labels(folder: Path, name: str) -> Manifest:
    """Return every event, or say that the tables are wrong without naming any."""
    dates = pd.read_csv(folder / "labels.csv")[["StartTime", "EndTime"]]
    try:
        manifest = load_manifest(folder, name, before=pd.Timestamp.max)
    except ValueError:
        manifest = None  # The original message would show an event ID.
    if manifest is None or dates.isna().any(axis=None):
        raise ValueError(f"{name}: the labels or their types are not valid")
    if (manifest.intervals["end"] < manifest.intervals["start"]).any():
        raise ValueError(f"{name}: an annotation ends before it starts")
    return manifest


def known_to_smed(folder: Path, manifest: Manifest, cut: pd.Timestamp) -> pd.DataFrame:
    """Return the annotations that SMED will avoid while it learns: `load_prior_labels`.

    It waits until the event is over in every channel, also in those that are not targets.
    """
    labels = pd.read_csv(folder / "labels.csv")
    ends = pd.to_datetime(labels["EndTime"], format="mixed", utc=True).dt.tz_localize(None)
    late = labels.loc[ends >= cut, "ID"]
    return manifest.intervals[~manifest.intervals["event_id"].isin(late)]


def count_test_events(manifest: Manifest, cut: pd.Timestamp) -> tuple[int, int, int]:
    """Count the faults, the rare events and the rare events that can be repeats."""
    events = manifest.events
    events = events.assign(split=np.where(events["start"] >= cut, "test", "train"))
    kinds = events.loc[events["split"] == "test", "category"]
    repeats = known_rare_ids(events) - rare_ids_overlapping_anomalies(manifest)
    return (kinds == "anomaly").sum(), (kinds == "rare").sum(), len(repeats)


def check(
    protocol_path: Path, data: Path, commit: str, out: Path
) -> tuple[Path, FrozenProtocol, dict[str, Any]]:
    """Find what could fail, without claiming, running a detector or showing any event.

    It reads the channels and labels, also after the cut, to see that they are complete.
    """
    data, out = data.resolve(), out.resolve()  # SMED runs from another folder.
    root, head, contents = committed_protocol(protocol_path)
    require_clean(root, protocol_path, head)
    protocol = parse_frozen(contents)
    if head != commit:
        raise RuntimeError(f"HEAD is {head}, not the approved commit {commit}")
    # SMED refuses a dirty repository: find it now, not after claiming the only attempt.
    if git(["status", "--porcelain"], root):
        raise RuntimeError("Uncommitted or untracked files in the repository")
    if out.is_relative_to(root):
        raise ValueError("The output must be outside the repository")
    remotes = git(["remote"], root)
    if protocol.invented and remotes:
        raise RuntimeError("Invented data only runs in a separate clone without remotes")
    if not protocol.invented:
        git(["merge-base", "--is-ancestor", head, "origin/main"], root)

    grids = 0
    for name, mission in protocol.missions.items():
        folder = check_mission_folder(data / name, name, channels=sorted(mission.channels))
        for file, digest in mission.files.items():
            if sha256_file(folder / file) != digest:
                raise ValueError(f"{name}/{file} is not the frozen file")
        if set(smed_plan(name, protocol, data)["channels"]) != mission.channels:
            raise ValueError(f"{name}: the frozen channels are not the target channels")
        manifest, cut = read_labels(folder, name), TEST_START[name]
        events = manifest.events
        counts = count_test_events(manifest, cut)
        if counts != (mission.faults, mission.rares, mission.known_rares):
            raise ValueError(f"{name}: the number of events is not the frozen one")
        if ((events["start"] < cut) & (events["end"] >= cut)).any():
            raise ValueError(f"{name}: an event crosses the test start; decide its rule first")
        known = known_to_smed(folder, manifest, cut)
        start = mission.history_start
        last = max(
            last_sample(folder / "channels" / f"{channel}.parquet", start, cut, known)
            for channel in sorted(mission.channels)
        )
        # Only one end is valid: choosing it could leave events out or change the last decisions.
        if mission.end != max(last, events["end"].max()).normalize() + DAY:
            raise ValueError(f"{name}: end must be the midnight after the last data")
        steps = (mission.end - mission.history_start) // MISSIONS[name].step
        grids = max(grids, steps * len(mission.channels) * 4)
    out.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(out.parent).free < 2 * grids + 2**30:
        raise OSError(f"Not enough free space next to {out}")
    subprocess.run([*smed_command(root), "--help"], cwd=root, check=True, capture_output=True)
    plan = {
        "commit": head,
        "protocol_sha256": hashlib.sha256(contents).hexdigest(),
        "invented": protocol.invented,
        "out": str(out),
        "smed": {name: smed_plan(name, protocol, data) for name in protocol.missions},
    }
    return root, protocol, plan


def prepare_mission(
    name: str, protocol: FrozenProtocol, folder: Path, active: pd.DataFrame, grid_path: Path
) -> Case:
    """Learn from everything before the test start and describe every notification after it."""
    mission, start = protocol.missions[name], TEST_START[name]
    hashes: dict[str, str] = {}
    table, hashes["channels.csv"] = read_csv_hashed(folder / "channels.csv")
    manifest = load_manifest(folder, name, before=mission.end, hashes=hashes, channels=table)
    channel_hashes: dict[str, str] = {}
    grid = open_telemetry(
        folder / "channels",
        table.loc[table["Target"] == "YES", "Channel"].tolist(),
        grid_path,
        start=mission.history_start,
        end=mission.end,
        step=MISSIONS[name].step,
        hashes=channel_hashes,
    )
    if (
        hashes | {f"channels/{key}": value for key, value in channel_hashes.items()}
        != mission.files
    ):
        raise ValueError(f"{name}: the inputs changed after the check")
    known = confirmed_before(manifest.intervals, start)
    past = grid.loc[: start - TICK]
    scale = {
        channel: fit_global_std(past[[channel]], annotated_mask(known, past.index, [channel])).std[
            channel
        ]
        for channel in grid
    }

    def describe(period: Period, config: Config) -> Any:
        return partial(
            simple_descriptor,
            grid,
            window=config.window,
            reference=config.reference,
            scale=period.scale,
        )

    period = Period(start, mission.end, {"smed": active}, pd.Series(scale))
    # `test_start` limits what `prepare` may score. Only this authorized run moves it.
    [case] = prepare(manifest, [period], config_of(protocol), describe, test_start=mission.end)
    return case


def score(
    name: str, case: Case, protocol: FrozenProtocol
) -> tuple[dict[str, pd.DataFrame], Verdict]:
    """Compare the memory with its controls on the same notifications."""
    policies = {
        "always_emit": AlwaysEmit(),
        "memory": memory(case, config_of(protocol)),
        **{f"cooldown_{d / DAY:g}d": Cooldown(d) for d in protocol.cooldowns},
        "oracle_class": perfect_class(case.window),  # Knows what nobody knows in practice.
    }
    rows, decisions = [], []
    for policy, rule in policies.items():
        counts, decided = measure(case, rule)
        rows.append({"policy": policy} | counts)
        decisions.append(decision_table(case, decided).assign(policy=policy))
        if policy == "memory":
            verdict = judge([case], [decided], repeats=protocol.random_repeats, seed=protocol.seed)
    points = pd.DataFrame(verdict.random_points, columns=["lost", "avoided"])
    base = rows[0]
    rows.append(
        {
            "policy": "random_mean",
            "alerted_anomalies": base["alerted_anomalies"],
            "lost_anomalies": points["lost"].mean(),
            "baseline_known_rares": base["baseline_known_rares"],
            "alerted_known_rares": base["baseline_known_rares"] - points["avoided"].mean(),
            "as_good_as_memory": verdict.random_matches.hits,
            "repeats": verdict.random_matches.total,
        }
    )
    decisions = pd.concat(decisions, ignore_index=True)
    # First time that each event reaches the operator, with and without memory.
    own = decisions[decisions.policy == "memory"][["notification_id", "decision_time", "emitted"]]
    seen = scored_matches(case).merge(own, on="notification_id")
    keys = ["event_id", "category", "event_class"]
    events = (
        seen.groupby(keys, dropna=False)["decision_time"]
        .min()
        .rename("without_memory")
        .reset_index()
    )
    first = seen[seen.emitted].groupby("event_id")["decision_time"].min()
    events["with_memory"] = first.reindex(events["event_id"]).to_numpy()
    events["delay_hours"] = (events.with_memory - events.without_memory) / pd.Timedelta("1h")
    # Every event of the period with its notifications. Without any, the detector missed it.
    window = case.window
    truth = window.events[window.events.split == "test"].drop(columns="split")
    matches = truth.merge(window.matches, on="event_id", how="left")
    matches["notification_id"] = matches["notification_id"].astype("Int64")
    matches["known_rare"] = matches.event_id.isin(window.known_rare)
    matches["overlaps_fault"] = matches.event_id.isin(window.overlapping_rare)
    tables = {
        "summary": pd.DataFrame(rows),
        "decisions": decisions,
        "events": events,
        "matches": matches,
    }
    return {file: table.assign(mission=name) for file, table in tables.items()}, verdict


def measure_all(
    root: Path,
    protocol: FrozenProtocol,
    plan: dict[str, Any],
    data: Path,
    work: Path,
    smed: SmedRunner,
) -> None:
    """Fill the output folder. Repeating it after a cut gives the same tables."""
    began = time.perf_counter()
    results, scored = [], {}
    label = "INVENTED DATA. " if protocol.invented else ""
    for name in protocol.missions:
        folder, alarms = data / name, work / f"smed-{name}.parquet"
        own = plan["smed"][name]
        if not alarms.with_suffix(".json").exists():  # SMED writes its note last.
            smed(root, own, folder, alarms)
        files = protocol.missions[name].files
        active, scored[alarms.name] = smed_alarms(alarms, own, plan["commit"], files)
        with tempfile.TemporaryDirectory(dir=work.parent, ignore_cleanup_errors=True) as temporary:
            case = prepare_mission(name, protocol, folder, active, Path(temporary) / "grid.npy")
            tables, verdict = score(name, case, protocol)
        results.append(tables)
        if name == MAIN_MISSION:
            title = f"{label}Final test, {name}"
            text = format_markdown(verdict, title=title, synthetic=protocol.invented)
            (work / "verdict.md").write_text(text, encoding="utf8")
            svg = render_svg(verdict, title=title, synthetic=protocol.invented)
            (work / "verdict.svg").write_text(svg, encoding="utf8")
            status = verdict.status
    for file in results[0]:
        table = pd.concat([tables[file] for tables in results], ignore_index=True)
        table["invented"] = protocol.invented
        table.to_csv(work / f"{file}.csv", index=False)
    outputs = {path.name: sha256_file(path) for path in sorted(work.iterdir())}
    outputs.pop("run.json", None)
    if any(outputs[file] != digest for file, digest in scored.items()):
        raise ValueError("The SMED alarms are not the ones that were scored")
    # The output path stays out: it would show folders of this computer.
    record = {key: value for key, value in plan.items() if key != "out"} | {
        "verdict": {MAIN_MISSION: status, "mission2": "descriptive: too few faults to judge"},
        "versions": {"python": platform.python_version()}
        | {name: version(name) for name in ("numpy", "pandas", "pyarrow")},
        "outputs_sha256": outputs,
        "seconds": round(time.perf_counter() - began, 1),
        "peak_memory_mb": round(peak_memory_mb()),
    }
    (work / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf8")


def run(
    protocol_path: Path,
    data: Path,
    commit: str,
    out: Path,
    *,
    correction: str | None = None,
    smed: SmedRunner = run_smed,
) -> None:
    """Claim the only attempt, measure and publish. An interrupted run can continue."""
    data, out = data.resolve(), out.resolve()
    root, protocol, plan = check(protocol_path, data, commit, out)
    folder, work = claims_folder(root), out.with_name(out.name + ".partial")
    with study_lock(folder):
        old = read_claim(folder)
        fresh = old is None or old["out"] != plan["out"]
        if fresh and (out.exists() or work.exists()):
            raise FileExistsError(f"Expected a new output folder: {out}")
        claim = open_claim(folder, plan, correction=correction)
        if claim["state"] == "started":
            work.mkdir(exist_ok=True)
            measure_all(root, protocol, plan, data, work, smed)
            claim |= {"state": "measured", "run_sha256": sha256_file(work / "run.json")}
            save_claim(folder, claim)
        if not out.exists():
            work.rename(out)
        recorded = json.loads((out / "run.json").read_text(encoding="utf8"))["outputs_sha256"]
        recorded["run.json"] = claim["run_sha256"]  # It must be the run that was claimed.
        if any(sha256_file(out / name) != digest for name, digest in recorded.items()):
            raise ValueError("The output changed before it was published")
        claim["state"] = "published"
        save_claim(folder, claim)
    print(f"{'INVENTED DATA. ' if protocol.invented else ''}Published in {out}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("mode", choices=["rehearse", "check", "measure"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--protocol", type=Path)
    parser.add_argument("--data", type=Path, help="folder with mission1 and mission2")
    parser.add_argument("--commit", help="full SHA of the approved commit")
    parser.add_argument("--authorized", action="store_true", help="the user approved this run")
    parser.add_argument("--correction", help="written reason to repeat with a corrected commit")
    args = parser.parse_args(argv)
    given = [args.protocol, args.data, args.commit]
    if args.mode == "rehearse":
        if any(given) or args.authorized or args.correction:
            parser.error("rehearse only takes --out")
        from esa_audit.rehearsal import rehearse

        rehearse(args.out)
        return
    if not all(given):
        parser.error("Expected --protocol, --data and --commit")
    if args.mode == "check":
        check(args.protocol, args.data, args.commit, args.out)
        print("Ready. Nothing was claimed or measured.")
    elif not args.authorized:
        parser.error("measure uses the only attempt: it needs --authorized")
    else:
        run(args.protocol, args.data, args.commit, args.out, correction=args.correction)


if __name__ == "__main__":
    sys.exit(main())
