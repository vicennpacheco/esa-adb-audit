# ESA-ADB Audit

**Can a satellite alert system learn when to stay quiet, without hiding a real fault?**

Satellite operators get alerts about events that are unusual but harmless, such as manoeuvres. They dismiss one, and the next similar event raises the same alert again. This project adds a **memory** after the anomaly detector: when an operator marks an alert as normal, later alerts that look like it are held back. Then it measures what that costs, on years of real telemetry from two satellites, published by the European Space Agency (ESA) in its [Anomaly Detection Benchmark](https://zenodo.org/records/15237121) (ESA-ADB). This is an independent student project, not an ESA one.

**Not this memory, by one fault.** The goal was set before measuring: avoid at least half of the repeats, lose at most one fault, and do clearly better than silencing alerts at random. In the final test, run once on seven years that were not used to design it, the memory avoided 13 of 17 repeats, and none of 2,000 random trials did as well. But it hid 2 of 36 faults, so it failed. The value of the project is an evaluation strict enough to reject its own idea.

| Main comparison | Repeats avoided | Faults lost | Random trials as good |
|---|---:|---:|---:|
| Goal | at least half | at most 1 | fewer than 100/2,000 |
| **Final test, Mission1, memory of all channels** | **13/17** | **2/36** | **0/2,000** |
| *On training data:* | | | |
| Mission1, memory of all channels | 5/25 | 2/48 | 25/2,000 |
| Mission1, memory of the channels that stand out | 11/25 | 4/48 | 0/2,000 |
| Mission2, first memory without retuning | 2/183 | 0/13 | 1,271/2,000 |

Do not read too much into 13/17: 11 of the 13 belong to one kind of event. And all 19 alerts held back were judged by cases from before the test, so the result does not show that learning from new answers helps. On the second satellite, where the final test was only descriptive, the same memory avoided 8/343 repeats and lost 0/3 faults.

![An alert held back by mistake, compared with the case behind it](docs/tool/held-back.png)

*The operator tool running its demo. The telemetry in this picture is synthetic.*

## Try it

You need Git and [uv](https://docs.astral.sh/uv/), which installs the right Python version. The demo uses synthetic telemetry, so there is nothing else to download.

```
git clone https://github.com/vicennpacheco/esa-adb-audit.git
cd esa-adb-audit
uv run --locked --extra tool python -m esa_audit.tool --demo
```

It opens a page in your browser. Press `→` for the next alert, then `N` (normal) or `F` (fault). The seven alerts take about a minute, and one of them is a fault held back by mistake. The [tool README](src/esa_audit/tool/README.md) explains each one and how to use real telemetry.

## How it works

```mermaid
flowchart LR
    T[Telemetry] --> D[Detector] --> E[Alert episodes] --> M{Memory}
    M -->|shown| O[Operator]
    M -->|held back| H[Held-back list]
    O -->|normal or fault| M
```

- **Detector.** It flags unusual telemetry. Flags at most 1 h apart form one episode. It gets a decision after a fixed wait, and another every 24 h while it lasts.
- **Memory.** It summarises the signal up to that moment and looks for the nearest past case. It holds the alert back only if a normal case is close enough and every known fault is further away.
- **Operator.** Their answer becomes a new case. Held-back alerts are never deleted, and each one shows the case that explains it.

The tool and the evaluation run the same memory code.

## Why you can trust the numbers

Most of the work went into making the result hard to get wrong:

- **Benefit and harm together.** Every result gives repeats avoided and faults lost, always with the denominator.
- **Fair rivals.** The memory competes with random silence, with a plain cooldown and with a perfect memory that knows the true class.
- **No look-ahead.** Decisions use only what was known at that moment, and the simulated operator answers only the alerts it saw. Tests change the future and check that past decisions stay the same.
- **Rules before results.** The criteria for the main comparisons were in a commit before measuring. The [protocol register](docs/protocol/README.md) lists every protocol, the changes made and what Git cannot prove.
- **A second count.** A [separate program](docs/resultados/recuento-principal.md) that does not use this code recounted the SMED decisions for the main comparisons and got the same repeats avoided and faults lost.
- **Deliberate bugs.** We broke copies of the evaluator, the memory and the detectors on purpose to see whether the tests noticed, and added tests where they did not.
- **One shot at the final test.** Its years stayed closed to the memory until the [rules](docs/resultados/prueba-final-protocolo.md) were frozen in a commit. The program ran once. [Another program](docs/resultados/recuento-prueba-final.py), finished before the result existed, recounted every decision and matched.

The final test years were not completely unknown, and the [rules](docs/resultados/prueba-final-protocolo.md#qué-se-sabía-ya-del-test) list what we had seen: how many events there were, their classes and lengths, and some dates and published results for Mission2 events. We had also run the official GlobalSTD replica to check our data preparation. It detects 7 of 29 anomalies on Mission1 light, the same as the published figure. No memory had seen that period.

## Results

![Final test on Mission1: the memory against 2,000 random trials](docs/resultados/prueba-final/verdict.svg)

*Final test, Mission1. Each circle counts random trials that hid as many alerts as the memory. To pass, the diamond had to be on or left of the vertical dashed line, and on or above the horizontal one.*

The [final test report](docs/resultados/prueba-final.md) (in Spanish) covers the two lost faults, the simple rivals and why the result is better than in training. One of the lost faults lasted an instant, in the middle of a normal event that the memory recognised. The rest of this section is about training data.

![Training comparison of repeated alerts avoided and fault alerts lost in Mission1 and Mission2](docs/resultados/figura-principal.svg)

*The list under each plot gives repeats avoided, then faults lost. **A** and **F** are the two memories: all channels, and only those that stand out. **R-A** and **R-F** are the average of silencing the same number of alerts at random. **1d** stays silent for one day after each alert shown. **True class** knows the class of every event, which nobody has in practice.*

What we learned:

- **Knowing the kind of event is not enough.** In Mission1 some event classes contain both faults and normal events, so even a memory that knows the class loses 12/48 faults.
- **Chance is a strong rival.** In Mission2 the second memory avoided 97/183 repeats, which looks good until you see that random silence averages about 94.
- **So is the calendar.** We also tried showing past cases instead of silencing. In Mission2, a pretrained time series model (TSPulse) found a useful case for 109/160 events. Showing the three most recent normal cases, without looking at the signal, found 117/160.
- **There was room to do better.** In Mission2 the memory that knows the class avoids 173/183 repeats and loses 0/13 faults. The difficulty is telling the classes apart from the signal.

The two missions answer different questions. The main detector, SMED, alerts only once every 17.6 days in Mission1, so its 48 alerted faults mainly show the risk of hiding faults. In Mission2 it alerts every 1.9 days and catches 183 repeated events, but only 13 faults, too few to prove safety.

More detail: [technical report](docs/report/report.md) · [thresholds, past cases and the three secondary training comparisons that did pass, of 32 with enough events](docs/training-results.md) · [report for each round, in Spanish](docs/README.md) · [a second domain we studied and dropped, in Spanish](docs/investigacion/turbinas-descartadas.md)

## Check it yourself

```
uv sync --locked
uv run pytest
uv run python -m esa_audit.training_figure
```

The tests and the figure do not need the dataset. Tests that use the real labels are skipped when the files are missing. The [reproduction guide](docs/reproduce.md) goes from these commands to the full measurement.

To prepare Mission1, download `ESA-Mission1.zip` from [Zenodo](https://zenodo.org/records/15237121) (about 3.8 GB download, 4.5 GB converted) and run:

```
uv run esa-audit prepare --zip ESA-Mission1.zip --mission mission1 --out data/mission1
```

The original channels are pickles, which can run code when opened. `prepare` checks the official MD5 of the ZIP before opening them, and converts them to Parquet. Data stays in `data/`, which Git ignores.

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
| `docs/` | Design, results, decisions and research notes |

The code is in English. Most documents are in Spanish; the [documentation guide](docs/README.md) says where to start.

## Security

See [SECURITY.md](SECURITY.md) to report a vulnerability. This is a research project, not software for operating satellites.

## Data and credits

The telemetry comes from the *ESA Anomaly Dataset* by Gabriele De Canio, Krzysztof Kotowski and Christoph Haskamp ([doi:10.5281/zenodo.15237121](https://doi.org/10.5281/zenodo.15237121)), published under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). It is not included in this repository, but several tables in `docs/resultados/` are derived from its annotations and modified: they contain event identifiers, classes and dates. The [third-party notices](THIRD_PARTY_NOTICES.md) give the details and the licenses of the adapted code. This project is independent and is not affiliated with or endorsed by ESA.

The isolated [SMED runner](tools/smed/README.md) uses MIT-licensed upstream code. The [TSPulse checkpoint](tools/tspulse/README.md) is Apache-2.0 licensed.

## License

The code is released under the [MIT License](LICENSE). The dataset keeps its own license.
