"""Random baseline and class-memory control for notification filtering."""

from collections.abc import Mapping, Sequence
from random import Random

import pandas as pd

from esa_audit.replay import Decision, FeedbackLabel


def random_silence(notification_ids: Sequence[int], *, silenced: int, seed: int) -> set[int]:
    """Return emitted IDs after suppressing a seeded sample without replacement."""
    ids = set(notification_ids)
    if len(ids) != len(notification_ids):
        raise ValueError("Notification IDs must be unique")
    return ids.difference(Random(seed).sample(sorted(ids), silenced))


class PerfectClassMemory:
    """Control using real event-class labels as perfect memory; not deployable."""

    def __init__(
        self,
        events: Mapping[int, Sequence[tuple[str, pd.Timestamp]]],
        known_since: Mapping[str, pd.Timestamp],
    ) -> None:
        """Take each notification's events as (class, start) and when each class became known."""
        self._events = events
        self._known_since = known_since

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Silence only if every event started after its class was already known."""
        events = self._events.get(notification_id, ())
        # Comparing with the start, not `time`, stops a short event from silencing itself.
        known = [self._known_since.get(name, pd.Timestamp.max) < start for name, start in events]
        if known and all(known):
            return Decision(emit=False, reason="class:" + min(name for name, _ in events))
        return Decision(emit=True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Ignore operator feedback."""
