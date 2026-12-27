"""Prepare the input of the frozen TSPulse model and balance its vectors with memory A.

The rules are in docs/resultados/tspulse-protocolo.md. The model itself runs in the separate
environment of tools/tspulse, so nothing here needs it.
"""

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from esa_audit.bench import CONFIG
from esa_audit.combined import combined_descriptor
from esa_audit.experiment import TICK
from esa_audit.memory import Example
from esa_audit.training import LOOK_BACK
from esa_audit.weights import distance_scale, history

CELLS = 512  # The length that the model expects.
CELL = CONFIG.window / CELLS  # 63.28125 seconds, exactly.


def cells(grid: pd.DataFrame, opening: pd.Timestamp) -> np.ndarray:
    """Average the nine hours of A in 512 cells, each one open on the left and closed on the right.

    Missing samples do not count. A cell without samples is NaN, never filled in.
    """
    start, end = opening - LOOK_BACK, opening + CONFIG.wait
    crop = grid.loc[start + TICK : end]
    # A sample at the very end of a cell belongs to it: go back one tick before dividing.
    number = (crop.index - start - TICK) // CELL
    return crop.groupby(number).mean().reindex(range(CELLS)).to_numpy(dtype="float32")


def balance(
    moments: pd.DataFrame,
    examples: Sequence[Example],
    alerts: Mapping[int, np.ndarray],
    ends: pd.Series,
    *,
    width: int,
) -> tuple[dict[int, np.ndarray], list[Example], list[float | None]]:
    """Make the first `width` numbers weigh as much as all the others together.

    Each block is divided by its usual distance between past events. Without both scales there
    is nothing to compare: no examples are left and no alert has a vector.
    """
    scales = [None, None]
    if examples:
        _, past = history(moments, examples, ends)
        scales = [distance_scale(past[:, :width]), distance_scale(past[:, width:])]
    if None in scales:
        return {i: np.full(vector.size, np.nan) for i, vector in alerts.items()}, [], scales

    def join(vector: np.ndarray) -> np.ndarray:
        first, second = vector[:width], vector[width:]
        # `combined_descriptor` measures plain distances; the memory, root mean squares.
        return combined_descriptor(
            first,
            second,
            simple_scale=scales[0] * np.sqrt(first.size),
            tspulse_scale=scales[1] * np.sqrt(second.size),
        )

    joined = [Example(example.key, join(example.vector), example.label) for example in examples]
    return {i: join(vector) for i, vector in alerts.items()}, joined, scales
