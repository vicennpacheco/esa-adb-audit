"""Measure the synthetic cost of describing an alert and searching NearestMemory.

All data are synthetic; no telemetry is read. Run from the repository root:
    uv run python docs/resultados/coste_memoria.py
"""

import argparse
import gc
import platform
import time
import tracemalloc
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

WINDOW = pd.Timedelta(hours=9)
REFERENCE = pd.Timedelta(days=7)
THRESHOLD = 0.5
SEED = 2026
CASES = (100, 1_000, 10_000)


@dataclass(frozen=True)
class Scenario:
    name: str
    channels: int
    step: pd.Timedelta


SCENARIOS = (
    Scenario("30s", 58, pd.Timedelta(seconds=30)),
    Scenario("18s", 47, pd.Timedelta(seconds=18)),
)


def make_synthetic_grid(channels, step, window, reference, *, seed=SEED):
    """Make a float32 grid covering the reference and window before one decision."""
    decision_time = pd.Timestamp("2000-01-01") + reference + window
    index = pd.date_range(decision_time - reference - window + step, decision_time, freq=step)
    rng = np.random.default_rng(seed)
    values = np.asfortranarray(rng.normal(size=(len(index), channels)).astype(np.float32))
    columns = [f"channel_{i:02d}" for i in range(channels)]
    grid = pd.DataFrame(values, index=index, columns=columns)
    scale = pd.Series(rng.uniform(0.5, 2.0, size=channels), index=columns)
    return grid, decision_time, scale


def timings(call, *, repeats, warmup):
    """Return median and 95th percentile in milliseconds after warmup calls."""
    if repeats < 1 or warmup < 0:
        raise ValueError("repeats must be positive and warmup non-negative")
    for _ in range(warmup):
        call()
    samples = np.empty(repeats)
    for i in range(repeats):
        start = time.perf_counter()
        call()
        samples[i] = time.perf_counter() - start
    return float(np.median(samples) * 1000), float(np.percentile(samples, 95) * 1000)


def traced_peak(call):
    """Return the call result and the peak bytes allocated while it ran."""
    gc.collect()
    tracemalloc.start()
    try:
        result = call()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return result, int(peak)


def make_examples(cases, channels, *, seed=SEED):
    """Make alternating normal and anomaly vectors of a descriptor's size."""
    from esa_audit.memory import Example

    rng = np.random.default_rng(seed)
    size = 3 * channels
    values = rng.normal(0.0, 0.3, size=(cases, size))
    examples = [
        Example(f"case:{i}", values[i].copy(), "normal" if i % 2 == 0 else "anomaly")
        for i in range(cases)
    ]
    query = rng.normal(0.0, 0.3, size=size)
    return examples, query


def stored_vector_bytes(examples):
    """Return bytes of one stored vector and of all of them, using nbytes."""
    sizes = [int(example.vector.nbytes) for example in examples]
    if len(set(sizes)) > 1:
        raise ValueError("All stored vectors should have the same size")
    return sizes[0], int(sum(sizes))


def metadata():
    """Describe the machine and software versions for the CSV."""
    return {
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "processor": platform.processor() or platform.machine(),
        "python": platform.python_version(),
        "numpy": np.__version__,
    }


def run_benchmark(
    out,
    *,
    scenarios=SCENARIOS,
    case_sizes=CASES,
    window=WINDOW,
    reference=REFERENCE,
    repeats=200,
    warmup=10,
    seed=SEED,
    note="not recorded",
):
    """Measure both operations on synthetic data and write one CSV file."""
    from esa_audit.descriptors import simple_descriptor
    from esa_audit.memory import NearestMemory

    meta = {**metadata(), "load_note": note}
    rows = []
    for number, scenario in enumerate(scenarios):
        grid, decision_time, scale = make_synthetic_grid(
            scenario.channels, scenario.step, window, reference, seed=seed + number
        )
        describe = partial(
            simple_descriptor,
            grid,
            decision_time,
            window=window,
            reference=reference,
            scale=scale,
        )
        vector = describe()
        median_ms, p95_ms = timings(describe, repeats=repeats, warmup=warmup)
        _, peak = traced_peak(describe)
        rows.append(
            {
                **meta,
                "scenario": scenario.name,
                "cadence_s": int(scenario.step.total_seconds()),
                "channels": scenario.channels,
                "window_hours": window.total_seconds() / 3600,
                "reference_hours": reference.total_seconds() / 3600,
                "operation": "describe",
                "cases": 0,
                "repeats": repeats,
                "median_ms": round(median_ms, 4),
                "p95_ms": round(p95_ms, 4),
                "vector_bytes_per_case": int(vector.nbytes),
                "vector_bytes_total": None,
                "tracemalloc_peak_bytes": peak,
                "threshold": None,
                "contrast": None,
                "usual": None,
            }
        )
        del grid, scale, vector

        for case_number, cases in enumerate(case_sizes):
            example_seed = seed + 1000 * number + case_number
            examples, query = make_examples(cases, scenario.channels, seed=example_seed)
            memory = NearestMemory(
                {1: query},
                threshold=THRESHOLD,
                contrast=True,
                examples=examples,
            )
            decide = partial(memory.decide, 1, decision_time)
            median_ms, p95_ms = timings(decide, repeats=repeats, warmup=warmup)
            _, peak = traced_peak(decide)
            per_case, total = stored_vector_bytes(examples)
            rows.append(
                {
                    **meta,
                    "scenario": scenario.name,
                    "cadence_s": int(scenario.step.total_seconds()),
                    "channels": scenario.channels,
                    "window_hours": window.total_seconds() / 3600,
                    "reference_hours": reference.total_seconds() / 3600,
                    "operation": "decide",
                    "cases": cases,
                    "repeats": repeats,
                    "median_ms": round(median_ms, 4),
                    "p95_ms": round(p95_ms, 4),
                    "vector_bytes_per_case": per_case,
                    "vector_bytes_total": total,
                    "tracemalloc_peak_bytes": peak,
                    "threshold": THRESHOLD,
                    "contrast": True,
                    "usual": False,
                }
            )
            del examples, query, memory

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(rows)
    table.to_csv(out, index=False, lineterminator="\n")
    return table


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("docs/resultados/coste-memoria.csv"),
        help="output CSV path",
    )
    parser.add_argument("--repeats", type=int, default=200, help="measured repetitions")
    parser.add_argument("--warmup", type=int, default=10, help="calls before measuring")
    parser.add_argument("--note", default="not recorded", help="state of the machine")
    args = parser.parse_args(argv)
    table = run_benchmark(
        args.out, repeats=args.repeats, warmup=args.warmup, note=args.note
    )
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
