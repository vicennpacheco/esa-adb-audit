"""Random baseline for notification filtering."""

from collections.abc import Sequence
from random import Random


def random_silence(notification_ids: Sequence[int], *, silenced: int, seed: int) -> set[int]:
    """Return emitted IDs after suppressing a seeded sample without replacement."""
    ids = set(notification_ids)
    if len(ids) != len(notification_ids):
        raise ValueError("Notification IDs must be unique")
    return ids.difference(Random(seed).sample(sorted(ids), silenced))
