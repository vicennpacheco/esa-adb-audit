"""Balance simple and TSPulse descriptors under root-mean-square distance."""

import numpy as np


def block_scale(history: np.ndarray) -> float:
    """Median distance between complete examples supplied from before the evaluation window.

    Vector size would not do: TSPulse vectors are large but nearly parallel, so
    dividing by their norm would erase the differences between them.
    """
    rows = np.asarray(history, dtype=float)
    rows = rows[np.isfinite(rows).all(axis=1)]
    if len(rows) < 2:
        raise ValueError("At least two complete examples are needed for this block")
    pairs = [np.linalg.norm(rows[i + 1 :] - rows[i], axis=1) for i in range(len(rows) - 1)]
    scale = np.median(np.concatenate(pairs))
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("Expected a finite positive median distance")
    return float(scale)


def combined_descriptor(
    simple: np.ndarray, tspulse: np.ndarray, *, simple_scale: float, tspulse_scale: float
) -> np.ndarray:
    """Use fixed historical scales, so a typical difference in either block counts the same."""
    for scale in (simple_scale, tspulse_scale):
        if not np.isfinite(scale) or scale <= 0:
            raise ValueError("Block scales must be finite and positive")
    blocks = np.concatenate((simple / simple_scale, tspulse / tspulse_scale))
    # NearestMemory divides by sqrt(total size), leaving equal squared weights of 1/2.
    return blocks * np.sqrt(blocks.size / 2)
