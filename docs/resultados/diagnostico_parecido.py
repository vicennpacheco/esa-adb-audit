"""Build the tables of diagnostico-parecido.md from the vectors saved by `esa_audit.bench`.

It reads training data only. It learns nothing and chooses nothing.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from esa_audit.bench import (
    CONFIG,
    archive_moments,
    channel_shares,
    coverage,
    first_alerts,
    has_sample,
    last_active,
    lost_together,
    permuted_hits,
    run_bench,
    sees,
    unordered,
    viability,
)
from esa_audit.experiment import HOUR, _hours, prepare_window
from esa_audit.memory import Example, NearestMemory
from esa_audit.selection import temporal_windows
from esa_audit.training import LOOK_BACK, MISSIONS, load_manifest, window_name

# Name: vectors of the archive, vectors of the alerts, and what to do with both.
BENCHES = {
    "A": ("A", "A", None),
    "H": ("H", "H", None),
    "U": ("H", "U", None),
    "A24": ("A24", "A24", None),
    "S": ("O", "O", unordered),
    "O": ("O", "O", None),
    "M": ("A", "A", None),
    "A media": ("A", "A", lambda v: v[:, 0::3]),
    "H media": ("H", "H", lambda v: v[:, 0::3]),
    "A pico": ("A", "A", lambda v: v[:, 1::3]),
    "H pico": ("H", "H", lambda v: v[:, 1::3]),
    "A dispersion": ("A", "A", lambda v: v[:, 2::3]),
    "H dispersion": ("H", "H", lambda v: v[:, 2::3]),
}
# The same benches if a crop of the archive must hold an annotated grid sample, not only touch
# an annotation. The protocol said sample; the main tables use the looser rule.
STRICT = " muestra"
BENCHES |= {name + STRICT: BENCHES[name] for name in list(BENCHES) if BENCHES[name][0] in "HO"}
COMPARISONS = [("A", "H"), ("H", "U"), ("A", "A24"), ("S", "O"), ("A", "M")]
MAIN = ["A", "H", "U", "A24", "S", "O", "M"]
EVENT_COLUMNS = (
    "mission bench window event_id category event_class clear notification_id linked_anomalies "
    "own_class normals anomalies crops abstained winner winner_label winner_class distance "
    "to_normal to_anomaly hit confused reciprocal_rank chance_hit chance_confused same_class "
    "annotated offset_hours displaced active_hours last_active_hours occupied"
).split()
SEEN_IN_FIRST_HOUR = {"H", "O"}  # Archives whose crops must see the event in that hour.


class Case:
    """One window with its alerts, its archive and the saved vectors."""

    def __init__(self, data: Path, saved: Path, mission: str, start, end) -> None:
        self.name = window_name(start, end)
        self.start, self.end = start, end
        self.folder = saved / mission / self.name
        self.manifest = load_manifest(data, mission, before=MISSIONS[mission].boundaries[-1])
        self.active = pd.read_parquet(data / "smed" / f"{self.name}.parquet")
        self.window = prepare_window(
            self.active,
            self.manifest,
            CONFIG,
            start=start,
            end=end,
            test_start=MISSIONS[mission].test_start,
        )
        self.moments = archive_moments(self.manifest, start)
        spans = dict(iter(self.manifest.intervals.groupby("event_id")))
        self.moments["first_hour_sample"] = [
            has_sample(spans[row.event_id], row.opening, row.opening + HOUR, MISSIONS[mission].step)
            for row in self.moments.itertuples()
        ]
        self.first = first_alerts(self.window)
        self.classes = self.manifest.events.set_index("event_id")["event_class"]
        usual = self.folder / "usual.npz"
        self.usual = np.load(usual)["usual"] if usual.exists() else None

    def vectors(self, name: str) -> tuple[dict[int, np.ndarray], list[Example]]:
        """Return the vectors of the alerts and the examples of a bench."""
        archive, alerts, change = BENCHES[name]
        change = change or (lambda vectors: vectors)
        examples = change(np.load(self.folder / f"{archive}.npz")["examples"])
        vectors = change(np.load(self.folder / f"{alerts}.npz")["alerts"])
        in_hour = "first_hour_sample" if name.endswith(STRICT) else "first_hour_sees"
        rows = self.moments.itertuples()
        kept = [
            Example(row.key, vector, row.label)
            for row, vector in zip(rows, examples, strict=True)
            if (getattr(row, in_hour) or archive not in SEEN_IN_FIRST_HOUR)
            and np.isfinite(vector).all()
        ]
        ids = self.window.notes["notification_id"]
        return dict(zip(ids, vectors, strict=True)), kept

    def bench(self, name: str) -> pd.DataFrame:
        """Run one bench on this window."""
        vectors, examples = self.vectors(name)
        usual = self.usual if name == "M" else None
        memory = NearestMemory(
            {}, threshold=np.inf, contrast=True, examples=examples, usual=usual
        )
        table = run_bench(self.first, vectors, memory, self.classes)
        # Not in the protocol: does the winner share the class, whatever its label?
        archive = self.classes[list({example.key.split("@")[0] for example in examples})]
        same = table.winner_class == table.event_class
        chance = table.event_class.map(archive.value_counts(normalize=True)).fillna(0)
        chance = chance.mask(table.abstained, 0)
        return table.assign(
            bench=name, window=self.name, crops=len(examples), same_class=same, chance_same=chance
        )

    def rare_classes(self, name: str) -> pd.Series:
        """Return the class of each rare event that a bench has in its archive."""
        _, examples = self.vectors(name)
        normal = [example.key.split("@")[0] for example in examples if example.label == "normal"]
        return self.classes[list(dict.fromkeys(normal))]


def summary(benches: pd.DataFrame, cases: list[Case]) -> pd.DataFrame:
    """Count R, C and what chance would give, for each bench."""
    rows = []
    for name, table in benches.groupby("bench", sort=False):
        rares = table[(table.category == "rare") & table.clear]
        faults = table[table.category == "anomaly"]
        parts = [(table[table.window == case.name], case.rare_classes(name)) for case in cases]
        permuted = permuted_hits(parts, repeats=1000, seed=0)
        rows.append(
            {
                "bench": name,
                "R": rares.hit.sum(),
                "rares": len(rares),
                "rare_alerts": len(rares.drop_duplicates(["window", "notification_id"])),
                "with_precedent": (rares.own_class > 0).sum(),
                "R_chance": rares.chance_hit.sum(),
                "permuted_as_good": (permuted >= rares.hit.sum()).sum(),
                "permuted_mean": permuted.mean(),
                "macro": rares.groupby("event_class").hit.mean().mean(),
                "reciprocal_rank": rares.reciprocal_rank.mean(),
                "C": faults.confused.sum(),
                "faults": len(faults),
                "fault_alerts": len(faults.drop_duplicates(["window", "notification_id"])),
                "C_chance": faults.chance_confused.sum(),
                "without_contrast": ((faults.anomalies == 0) | (faults.normals == 0)).sum(),
                "same_class_rares": rares.same_class.sum(),
                "same_class_rares_chance": rares.chance_same.sum(),
                "same_class_faults": faults.same_class.sum(),
                "same_class_faults_chance": faults.chance_same.sum(),
                "abstained_rares": rares.abstained.sum(),
                "abstained_faults": faults.abstained.sum(),
            }
        )
    return pd.DataFrame(rows)


def compare(benches: pd.DataFrame, before: str, after: str) -> dict[str, object]:
    """List the events that change between two benches and test how solid the direction is."""
    key = ["window", "event_id"]
    old, new = (benches[benches.bench == name].set_index(key) for name in (before, after))
    rare = (old.category == "rare") & old.clear
    fault = old.category == "anomaly"
    gain = (new.hit.astype(int) - old.hit.astype(int))[rare]
    worse = (new.confused.astype(int) - old.confused.astype(int))[fault]
    common = {
        "rare": old[rare].event_class.value_counts().index[0],
        "fault": old[fault].event_class.value_counts().index[0],
    }

    def names(change: pd.Series, sign: int) -> str:
        return " ".join(change[change == sign].index.get_level_values("event_id"))

    without = {
        window: (
            gain[gain.index.get_level_values("window") != window].sum(),
            worse[worse.index.get_level_values("window") != window].sum(),
        )
        for window in old.index.unique("window")
    }
    without[f"class {common['rare']} / {common['fault']}"] = (
        gain[old[rare].event_class != common["rare"]].sum(),
        worse[old[fault].event_class != common["fault"]].sum(),
    )
    return {
        "from": before,
        "to": after,
        "R_change": gain.sum(),
        "R_gained": names(gain, 1),
        "R_lost": names(gain, -1),
        "C_change": worse.sum(),
        "C_added": names(worse, 1),
        "C_removed": names(worse, -1),
        "without": "; ".join(f"{name}: R {r:+d} C {c:+d}" for name, (r, c) in without.items()),
    }


def context(case: Case) -> pd.DataFrame:
    """Describe each first alert with annotations. Only to explain errors afterwards."""
    events = case.manifest.events
    kinds = events[events.category.isin(["rare", "anomaly"])]
    spans = case.manifest.intervals.merge(
        kinds[["event_id", "end"]].rename(columns={"end": "over"}), on="event_id"
    )
    rows = []
    for row in case.first.itertuples():
        own = spans[spans.event_id == row.event_id]
        crop = row.window_start - LOOK_BACK
        week = crop - CONFIG.reference

        def occupied(confirmed_by: pd.Timestamp, week=week, crop=crop) -> float:
            known = spans.loc[spans.over < confirmed_by, ["start", "end"]]
            return _hours(known, week, crop) / (CONFIG.reference / HOUR)

        rows.append(
            {
                "event_id": row.event_id,
                "window": case.name,
                "annotated": _hours(own[["start", "end"]], crop, row.decision_time) / 9,
                "offset_hours": (row.start - row.window_start) / HOUR,
                "displaced": not sees(own, row.window_start, row.window_start + HOUR),
                "active_hours": _hours(case.active, row.window_start, row.decision_time),
                "last_active_hours": (
                    last_active(case.active, row.decision_time) - row.window_start
                )
                / HOUR,
                "occupied": occupied(row.window_start),
                "occupied_before_period": occupied(case.start),
            }
        )
    return pd.DataFrame(rows)


def shares(case: Case, table: pd.DataFrame) -> pd.DataFrame:
    """Split the distance of right and wrong pairs of A by channel."""
    vectors, examples = case.vectors("A")
    by_key = {example.key: example.vector for example in examples}
    rows = []
    for row in table.itertuples():
        pairs = {"winner": row.winner}
        if row.category == "rare":
            pairs["right"] = row.nearest_right
        for pair, key in pairs.items():
            if isinstance(key, str):
                found = channel_shares(vectors[row.notification_id], by_key[key], case.usual)
                rows.append(
                    {"event_id": row.event_id, "category": row.category, "pair": pair}
                    | {"good": row.hit or (row.category == "anomaly" and not row.confused)}
                    | found
                )
    return pd.DataFrame(rows)


def groups(benches: pd.DataFrame) -> pd.DataFrame:
    """Count R and C by window, by class and by what each diagnosis predicts."""
    table = benches[benches.bench.isin(MAIN)]
    splits = {"window": table.window, "class": table.event_class}
    if "annotated" in table:  # Only Mission1: Mission2 must not help to design a descriptor.
        limits, names = [-1, 1 / 9 - 1e-9, 0.5, 1], ["<1/9", "1/9-1/2", ">1/2"]
        splits |= {
            "annotated": pd.cut(table.annotated, limits, labels=names).astype(str),
            "displaced": table.displaced,
            "occupied": table.occupied > 0,
            "occupied_before_period": table.occupied_before_period > 0,
        }
    rare = (table.category == "rare") & table.clear
    fault = table.category == "anomaly"
    counted = table.assign(
        R=table.hit & rare,
        rares=rare,
        with_precedent=rare & (table.own_class > 0),
        R_chance=table.chance_hit * rare,
        C=table.confused & fault,
        faults=fault,
        C_chance=table.chance_confused * fault,
    )
    columns = ["R", "rares", "with_precedent", "R_chance", "C", "faults", "C_chance"]
    found = [
        counted.groupby(["bench", values.rename("group")], sort=False)[columns]
        .sum()
        .reset_index()
        .assign(split=name)
        for name, values in splits.items()
    ]
    return pd.concat(found)[["split", "group", "bench", *columns]]


def draw(totals: pd.DataFrame) -> str:
    """Place each variant by its confusions and hits, with an arrow for each comparison."""
    rows = totals.set_index("bench").loc[MAIN]

    def x(value: float) -> float:
        return 90 + 30 * value

    def y(value: float) -> float:
        return 390 - 30 * value

    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 450" font-family="sans-serif">',
        '<rect width="640" height="450" fill="white"/>',
        '<defs><marker id="tip" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        '<path d="M0 0L8 4L0 8z" fill="#888"/></marker></defs>',
        '<text x="90" y="26" font-size="16" font-weight="bold">'
        "Mission1, entrenamiento: aciertos y confusiones</text>",
    ]
    for value in range(0, 17, 4):
        lines.append(
            f'<path d="M{x(value)} 60V390" stroke="#ddd"/>'
            f'<text x="{x(value)}" y="410" font-size="12" text-anchor="middle">{value}</text>'
        )
    for value in range(0, 11, 2):
        lines.append(
            f'<path d="M90 {y(value)}H600" stroke="#ddd"/>'
            f'<text x="80" y="{y(value) + 4}" font-size="12" text-anchor="end">{value}</text>'
        )
    lines.append(
        '<text x="345" y="436" font-size="13" text-anchor="middle">'
        f"C: averías cuyo vecino es un raro, de {rows.faults['A']} (menos es mejor)</text>"
        '<text transform="translate(40 225) rotate(-90)" font-size="13" text-anchor="middle">'
        f"R: raros reconocidos, de {rows.rares['A']} (más es mejor)</text>"
    )
    for before, after in COMPARISONS:
        start = np.array([x(rows.C[before]), y(rows.R[before])])
        end = np.array([x(rows.C[after]), y(rows.R[after])])
        step = 11 * (end - start) / np.linalg.norm(end - start)  # Leave room for the dots.
        a, b = start + step, end - step
        lines.append(
            f'<path d="M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}" stroke="#888" '
            'stroke-width="1.5" marker-end="url(#tip)"/>'
        )
    for name, row in rows.iterrows():
        color = "#c2410c" if name == "A" else "#1d4ed8"
        lines.append(
            f'<circle cx="{x(row.C)}" cy="{y(row.R)}" r="7" fill="{color}"/>'
            f'<text x="{x(row.C) + 11}" y="{y(row.R) - 9}" font-size="14" font-weight="bold">'
            f"{name}</text>"
        )
    chance = rows.loc["A"]
    lines.append(
        f'<path d="M{x(chance.C_chance) - 6:.1f} {y(chance.R_chance) - 6:.1f}l12 12m0 -12l-12 12" '
        'stroke="#555" stroke-width="2"/>'
        f'<text x="{x(chance.C_chance) + 11:.1f}" y="{y(chance.R_chance) + 5:.1f}" '
        'font-size="13">azar</text></svg>'
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    """Write the tables and print them."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="folder with both missions")
    parser.add_argument("--saved", type=Path, default=Path("data/diagnostico-parecido"))
    parser.add_argument("--out", type=Path, required=True, help="new folder for the tables")
    args = parser.parse_args()
    args.out.mkdir(parents=True)  # Fails if it exists, so no earlier table is overwritten.
    every, totals, viable, split, union = [], [], [], [], []
    for mission in MISSIONS:
        spec = MISSIONS[mission]
        windows = temporal_windows(list(spec.boundaries), test_start=spec.test_start)
        cases = [Case(args.data / mission, args.saved, mission, *window) for window in windows]
        names = list(BENCHES) if mission == "mission1" else ["A"]
        benches = pd.concat(
            [case.bench(name) for name in names for case in cases], ignore_index=True
        )
        if mission == "mission1":
            explained = pd.concat([context(case) for case in cases])
            benches = benches.merge(explained, on=["window", "event_id"], validate="many_to_one")
        every.append(benches[benches.bench.isin(MAIN)].assign(mission=mission))
        split.append(groups(benches).assign(mission=mission))
        totals.append(summary(benches, cases).assign(mission=mission))
        for case in cases:
            print(mission, case.name, coverage(case.window, case.first))
            vectors, examples = case.vectors("A")
            known = {case.classes[e.key.split("@")[0]] for e in examples if e.label == "normal"}
            table = viability(case.window, vectors, known)
            viable.append(table.assign(mission=mission, window=case.name))
            safe = set(table.event_id[table.would_lose == ""])
            for rares, ids in {"all": set(table.event_id), "each one safe": safe}.items():
                lost = lost_together(case.window, ids)
                union.append(
                    {"mission": mission, "window": case.name, "rares": rares, "silenced": len(ids)}
                    | {"lost": len(lost), "lost_ids": " ".join(sorted(lost))}
                )
        if mission == "mission1":
            changes = pd.DataFrame([compare(benches, *pair) for pair in COMPARISONS])
            changes.to_csv(
                args.out / "diagnostico-parecido-cambios.csv", index=False, lineterminator="\n"
            )
            own = benches[(benches.bench == "A") & ((benches.category == "anomaly") | benches.clear)]
            channels = pd.concat([shares(case, own[own.window == case.name]) for case in cases])
            (args.out / "diagnostico-parecido.svg").write_text(
                draw(totals[0]), encoding="utf8", newline="\n"
            )
    tables = {
        "eventos": pd.concat(every),
        "resumen": pd.concat(totals),
        "grupos": pd.concat(split),
        "canales": channels.assign(mission="mission1"),
        "viabilidad": pd.concat(viable),
        "union": pd.DataFrame(union),
    }
    for name, table in tables.items():
        columns = ["mission", *table.columns.drop("mission")]
        if name == "eventos":
            columns = EVENT_COLUMNS
        table[columns].to_csv(
            args.out / f"diagnostico-parecido-{name}.csv",
            index=False,
            float_format="%.4f",
            lineterminator="\n",
        )
    with pd.option_context("display.width", 250, "display.max_columns", 40):
        print(tables["resumen"].round(3).to_string(index=False))
        print(changes.T.to_string())


if __name__ == "__main__":
    main()
