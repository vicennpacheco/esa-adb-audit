# ESA-ADB Audit

Satellite operators receive alarms about events that are unusual but harmless, such as manoeuvres. They dismiss one, and the next similar event raises the same alarm again.

ESA-ADB Audit aims to add an **operator memory** on top of an anomaly detector. When an operator marks an alarm as normal, similar alarms would be held back later, along with the past case that explains why. Because a memory like this could also hide real faults, the project will measure both effects on the [ESA Anomaly Detection Benchmark](https://zenodo.org/records/15237121).

## Status

In development. **There are no results yet**, and neither the memory nor the operator tool is on `main`.

Working on `main`: safe reading of the official archives, the event manifest, alarm episodes and notifications, the simulated operator, and event-level metrics.

## Setup

You need Git and [uv](https://docs.astral.sh/uv/), which installs the right Python version for you. Clone the repository and run these commands from its root:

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

## Planned evaluation protocol

- Parameters will be chosen on training data only, and frozen in a commit before any detector runs on the test period. The number and classes of test events have already been inspected; no detector output has.
- Each decision will use only information available at that moment.
- Repeated alarms avoided will always be reported together with the faults missed because of the memory.
- The memory will be compared with silencing the same number of alarms at random.

## Data and credits

The telemetry comes from the *ESA Anomaly Dataset* ([doi:10.5281/zenodo.15237121](https://doi.org/10.5281/zenodo.15237121)), published under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). It is not included in this repository. This project is independent and is not affiliated with or endorsed by ESA.

## License

The code is released under the [MIT License](LICENSE). The dataset keeps its own license.
