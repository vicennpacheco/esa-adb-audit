"""Measure TSPulse on Mission2 as tspulse-mission2-protocolo.md says. Training data only.

There are three steps: `preparar` describes every alert with A and cuts the input of the model,
tools/tspulse/encode.py runs the model twice in its own environment and `medir` compares the
three cases that TSPulse finds most alike with the three most recent ones. It is measured once.
Do not run any step on real data until another provider has reviewed it and the director orders it.
"""

import argparse
import json
from collections.abc import Callable, Mapping, Sequence
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd
from diagnostico_parecido import Case
from pesos import save
from tspulse import REVISION, Shapes, checked_vectors, load_inputs, prepare_all

from esa_audit.memory import TIE, Example
from esa_audit.precedents import (
    REPEATS,
    SHOWN,
    make_panels,
    past_cases,
    permutations,
    score_events,
    upper_limit,
)
from esa_audit.training import MISSIONS, git

# What the rehearsal without telemetry already found. Anything else means that there is an error.
EXPECTED = {
    "rares": 160,
    "rare_alerts": 157,
    "faults": 13,
    "recent_only_normal": 13,
    "any_only_normal": 6,
    "chance_only_normal": 10.22,
    # Rares, hits of the calendar, hits of any kind and hits by chance.
    "all": [160, 117, 114, 79.75],
    "all but class_19": [66, 32, 30, 25.54],
    "class_19": [94, 85, 84, 54.21],
    "class_30": [27, 8, 6, 6.2],
    "class_20": [22, 18, 18, 13.05],
    "class_18": [9, 4, 4, 6.05],
    "other": [8, 2, 2, 0.24],
}
ENOUGH_HITS = 133  # Condition a: ten points more than the calendar, 117 + 16.
MOST_ONLY_NORMAL = 1  # Condition b: 15 % of 13 anomalies. One that shows nothing counts too.
MAIN_CLASS = "class_19"
ALERT = ["window", "notification_id"]  # Alerts of different windows may share a number.
EVENT = ["event_id", "category", "event_class", "clear", "notification_id"]
# What is scored and its descriptor. Only the first one is judged. The second one chooses among the
# normal cases, like the calendar. If every case has a descriptor, only likeness and date differ.
NORMALS = "TSPulse, only normals"
VARIANTS = {"TSPulse": "TSPulse", NORMALS: "TSPulse", "A": "A"}


# The controls. They never see a descriptor.


def show(case: Case, cases: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Show the first three cases of each alert. Return the panels and the score of each event."""
    panels = make_panels(cases, case.window.notes.notification_id, np.inf)
    return panels, score_events(case.first, cases, panels, np.inf)


def tied_dates(latest: pd.DataFrame) -> set[int]:
    """Return the alerts where the identifier, and not the date, decided the third place."""
    dates = latest.groupby("notification_id").known_since
    return {
        alert
        for alert, own in dates
        if len(own) > SHOWN and own.iloc[SHOWN] == own.iloc[SHOWN - 1]
    }


def count_episodes(units: pd.Series) -> pd.Series:
    """Count the cases of each panel that are answered episodes. The rest are of the archive."""
    return units.str.split().map(lambda names: sum(n.startswith("episode:") for n in names))


def controls(case: Case) -> pd.DataFrame:
    """Score chance, the calendar ("recent") and the last three cases of any kind ("any").

    Every alert and every example gets the same vector, so no case is ever left out.
    """
    same = np.zeros(1)
    alerts = dict.fromkeys(case.window.notes.notification_id, same)
    archive = [Example(row.key, same, row.label) for row in case.moments.itertuples()]
    known = past_cases(case.window, alerts, archive, case.manifest.events.set_index("event_id"))
    # The most recent first. In a tie, the one with the last identifier.
    latest = known.sort_values(["known_since", "unit"], ascending=False)
    orders = {"recent": latest[~latest.anomaly.astype(bool)], "any": latest}
    scores = {name: show(case, cases)[1] for name, cases in orders.items()}
    chance = scores["any"][["cases", "chance_hit", "chance_only_normal"]]
    table = scores["any"][EVENT].join(chance.rename(columns={"cases": "known"}))
    episodes = known[known.unit.str.startswith("episode:")].groupby("notification_id").size()
    table = table.assign(
        known_faults=scores["any"].cases - scores["any"].normals,
        known_episodes=table.notification_id.map(episodes).fillna(0).astype(int),
        recent_tied=table.notification_id.isin(tied_dates(orders["recent"])),
    )
    for name, scored in scores.items():
        own = scored[["hit", "only_normal"]].assign(units=scored.shown_units)
        table = table.join(own.add_prefix(f"{name}_"))
    return table.assign(window=case.name)


def scored_rares(events: pd.DataFrame) -> pd.DataFrame:
    """Keep the rares that can be scored: those whose alert covers rares of only one class."""
    return events[(events.category == "rare") & events.clear.astype(bool)]


def known_figures(events: pd.DataFrame) -> dict[str, object]:
    """Count what does not depend on the signal: the table of the protocol."""
    rares, faults = scored_rares(events), events[events.category == "anomaly"]
    figures = {
        "rares": len(rares),
        "rare_alerts": len(rares.drop_duplicates(ALERT)),
        "faults": len(faults),
        "recent_only_normal": int(faults.recent_only_normal.sum()),
        "any_only_normal": int(faults.any_only_normal.sum()),
        "chance_only_normal": round(float(faults.chance_only_normal.sum()), 2),
    }
    named = rares.event_class.where(rares.event_class.isin(list(EXPECTED)), "other")
    rest = rares[rares.event_class != MAIN_CLASS]
    for name, own in [("all", rares), (f"all but {MAIN_CLASS}", rest), *rares.groupby(named)]:
        hits = [int(own.recent_hit.sum()), int(own.any_hit.sum())]
        figures[name] = [len(own), *hits, round(float(own.chance_hit.sum()), 2)]
    return figures


def check_figures(events: pd.DataFrame, expected: Mapping[str, object]) -> None:
    """Stop if the controls do not give the figures of the protocol."""
    found = known_figures(events)
    wrong = [
        f"{name}: {found.get(name)}, not {expected[name]}"
        for name in expected
        if found.get(name) != expected[name]
    ]
    if wrong:
        raise ValueError(f"There is an error, so TSPulse was not scored. {'; '.join(wrong)}")


# A descriptor beside the controls.


def in_common(shown: pd.Series, others: pd.Series) -> list[int]:
    """Count the cases that two panels share in each row."""
    pairs = zip(shown, others, strict=True)
    return [len(set(one.split()) & set(other.split())) for one, other in pairs]


def beside(scored: pd.DataFrame, known: pd.DataFrame) -> pd.DataFrame:
    """Put the score of a descriptor beside the controls of the same events."""
    names = {name: f"{name}_available" for name in ("chance_hit", "chance_only_normal")}
    own = ["event_id", "cases", "shown", "shown_units", "hit", "only_normal", *names]
    table = known.merge(scored[own].rename(columns=names), on="event_id", validate="one_to_one")
    return table.assign(
        also_recent=in_common(table.shown_units, table.recent_units),
        also_any=in_common(table.shown_units, table.any_units),
        shown_episodes=count_episodes(table.shown_units),
    )


def tied_at_the_end(cases: pd.DataFrame) -> int:
    """Count the alerts where the last case shown and the first one left out are equally far."""
    distances = cases.groupby("notification_id").distance
    return sum(
        len(own) > SHOWN and own.iloc[SHOWN] - own.iloc[SHOWN - 1] <= TIE for _, own in distances
    )


# The tables.


def sign_test(won: int, lost: int) -> float:
    """Return the chance of winning at least this often if winning and losing were equally likely."""
    total = won + lost
    return sum(comb(total, k) for k in range(won, total + 1)) / 2**total


def compare_alerts(events: pd.DataFrame) -> pd.DataFrame:
    """Return one row for each alert with rares. All of them have one class, so one same score."""
    alerts = scored_rares(events).groupby(["variant", *ALERT], sort=False)
    return alerts.agg(
        event_ids=("event_id", " ".join),
        event_class=("event_class", "first"),
        hit=("hit", "first"),
        recent_hit=("recent_hit", "first"),
    ).reset_index()


def signs(alerts: pd.DataFrame) -> pd.DataFrame:
    """Compare each descriptor with the calendar, alert by alert."""
    rows = []
    for variant, own in alerts.groupby("variant", sort=False):
        won, lost = int((own.hit & ~own.recent_hit).sum()), int((~own.hit & own.recent_hit).sum())
        both = int((own.hit & own.recent_hit).sum())
        row = {"variant": variant, "alerts": len(own), "won": won, "lost": lost, "both": both}
        row |= {"neither": len(own) - won - lost - both, "p_value": sign_test(won, lost)}
        rows.append(row)
    return pd.DataFrame(rows)


def groups(events: pd.DataFrame) -> pd.DataFrame:
    """Count everything in total, without the main class, by window and by class."""
    fault = events.category == "anomaly"
    counted = events.assign(
        rares=events.index.isin(scored_rares(events).index),
        faults=fault,
        faults_covered=fault & (events.shown > 0),
    )
    chances = [name for name in events if name.startswith("chance_")]
    counted[chances] = counted[chances].astype(float)
    hits = ["hit", "recent_hit", "any_hit", "chance_hit", "chance_hit_available"]
    failures = ["only_normal", "recent_only_normal", "any_only_normal"]
    failures += ["chance_only_normal", "chance_only_normal_available"]
    parts = {
        "all": counted.assign(group="all"),
        "rest": counted[counted.event_class != MAIN_CLASS].assign(group=f"all but {MAIN_CLASS}"),
        "window": counted.assign(group=counted.window),
        "class": counted.assign(group=counted.event_class),
    }
    tables = [
        own.groupby(["variant", "group"], sort=False)[
            ["rares", *hits, "faults", "faults_covered", *failures]
        ]
        .sum()
        .reset_index()
        .assign(split=name)
        for name, own in parts.items()
    ]
    table = pd.concat(tables, ignore_index=True)
    return table[table.rares + table.faults > 0].reset_index(drop=True)


def summary(events: pd.DataFrame, shuffled: Mapping[str, np.ndarray]) -> dict[str, object]:
    """Count the hits and the failures of one descriptor, and what chance would give."""
    rares, faults = scored_rares(events), events[events.category == "anomaly"]
    hit, only_normal = int(rares.hit.sum()), int(faults.only_normal.sum())
    # An alert may have several rares, or a rare and a fault. Its cases count once.
    panels = pd.concat([rares, faults]).drop_duplicates(ALERT)
    return {
        "hit": hit,
        "rares": len(rares),
        "recent_hit": int(rares.recent_hit.sum()),
        "any_hit": int(rares.any_hit.sum()),
        "chance_hit": float(rares.chance_hit.sum()),
        "chance_hit_available": float(rares.chance_hit_available.sum()),
        "hit_as_good": int((shuffled["hit"] >= hit).sum()),
        "only_normal": only_normal,
        "faults": len(faults),
        "faults_covered": int((faults.shown > 0).sum()),
        "only_normal_ids": " ".join(faults.event_id[faults.only_normal.astype(bool)]),
        "only_normal_upper": upper_limit(only_normal, len(faults)) if len(faults) else None,
        "chance_only_normal": float(faults.chance_only_normal.sum()),
        "chance_only_normal_available": float(faults.chance_only_normal_available.sum()),
        "only_normal_as_good": int((shuffled["only_normal"] <= only_normal).sum()),
        "shown": int(panels.shown.sum()),
        "also_recent": int(panels.also_recent.sum()),
        "also_any": int(panels.also_any.sum()),
        "shown_episodes": int(panels.shown_episodes.sum()),
        # If the cases shown were drawn among all the known ones.
        "chance_episodes": float((panels.shown * panels.known_episodes / panels.known).sum()),
    }


def judge(row: Mapping[str, object]) -> pd.DataFrame:
    """Apply the two conditions of the protocol. Both must pass.

    A rare or an anomaly that shows nothing is a failure, so a missing descriptor never helps.
    """
    hit, misled = row["hit"], row["only_normal"] + row["faults"] - row["faults_covered"]
    rows = [
        ("a", "beats the calendar", hit, row["rares"], ENOUGH_HITS, hit >= ENOUGH_HITS),
        (
            "b",
            "does not mislead in the anomalies",
            misled,
            row["faults"],
            MOST_ONLY_NORMAL,
            misled <= MOST_ONLY_NORMAL,
        ),
    ]
    return pd.DataFrame(rows, columns=["criterion", "what", "count", "total", "limit", "passes"])


def run(
    cases: Sequence[Case],
    vectors_of: Callable[[Case, str], Shapes],
    *,
    expected: Mapping[str, object],
    reserve: Callable[[], None] = lambda: None,
    repeats: int = REPEATS,
) -> dict[str, pd.DataFrame]:
    """Check the controls and only then score TSPulse and, just to describe it, the other two.

    `reserve` notes that the only measurement has begun, before anything is scored.
    """
    known = {case.name: controls(case) for case in cases}
    check_figures(pd.concat(known.values()), expected)
    reserve()

    events, panels, seen, rows = [], [], [], []
    for variant, descriptor in VARIANTS.items():
        rng = np.random.default_rng(0)
        parts, draws = [], []
        counts = dict.fromkeys(
            ["alerts", "alerts_without_descriptor", "examples", "examples_without_descriptor"], 0
        )
        counts["tied_at_the_end"] = 0
        for case in cases:
            vectors, examples = vectors_of(case, descriptor)
            history = case.manifest.events.set_index("event_id")
            own = past_cases(case.window, vectors, examples, history)
            if variant == NORMALS:
                own = own[~own.anomaly.astype(bool)]
            shown, scored = show(case, own)
            draws.append(permutations(scored, own, np.inf, repeats=repeats, rng=rng))
            parts.append(beside(scored, known[case.name]))
            counts["alerts"] += len(vectors)
            counts["alerts_without_descriptor"] += sum(
                not np.isfinite(vector).all() for vector in vectors.values()
            )
            counts["examples"] += len(case.moments)
            counts["examples_without_descriptor"] += len(case.moments) - len(examples)
            counts["tied_at_the_end"] += tied_at_the_end(own)
            panels.append(shown.assign(variant=variant, window=case.name))
            seen.append(own.assign(variant=variant, window=case.name))
        table = pd.concat(parts, ignore_index=True)
        shuffled = {name: sum(draw[name] for draw in draws) for name in draws[0]}
        rows.append({"variant": variant} | summary(table, shuffled) | counts)
        events.append(table.assign(variant=variant))

    table = pd.concat(events, ignore_index=True)
    alerts = compare_alerts(table)
    changes = alerts[alerts.hit != alerts.recent_hit]
    only = np.where(changes.hit, "descriptor", "calendar")
    return {
        "criterios": judge(rows[0]),  # Only TSPulse is judged.
        "resumen": pd.DataFrame(rows),
        "grupos": groups(table),
        "signos": signs(alerts),
        "diferencias": changes.drop(columns=["hit", "recent_hit"]).assign(only=only),
        "eventos": table,
        "paneles": pd.concat(panels, ignore_index=True),
        "casos": pd.concat(seen, ignore_index=True),
    }


def begin(mark: Path, inputs: Mapping[str, object]) -> None:
    """Note that the only measurement has begun, unless it was finished or had other inputs.

    One that was cut short can be repeated: the same commit and vectors give the same result.
    """
    if not mark.exists():
        with mark.open("x", encoding="utf8") as file:
            json.dump({"finished": False, "inputs": inputs}, file)
        return
    note = json.loads(mark.read_text(encoding="utf8"))
    if note["finished"] or note["inputs"] != inputs:
        raise ValueError(f"It was already measured, or begun with other inputs: see {mark}")
    print("The last run was cut short. This one repeats it with the same inputs")


def main(argv: Sequence[str] | None = None) -> None:
    """Prepare the descriptors of Mission2 or measure them once."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with the missions")
    parser.add_argument("--folder", type=Path, required=True, help="folder of descriptors")
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("preparar", help="describe with A and cut the input of the model")
    final = steps.add_parser("medir", help="measure once")
    final.add_argument("--out", type=Path, required=True, help="new folder for the tables")
    args = parser.parse_args(argv)
    mark = args.folder / "medida.json"
    if args.step == "medir":
        if mark.exists() and json.loads(mark.read_text(encoding="utf8"))["finished"]:
            parser.error(f"These descriptors were already measured: see {mark}")
        partial = args.out.with_name(args.out.name + ".partial")
        if args.out.exists() or partial.exists():
            parser.error(f"There is already a measurement in {args.out} or in {partial}")
    if git("status", "--porcelain"):
        parser.error("Commit every change first: the result must belong to one commit")
    commit = git("rev-parse", "HEAD")
    build = args.step == "preparar"
    cases, origins, alarms = load_inputs(args.data, args.folder, build=build, mission="mission2")
    if build:
        prepare_all(args.folder, cases, origins, "mission2")
        return

    shapes, files, notes = checked_vectors(cases, origins, alarms)

    def vectors_of(case: Case, descriptor: str) -> Shapes:
        return shapes[case.name] if descriptor == "TSPulse" else case.vectors("A")

    grid = json.loads((args.folder / "rejilla" / "run.json").read_text(encoding="utf8"))
    if not isinstance(grid.get("invented"), bool):
        raise ValueError("The grid does not say whether it is real. Prepare it again")
    invented = grid["invented"]  # ensayo_descriptores_mission2.py invents them.
    if invented:
        print("REHEARSAL: these vectors are invented")

    inputs = {"commit": commit, "files": files, "invented": invented}
    tables = run(cases, vectors_of, expected=EXPECTED, reserve=lambda: begin(mark, inputs))
    if invented:
        tables = {name: table.assign(invented=True) for name, table in tables.items()}
    # The folder gets its name at the end: one that has it is always complete.
    partial.mkdir(parents=True)
    for name in ("paneles", "casos"):  # Too long to print, which is what `save` does.
        tables.pop(name).to_csv(partial / f"{name}.csv", index=False, lineterminator="\n")
    save(
        tables,
        partial,
        commit=commit,
        mission="mission2",
        invented=invented,
        boundaries=[str(date.date()) for date in MISSIONS["mission2"].boundaries],
        fractions=None,  # There is no limit of distance.
        revision=REVISION,
        shown=SHOWN,
        known_figures=EXPECTED,
        files=files,
        origins=notes,
    )
    partial.rename(args.out)
    done = {"finished": True, "inputs": inputs, "out": str(args.out)}
    mark.write_text(json.dumps(done), encoding="utf8")


if __name__ == "__main__":
    main()
