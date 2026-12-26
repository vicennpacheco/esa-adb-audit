# ESA-ADB Audit

Satellite operators receive alarms about events that are unusual but harmless, such as manoeuvres. They dismiss one, and the next similar event raises the same alarm again.

ESA-ADB Audit adds an **operator memory** on top of an anomaly detector. When an operator marks an alarm as normal, similar alarms are held back later, along with the past case that explains why. Because a memory like this could also hide real faults, the project measures both effects on the [ESA Anomaly Detection Benchmark](https://zenodo.org/records/15237121).

## Status

In development. **There are no results yet**, and the operator tool has not been built.

Working on `main`: the event manifest, alarm episodes and notifications, and event-level metrics.

## Setup

You need [uv](https://docs.astral.sh/uv/). It installs the right Python version for you.

```
uv sync --locked
uv run esa-audit --version
uv run pytest
```

The tests do not need the dataset. Tests that use the real labels are skipped when the files are missing.

## How the evaluation stays honest

- Parameters are chosen on training data only, and frozen in a commit before the test period is used.
- Each decision uses only information available at that moment.
- Repeated alarms avoided are always reported together with the faults missed because of the memory.
- The memory is compared with silencing the same number of alarms at random.

## Data and credits

The telemetry comes from the *ESA Anomaly Dataset* ([doi:10.5281/zenodo.15237121](https://doi.org/10.5281/zenodo.15237121)), published under [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). It is not included in this repository. This project is independent and is not affiliated with or endorsed by ESA.
