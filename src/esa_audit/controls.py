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
        classes: Mapping[int, set[str]],
        known_since: Mapping[str, pd.Timestamp],
    ) -> None:
        self._classes = classes
        self._known_since = known_since

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Silence only when all true classes are known strictly before `time`."""
        notification_classes = self._classes.get(notification_id)
        if not notification_classes:
            return Decision(emit=True)
        if all(
            cls in self._known_since and self._known_since[cls] < time
            for cls in notification_classes
        ):
            return Decision(emit=False, reason="class:" + min(notification_classes))
        return Decision(emit=True)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Ignore operator feedback."""
        return
