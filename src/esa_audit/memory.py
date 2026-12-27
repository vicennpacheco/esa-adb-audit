"""Nearest-neighbor notification policy for simulated operator replay."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from esa_audit.descriptors import channel_size
from esa_audit.replay import Decision, FeedbackLabel

# Numbers closer than this are equal: rounding could order them either way.
TIE = 1e-9


def stands_out(vectors: np.ndarray, usual: np.ndarray) -> np.ndarray:
    """Tell which channels go beyond their usual size. Being just at the limit is not enough."""
    return channel_size(vectors) > usual + TIE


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
        usual: np.ndarray | None = None,
    ) -> None:
        """Start with labeled history and descriptors indexed by notification ID.

        `usual` is the largest normal size of each channel. If given, only the channels that
        go beyond it are compared.
        """
        if not threshold >= 0:
            raise ValueError("Threshold must be non-negative")
        self._threshold = threshold
        self._contrast = contrast
        self._learning = learning
        self._vectors = vectors
        self._usual = usual
        self._examples: dict[str, Example] = {}
        self._size = None
        for vector in vectors.values():
            self._check_size(vector)
        for example in examples:
            self._check_size(example.vector)
            self._add(example)
        if usual is not None:
            if usual.ndim != 1 or not np.isfinite(usual).all() or (usual < 0).any():
                raise ValueError("Expected a finite, non-negative usual size per channel")
            if self._size not in (None, 3 * usual.size):
                raise ValueError(f"Expected one usual size per channel, found {usual.size}")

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

    def _distances(self, vector: np.ndarray) -> np.ndarray:
        """Return the root mean square difference with each example."""
        examples = np.stack([e.vector for e in self._examples.values()])
        differences = examples - vector
        if self._usual is None:
            # `vecdot` gives bit for bit the norm that the operator tool shows; `axis=1` does not.
            return np.sqrt(np.vecdot(differences, differences)) / np.sqrt(vector.size)
        # A channel counts if it stands out in the alert or in the example.
        counts = stands_out(examples, self._usual) | stands_out(vector, self._usual)
        squares = np.square(differences).reshape(*counts.shape, 3)
        # One root at the end: rounding one per channel would break exact ties.
        total = (squares * counts[:, :, np.newaxis]).sum(axis=(1, 2))
        return np.sqrt(total / (3 * counts.sum(axis=1)))

    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision:
        """Emit unless a known normal example justifies silence."""
        vector = self._vector(notification_id).astype(float, copy=False)
        if not np.isfinite(vector).all():
            return Decision(True)

        if not self._examples:
            return Decision(True)
        if self._usual is not None and not stands_out(vector, self._usual).any():
            return Decision(True)  # Nothing stands out, so there is nothing to recognize.
        distances = self._distances(vector)
        is_normal = np.array([e.label == "normal" for e in self._examples.values()])
        to_normals = np.where(is_normal, distances, np.inf)
        nearest = int(to_normals.argmin())  # The first one added wins a tie.
        if not is_normal.any() or to_normals[nearest] > self._threshold:
            return Decision(True)
        to_anomalies = np.where(is_normal, np.inf, distances)
        if self._contrast and to_normals[nearest] >= to_anomalies.min() - TIE:
            return Decision(True)  # As close to an anomaly, or closer.
        return Decision(False, list(self._examples)[nearest])

    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None:
        """Store a finite descriptor when its feedback arrives during replay."""
        if not self._learning:
            return
        vector = self._vector(notification_id)
        if np.isfinite(vector).all():
            self._add(Example(f"notification:{notification_id}", vector, label))
