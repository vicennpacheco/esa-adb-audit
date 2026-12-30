# Reproducing ESA-ADB Audit

This guide explains how an outside reader can verify the repository at three levels, from a quick local check with no dataset to a full training-period reproduction with the official ESA-ADB archives.

Times are listed **only** for steps measured directly on a clean clone (Windows, Python 3.12.16, warm `uv` cache, meaning the packages were already downloaded; the first time takes longer). Commands that require the official ESA dataset were **verified with `--help` only** and were **not executed** during this check; they are clearly marked below.

---

## Pinned environments and integrity checks

The repository uses three separate `uv` environments, each pinned by its own lockfile and Python 3.12 (`>=3.12,<3.13`):

| Environment | Lockfile | Purpose |
|---|---|---|
| Root (`esa-audit`) | `uv.lock` | Core package, archive preparation, evaluation, training runs, tests. Add `--extra tool` for FastAPI/Uvicorn and the local web tool. |
| SMED (`tools/smed`) | `tools/smed/uv.lock` | Isolated runner for `tsadbench` SMED, pinned to Git commit `ba095353913465c9974c3999ad26fdb3ca93cef9` of `Alessandro-Lucchetti/esa-adb-benchmarking` (MIT). Isolated because its numeric stack (`numpy==2.2.6`, `pandas==2.3.3`, `numba==0.63.1`) conflicts with the root environment. Its vulnerable `pyarrow` pin is overridden with `27.0.0`. |
| TSPulse (`tools/tspulse`) | `tools/tspulse/uv.lock` | Isolated CPU-only runner (`granite-tsfm==0.3.12`, `torch==2.13.0+cpu`, `transformers==5.27.1`, Windows/Linux) for frozen IBM TSPulse embeddings. |

Every external download and its verification check:

| Artifact | Source | Verification check |
|---|---|---|
| `ESA-Mission1.zip` (~3.8 GB) | [Zenodo record 15237121](https://zenodo.org/records/15237121) (v2) | Verified automatically by `esa-audit prepare` against official MD5 `9770ad12ed730238f37c42d5c27ab436` **before** opening any channel pickle. Also enforces member size limits (`<= 512 MiB` member, `<= 2 GiB` inner pickle), path-traversal checks, duplicate checks, and CRC-32. |
| `ESA-Mission2.zip` (~4.1 GB) | [Zenodo record 15237121](https://zenodo.org/records/15237121) (v2) | Verified automatically by `esa-audit prepare` against official MD5 `bfc72012691427d9327eb41f726ce45e` with the same archive guards. |
| `tsadbench` (SMED) | `Alessandro-Lucchetti/esa-adb-benchmarking` | Pinned by full 40-character Git commit `ba095353913465c9974c3999ad26fdb3ca93cef9` in `tools/smed/pyproject.toml` and `tools/smed/uv.lock`. |
| TSPulse checkpoint | `ibm-granite/granite-timeseries-tspulse-r1` (`tspulse-hybrid-dualhead-512-p8-r1`, Apache-2.0) | Pinned by full Hugging Face commit `b12164578f7b893ada0028c00d292ba10383d25a` in `tools/tspulse/embed.py`. Loaded with `use_safetensors=True` and `trust_remote_code=False` (no pickle weights, no remote code). `encode.py` runs offline and verifies `cells.npz` SHA-256 and bit-for-bit repeatability across two processes (`--check`). |
| Telemanom-ESA-Pruned CSVs | [Published benchmark artifacts](https://github.com/kplabs-pl/ESA-ADB/blob/main/results/README.md) | The download page lists no CSV checksums. On first acquisition, save each uncompressed CSV's SHA-256 separately (PowerShell: `Get-FileHash anomaly_scores.ts -Algorithm SHA256`). Pass that saved hex string as `expected_sha256` to `esa_audit.telemanom.read_scores` with a seekable binary stream. It checks the entire file before parsing. This detects later changes only and cannot authenticate the first copy. |
| Finished training runs | Local `run.json` + the JSON file saved next to each SMED output | Verified with `uv run python -m esa_audit.provenance --run <RUN_DIR> --data <MISSION_DIR>`, which recomputes SHA-256 digests of labels, channels, SMED outputs, and run outputs. |

---

## Level (a): Without ESA data — install, tests, and synthetic demo

**Requirements:** Git and [uv](https://docs.astral.sh/uv/). No dataset download. All telemetry in this level is **synthetic**.

### 1. Clone and install

```sh
git clone https://github.com/vicennpacheco/esa-adb-audit.git
cd esa-adb-audit
uv sync --locked
uv run esa-audit --version
```

Measured on a clean clone (warm `uv` cache): `git clone` **2.0 s**, `uv sync --locked` **2.4 s**, `esa-audit --version` **3.2 s** (prints `esa-audit 0.1.0`).

### 2. Run the test suites

```sh
uv run pytest
```

Measured on 2026-12-29, at commit `f1e7917`: **6 min 7 s** (`918 passed, 11 skipped, 1 xfailed`). The xfailed test is an expected failure that records a known limitation. The number of passed tests grows as tests are added.

Why tests are skipped without extra flags or data:
- **1 file skipped** (`tests/test_tool_api.py`): requires the `tool` extra (`fastapi`/`uvicorn`).
- **4 tests skipped** (`tests/test_manifest.py`): require the official label CSVs via `ESA_LABELS_DIR`.
- **6 tests skipped** (`tools/tspulse/test_embed.py` and `tools/tspulse/test_encode.py`): require `TEST_TSPULSE=1` and the cached TSPulse model inside `tools/tspulse`.

To include the local web API tests (keep `--locked` so the pinned `fastapi` version with `max_body_size` is used):

```sh
uv run --locked --extra tool pytest tests/test_tool_api.py
```

Measured at the same commit: **11 s** (`22 passed`).

To run the two tool suites in their own environments, also on synthetic data. The root `pytest` does not collect the SMED suite. It does collect the TSPulse one, so the second command repeats it:

```sh
uv run --locked --project tools/smed pytest tools/smed
uv run --locked --project tools/tspulse pytest tools/tspulse
```

Measured at the same commit (warm `uv` cache): SMED **33 s** (`32 passed`; upstream `tsadbench` emits harmless Python 3.12 `SyntaxWarning` messages); TSPulse **28 s** (`18 passed, 6 skipped`).

> **Note:** Running `uv sync --locked` after `--extra tool` removes the `tool` extra packages again. Use `uv sync --locked --extra tool` if you want to keep both installed.

### 3. Run the local web demo (synthetic telemetry)

```sh
uv run --locked --extra tool python -m esa_audit.tool --demo
```

Add `--no-browser` on headless machines or when checking from a script. The server listens only on `http://127.0.0.1:8000` and saves answers to `data/tool.sqlite` (with a companion `data/tool.sqlite.tips.json`).

Measured startup to HTTP 200 on `GET /` and `GET /api/state`: **2.4 s**.

Press `Ctrl+C` to stop the server, then verify the SHA-256 audit chain:

```sh
uv run --locked --extra tool python -m esa_audit.tool --verify --db data/tool.sqlite
```

Measured: **< 1 s** (exit code `0`).

---

## Level (b): Published tables from CSVs or official labels

### 1. Recalculate published summary and threshold tables from committed CSVs (no download)

All published training-period tables live as CSVs under `docs/resultados/` (for example `entrenamiento-configuraciones.csv`, `entrenamiento-resumen.csv`, `descriptor-v2-resumen.csv`, `mission2-resumen.csv`, `tspulse-resumen.csv`, `precedentes-resumen.csv`, `pesos-resumen.csv`, `sensibilidad-margen.csv`, `recuperacion-eventos.csv`).

You can recompute the comparison in the README and the thresholds and past cases in [the training results](training-results.md) directly from those CSVs. Create the folder `data`, which Git ignores, save this there as `check_tables.py` and run `uv run python data/check_tables.py` from the repository root. It works the same on Windows and Linux:

```python
import pandas as pd

cfg = pd.read_csv("docs/resultados/entrenamiento-configuraciones.csv")
sub = cfg[
    (cfg.detector == "smed")
    & (cfg.pair == "gap1h-wait6h")
    & cfg.config_id.str.contains("ref168h")
    & cfg.config_id.str.endswith("-contrast")
]
g = sub.groupby("config_id", sort=False)[
    ["silenced_notifications", "notifications", "baseline_known_rares",
     "alerted_known_rares", "lost_anomalies", "alerted_anomalies"]
].sum()
g["avoided"] = g["baseline_known_rares"] - g["alerted_known_rares"]
for cid, r in g.iterrows():
    print(f"{cid}: held={int(r.silenced_notifications)}/{int(r.notifications)}, "
          f"avoided={int(r.avoided)}/{int(r.baseline_known_rares)}, "
          f"lost={int(r.lost_anomalies)}/{int(r.alerted_anomalies)}")

for label, path, q in [
    ("Mission1 round 1 (A)", "docs/resultados/entrenamiento-resumen.csv",
     "pair=='gap1h-wait6h' and detector=='smed' and policy=='history+learning+contrast'"),
    ("Mission1 round 2 (F)", "docs/resultados/descriptor-v2-resumen.csv",
     "pair=='gap1h-wait6h' and detector=='smed' and policy=='history+learning+contrast'"),
    ("Mission2 transferred (A)", "docs/resultados/mission2-resumen.csv",
     "run=='m2-a-transferida' and pair=='gap1h-wait6h' and detector=='smed' and policy=='history+learning+contrast'"),
]:
    r = pd.read_csv(path).query(q).iloc[0]
    avoided = int(r.baseline_known_rares - r.alerted_known_rares)
    print(f"{label}: avoided={avoided}/{int(r.baseline_known_rares)}, "
          f"lost={int(r.lost_anomalies)}/{int(r.alerted_anomalies)}, "
          f"random={int(r.random_as_good)}/{int(r.random_repeats)}")

prec = pd.read_csv("docs/resultados/precedentes-resumen.csv")
for _, r in prec.iterrows():
    print(f"precedents {r.variant} ({r.limit}): "
          f"hit={int(r.hit)}/{int(r.rares)}, only_normal={int(r.only_normal)}/{int(r.faults)}")
```

Measured: **1.1 s** (matches the README tables exactly).

### 2. Recount the final test from its published tables (no download)

The tables of the final test are in [`docs/resultados/prueba-final/`](resultados/prueba-final/summary.csv). Save this as `data/check_final.py` and run `uv run python data/check_final.py`. It counts from the individual decisions, not from the summary:

```python
import pandas as pd

folder = "docs/resultados/prueba-final"
decisions = pd.read_csv(f"{folder}/decisions.csv").query("policy == 'memory'")
matches = pd.read_csv(f"{folder}/matches.csv").dropna(subset="notification_id")

for mission, shown in decisions.groupby("mission"):
    emitted = shown.set_index("notification_id")["emitted"]
    found = matches[matches.mission == mission]
    found = found.assign(shown=found.notification_id.map(emitted).astype(bool))
    repeats = found[found.known_rare & ~found.overlaps_fault].groupby("event_id").shown.any()
    faults = found[found.category == "anomaly"].groupby("event_id").shown.any()
    print(f"{mission}: held={(~emitted).sum()}/{len(emitted)}, "
          f"avoided={(~repeats).sum()}/{len(repeats)}, lost={(~faults).sum()}/{len(faults)}")
```

Expected:

```
mission1: held=19/111, avoided=13/17, lost=2/36
mission2: held=21/404, avoided=8/343, lost=0/3
```

### 3. Verify event manifests from the 6 official label CSVs

This needs six CSVs in `data/labels/`: `M1_labels.csv`, `M1_anomaly_types.csv`, `M1_channels.csv`, `M2_labels.csv`, `M2_anomaly_types.csv` and `M2_channels.csv`. They are the `labels.csv`, `anomaly_types.csv` and `channels.csv` of each official archive, copied with the mission prefix. `esa-audit prepare` (level c) writes them to `data/mission1` and `data/mission2`:

```sh
# POSIX
ESA_LABELS_DIR=data/labels uv run pytest -rs tests/test_manifest.py
```

```powershell
# PowerShell
$env:ESA_LABELS_DIR = "data/labels"
uv run pytest -rs tests/test_manifest.py
```

Measured later on a machine that already had the six CSVs: **1.1 s** (`17 passed`).

---

## Level (c): Full reproduction with the official ESA-ADB data

> **Status:** Every command below was verified with `--help` to confirm the CLI and flags exist, but **none of the commands in Level (c) were executed** during this check (no timings measured here). Except for the replica in step 2, everything below uses the **training period only** (Mission1 before `2007-01-01`, Mission2 before `2001-10-01`). The final test was run once, on 29 December 2026, and is not part of this guide. Its [report](resultados/prueba-final.md) gives the commit, the tables and the independent recount.

### 1. Download and convert the official archives

Download `ESA-Mission1.zip` (~3.8 GB) and `ESA-Mission2.zip` (~4.1 GB) from [Zenodo record 15237121](https://zenodo.org/records/15237121) (v2). **Never open the channel pickles directly.** Always use `esa-audit prepare`, which verifies the official MD5 before extracting CSVs and converting target channels to Parquet:

```sh
uv run esa-audit prepare --zip ESA-Mission1.zip --mission mission1 --out data/mission1
uv run esa-audit prepare --zip ESA-Mission2.zip --mission mission2 --out data/mission2
```

### 2. Optional: Official GlobalSTD Mission1 light replica (aggregate-only exception)

It checks the data preparation against the published benchmark, not the memory. It was the only command allowed to read the Mission1 test period before the protocol was frozen, so it prints aggregate counts only (expected: `7 / 29` anomalies detected, matching the published benchmark):

```sh
uv run python -m esa_audit.replica --data data/mission1
```

### 3. Run SMED on each training validation window

Install the isolated SMED environment once (`uv sync --locked --project tools/smed`), then run `tools/smed/run_smed.py` once per validation window with `--max-gap 1h` and `--warmup-start 2000-01-01`.

- **Mission1** (4 windows, 58 target channels):
  `2000-07-01` to `2001-01-01`, `2001-01-01` to `2003-01-01`, `2003-01-01` to `2005-01-01`, `2005-01-01` to `2007-01-01`.
- **Mission2** (3 windows, 47 target channels):
  `2000-04-01` to `2000-10-01`, `2000-10-01` to `2001-04-01`, `2001-04-01` to `2001-10-01`.

Example for one window (replace `MISSION`, `START`, `END`):

```sh
# POSIX
CHANNELS=$(uv run python -c "import pandas as pd; df=pd.read_csv('data/MISSION/channels.csv'); print(' '.join(df.loc[df.Target=='YES','Channel']))")
uv run --locked --project tools/smed python tools/smed/run_smed.py \
  --mission MISSION \
  --channels-dir data/MISSION/channels \
  --labels data/MISSION/labels.csv \
  --channels $CHANNELS \
  --max-gap 1h \
  --warmup-start 2000-01-01 \
  --score-start START \
  --score-end END \
  --out data/MISSION/smed/START_END.parquet
```

```powershell
# PowerShell
$channels = (uv run python -c "import pandas as pd; df=pd.read_csv('data/MISSION/channels.csv'); print(' '.join(df.loc[df.Target=='YES','Channel']))") -split ' '
uv run --locked --project tools/smed python tools/smed/run_smed.py `
  --mission MISSION `
  --channels-dir data/MISSION/channels `
  --labels data/MISSION/labels.csv `
  --channels $channels `
  --max-gap 1h `
  --warmup-start 2000-01-01 `
  --score-start START `
  --score-end END `
  --out data/MISSION/smed/START_END.parquet
```

> **Expect 134 alerts, not 135,** on Mission1 with SMED, a 1 h gap and a 6 h wait. The published training tables were measured before a [small fix to one alarm](resultados/sensibilidad.md). The avoided repeats and lost faults are the same.

### 4. Core training rounds (Mission1 A, Mission1 F, Mission2 transferred & chosen)

Each command refuses to write into a non-empty `--out` directory.

```sh
# Mission1 round 1 (memory A) and round 2 (memory F)
uv run python -m esa_audit.training --mission mission1 --out data/entrenamiento-a
uv run python -m esa_audit.training --mission mission1 --focus --out data/entrenamiento-f

# Mission1 dilution diagnosis (requires both runs above)
uv run python -m esa_audit.dilution \
  --data data/mission1 \
  --run data/entrenamiento-a \
  --focus-run data/entrenamiento-f \
  --out data/dilucion

# Mission2 transferred (using the 4 configs chosen on Mission1), then chosen within Mission2
uv run python -m esa_audit.training --mission mission2 --out data/m2-a-transferida \
  --configs gap1h-wait1h-ref168h-t0.25-contrast gap1h-wait6h-ref168h-t0.5-contrast \
            gap6h-wait1h-ref168h-t0.5-contrast gap6h-wait6h-ref168h-t0.5-contrast

uv run python -m esa_audit.training --mission mission2 --focus --out data/m2-f-transferida \
  --configs gap1h-wait1h-ref168h-t1-contrast gap1h-wait6h-ref168h-t1-contrast \
            gap6h-wait1h-ref168h-t1-contrast gap6h-wait6h-ref168h-t1-contrast

uv run python -m esa_audit.training --mission mission2 --out data/m2-a-elegida
uv run python -m esa_audit.training --mission mission2 --focus --out data/m2-f-elegida

# Mission2 per-class breakdown (SMED, gap 1 h, wait 6 h)
uv run python docs/resultados/mission2_clases.py --data data/mission2 --runs data --out data/mission2-clases.csv
```

### 5. Sensitivity and official-recovery analyses (training only)

```sh
uv run python -m esa_audit.sensitivity --mission mission1 --out data/sensibilidad-m1
uv run python -m esa_audit.sensitivity --mission mission2 --out data/sensibilidad-m2
uv run python -m esa_audit.recovery --data data/mission1 --out data/recuperacion
```

Add `--focus` to `esa_audit.sensitivity` to repeat the margin analysis for memory F.

### 6. Retrieval diagnosis, learned weights, frozen TSPulse, and precedents (Mission1 training)

```sh
# 6a. Save retrieval vectors and build diagnosis tables
uv run python -m esa_audit.bench --mission mission1 --data data/mission1 --run data/entrenamiento-a --out data/diagnostico-vectores
uv run python -m esa_audit.bench --mission mission2 --data data/mission2 --run data/m2-a-transferida --out data/diagnostico-vectores
uv run python docs/resultados/diagnostico_parecido.py --data data --saved data/diagnostico-vectores \
  --out data/diagnostico-tablas

# 6b. Three learned weights (reads vectors saved by esa_audit.bench)
uv run python docs/resultados/pesos.py --data data --saved data/diagnostico-vectores --out data/pesos

# 6c. Frozen TSPulse descriptors (requires tools/tspulse env and cached pinned model)
uv sync --locked --project tools/tspulse
uv run python docs/resultados/tspulse.py --data data --folder data/tspulse-descriptores preparar
uv run --locked --project tools/tspulse python tools/tspulse/encode.py --folder data/tspulse-descriptores/mission1
uv run --locked --project tools/tspulse python tools/tspulse/encode.py --folder data/tspulse-descriptores/mission1 --check
uv run python docs/resultados/tspulse.py --data data --folder data/tspulse-descriptores medir \
  --previous docs/resultados/diagnostico-parecido-eventos.csv --out data/tspulse-medicion

# 6d. Precedents panel (plan B)
uv run python docs/resultados/precedentes.py \
  --data data \
  --folder data/tspulse-descriptores \
  --previous data/tspulse-medicion/run.json \
  --out data/precedentes-medicion
```

### 7. Verify provenance of any finished run

```sh
uv run python -m esa_audit.provenance --run <RUN_DIR> --data data/<mission>
```

Exits `0` only if there is something to check and every SHA-256 recorded in `<RUN_DIR>/run.json` matches the files on disk. Files from older runs without a recorded hash are listed as `UNRECORDED`.
