"""Training diagnostic. Run ensayo --out DIR for a completely invented rehearsal.

summary.csv compares A+ to each row. Difference is row volume minus A+ volume.
The selected total combines the thresholds selected separately in each window.
decisions.csv has one row per match (or one for an unmatched decision).
Look up notification:N within the same mission, window and policy.
"""

import argparse
import json
import os
import platform
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from functools import partial
from itertools import pairwise
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from esa_audit import training as tr
from esa_audit.controls import random_silence
from esa_audit.descriptors import simple_descriptor
from esa_audit.experiment import HOUR, prepare_window
from esa_audit.global_std import fit_global_std
from esa_audit.grid import annotated_mask, flags_to_active
from esa_audit.manifest import Manifest
from esa_audit.provenance import read_csv_hashed, sha256_file
from esa_audit.replay import Cooldown, replay

CONFIG_NAME = "gap1h-wait6h-ref168h-t0.5-contrast"
CONFIG = tr.configurations()[CONFIG_NAME]
LEVELS = np.arange(5, 20.25, 0.25)
DRAWS = 2000
TSPULSE_COMMITS = {
    "mission1": "85cd2141c452f6792428079fe43449836a8b0854",
    "mission2": "debbf9c9e4840996fdf4d968723d10b0ce6c6314",
}


def plus(case):
    w = case.window
    return replay(w.notes, w.matches, w.events, tr.memory(case, CONFIG), unannotated_is_normal=True)


def missing(*values):
    return any(pd.isna(v) or not np.isfinite(v) for v in values)


def choose(counts, target):
    if missing(target, *counts.values()):
        return None
    eligible = [s for s, n in counts.items() if n <= target]
    return min(eligible, key=lambda s: (target - counts[s], s), default=None)


def compare(kept, volume, other_kept, other_volume):
    if missing(kept, volume, other_kept, other_volume):
        return "not_evaluable"
    if (kept, volume) == (other_kept, other_volume):
        return "tie"
    if kept >= other_kept and volume <= other_volume:
        return "A+"
    if kept <= other_kept and volume >= other_volume:
        return "control"
    return "unresolved"


@dataclass
class Score:
    volume: int
    unannotated: int
    hours: float
    first: dict

    def __add__(self, other):
        if self.first.keys() & other.first.keys():
            raise ValueError("Fault scored in two windows")
        return Score(
            self.volume + other.volume,
            self.unannotated + other.unannotated,
            self.hours + other.hours,
            self.first | other.first,
        )


def scorer(w):
    # IDs restart in each window. Only score faults starting in this window.
    times = w.notes.set_index("notification_id").decision_time.to_dict()
    unmarked = times.keys() - set(w.matches.notification_id)
    hits = w.matches[w.matches.event_id.isin(w.baseline.alerted_anomaly_ids)]
    ordered = hits.assign(time=hits.notification_id.map(times)).sort_values("time")
    alerts = ordered.groupby("event_id").notification_id.agg(list).to_dict()

    def score(visible):
        first = {}
        for eid, ids in alerts.items():
            for nid in ids:
                if nid in visible:
                    first[eid] = times[nid]
                    break
        return Score(len(visible), len(visible & unmarked), w.valid_hours, first)

    return score


def summarize(score, base, old):
    kept = base.keys() & score.first.keys()
    lost = base.keys() - kept
    delays = [(score.first[e] - base[e]) / HOUR for e in kept]
    if missing(*delays):
        raise ValueError("Missing decision time")
    later = [d for d in delays if d > 0]
    valid = not missing(score.hours) and score.hours > 0

    def ids(values):
        return " ".join(sorted(values))

    return {
        "volume": score.volume,
        "unannotated": score.unannotated,
        "valid_hours": score.hours,
        "per_week": 168 * score.volume / score.hours if valid else None,
        "unannotated_per_1000h": 1000 * score.unannotated / score.hours if valid else None,
        "baseline": len(base),
        "retained": len(kept),
        "lost": ids(lost),
        "inherited": ids(old & lost),
        "new_losses": ids(lost - old),
        "recovered": ids(old - lost),
        "added": ids(score.first.keys() - kept),
        "earlier": sum(d < 0 for d in delays),
        "delayed": len(later),
        "median_hours": median(later) if later else None,
        "max_hours": max(later, default=None),
    }


def verify(name, rows):
    source = "entrenamiento" if name == "mission1" else "mission2"
    ref = pd.read_csv(
        Path(__file__).with_name(source + "-configuraciones.csv"), keep_default_na=False
    )
    if name == "mission2":
        ref = ref[ref.run == "m2-a-elegida"]
    ref = ref[(ref.config_id == CONFIG_NAME) & (ref.detector == "global_std")]
    if not rows or len(rows) != len(ref):
        raise ValueError("Missing published windows")
    actual = pd.DataFrame(rows)
    expected = ref.drop(columns=["config_id", "pair", "run", "selection"], errors="ignore")
    if set(actual) != set(expected) or actual.isna().any().any():
        raise ValueError("Missing counts for published windows")
    pd.testing.assert_frame_equal(
        actual,
        expected[actual.columns].reset_index(drop=True),
        check_dtype=False,
        rtol=0,
        atol=1e-8,
    )


def levels(grid, intervals, start, end):
    """Count strict GlobalSTD thresholds crossed, preserving the original float64 limits."""
    confirmed = tr.confirmed_before(intervals, start)
    index = grid.loc[start : end - tr.TICK].index
    ranks = np.zeros(len(index), dtype=np.uint8)
    scales = {}
    for col in grid:
        past = grid.loc[: start - tr.TICK, [col]]
        model = fit_global_std(past, annotated_mask(confirmed, past.index, [col]))
        scales[col] = model.std[col]
        x = grid.loc[start : end - tr.TICK, col].to_numpy(dtype=float)
        mu = model.mean[col]
        margins = LEVELS * scales[col]
        # searchsorted(left) excludes equality, even on the negative side.
        for sign in (1, -1):
            values = sign * x
            limits = sign * mu + margins
            hit = values > limits[0]
            ranks[hit] = np.maximum(ranks[hit], np.searchsorted(limits, values[hit]))
    return pd.Series(ranks, index=index), pd.Series(scales)


def invented(mission, i, index, rng):
    size = {"mission1": [342, 973, 2897, 3032], "mission2": [290, 150, 496]}[mission.name][i]
    positions = np.linspace(0, len(index) - int(7 * HOUR / mission.step), size, dtype=int)
    ranks = pd.Series(np.zeros(len(index), dtype=np.uint8), index=index)
    ranks.iloc[positions] = rng.integers(1, len(LEVELS) + 1, size=size)
    starts = index[positions[::12]]
    events = pd.DataFrame(
        {
            "event_id": [f"fake_{i}_{j}" for j in range(len(starts))],
            "start": starts,
            "end": starts + 18 * HOUR,
            "category": np.resize(["rare", "anomaly", "gap", "invalid", "rare"], len(starts)),
            "event_class": "fake",
            "subclass": "fake",
            "split": "train",
        }
    )
    spans = events[["event_id", "start", "end"]].assign(channel="fake")
    width = 174 if mission.name == "mission1" else 141

    def describe(period, config):
        return lambda t: rng.normal(size=width) * rng.choice([0.2, 0.9])

    return ranks, Manifest(events, spans), pd.Series(dtype=float), describe


def inputs(mission, data, folder, hashes):
    windows = list(pairwise(mission.boundaries))
    if any(not start < end <= mission.test_start for start, end in windows):
        raise ValueError("Outside training")
    if data is not None:
        root = tr.check_mission_folder(data / mission.name, mission.name)
        table, hashes["channels.csv"] = read_csv_hashed(root / "channels.csv")
        channels = table.loc[table.Target == "YES", "Channel"].tolist()
        tr.check_mission_folder(root, mission.name, channels=channels)
        manifest = tr.load_manifest(
            root, mission.name, before=mission.test_start, channels=table, hashes=hashes
        )
        grid = tr.open_telemetry(
            root / "channels",
            channels,
            folder / (mission.name + ".npy"),
            start=pd.Timestamp("2000-01-01"),
            end=mission.test_start,
            step=mission.step,
            hashes=hashes,
        )
        hashes["grid.npy"] = sha256_file(folder / (mission.name + ".npy"))

        def describe(period, config):
            return partial(
                simple_descriptor,
                grid,
                window=config.window,
                reference=config.reference,
                scale=period.scale,
            )

    rng = np.random.default_rng(0)
    for i, (start, end) in enumerate(windows):
        if data is None:
            index = pd.date_range(start, end, freq=mission.step, inclusive="left")
            ranks, manifest, scale, describe = invented(mission, i, index, rng)
        else:
            ranks, scale = levels(grid, manifest.intervals, start, end)
        active = flags_to_active((ranks > 0).to_frame(), step=mission.step)
        period = tr.Period(start, end, {"global_std": active}, scale)
        (case,) = tr.prepare(manifest, [period], CONFIG, describe, test_start=mission.test_start)
        counts, decisions = tr.measure(case, tr.memory(case, CONFIG))
        yield counts, case, decisions, ranks, manifest


def window_scores(mission, i, item, log):
    _, case, original, ranks, manifest = item
    w = case.window
    score = scorer(w)
    ids = w.notes.notification_id.tolist()
    results = {5.0: score(set(ids))}
    unmarked = set(ids) - set(w.matches.notification_id)
    for name, decisions in (("A", original), ("A+", plus(case))):
        results[name] = score(set(decisions.loc[decisions.emitted, "notification_id"]))
        notes = w.notes.merge(decisions, on="notification_id", validate="1:1")
        notes["unannotated"] = notes.notification_id.isin(unmarked)
        notes["source_unannotated"] = notes.reason.isin({f"notification:{n}" for n in unmarked})
        log.append(
            notes.merge(w.matches, how="left", on="notification_id").assign(
                mission=mission.name, window=case.period, policy=name
            )
        )
    start, end = mission.boundaries[i : i + 2]
    counts = {5.0: len(ids)}
    for j, sigma in enumerate(LEVELS[1:], 1):
        active = flags_to_active((ranks > j).to_frame(), step=mission.step)
        control = prepare_window(
            active, manifest, CONFIG, start=start, end=end, test_start=mission.test_start
        )
        counts[sigma] = len(control.notes)
        results[sigma] = scorer(control)(set(control.notes.notification_id))
    selected = choose(counts, results["A+"].volume)
    if selected is not None:
        results["selected"] = results[selected]
    for days in (1, 3, 7):
        decisions = replay(w.notes, w.matches, w.events, Cooldown(days * tr.DAY))
        results[f"cooldown_{days}d"] = score(
            set(decisions.loc[decisions.emitted, "notification_id"])
        )
    silent = len(ids) - results["A+"].volume
    for draw, seed in enumerate(np.random.default_rng(i).integers(0, 2**63, size=DRAWS)):
        results[f"draw_{draw}"] = score(random_silence(ids, silenced=silent, seed=int(seed)))
    return results, selected


def report(name, window, scores, selected):
    base = scores[5.0].first
    old = base.keys() - scores["A"].first.keys()
    target = scores["A+"]
    kept = len(base.keys() & target.first.keys()) if base else None
    for method, score in scores.items():
        row = summarize(score, base, old)
        yield dict(
            mission=name,
            window=window,
            method=method,
            selected_sigma=selected if method == "selected" else None,
            difference=None
            if missing(score.volume, target.volume)
            else score.volume - target.volume,
            comparison=compare(kept, target.volume, row["retained"], score.volume),
            **row,
        )
    if "selected" not in scores:
        yield {"mission": name, "window": window, "method": "selected", "comparison": "unresolved"}


def check_inputs(data, mission, files, reference):
    """Compare with independent records, then recheck the files read during preparation."""
    name = mission.name
    root = data / name
    note = json.loads(reference.read_text(encoding="utf8"))
    if note["commit"] != TSPULSE_COMMITS[name] or note.get("invented", False) is not False:
        raise ValueError(f"TSPulse reference mismatch: {name}")
    channels = {k: v for k, v in files.items() if k.endswith(".parquet")}
    for start, end in pairwise(mission.boundaries):
        window = tr.window_name(start, end)
        origin = note["origins"][window]
        if origin["grid"] != files["grid.npy"]:
            raise ValueError(f"TSPulse grid mismatch: {window}")
        for filename in ("labels.csv", "anomaly_types.csv", "channels.csv"):
            if origin["annotations"][filename] != files[filename]:
                raise ValueError(f"TSPulse mismatch: {window}/{filename}")
        path = root / "smed" / f"{window}.json"
        smed = json.loads(path.read_text(encoding="utf8"))
        if not channels or smed["channels_sha256"] != channels:
            raise ValueError(f"SMED channel mismatch: {window}")
        if smed["labels_sha256"] != {"labels.csv": files["labels.csv"]}:
            raise ValueError(f"SMED label mismatch: {window}")
    for filename, digest in files.items():
        if filename == "grid.npy":  # Temporary, already compared with TSPulse.
            continue
        directory = root / "channels" if filename in channels else root
        if sha256_file(directory / filename) != digest:
            raise ValueError(f"Input changed during preparation: {name}/{filename}")


def run(data, folder, hashes, references=None):
    prepared = {}
    for name, mission in tr.MISSIONS.items():
        hashes[name] = {}
        # Exhaust the generator so its grid and descriptor release the Windows file mapping.
        with TemporaryDirectory(dir=folder) as temp:
            prepared[name] = list(inputs(mission, data, Path(temp), hashes[name]))
        if data is not None:
            verify(name, [item[0] for item in prepared[name]])

    # Both missions must reproduce A before the first A+ decision.
    if data is not None:
        for name, files in hashes.items():
            check_inputs(data, tr.MISSIONS[name], files, references[name])
        reserve(data, hashes)
    rows, log = [], []
    for name, items in prepared.items():
        totals = {}
        for i, item in enumerate(items):
            scores, selected = window_scores(tr.MISSIONS[name], i, item, log)
            rows.extend(report(name, item[1].period, scores, selected))
            if i == 0:
                totals = scores
            else:
                totals = {k: v + scores[k] for k, v in totals.items() if k in scores}
        rows.extend(report(name, "total", totals, None))
    return pd.DataFrame(rows), pd.concat(log, ignore_index=True)


def reserve(data, hashes):
    if tr.git("status", "--porcelain"):
        raise ValueError("A clean working tree is required")
    mark = data / "avisos-sin-anotar.json"
    pending = {"commit": tr.git("rev-parse", "HEAD"), "inputs": hashes, "finished": False}
    if mark.exists():
        if json.loads(mark.read_text(encoding="utf8")) != pending:
            raise ValueError(f"Run finished or commit or inputs changed: {mark}")
        print("Repeating an interrupted run with the same commit and inputs")
        return
    with mark.open("x", encoding="utf8") as file:
        json.dump(pending, file)


def write_mark(mark, record):
    temp = mark.with_suffix(".tmp")
    temp.write_text(json.dumps(record), encoding="utf8")
    temp.replace(mark)


def finish(mark, ready):
    """Recover either side of the final rename without measuring again."""
    out = mark.parent / ready["out"]
    if not out.exists():
        out.with_name(out.name + ".partial").rename(out)
    if any(not (out / name).is_file() for name in ("summary.csv", "decisions.csv", "run.json")):
        raise ValueError("Incomplete output")
    meta = json.loads((out / "run.json").read_text(encoding="utf8"))
    if meta["invented"] or meta["commit"] != ready["commit"] or meta["inputs"] != ready["inputs"]:
        raise ValueError("Output does not match the reservation")
    write_mark(mark, ready | {"finished": True})


def execute(data, out, references):
    """Hold the lock from the first check until the result is marked finished."""
    if data is None:
        return publish(data, out, references)
    mark = data / "avisos-sin-anotar.json"
    # SQLite releases the file lock even if the process dies.
    with closing(sqlite3.connect(data / "avisos-sin-anotar.lock", timeout=0)) as lock:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            raise ValueError("Cannot lock data; another measurement may be in progress") from error
        if mark.exists():
            saved = json.loads(mark.read_text(encoding="utf8"))
            if saved["finished"]:
                raise ValueError("Measurement already finished")
            if "out" in saved:
                finish(mark, saved)
                print("Finished publishing the previous measurement")
                return
        if tr.git("status", "--porcelain"):
            raise ValueError("Working tree is not clean")
        publish(data, out, references)


def publish(data, out, references):
    fake = data is None
    partial = out.with_name(out.name + ".partial")
    if out.exists() or partial.exists():
        raise ValueError("Use a new output directory")
    if not fake:
        relative = os.path.relpath(out, data)
    start = time.perf_counter()
    partial.mkdir(parents=True)
    hashes = {}
    summary, log = run(data, partial, hashes, references)
    for name, table in [("summary", summary), ("decisions", log)]:
        table.assign(invented=fake).to_csv(partial / (name + ".csv"), index=False)
    meta = {
        "invented": fake,
        "commit": tr.git("rev-parse", "HEAD"),
        "dirty": bool(tr.git("status", "--porcelain")),
        "seed": 0,
        "draws": DRAWS,
        "config": CONFIG_NAME,
        "inputs": hashes,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "seconds": time.perf_counter() - start,
        "peak_mb": tr.peak_memory_mb(),
    }
    (partial / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf8")
    if fake:
        partial.rename(out)
    else:
        mark = data / "avisos-sin-anotar.json"
        ready = json.loads(mark.read_text(encoding="utf8")) | {"out": relative}
        write_mark(mark, ready)
        finish(mark, ready)
    print(f"invented={fake} seconds={meta['seconds']:.1f} peak_MB={meta['peak_mb']:.1f}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=["ensayo", "medir"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--tspulse", type=Path, nargs=2, metavar=("M1_JSON", "M2_JSON"))
    parser.add_argument("--autorizado", action="store_true")
    args = parser.parse_args(argv)
    if args.mode == "ensayo":
        if args.data or args.autorizado or args.tspulse:
            parser.error("Invented rehearsal takes only --out")
        execute(None, args.out.resolve(), None)
    else:
        if not (args.data and args.autorizado and args.tspulse):
            parser.error("Measurement needs --data, --tspulse and explicit --autorizado")
        references = dict(zip(("mission1", "mission2"), args.tspulse, strict=True))
        execute(args.data.resolve(), args.out.resolve(), references)


if __name__ == "__main__":
    main()
