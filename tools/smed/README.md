# Isolated SMED Runner (`tools/smed`)

Standalone `uv` project that runs the SMED anomaly detector from
[`Alessandro-Lucchetti/esa-adb-benchmarking`](https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking)
(MIT license, pinned at commit `ba095353913465c9974c3999ad26fdb3ca93cef9`) in an isolated
environment, because its pinned numeric stack (`numpy==2.2.6`, `pandas==2.3.3`,
`numba==0.63.1`, `rocket-fft==0.3.1`) conflicts with the root `esa-audit` environment.
It also pins `pyarrow==23.0.0`, which has known vulnerabilities, so we override it with
`27.0.0`.

## Design Constraints

- Imports **only** `run_algorithm` and distance functions (`best_match`) from `tsadbench`.
  Never invokes `run_smed`, `eval_channel`, `warm_up`, `metrics_light`, or any metric code.
- Uses the published SMED parameters (`query_length=100`, `reference_length=750`,
  `slide_length=5`, `k=1.5`, `p=0.1`) and replicates `warm_up` label exclusion (using only
  events that ended before `--score-start`) and Tukey thresholding.
- **Test-split guard:** `--score-end` is mandatory and must not exceed the mission test
  cutoff (`2007-01-01` for `mission1`, `2001-10-01` for `mission2`). Violations fail
  immediately before reading any channel files. The end is exclusive, so a sample exactly at the
  cutoff is not scored. The only exception is `--claim`: it
  accepts exactly the period, channels and gap that `esa_audit.final_test` claimed for the single
  final test.
- **Last window:** the original code needs one more sample to score the window that ends at the
  last one, so each channel leaves its last complete window without a label. The value of a
  window never depends on that sample. Training and the final test use the same code.
- **Mission folder:** the channels and the labels must be in one folder with the name of the
  mission (`mission1/channels`, `mission1/labels.csv`). Otherwise the Mission1 cutoff could be
  applied to Mission2 data. This is also checked before reading anything.
- **Closed active spans:** Outputs a Parquet table with columns `start` and `end`
  (timezone-naive UTC `datetime64`), sorted and merged across channels. Semi-open runs
  `[a, b)` are stored as closed `[a, b - 1 µs]`. Because a gap strictly greater than
  `--max-gap` cannot be known until `--max-gap` has elapsed without telemetry, an active
  span remains open until `last_sample + --max-gap` (including after the final sample),
  always clipped to strictly before `--score-end` (`--score-end - 1 µs`).
- **Alarm time differs from the original:** SMED needs a full window of 100 samples to decide.
  The original code dates the alarm at the first sample of that window, before the alarm could
  exist. We date it at the last one. To compare with published figures, use the original dating.
- **Single-process execution:** Channels are processed sequentially in a single process to
  keep memory usage predictable on Windows / 14 GB RAM machines.

## Usage

```bash
uv run --project tools/smed python tools/smed/run_smed.py \
  --channels-dir data/mission1/channels \
  --channels channel_41 channel_42 \
  --mission mission1 \
  --max-gap 10min \
  --warmup-start 2005-01-01T00:00:00 \
  --score-start 2006-01-01T00:00:00 \
  --score-end 2006-06-01T00:00:00 \
  --labels data/mission1/labels.csv \
  --out active.parquet
```

## Running Tests

The isolated tests are not collected by the root `uv run pytest` command. Run them with:

```bash
uv run --project tools/smed pytest tools/smed
```

On Windows, if the repository path approaches the 260-character limit, point
`UV_PROJECT_ENVIRONMENT` to a short temporary path (for example `C:\Temp\smed-venv`)
before invoking `uv run --project tools/smed ...`.
