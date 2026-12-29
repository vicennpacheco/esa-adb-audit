# ESA-ADB Audit

Satellite operators receive alerts about events that are unusual but harmless, such as manoeuvres. They dismiss one, and the next similar event raises the same alert again.

ESA-ADB Audit is a research prototype that tests an **operator memory** placed after an anomaly detector. When the operator marks an alert as normal, later alerts that look like it are held back, next to the past case that explains why. A memory like this could also hide real faults. So the project measures both effects on the [ESA Anomaly Detection Benchmark](https://zenodo.org/records/15237121).

![An alert held back by mistake, compared with the case behind it](docs/tool/held-back.png)

*The operator tool running its demo. The telemetry in this picture is synthetic.*

## Try it

You need Git and [uv](https://docs.astral.sh/uv/), which installs the right Python version:

```
git clone https://github.com/vicennpacheco/esa-adb-audit.git
cd esa-adb-audit
uv sync --locked
uv run --locked --extra tool python -m esa_audit.tool --demo --no-browser
```

The demo uses synthetic telemetry, so there is nothing to download. Open the address printed in the terminal, or remove `--no-browser` to open the page automatically. Press `→` for the next alert, then `N` (normal) or `F` (fault). The [tool README](src/esa_audit/tool/README.md) walks through its seven alerts and explains how to use real telemetry. For reproduction steps, see the [reproduction guide](docs/reproduce.md).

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
- The [protocol register](docs/protocol/README.md) links each training protocol to its result and records what Git can and cannot establish about their order.
- There are two exceptions so far. The number and classes of test events have been inspected, and the official GlobalSTD replica ran on the test period to check our data preparation. Only its aggregate figures were looked at.
- The program for the final test takes every parameter from a protocol frozen in a commit and refuses anything else. It allows one run for the whole study. If a bug appears, both results are kept. It has only been rehearsed with invented data (`python -m esa_audit.final_test rehearse --out DIR`): the test has not been run with the memory.

The full protocol and success criteria are in the [design document](docs/superpowers/specs/2026-12-26-esa-adb-audit-design.md) (in Spanish).

## Status

In development. On `main`:

- Safe reading of the official archives, the event manifest, alert episodes and event-level metrics.
- Detectors: GlobalSTD, SMED and the published Telemanom-ESA-Pruned predictions.
- Simple and TSPulse descriptors, the memory, the simulated operator, the controls and the training-only selection.
- The test-period guard, the program for the final test (rehearsed with invented data only) and the operator tool.

Not done yet: freezing the protocol, the single test run and the final report.

The official GlobalSTD replica on Mission1 light, the benchmark's smaller set of channels, detects 7 of 29 anomalies, the same as the published figure.

## Results

![Training comparison of repeated alerts avoided and fault alerts lost in Mission1 and Mission2](docs/resultados/figura-principal.svg)

The list under each plot gives repeats avoided, then faults lost. **A** and **F** are our two memories. **R-A** and **R-F** are the average of silencing the same number of alerts at random. **1d** stays silent for one day after each alert. **True class** is an ideal memory that knows the class of every event, which nobody has in practice.

Regenerate the figure from the summary CSVs with `uv run python -m esa_audit.training_figure`.

**On training data the memory does not meet its goal.** The goal is to avoid at least half of the repeated alerts, lose at most one fault, and be matched by fewer than 100 of 2,000 random silences.

SMED alerts only once every 17.6 days in Mission1, so its 48 alerted faults mainly show the risk of hiding faults. Repeated alerts matter in Mission2, but there SMED alerted on only 13 faults. The figure includes the one-day cooldown because it is the shortest one we tested.

Three of the 48 comparisons met the goal, none of them a main one. All use the second memory (F) with GlobalSTD and a 6 h gap: two in [Mission1](docs/resultados/descriptor-v2.md) and one in [Mission2](docs/resultados/mission2.md). That detector alerted on only 21/53, 28/53 and 12/23 faults, and picking the best of many attempts afterwards would not be a fair test.

There are no test results yet. They will appear here after the single test run.

These are the main comparisons of each round (SMED detector; alerts less than 1 h apart are grouped, and the decision comes 6 h after the first one):

| Round | Memory | Repeats avoided | Faults lost | Random silences as good |
|---|---|---:|---:|---:|
| [Mission1, first](docs/resultados/entrenamiento.md) | All channels | 5/25 | 2/48 | 25/2,000 |
| [Mission1, second](docs/resultados/descriptor-v2.md) | Only channels that stand out | 11/25 | 4/48 | 0/2,000 |
| [Mission2, transferred](docs/resultados/mission2.md) | All channels | 2/183 | 0/13 | 1,271/2,000 |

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

We tested that hint once more, on Mission2 training data, with rules fixed beforehand ([report](docs/resultados/tspulse-mission2.md)). It did not hold:

| Panel without a limit, Mission2 | Known rare events with a useful case | Faults shown only harmless cases |
|---|---:|---:|
| Required | at least 133/160 | at most 1/13 |
| **TSPulse, most similar cases** | **109/160** | **11/13** |
| Three most recent harmless cases | 117/160 | 13/13 |

This closes the search for a memory on the training data.

The reports are in Spanish.

## Code layout

| Path | What it holds |
|---|---|
| `src/esa_audit/archive.py`, `manifest.py` | Archive verification, Parquet conversion, event labels |
| `src/esa_audit/global_std.py`, `telemanom.py`, `tools/smed/` | Detectors |
| `src/esa_audit/episodes.py`, `descriptors.py`, `memory.py` | Episodes, descriptors, operator memory |
| `src/esa_audit/replay.py`, `evaluation.py`, `controls.py` | Simulated operator, metrics, controls |
| `src/esa_audit/selection.py`, `verdict.py` | Training-only selection, verdict |
| `src/esa_audit/final_test.py`, `protocol.py`, `rehearsal.py` | Final test, its guard and its rehearsal with invented data |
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

The telemetry comes from the *ESA Anomaly Dataset* by Gabriele De Canio, Krzysztof Kotowski and Christoph Haskamp ([doi:10.5281/zenodo.15237121](https://doi.org/10.5281/zenodo.15237121)), published under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). It is not included in this repository, but several tables in `docs/resultados/` are derived from its annotations and modified: they contain event identifiers, classes and dates. The [third-party notices](THIRD_PARTY_NOTICES.md) give the details and the licenses of the adapted code. This project is independent and is not affiliated with or endorsed by ESA.

The isolated [SMED runner](tools/smed/README.md) uses MIT-licensed upstream code. The [TSPulse checkpoint](tools/tspulse/README.md) is Apache-2.0 licensed.

## License

The code is released under the [MIT License](LICENSE). The dataset keeps its own license.
