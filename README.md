# ESA-ADB Audit

Satellite operators receive alerts about events that are unusual but harmless, such as manoeuvres. They dismiss one, and the next similar event raises the same alert again.

ESA-ADB Audit adds an **operator memory** on top of any anomaly detector. When the operator marks an alert as normal, later alerts that look like it are held back, next to the past case that explains why. A memory like this could also hide real faults. So the project measures both effects on the [ESA Anomaly Detection Benchmark](https://zenodo.org/records/15237121).

![An alert held back by mistake, compared with the case behind it](docs/tool/held-back.png)

*The operator tool running its demo. The telemetry in this picture is synthetic.*

## Try it

You need Git and [uv](https://docs.astral.sh/uv/), which installs the right Python version. From the root of the repository:

```
uv run --extra tool python -m esa_audit.tool --demo
```

It opens `http://127.0.0.1:8000`. The demo uses synthetic telemetry, so there is nothing to download. Press `→` for the next alert, then `N` (normal) or `F` (fault). The [tool README](src/esa_audit/tool/README.md) walks through its seven alerts and explains how to use real telemetry.

## How it works

```mermaid
flowchart LR
    T[Telemetry] --> D[Detector] --> E[Alert episodes] --> M{Memory}
    M -->|shown| O[Operator]
    M -->|held back| H[Held-back list]
    O -->|normal or fault| M
```

- A detector flags telemetry. Nearby flags are grouped into episodes, and each episode asks for one decision after a fixed wait.
- A causal descriptor summarises the telemetry up to that moment.
- The memory holds the alert if its nearest normal case is close enough and every known fault is further away. Otherwise it shows it.
- The operator's answer is added to the memory. Held-back alerts are never deleted and can be reviewed.
- The tool and the evaluation use the same memory code.

## How it is evaluated

- Every result is counted per event, with numerator and denominator.
- Two numbers always go together: repeated alerts about known harmless events, and faults missed because of the memory.
- The memory is compared with silencing the same number of alerts at random, with a simple cooldown, and with a perfect memory that knows the true class.
- A simulated operator answers only alerts that were shown, and only once the events end. Changing the future must not change a past decision; a test checks this.
- Thresholds, gaps, waits and descriptors are chosen on training data only. The test period (Mission1 from 2007-01-01, Mission2 from 2001-10-01) stays closed until the protocol is frozen in a commit.
- The [protocol register](docs/protocol/README.md) links each training protocol to its result and records whether Git can prove their order.
- There are two exceptions so far. The number and classes of test events have been inspected, and the official GlobalSTD replica ran on the test period to check our data preparation. Only its aggregate figures were looked at.
- A guard refuses a test run whose configuration is not the frozen one. The main test runs once. If a bug appears, both results are kept.

The full protocol and success criteria are in the [design document](docs/superpowers/specs/2026-12-26-esa-adb-audit-design.md) (in Spanish).

## Status

In development. On `main`:

- Safe reading of the official archives, the event manifest, alert episodes and event-level metrics.
- Detectors: GlobalSTD, SMED and the published Telemanom-ESA-Pruned predictions.
- Simple and TSPulse descriptors, the memory, the simulated operator, the controls and the training-only selection.
- The test-period guard and the operator tool.

Not done yet: connecting the guard to the test run, freezing the protocol, the single test run and the final report.

The official GlobalSTD replica on Mission1 light detects 7 of 29 anomalies, the same as the published figure.

## Results

![Training comparison of repeated alerts avoided and fault alerts lost in Mission1 and Mission2](docs/resultados/figura-principal.svg)

Each point shows the share of known-rare repetitions avoided and alerted faults lost, with both counts beside it; the hatched area is the goal of avoiding at least half the repetitions while losing no more than one fault. Neither memory reaches that goal, and the perfect-class memory also loses faults in Mission1.

Regenerate the figure from the summary CSVs with `uv run python -m esa_audit.training_figure`.

The plot uses the one-day cooldown because it is the shortest fixed interval tested and a simple 24-hour baseline, not because of its result. Mission1 has no alert fatigue in this detector setup, so its 48 alerted faults make it mainly a test of the risk of hiding faults; Mission2 is where repetitions matter, but SMED alerted only 13 faults.

One of the 15 secondary transferred comparisons in Mission2 did meet all three criteria: F with GlobalSTD and a 6 h gap and wait avoided 56/104 repetitions, lost 1/12 alerted faults, and no random allocation matched it (0/2,000). This does not change the conclusion: the preregistered primary comparison failed, F had already been abandoned in Mission1, this was one result among 32 Mission2 comparisons (16 evaluable), and losing 1/12 faults is still compatible with a true loss rate up to 33.9% (the exact upper bound from 1/12).

There are no test results yet. They will appear here after the single test run.

On training data the memory does **not** meet its goal yet. The goal is to avoid at least half of the repeated alerts, lose at most one fault, and be matched by fewer than 100/2,000 random silences. These are the main comparison of each round (SMED detector, 1 h gap, 6 h wait):

| Round | Memory | Repeats avoided | Faults lost | Random silences as good |
|---|---|---:|---:|---:|
| [Mission1, first](docs/resultados/entrenamiento.md) | All channels | 5/25 | 2/48 | 25/2,000 |
| [Mission1, second](docs/resultados/descriptor-v2.md) | Only channels that stand out | 11/25 | 4/48 | 0/2,000 |
| [Mission2, transferred](docs/resultados/mission2.md) | All channels | 2/183 | 0/13 | 1,271/2,000 |

A memory that knew the true class of each event would avoid 173/183 repeats on Mission2 and lose 0/13 faults.

### What a looser threshold costs

The threshold says how alike two alerts must be for the memory to hold one back. A looser one avoids more repeats and loses more faults. This is the first memory on Mission1 training data (SMED, 1 h gap, 6 h wait, seven days of reference), with the check against known faults:

![Repeats avoided and faults lost at each threshold](docs/resultados/umbrales.svg)

| Threshold | Alerts held back | Repeats avoided | Faults lost |
|---:|---:|---:|---:|
| 0.125 | 0/135 | 0/25 | 0/48 |
| 0.25 | 2/135 | 0/25 | 1/48 |
| 0.5 | 17/135 | 5/25 | 2/48 |
| 1 | 55/135 | 13/25 | 9/48 |

No threshold avoids 13/25 repeats and loses at most 1/48 faults. The figures come from the [published table](docs/resultados/entrenamiento-configuraciones.csv), measured before a [small fix to one SMED alarm](docs/resultados/sensibilidad.md), so they count 135 alerts instead of 134.

### Other ways to compare signals

On Mission1 training data, neither [learned weights](docs/resultados/pesos.md) nor [TSPulse](docs/resultados/tspulse.md) met the selection criteria. TSPulse alone recognised 10/24 known rare events, up from 7/24, but avoided 0/25 repeats at both preset thresholds.

### Showing past cases instead of silencing

The fallback plan never silences. It shows up to three similar past cases beside each alert, with the operator's answers. It does **not** meet its rules either ([report](docs/resultados/precedentes.md), Mission1 training data, measured once):

| Panel | Known rare events with a useful case | Faults shown only harmless cases |
|---|---:|---:|
| Required | at least 12/24 | at most 7/48 |
| **First memory, with a similarity limit** | **3/24** | **2/48** |
| TSPulse, no limit (exploratory) | 16/24 | 3/48 |

For this reason the tool's `--recommend` mode is marked as experimental.

The exploratory row does not change the verdict. It was included after seeing related results on the same data. Showing the three most recent harmless cases, without looking at the signal, also reaches 16/24. But it would show only harmless cases in 45/48 faults.

The reports are in Spanish.

## Code layout

| Path | What it holds |
|---|---|
| `src/esa_audit/archive.py`, `manifest.py` | Archive verification, Parquet conversion, event labels |
| `src/esa_audit/global_std.py`, `telemanom.py`, `tools/smed/` | Detectors |
| `src/esa_audit/episodes.py`, `descriptors.py`, `memory.py` | Episodes, descriptors, operator memory |
| `src/esa_audit/replay.py`, `evaluation.py`, `controls.py` | Simulated operator, metrics, controls |
| `src/esa_audit/selection.py`, `protocol.py`, `verdict.py` | Training-only selection, test guard, verdict |
| `src/esa_audit/tool/` | Local web tool for the operator |
| `tools/tspulse/` | Frozen TSPulse descriptors, in their own environment |
| `docs/` | Design, decisions and research notes (in Spanish) |

## Preparing the data

```
uv sync --locked
uv run esa-audit --version
uv run pytest
```

The tests do not need the dataset. Tests that use the real labels are skipped when the files are missing.

To prepare Mission1, download `ESA-Mission1.zip` from [Zenodo](https://zenodo.org/records/15237121) (about 3.8 GB download, 4.5 GB converted) and run:

```
uv run esa-audit prepare --zip ESA-Mission1.zip --mission mission1 --out data/mission1
```

The original channels are pickles, which can run code when opened. `prepare` checks the official MD5 of the ZIP before opening them, and converts them to Parquet. Data stays in `data/`, which Git ignores.

## Security

See [SECURITY.md](SECURITY.md) to report a vulnerability. This is a research project, not software for operating satellites.

## Data and credits

The telemetry comes from the *ESA Anomaly Dataset* ([doi:10.5281/zenodo.15237121](https://doi.org/10.5281/zenodo.15237121)), published under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). It is not included in this repository. This project is independent and is not affiliated with or endorsed by ESA.

## License

The code is released under the [MIT License](LICENSE). The dataset keeps its own license.
