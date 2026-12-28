"""Show past cases beside every alert and count when they would help and when they would mislead.

Nothing is silenced here. The rules are in docs/resultados/precedentes-protocolo.md.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from math import comb

import numpy as np
import pandas as pd

from esa_audit.experiment import Window
from esa_audit.memory import TIE, Example, NearestMemory
from esa_audit.replay import Decision, FeedbackLabel, replay

SHOWN = 3  # Cases beside an alert, without the contrast.
FRACTION = 0.5  # Limit of distance, as a part of the usual distance between past events.
REPEATS = 2000
MAX_AS_GOOD = Fraction(5, 100)  # Shuffles that may do as well as the panel, not included.
EDGE = 1e-12  # Closer than this to the limit, rounding could have changed the panel.
CASE = ["unit", "anomaly", "event_class", "known_since", "distance"]
ONLY_NORMAL = ["only_normal", "only_normal_contrast"]  # Without and with the contrast.


# Which past cases exist at each decision.


def one_class(classes: pd.Series) -> str | None:
    """Return the class if there is only one and it is known."""
    found = classes.unique()
    return found[0] if len(found) == 1 and pd.notna(found[0]) else None


@dataclass(frozen=True)
class Past:
    """What is known of a past case: an event of the archive or an answered episode."""

    anomaly: bool
    event_class: str | None  # Only of normal cases, and only used to score.
    known_since: pd.Timestamp


class Shelf:
    """Emit every alert and note the past cases known at that moment, nearest first.

    Several examples of the memory may belong to one unit, which takes one place. `unit_of` says
    to which one, and `units` what is known of it.
    """

    def __init__(
        self,
        memory: NearestMemory,
        unit_of: Mapping[str, str],
        units: Mapping[str, Past],
        alerts: Mapping[int, tuple[int, str | None]],
    ) -> None:
        """`alerts` gives the episode of each alert and the class of its rares, if only one."""
        self._memory, self._unit_of, self._units = memory, dict(unit_of), dict(units)
        self._alerts = alerts
        self.tables: list[pd.DataFrame] = []

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Emit, and rank the cases if the alert can be compared with any."""
        vector = self._memory._vector(notification_id)
        if self._unit_of and np.isfinite(vector).all():
            distances = pd.Series(self._memory._distances(vector), index=self._unit_of.values())
            nearest = distances.groupby(level=0, sort=False).min()
            table = pd.DataFrame(
                [
                    (unit, past.anomaly, past.event_class, past.known_since, nearest[unit])
                    for unit in nearest.index
                    for past in [self._units[unit]]
                ],
                columns=CASE,
            )
            # An anomaly wins a tie.
            table["order"] = table.distance - TIE * table.anomaly
            table = table.sort_values(["order", "anomaly"], ascending=[True, False], kind="stable")
            self.tables.append(table[CASE].assign(notification_id=notification_id))
        return Decision(True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Note the answer of the episode. The alert can be shown only if it has a vector."""
        episode, event_class = self._alerts[notification_id]
        unit = f"episode:{episode}"
        before = self._units.get(unit)
        anomaly = label == "anomaly"
        if before is not None:  # One anomaly is enough, and two classes are no class.
            anomaly |= before.anomaly
            event_class = event_class if event_class == before.event_class else None
        self._units[unit] = Past(anomaly, None if anomaly else event_class, time)
        if np.isfinite(self._memory._vector(notification_id)).all():
            # The memory adds its example at the same time, so both keep the same order.
            self._unit_of[f"notification:{notification_id}"] = unit
            self._memory.learn(notification_id, label, time)


def past_cases(
    window: Window,
    vectors: Mapping[int, np.ndarray],
    examples: Sequence[Example],
    history: pd.DataFrame,
) -> pd.DataFrame:
    """Replay a window and list every case known at each decision, nearest first.

    `history` gives the class and the end of each event of the archive, by event ID. The classes
    are only used to score: the tool never sees them.
    """
    unit_of = {example.key: example.key.split("@")[0] for example in examples}
    units = {}
    for example in examples:
        event = history.loc[unit_of[example.key]]
        anomaly = example.label == "anomaly"
        known = not anomaly and pd.notna(event.event_class)
        units[event.name] = Past(anomaly, event.event_class if known else None, event.end)
    pairs = window.matches.merge(window.events, on="event_id")
    rares = pairs[pairs.category == "rare"].groupby("notification_id")["event_class"].agg(one_class)
    alerts = {
        note.notification_id: (note.episode_id, rares.get(note.notification_id))
        for note in window.notes.itertuples()
    }
    memory = NearestMemory(vectors, threshold=np.inf, contrast=True, examples=examples)
    shelf = Shelf(memory, unit_of, units, alerts)
    replay(window.notes, window.matches, window.events, shelf)
    empty = pd.DataFrame(columns=["notification_id", *CASE])
    return pd.concat(shelf.tables, ignore_index=True)[empty.columns] if shelf.tables else empty


# What the operator would see.


def by_alert(cases: pd.DataFrame) -> dict[int, pd.DataFrame]:
    """Split the cases by alert."""
    return dict(iter(cases.groupby("notification_id", sort=False)))


def within(own: pd.DataFrame, limit: float | None) -> pd.DataFrame:
    """Keep the cases close enough to be shown. Without a limit nothing can be compared."""
    return own.iloc[:0] if limit is None else own[own.distance <= limit]


def make_panels(
    cases: pd.DataFrame, notification_ids: Sequence[int], limit: float | None
) -> pd.DataFrame:
    """Describe the panel of each alert: up to three cases and, beside them, the contrast."""
    tables, rows = by_alert(cases), []
    for notification_id in notification_ids:
        own = tables.get(notification_id, cases.iloc[:0])
        near = within(own, limit)
        shown = near.head(SHOWN)
        only_normal = len(shown) > 0 and not shown.anomaly.any()
        contrast = near[near.anomaly.astype(bool)].head(1) if only_normal else near.iloc[:0]
        edges = 0 if limit is None else int((abs(own.distance - limit) < EDGE).sum())
        rows.append(
            {
                "notification_id": notification_id,
                "cases": len(own),
                "normals": int((~own.anomaly.astype(bool)).sum()),
                "near": len(near),
                "shown": len(shown),
                "shown_units": " ".join(shown.unit),
                "contrast": " ".join(contrast.unit),
                "only_normal": only_normal,
                "only_normal_contrast": only_normal and contrast.empty,
                "near_limit": edges,
            }
        )
    return pd.DataFrame(rows)


# Scores. Each event counts once, with its first alert.


def chance_all(good: int, total: int, drawn: int) -> Fraction:
    """Return the chance that every one of the cases drawn is good. Without cases it is zero."""
    return Fraction(comb(good, drawn), comb(total, drawn)) if drawn else Fraction(0)


def score_events(
    first: pd.DataFrame, cases: pd.DataFrame, panels: pd.DataFrame, limit: float | None
) -> pd.DataFrame:
    """Score the first alert of each event, beside what answers dealt by chance would give.

    Rares that are not `clear` stay in the table with nothing scored.
    """
    tables, rows = by_alert(cases), []
    table = first.merge(panels, on="notification_id", validate="many_to_one")
    for asked in table.itertuples():
        own = tables.get(asked.notification_id, cases.iloc[:0])
        near = within(own, limit)
        row = {"hit": False, "reciprocal_rank": 0.0, "recent_hit": False}
        row |= {"chance_hit": Fraction(0)}
        row |= {f"chance_{name}": Fraction(0) for name in ONLY_NORMAL}
        if asked.category == "anomaly":
            counts = asked.normals, asked.cases
            row["chance_only_normal"] = chance_all(*counts, asked.shown)
            # With the contrast, every case within the limit must be normal.
            row["chance_only_normal_contrast"] = chance_all(*counts, asked.near)
        elif asked.clear:
            # The class of an anomaly is never kept, so only normal cases can be right.
            places = np.flatnonzero(near.head(SHOWN).event_class == asked.event_class)
            row["hit"] = len(places) > 0
            row["reciprocal_rank"] = 1 / (places[0] + 1) if len(places) else 0.0
            # The unit breaks ties of time, so that the signal plays no part.
            normals = own[~own.anomaly.astype(bool)].sort_values(["known_since", "unit"])
            row["recent_hit"] = bool((normals.tail(SHOWN).event_class == asked.event_class).any())
            if asked.shown:
                wrong = int((own.event_class != asked.event_class).sum())
                row["chance_hit"] = 1 - chance_all(wrong, asked.cases, asked.shown)
        rows.append(row)
    table.loc[table.category == "rare", ONLY_NORMAL] = False  # These are about anomalies.
    return pd.concat([table, pd.DataFrame(rows)], axis=1)


def permutations(
    events: pd.DataFrame,
    cases: pd.DataFrame,
    limit: float | None,
    *,
    repeats: int,
    rng: np.random.Generator,
) -> dict[str, np.ndarray]:
    """Count hits and failures after shuffling the answers of the cases of one window.

    Distances and empty panels stay the same. Each shuffle is shared by every alert. Classes move
    between the cases that were ever normal; "normal" and "anomaly", between all of them. Each
    case takes part once in each draw, with the last thing known of it.
    """
    totals = {name: np.zeros(repeats, int) for name in ("hit", *ONLY_NORMAL)}
    if cases.empty:
        return totals
    everyone = cases.drop_duplicates("unit", keep="last").set_index("unit").anomaly.astype(bool)
    normal = cases[~cases.anomaly.astype(bool)].drop_duplicates("unit", keep="last")
    normal = normal.set_index("unit").event_class
    codes, names = pd.factorize(normal)  # An unknown class gets -1.
    classes = rng.permuted(np.tile(codes, (repeats, 1)), axis=1)
    faults = rng.permuted(np.tile(everyone, (repeats, 1)), axis=1)

    tables = by_alert(cases)
    for asked in events[events.shown > 0].itertuples():
        near = within(tables[asked.notification_id], limit)
        shown = near.head(SHOWN)
        if asked.category == "anomaly":
            for name, own in zip(ONLY_NORMAL, (shown, near), strict=True):
                totals[name] += ~faults[:, everyone.index.get_indexer(own.unit)].any(axis=1)
        elif asked.clear and asked.event_class in names:
            places = normal.index.get_indexer(shown.unit[~shown.anomaly.astype(bool)])
            own_class = names.get_loc(asked.event_class)
            totals["hit"] += (classes[:, places] == own_class).any(axis=1)
    return totals


def upper_limit(hits: int, total: int) -> float:
    """Return the exact upper end of the two-sided 95 % interval of a proportion."""
    if hits == total:
        return 1.0
    low, high = hits / total, 1.0
    for _ in range(60):  # Halve the interval until it is far below any printed digit.
        rate = (low + high) / 2
        at_most = sum(comb(total, k) * rate**k * (1 - rate) ** (total - k) for k in range(hits + 1))
        low, high = (rate, high) if at_most > 0.025 else (low, rate)
    return high


def summary(
    events: pd.DataFrame,
    panels: pd.DataFrame,
    matches: pd.DataFrame,
    shuffled: Mapping[str, np.ndarray],
) -> dict[str, object]:
    """Count everything that the protocol publishes. Alerts are told apart by their ID."""
    rares = events[(events.category == "rare") & events.clear.astype(bool)]
    faults = events[events.category == "anomaly"]
    asked = rares.groupby("event_class").hit.agg(["size", "sum"])
    # The class with most rares. In a tie, the one with most hits, and then the last by name.
    main = asked.sort_values(["size", "sum"], kind="stable").index[-1] if len(asked) else None
    rest = rares[rares.event_class != main]
    unannotated = panels[~panels.notification_id.isin(matches.notification_id)]
    linked = matches.merge(panels[panels.only_normal], on="notification_id")
    exposed = faults.event_id[faults.event_id.isin(linked.event_id)]
    row = {
        "rares": len(rares),
        "hit": int(rares.hit.sum()),
        "chance_hit": sum(rares.chance_hit, Fraction(0)),
        "main_class": main,
        "rest_rares": len(rest),
        "rest_hit": int(rest.hit.sum()),
        "rest_chance_hit": sum(rest.chance_hit, Fraction(0)),
        "recent_hit": int(rares.recent_hit.sum()),
        "reciprocal_rank": rares.reciprocal_rank.mean(),
        "macro_hit": rares.groupby("event_class").hit.mean().mean(),
        "rares_covered": int((rares.shown > 0).sum()),
        "faults": len(faults),
        "faults_covered": int((faults.shown > 0).sum()),
        "unannotated": len(unannotated),
        "unannotated_covered": int((unannotated.shown > 0).sum()),
        "any_alert_only_normal": len(exposed),
        "any_alert_only_normal_ids": " ".join(sorted(exposed)),
        "near_limit": int(panels.near_limit.sum()),
    }
    for name in ONLY_NORMAL:
        count = int(faults[name].sum())
        row[name] = count
        row[f"chance_{name}"] = sum(faults[f"chance_{name}"], Fraction(0))
        row[f"{name}_upper"] = upper_limit(count, len(faults)) if len(faults) else None
    if shuffled:
        row["hit_as_good"] = int((shuffled["hit"] >= row["hit"]).sum())
        for name in ONLY_NORMAL:
            row[f"{name}_as_good"] = int((shuffled[name] <= row[name]).sum())
    return row


# The verdict.


def judge(
    found: Mapping[str, object], free: Mapping[str, object], *, repeats: int = REPEATS
) -> pd.DataFrame:
    """Apply the four criteria to a panel. `free` is the same one without limit of distance."""
    rares, faults = found["rares"], found["faults"]
    rows = [
        ("evaluable", "at least 10 rares and 10 anomalies", rares >= 10 and faults >= 10),
        ("a", "hits in half of the rares", 2 * found["hit"] >= rares),
        (
            "a",
            "15 points above chance",
            found["hit"] - found["chance_hit"] >= Fraction(15, 100) * rares,
        ),
        (
            "a",
            "above chance without the main class",
            found["rest_hit"] > found["rest_chance_hit"],
        ),
        ("b", "only normals in 15 % at most", 100 * found["only_normal"] <= 15 * faults),
        ("b", "only normals below chance", found["only_normal"] < found["chance_only_normal"]),
        ("c", "hits are not luck", found["hit_as_good"] < MAX_AS_GOOD * repeats),
        ("c", "only normals are not luck", found["only_normal_as_good"] < MAX_AS_GOOD * repeats),
        ("d", "shows something in half of the rares", 2 * found["rares_covered"] >= rares),
        (
            "d",
            "shows no more in unannotated alerts",
            found["unannotated_covered"] * rares <= found["rares_covered"] * found["unannotated"],
        ),
        (
            "d",
            "the limit removes failures at least as much as hits",
            free["only_normal"] == 0
            or (free["only_normal"] - found["only_normal"]) * rares
            >= (free["hit"] - found["hit"]) * faults,
        ),
    ]
    return pd.DataFrame(rows, columns=["criterion", "what", "passes"])
