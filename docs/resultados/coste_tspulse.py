"""Measure one synthetic TSPulse alert at a time, offline on Windows."""

import os
import time
from functools import partial
from importlib.metadata import version
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from docs.resultados.coste_memoria import SEED, metadata, timings, traced_peak
from tools.tspulse import embed

THREADS = 2
WARMUP = 10
REPEATS = 200


def measure(channels):
    rng = np.random.default_rng(SEED)
    values = rng.standard_normal((embed.LENGTH, channels), dtype=np.float32)
    mask = np.isfinite(values)

    start = time.perf_counter()
    encode = embed.load_encoder(channels, threads=THREADS, offline=True)
    load_s = time.perf_counter() - start

    call = partial(encode, values, mask)
    median, p95 = timings(call, repeats=REPEATS, warmup=WARMUP)
    vector, peak = traced_peak(call)
    if vector.shape != (channels * embed.WIDTH,) or not np.isfinite(vector).all():
        raise ValueError("Invalid TSPulse vector")
    return {
        "channels": channels,
        "samples": embed.LENGTH,
        "seed": SEED,
        "threads": THREADS,
        "warmup": WARMUP,
        "repeats": REPEATS,
        "load_s": round(load_s, 4),
        "median_ms": round(median, 4),
        "p95_ms": round(p95, 4),
        "vector_bytes": vector.nbytes,
        "tracemalloc_peak_bytes": peak,
    }


def run_process(channels):
    import psutil

    row = measure(channels)
    row["process_peak_bytes"] = psutil.Process().memory_info().peak_wset
    return {**metadata(), "torch": version("torch"), "revision": embed.REVISION, **row}


if __name__ == "__main__":
    os.environ["HF_HUB_OFFLINE"] = "1"
    # Windows tracks the peak since process start. Use a fresh worker for each size.
    with get_context("spawn").Pool(1, maxtasksperchild=1) as pool:
        rows = pool.map(run_process, [58, 47], chunksize=1)
    out = Path(__file__).with_name("coste-tspulse.csv")
    pd.DataFrame(rows).to_csv(out, index=False, lineterminator="\n")
