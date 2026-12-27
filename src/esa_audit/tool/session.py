"""The operator's session: the clock, the saved answers and the memory built from them."""

import hashlib
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from esa_audit.memory import TIE, NearestMemory
from esa_audit.tool.sources import Source

Answer = Literal["normal", "anomaly", "withdrawn"]
SIGNALS = 3  # channels plotted for each alert

# Answers are only ever added, so a correction keeps the previous one. The latest one counts.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY, source TEXT NOT NULL, clock TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    run_id INTEGER NOT NULL, notification_id INTEGER NOT NULL,
    emitted INTEGER NOT NULL, evidence TEXT NOT NULL,
    position INTEGER NOT NULL, digest TEXT NOT NULL,
    PRIMARY KEY (run_id, notification_id)
);
CREATE TABLE IF NOT EXISTS answers (
    run_id INTEGER NOT NULL, notification_id INTEGER NOT NULL,
    label TEXT NOT NULL CHECK (label IN ('normal', 'anomaly', 'withdrawn')),
    clock TEXT NOT NULL, saved_at TEXT NOT NULL, answer_id INTEGER NOT NULL, digest TEXT NOT NULL,
    PRIMARY KEY (run_id, answer_id)
);
"""


class BrokenChain(ValueError):
    """A stored record no longer matches the audit chain."""


def _digest(*fields) -> str:
    if any(isinstance(field, bytes) for field in fields):
        raise BrokenChain("Broken chain: unexpected binary data.")
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def verify_chain(db: sqlite3.Connection, run: int, source: str) -> tuple[int, str]:
    """Replay the shared sequence of decisions and answers. Return its length and tip."""
    rows = db.execute(
        "SELECT position, 'decision', notification_id, emitted, evidence, NULL, digest "
        "FROM decisions WHERE run_id = ? UNION ALL "
        "SELECT answer_id, 'answer', notification_id, label, clock, saved_at, digest "
        "FROM answers WHERE run_id = ? ORDER BY 1",
        (run, run),
    )
    count, previous = 0, _digest(run, source)
    for position, kind, *fields, digest in rows:
        count += 1
        if position != count or digest != _digest(previous, position, kind, *fields):
            raise BrokenChain(f"Broken chain in run {run} at entry {count}.")
        previous = digest
    return count, previous


def verify_database(db: sqlite3.Connection) -> dict[int, tuple[int, str]]:
    """Check all saved runs, including those from before a restart."""
    for table in ("answers", "decisions"):
        columns = db.execute(f"PRAGMA table_info({table})")
        if "digest" not in {row[1] for row in columns}:
            raise ValueError("Missing audit hashes. Keep this file and use a new --db path.")
    runs = dict(db.execute("SELECT run_id, source FROM runs"))
    for (run,) in db.execute("SELECT run_id FROM answers UNION SELECT run_id FROM decisions"):
        if run not in runs:
            raise BrokenChain(f"Broken chain in run {run}: missing run.")
    return {run: verify_chain(db, run, source) for run, source in runs.items()}


class NotArrived(LookupError):
    """The alert does not exist at the current time."""


def distance(vector: np.ndarray, other: np.ndarray) -> float:
    """Measure what NearestMemory compares with its threshold, to show it to the operator."""
    return float(np.linalg.norm(vector - other) / np.sqrt(vector.size))


def fingerprint(source: Source, *, recommend: bool = False) -> str:
    """Identify the exact alerts, mode and settings, so runs never mix."""
    digest = hashlib.sha256(f"{source.name} {source.config}".encode())
    digest.update(source.notes.to_csv(index=False).encode())
    for vector in source.vectors.values():
        digest.update(vector.tobytes())
    if recommend:
        digest.update(b"recommend")
    return digest.hexdigest()


def _ms(time: pd.Timestamp) -> int:
    return time.value // 1_000_000


def _number(value: float) -> float | None:
    return float(value) if np.isfinite(value) else None


class Session:
    """Replay alerts in time order, one step at a time, using the operator's answers."""

    def __init__(self, source: Source, database: Path, *, recommend: bool = False) -> None:
        """Continue the last run saved for this source and mode, or start one."""
        self._source = source
        self._recommend = recommend
        self._notes = source.notes.set_index("notification_id").sort_values("decision_time")
        self._lock = threading.RLock()
        self._db = sqlite3.connect(database, check_same_thread=False)
        try:
            if not self._db.execute("SELECT 1 FROM sqlite_master").fetchone():
                self._db.executescript(_SCHEMA)
            verify_database(self._db)
        except (ValueError, sqlite3.Error):
            self.close()
            raise
        self._fingerprint = fingerprint(source, recommend=recommend)
        last = "SELECT max(run_id) FROM runs WHERE source = ?"
        self._run = self._db.execute(last, (self._fingerprint,)).fetchone()[0]
        if self._run is None:
            self.restart()

    def close(self) -> None:
        self._db.close()

    def restart(self) -> None:
        """Start a new empty run. Earlier runs stay in the database."""
        with self._lock, self._db:
            row = (self._fingerprint, self._source.start.isoformat())
            self._run = self._db.execute(
                "INSERT INTO runs (source, clock) VALUES (?, ?)", row
            ).lastrowid

    def advance(self) -> None:
        """Move time forward to the next alert and decide whether to show it."""
        with self._lock, self._db:
            count, previous = self._verified_history()
            waiting = self._notes.index.difference(list(self._decisions()), sort=False)
            clock = self._source.end
            if len(waiting):
                notification_id = int(waiting[0])
                clock = self._notes.decision_time[notification_id]
                self._decide(notification_id, clock, count + 1, previous)
            self._db.execute(
                "UPDATE runs SET clock = ? WHERE run_id = ?", (clock.isoformat(), self._run)
            )

    def _verified_history(self) -> tuple[int, str]:
        # Keep other writers out between checking the history and appending to it.
        self._db.execute("BEGIN IMMEDIATE")
        return verify_chain(self._db, self._run, self._fingerprint)

    def answer(self, notification_id: int, label: Answer) -> None:
        """Save what the operator says about an alert. It affects later decisions only."""
        with self._lock, self._db:
            count, previous = self._verified_history()
            self._require(notification_id)
            saved = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
            fields = (notification_id, label, self._clock().isoformat(), saved)
            digest = _digest(previous, count + 1, "answer", *fields)
            self._db.execute(
                "INSERT INTO answers VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self._run, *fields, count + 1, digest),
            )

    def _clock(self) -> pd.Timestamp:
        row = self._db.execute("SELECT clock FROM runs WHERE run_id = ?", (self._run,))
        return pd.Timestamp(row.fetchone()[0])

    def _decisions(self) -> dict[int, tuple[bool, dict]]:
        rows = self._db.execute(
            "SELECT notification_id, emitted, evidence FROM decisions WHERE run_id = ?",
            (self._run,),
        )
        return {i: (bool(emitted), json.loads(evidence)) for i, emitted, evidence in rows}

    def _answers(self) -> dict[int, str]:
        """Return the current label of each answered alert, in the order they were given."""
        rows = self._db.execute(
            "SELECT notification_id, label, max(answer_id) AS last FROM answers "
            "WHERE run_id = ? GROUP BY notification_id ORDER BY last",
            (self._run,),
        )
        return {i: label for i, label, _ in rows if label != "withdrawn"}

    def _require(self, notification_id: int) -> tuple[bool, dict]:
        decisions = self._decisions()
        if notification_id not in decisions:
            raise NotArrived(f"Alert {notification_id + 1} has not arrived.")
        return decisions[notification_id]

    def _memory(self) -> NearestMemory:
        """Build the evaluation's memory from the saved answers, also after a restart."""
        config = self._source.config
        memory = NearestMemory(
            self._source.vectors, threshold=config.threshold, contrast=config.contrast
        )
        for notification_id, label in self._answers().items():
            memory.learn(notification_id, label, self._clock())
        return memory

    def _decide(
        self, notification_id: int, time: pd.Timestamp, position: int, previous: str
    ) -> None:
        decision = self._memory().decide(notification_id, time)
        evidence = self._evidence(notification_id)
        would_hold = not decision.emit
        evidence["would_hold"] = would_hold
        if would_hold:  # The case shown must be the one the memory used.
            evidence["normal"]["id"] = int(decision.reason.removeprefix("notification:"))
        emitted = True if self._recommend else decision.emit
        fields = (notification_id, int(emitted), json.dumps(evidence))
        digest = _digest(previous, position, "decision", *fields, None)
        self._db.execute(
            "INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
            (self._run, *fields, position, digest),
        )

    def _closest(self, emitted: bool, evidence: dict) -> tuple[int | None, str | None]:
        """Return the past case shown beside this alert and its answer at decision time."""
        would_hold = evidence.get("would_hold", not emitted)
        if would_hold:
            return evidence["normal"]["id"], "normal"
        if not self._recommend:
            return None, None
        normal, anomaly = evidence["normal"], evidence["anomaly"]
        if normal is None and anomaly is None:
            return None, None
        if anomaly is not None and (
            normal is None or anomaly["distance"] <= normal["distance"] + TIE
        ):
            return anomaly["id"], "anomaly"
        return normal["id"], "normal"

    def _evidence(self, notification_id: int) -> dict:
        """Record the closest cases known at decision time, to explain the decision later."""
        vectors = self._source.vectors
        vector = vectors[notification_id]
        comparable = bool(np.isfinite(vector).all())
        evidence = {
            "comparable": comparable,
            "limit": self._source.config.threshold,
            "normal": None,
            "anomaly": None,
        }
        for case, label in self._answers().items():
            if comparable and np.isfinite(vectors[case]).all():
                found = {"id": case, "distance": distance(vector, vectors[case])}
                if evidence[label] is None or found["distance"] < evidence[label]["distance"]:
                    evidence[label] = found
        return evidence

    def _summary(self) -> list[dict]:
        memory, answers, clock = self._memory(), self._answers(), self._clock()
        alerts = []
        for i, (emitted, evidence) in sorted(self._decisions().items()):
            row = self._notes.loc[i]
            would_hold = evidence.get("would_hold", not emitted)
            case, case_label = self._closest(emitted, evidence)
            pending = not emitted and i not in answers
            alerts.append(
                {
                    "id": i,
                    "began": _ms(row.window_start),
                    "decided": _ms(row.decision_time),
                    "held_back": not emitted,
                    "would_hold": would_hold,
                    "case": case,
                    "case_label": case_label,
                    "answer": answers.get(i),
                    # Later answers may show that an old silence was a mistake.
                    "review": pending and memory.decide(i, clock).emit,
                }
            )
        return alerts

    def state(self) -> dict:
        """Describe everything known at the current time, and nothing after it."""
        with self._lock:
            source, clock = self._source, self._clock()
            labels = [
                label
                for i, label in self._answers().items()
                if np.isfinite(source.vectors[i]).all()
            ]
            return {
                "source": {
                    "name": source.name,
                    "synthetic": source.synthetic,
                    "attribution": source.attribution,
                },
                "recommend": self._recommend,
                "start": _ms(source.start),
                "clock": _ms(clock),
                "finished": clock >= source.end,
                "limit": source.config.threshold,
                "cases": {label: labels.count(label) for label in ("normal", "anomaly")},
                "alerts": self._summary(),
            }

    def detail(self, notification_id: int) -> dict:
        """Return one alert with its signals, its explanation and every answer given to it."""
        with self._lock:
            emitted, evidence = self._require(notification_id)
            case, case_label = self._closest(emitted, evidence)
            shown = [notification_id] if case is None else [notification_id, case]
            size = [self._changes(i) for i in shown]
            # Rank by the largest change in either alert, so a difference is not left out.
            ranking = np.nan_to_num(np.max([np.linalg.norm(s, axis=1) for s in size], axis=0))
            top = [self._source.grid.columns[i] for i in np.argsort(-ranking, kind="stable")]
            history = self._db.execute(
                "SELECT label, clock, saved_at FROM answers "
                "WHERE run_id = ? AND notification_id = ? ORDER BY answer_id",
                (self._run, notification_id),
            )
            return {
                "alert": next(a for a in self._summary() if a["id"] == notification_id),
                "guide": self._source.guide.get(notification_id),
                "evidence": evidence,
                "channels": self._channels(notification_id, case, top),
                "signals": [self._signal(notification_id, name) for name in top[:SIGNALS]],
                "comparison": None
                if case is None
                else {
                    "id": case,
                    "decided": _ms(self._notes.decision_time[case]),
                    "label": self._answers().get(case),
                    "label_then": case_label,
                    "signals": [
                        {
                            "channel": name,
                            "unit": self._source.units.get(name),
                            "current": self._from_baseline(notification_id, name),
                            "past": self._from_baseline(case, name),
                        }
                        for name in top[:SIGNALS]
                    ],
                },
                "history": [
                    {"label": label, "clock": _ms(pd.Timestamp(clock)), "saved_at": saved}
                    for label, clock, saved in history
                ],
            }

    def _changes(self, notification_id: int) -> np.ndarray:
        """Return the descriptor as one row per channel: mean, peak and spread."""
        return self._source.vectors[notification_id].reshape(len(self._source.grid.columns), -1)

    def _channels(self, notification_id: int, case: int | None, order: list[str]) -> list[dict]:
        """Turn the descriptor back into readable numbers for every channel."""
        rows = {}
        for i, name in enumerate(self._source.grid.columns):
            mean, peak, spread = changes = self._changes(notification_id)[i]
            rows[name] = {
                "channel": name,
                # Undo the descriptor's logarithms: standard deviations and a ratio.
                "mean": _number(np.sign(mean) * np.expm1(abs(mean))),
                "peak": _number(np.sign(peak) * np.expm1(abs(peak))),
                "spread": _number(np.exp(spread)),
                "distance": None
                if case is None
                else _number(distance(changes, self._changes(case)[i])),
            }
        return [rows[name] for name in order]

    def _between(self, name: str, after: pd.Timestamp, until: pd.Timestamp) -> pd.Series:
        """Return the values in (after, until], without the missing ones."""
        first, last = self._source.grid.index.searchsorted([after, until], side="right")
        return self._source.grid[name].iloc[first:last].dropna()

    def _signal(self, notification_id: int, name: str) -> dict:
        """Return what was known at the decision, and apart, what has been received since."""
        decided = self._notes.decision_time[notification_id]
        view = 3 * self._source.config.window
        later = min(self._clock(), decided + view)
        return {
            "channel": name,
            "unit": self._source.units.get(name),
            "points": self._points(self._between(name, decided - view, decided)),
            "since": self._points(self._between(name, decided, later)),
        }

    @staticmethod
    def _points(values: pd.Series) -> list[tuple[int, float]]:
        return list(zip(values.index.as_unit("ms").asi8.tolist(), values.tolist(), strict=True))

    def _from_baseline(self, notification_id: int, name: str) -> list[tuple[float, float]]:
        """Return the change from the descriptor's reference mean, in hours before the decision."""
        config = self._source.config
        decided = self._notes.decision_time[notification_id]
        split = decided - config.window
        baseline = self._between(name, split - config.reference, split).mean()
        if np.isnan(baseline):
            return []
        values = self._between(name, decided - 3 * config.window, decided) - baseline
        hours = (values.index - decided) / pd.Timedelta("1h")
        return list(zip(hours.tolist(), values.tolist(), strict=True))
