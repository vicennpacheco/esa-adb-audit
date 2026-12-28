"""Small synthetic check of the cost measurement script."""

import importlib.util
import sys
from pathlib import Path

import pandas as pd

RESULTS = Path(__file__).parents[1] / "docs" / "resultados"


def load_script():
    sys.path.insert(0, str(RESULTS))
    try:
        spec = importlib.util.spec_from_file_location("coste_memoria", RESULTS / "coste_memoria.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


def test_default_scenarios_match_the_real_sizes():
    scenarios = load_script().SCENARIOS
    assert [(s.channels, int(s.step.total_seconds())) for s in scenarios] == [(58, 30), (47, 18)]


def test_timings_warmup_and_synthetic_csv(tmp_path):
    script = load_script()
    calls = 0

    def call():
        nonlocal calls
        calls += 1

    median_ms, p95_ms = script.timings(call, repeats=3, warmup=2)
    assert calls == 5
    assert median_ms >= 0 and p95_ms >= median_ms

    out = tmp_path / "cost.csv"
    table = script.run_benchmark(
        out,
        scenarios=[script.Scenario("small", 2, pd.Timedelta("30s"))],
        case_sizes=(4,),
        window=pd.Timedelta("2min"),
        reference=pd.Timedelta("3min"),
        repeats=2,
        warmup=1,
        seed=1,
        note="test load",
    )
    written = pd.read_csv(out)
    assert len(table) == len(written) == 2
    describe = written.loc[written.operation == "describe"].iloc[0]
    decide = written.loc[written.operation == "decide"].iloc[0]
    assert describe.processor and describe.python and describe.numpy and describe.date_utc
    assert describe.load_note == "test load"
    assert describe.channels == 2 and describe.cadence_s == 30
    assert decide.cases == 4 and decide.repeats == 2
    # Two channels give three floats per channel, each float64: 48 bytes per vector.
    assert describe.vector_bytes_per_case == 48
    assert decide.vector_bytes_per_case == 48 and decide.vector_bytes_total == 192
    assert describe.median_ms >= 0 and describe.tracemalloc_peak_bytes > 0
    assert decide.median_ms >= 0 and decide.tracemalloc_peak_bytes > 0
