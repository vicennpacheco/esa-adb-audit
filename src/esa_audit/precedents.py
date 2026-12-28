"""Show past cases beside every alert and count when they would help and when they would mislead.

Nothing is silenced here. The rules are in docs/resultados/precedentes-protocolo.md.
"""

from collections.abc import Mapping, Sequence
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


# Which past cases exist at each decision.


def one_class(classes: pd.Series) -> str | None:
    """Return the class if there is only one and it is known."""
    found = classes.unique()
    return found[0] if len(found) == 1 and pd.notna(found[0]) else None


class Shelf:
    """Emit every alert and note the past cases known at that moment, nearest first.

    `crops` describes each example of the memory: its unit, answer, class and when it was known.
    Several examples may belong to one unit, which takes one place.
    """

    def __init__(
        self, memory: NearestMemory, crops: Mapping[str, tuple], answers: Mapping[int, tuple]
    ) -> None:
        self._memory, self._crops, self._answers = memory, dict(crops), answers
        self.tables: list[pd.DataFrame] = []

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Emit, and rank the cases if the alert can be compared with any."""
        vector = self._memory._vector(notification_id)
        if self._crops and np.isfinite(vector).all():
            crops = pd.DataFrame(self._crops.values(), columns=CASE[:-1])
            crops["distance"] = self._memory._distances(vector)
            # One anomaly answer makes the whole unit an anomaly.
            units = crops.groupby("unit", sort=False, as_index=False).agg(
                anomaly=("anomaly", "any"),
                event_class=("event_class", one_class),
                known_since=("known_since", "max"),
                distance=("distance", "min"),
            )
            # An anomaly wins a tie.
            units["order"] = units.distance - TIE * units.anomaly
            units = units.sort_values(["order", "anomaly"], ascending=[True, False], kind="stable")
            self.tables.append(units[CASE].assign(notification_id=notification_id))
        return Decision(True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Keep the answered alert as one more case, if it can be compared."""
        if np.isfinite(self._memory._vector(notification_id)).all():
            episode, event_class = self._answers[notification_id]
            unit, anomaly = f"episode:{episode}", label == "anomaly"
            # The memory adds its example at the same time, so both keep the same order.
            self._crops[f"notification:{notification_id}"] = (unit, anomaly, event_class, time)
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
    crops = {}
    for example in examples:
        event_id = example.key.split("@")[0]
        event = history.loc[event_id]
        crops[example.key] = (
            event_id,
            example.label == "anomaly",
            event.event_class if pd.notna(event.event_class) else None,
            event.end,
        )
    pairs = window.matches.merge(window.events, on="event_id")
    rares = pairs[pairs.category == "rare"].groupby("notification_id")["event_class"].agg(one_class)
    answers = {
        note.notification_id: (note.episode_id, rares.get(note.notification_id))
        for note in window.notes.itertuples()
    }
    memory = NearestMemory(vectors, threshold=np.inf, contrast=True, examples=examples)
    shelf = Shelf(memory, crops, answers)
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
    """Describe the panel of each alert. `bare` means without the contrast."""
    tables, rows = by_alert(cases), []
    for notification_id in notification_ids:
        own = tables.get(notification_id, cases.iloc[:0])
        near = within(own, limit)
        shown = near.head(SHOWN)
        only_normal_bare = len(shown) > 0 and not shown.anomaly.any()
        contrast = near[near.anomaly.astype(bool)].head(1) if only_normal_bare else near.iloc[:0]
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
                "only_normal_bare": only_normal_bare,
                "only_normal": only_normal_bare and contrast.empty,
                "near_limit": edges,
            }
        )
    return pd.DataFrame(rows)


# Scores. Each event counts once, with its first alert.


def chance_all(good: int, total: int, drawn: int) -> Fraction:
    """Return the chance that every one of the cases drawn is good. Without cases it is zero."""
    return Fraction(comb(good, drawn), comb(total, drawn)) if drawn else Fraction(0)


def score_events(first: pd.DataFrame, cases: pd.DataFrame, panels: pd.DataFrame) -> pd.DataFrame:
    """Score the first alert of each event, beside what labels dealt by chance would give."""
    tables, rows = by_alert(cases), []
    for asked in first.merge(panels, on="notification_id", validate="many_to_one").itertuples():
        own = tables.get(asked.notification_id, cases.iloc[:0])
        row = {"hit": False, "reciprocal_rank": 0.0, "recent_hit": False}
        row |= {"chance_hit": Fraction(0)}
        row |= {"chance_only_normal": Fraction(0), "chance_only_normal_bare": Fraction(0)}
        if asked.category == "rare":
            normal = ~own.anomaly.astype(bool)
            right = (normal & (own.event_class == asked.event_class)).to_numpy()
            places = np.flatnonzero(right[: asked.shown])
            recent = own[normal].sort_values("known_since", kind="stable").tail(SHOWN)
            row["hit"] = len(places) > 0
            row["reciprocal_rank"] = 1 / (places[0] + 1) if len(places) else 0.0
            row["recent_hit"] = bool((recent.event_class == asked.event_class).any())
            if asked.shown:
                wrong = asked.cases - int(right.sum())
                row["chance_hit"] = 1 - chance_all(wrong, asked.cases, asked.shown)
        else:
            counts = asked.normals, asked.cases
            row["chance_only_normal_bare"] = chance_all(*counts, asked.shown)
            # With the contrast, every case within the limit must be normal.
            row["chance_only_normal"] = chance_all(*counts, asked.near)
        rows.append(row)
    scores = pd.DataFrame(rows)
    table = first.merge(panels, on="notification_id")
    rare = table.category == "rare"
    table.loc[rare, ["only_normal", "only_normal_bare"]] = False  # These are about anomalies.
    return pd.concat([table, scores], axis=1)


def permutations(
    events: pd.DataFrame,
    cases: pd.DataFrame,
    panels: pd.DataFrame,
    *,
    repeats: int,
    rng: np.random.Generator,
) -> dict[str, np.ndarray]:
    """Count hits and failures after shuffling the answers of the cases of one window.

    Distances and empty panels stay the same. Each shuffle is shared by every alert.
    """
    totals = {name: np.zeros(repeats, int) for name in ("hit", "only_normal", "only_normal_bare")}
    if cases.empty:
        return totals
    # A case whose answer changed during the window counts as two.
    places = cases.groupby(["unit", "anomaly", "event_class"], sort=False, dropna=False).ngroup()
    pool = cases.assign(place=places).drop_duplicates("place").sort_values("place")
    tables = by_alert(cases.assign(place=places))
    anomaly = pool.anomaly.to_numpy(bool)
    codes, names = pd.factorize(pool.event_class)  # An unknown class gets -1.

    classes = np.tile(codes, (repeats, 1))
    classes[:, ~anomaly] = rng.permuted(classes[:, ~anomaly], axis=1)
    faults = rng.permuted(np.tile(anomaly, (repeats, 1)), axis=1)

    for asked in events[events.shown > 0].itertuples():
        near = tables[asked.notification_id].head(asked.near)
        shown = near.head(asked.shown)
        if asked.category == "anomaly":
            totals["only_normal"] += ~faults[:, near.place].any(axis=1)
            totals["only_normal_bare"] += ~faults[:, shown.place].any(axis=1)
        elif asked.clear:
            normals = shown.place[~shown.anomaly.astype(bool)]
            own = names.get_indexer([asked.event_class])[0]
            if own >= 0:
                totals["hit"] += (classes[:, normals] == own).any(axis=1)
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
    # The class with most rares. In a tie, the one with most hits.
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
    for name in ("only_normal", "only_normal_bare"):
        count = int(faults[name].sum())
        row[name] = count
        row[f"chance_{name}"] = sum(faults[f"chance_{name}"], Fraction(0))
        row[f"{name}_upper"] = upper_limit(count, len(faults)) if len(faults) else None
    if shuffled:
        row["hit_as_good"] = int((shuffled["hit"] >= row["hit"]).sum())
        for name in ("only_normal", "only_normal_bare"):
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
            free["only_normal_bare"] == 0
            or (free["only_normal_bare"] - found["only_normal_bare"]) * rares
            >= (free["hit"] - found["hit"]) * faults,
        ),
    ]
    return pd.DataFrame(rows, columns=["criterion", "what", "passes"])
