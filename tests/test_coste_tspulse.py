"""Check the synthetic benchmark without loading PyTorch."""

from pathlib import Path

import numpy as np


def test_single_alert_offline(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]))
    from docs.resultados import coste_tspulse as benchmark

    loads = []
    calls = []

    def load(channels, *, threads, offline):
        loads.append((channels, threads, offline))

        def encode(values, mask):
            assert values.shape == mask.shape == (512, channels)
            assert values.dtype == np.float32 and mask.all()
            calls.append(values)
            return np.zeros(240 * channels, dtype=np.float32)

        return encode

    monkeypatch.setattr(benchmark.embed, "load_encoder", load)
    row = benchmark.measure(47)
    assert loads == [(47, 2, True)]
    assert len(calls) == row["warmup"] + row["repeats"] + 1  # Separate traced call
    assert row["vector_bytes"] == 47 * 240 * 4
    assert row["p95_ms"] >= row["median_ms"] >= 0
