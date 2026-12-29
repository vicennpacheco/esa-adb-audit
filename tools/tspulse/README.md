# Frozen TSPulse descriptors

Run from the repository root with Python 3.12 on Windows or Linux (CPU only).

```sh
uv sync --locked --project tools/tspulse
uv run --locked --project tools/tspulse python tools/tspulse/embed.py --channels-dir data/mission1/channels --channels channel_41 channel_42 channel_43 channel_44 channel_45 channel_46 --times data/times.parquet --step 30s --mission mission1 --out data/vectors.parquet
uv run --locked --project tools/tspulse pytest tools/tspulse
```

The last command uses synthetic data and skips the model test. Set
`TEST_TSPULSE=1` to include it. For a cached model set `HF_HUB_OFFLINE=1`.
The first online run downloads IBM's Apache-2.0
[search checkpoint](https://huggingface.co/ibm-granite/granite-timeseries-tspulse-r1/tree/b12164578f7b893ada0028c00d292ba10383d25a)
from `tspulse-hybrid-dualhead-512-p8-r1`, pinned by commit. Only safetensors
are loaded. Inference uses local code, four CPU threads and a user mask to
disable random masking. No training or labels are involved.

`embed.py` was the first trial: no result in `docs/resultados` comes from its command line. It takes the
last value at each grid point, while the measurements use `encode.py`, which reads means of cells.
Do not mix their vectors. `encode.py` still loads the model with the code of `embed.py`.

## Time and missing values in `embed.py`

Supply a Parquet timestamp column named `time` in timezone-naive UTC.
Every time must precede 2007-01-01 for mission1 or 2001-10-01 for mission2.
The entire request is checked before loading channels. Each NAME.parquet
contains sorted `timestamp` and `value` columns. The last duplicate wins.

At each time t, sample [t - 511 steps, t] on a grid ending exactly at t.
Carry values forward only inside this window. A missing prefix or non-finite
sample is masked until the next observation. If a channel has no finite
grid point, the entire row is NaN so the operator memory emits the alert.

## Vectors for the phase 6 measurement

`encode.py` opens no telemetry. It reads each `<window>/cells.npz` that
`docs/resultados/tspulse.py preparar` cut (512 cells per crop) and writes
`tspulse.npz` beside it, with the origin of those cells. Run it twice; the second run repeats every vector in
another process and marks the window only if all the numbers are identical:

```sh
uv run --locked --project tools/tspulse python tools/tspulse/encode.py --folder FOLDER/mission1
uv run --locked --project tools/tspulse python tools/tspulse/encode.py --folder FOLDER/mission1 --check
```

It uses two threads and one crop at a time, and skips finished windows. It
works offline, so the pinned model must already be in the Hugging Face cache. It stops if a
valid crop gives a value that is not finite or if the cells have changed. The rules are in
[tspulse-protocolo.md](../../docs/resultados/tspulse-protocolo.md) (Spanish).

Mission2 takes the same two commands with `FOLDER/mission2`. Its cells come from
`docs/resultados/tspulse_mission2.py preparar`, and need a folder of their own.

## Storage and distance

Rows retain input order and duplicates. After `time`, columns v0, v1, ...
hold 240 float32 decoder register components per channel in CLI order.
Keep that order fixed across runs. Keeping all registers preserves channel
identity and the original search distance. At 58 channels this costs
13,920 floats or 55,680 bytes per row (53.1 MiB per 1,000 rows before
Parquet overhead and compression). Read one channel at a time for up to
128 windows and encode one window at a time.

For the combined descriptor, call `esa_audit.combined.block_scale` separately
on each block's examples strictly before the evaluation window. Pass those
two fixed median pairwise distances as `simple_scale` and `tspulse_scale` to
`combined_descriptor` for both history and queries. Fewer than two complete
examples, or a zero median, cannot define a scale. For block changes with L2
norms a and b and historical scales s and t, the memory's squared distance is
`((a/s)^2 + (b/t)^2) / 2`, so a typical difference weighs the same in each block.

The scale is a distance, not a vector norm. TSPulse vectors are nearly parallel:
on 22 training events of Mission1 light their median norm is 46.5 but the median
distance between two of them is 3.1. Dividing by the norm left TSPulse with 0.4%
of the median squared distance.
