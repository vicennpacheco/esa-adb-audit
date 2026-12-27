"""Nearest-neighbor notification policy for simulated operator replay."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from esa_audit.replay import Decision, FeedbackLabel


@dataclass(frozen=True)
class Example:
    """A labeled descriptor with a unique explanation key."""

    key: str
    vector: np.ndarray
    label: FeedbackLabel


class NearestMemory:
    """Suppress close matches to normal examples, optionally checking anomalies."""

    def __init__(
        self,
        vectors: Mapping[int, np.ndarray],
        *,
        threshold: float,
        contrast: bool,
        learning: bool = True,
        examples: Sequence[Example] = (),
    ) -> None:
        """Start with labeled history and descriptors indexed by notification ID."""
        if not threshold >= 0:
            raise ValueError("Threshold must be non-negative")
        self._threshold = threshold
        self._contrast = contrast
        self._learning = learning
        self._vectors = vectors
        self._examples: dict[str, Example] = {}
        self._size = None
        for vector in vectors.values():
            self._check_size(vector)
        for example in examples:
            self._check_size(example.vector)
            self._add(example)

    def _check_size(self, vector: np.ndarray) -> None:
        if self._size is None:
            self._size = vector.size
        if vector.ndim != 1 or not vector.size or vector.size != self._size:
            raise ValueError("Descriptors must be nonempty vectors of equal length")

    def _add(self, example: Example) -> None:
        if example.label not in ("normal", "anomaly"):
            raise ValueError(f"Unknown feedback label: {example.label!r}")
        if example.key in self._examples:
            raise ValueError(f"Duplicate example key: {example.key}")
        if not np.isfinite(example.vector).all():
            raise ValueError(f"Non-finite example: {example.key}")
        self._examples[example.key] = example

    def _vector(self, notification_id: int) -> np.ndarray:
        if notification_id not in self._vectors:
            raise ValueError(f"Missing vector for notification {notification_id}")
        return self._vectors[notification_id]

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Emit unless a known normal example justifies silence."""
        vector = self._vector(notification_id).astype(float, copy=False)
        if not np.isfinite(vector).all():
            return Decision(True)

        normal_distance = anomaly_distance = np.inf
        reason = None
        for example in self._examples.values():
            distance = np.linalg.norm(vector - example.vector) / np.sqrt(vector.size)
            if example.label == "normal":
                if distance < normal_distance:
                    normal_distance = distance
                    reason = example.key
            else:
                anomaly_distance = min(anomaly_distance, distance)

        if reason is None or normal_distance > self._threshold:
            return Decision(True)
        if self._contrast and normal_distance >= anomaly_distance:
            return Decision(True)
        return Decision(False, reason)

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Store a finite descriptor when its feedback arrives during replay."""
        if not self._learning:
            return
        vector = self._vector(notification_id)
        if np.isfinite(vector).all():
            self._add(Example(f"notification:{notification_id}", vector, label))
