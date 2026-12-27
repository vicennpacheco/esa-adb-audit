"""Balance simple and TSPulse descriptors under root-mean-square distance."""

import numpy as np


def block_scale(history: np.ndarray) -> float:
    """Median L2 norm of complete examples supplied from before the evaluation window."""
    rows = np.asarray(history, dtype=float)
    complete = rows[np.isfinite(rows).all(axis=1)]
    if not len(complete):
        raise ValueError("No complete examples for this block")
    scale = np.median(np.linalg.norm(complete, axis=1))
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("Expected a finite positive median norm")
    return float(scale)


def combined_descriptor(
    simple: np.ndarray, tspulse: np.ndarray, *, simple_scale: float, tspulse_scale: float
) -> np.ndarray:
    """Use fixed historical scales, preserving changes in individual vector magnitudes."""
    for scale in (simple_scale, tspulse_scale):
        if not np.isfinite(scale) or scale <= 0:
            raise ValueError("Block scales must be finite and positive")
    blocks = np.concatenate((simple / simple_scale, tspulse / tspulse_scale))
    # NearestMemory divides by sqrt(total size), leaving equal squared weights of 1/2.
    return blocks * np.sqrt(blocks.size / 2)
