# Third-party notices

This repository contains code adapted from the projects below, and tables derived from a public dataset. Their licenses apply to those parts, in addition to the repository [LICENSE](LICENSE). The license texts are exact copies of the linked files, read on 2026-12-29.

| Source | What this repository contains | License |
|---|---|---|
| [ESA-ADB](#esa-adb) | Adapted code | MIT |
| [GlobalSTD algorithm (`TimeEval-algorithms/std`)](#globalstd-algorithm) | Adapted code | MIT |
| [`tsadbench` (SMED)](#tsadbench-smed) | A short adapted function in a test, and a reimplemented calibration step | MIT |
| [ESA Anomaly Dataset](#esa-anomaly-dataset) | Derived and modified data | CC BY 3.0 IGO |
| [TSPulse](#tspulse-not-redistributed) | Nothing: it is downloaded | Apache-2.0 |

## ESA-ADB

- Source: <https://github.com/kplabs-pl/ESA-ADB>, commit `c0b6b7273e3700c22a2fc02187bf2ae293e7027d`. It is based on [TimeEval](https://github.com/TimeEval/TimeEval), whose copyright line is part of the license below.
- License file: <https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/LICENSE>

| File here | Adapted from |
|---|---|
| [`src/esa_audit/replica.py`](src/esa_audit/replica.py) | `notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py`, `timeeval/metrics/ESA_ADB_metrics.py`, `timeeval/metrics/utils.py` |
| [`src/esa_audit/recovery.py`](src/esa_audit/recovery.py) | Lines 124-142 of `notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py` |
| [`tests/test_recovery.py`](tests/test_recovery.py) (`official_loop`) | The same lines |

```text
MIT License

Copyright (c) 2024 Airbus
Copyright (c) 2024 KP Labs
Copyright (c) 2020-2021 Phillip Wenig and Sebastian Schmidl

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## GlobalSTD algorithm

- Source: `TimeEval-algorithms/std/algorithm.py` in the same repository and commit. That folder has its own license file.
- License file: <https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/std/LICENSE>
- Files here: [`src/esa_audit/replica.py`](src/esa_audit/replica.py) (`fit_official_global_std`) and [`src/esa_audit/global_std.py`](src/esa_audit/global_std.py), which follows the same rule.

```text
MIT License

Copyright (c) 2020-2022 Phillip Wenig and Sebastian Schmidl

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## tsadbench (SMED)

- Source: <https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking>, commit `ba095353913465c9974c3999ad26fdb3ca93cef9`.
- License file: <https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking/blob/ba095353913465c9974c3999ad26fdb3ca93cef9/LICENSE>
- The package is not copied here. [`tools/smed`](tools/smed/README.md) installs it from its repository.
- Two files follow parts of `src/tsadbench/detectors/smed/core.py`: [`tests/test_revision_medicion.py`](tests/test_revision_medicion.py) has a short stand-in for `run_algorithm`, and [`tools/smed/run_smed.py`](tools/smed/run_smed.py) (`learn_threshold`) reimplements the warm-up and its threshold.
- Paper: L. Brancato, A. Lucchetti, Y. Kimura, N. Omata, M. Giglio, S. Tsutsumi and F. Cadini, *Evaluating scalable similarity search and gaussian process regression for satellite telemetry anomaly detection on the ESA-ADB benchmark*, Aerospace Science and Technology 180 (2027) 113957, <https://doi.org/10.1016/j.ast.2026.113957>.

```text
MIT License

Copyright (c) 2025-2026 Alessandro Lucchetti and Lorenzo Brancato, Politecnico di Milano

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## ESA Anomaly Dataset

- Title: *ESA Anomaly Dataset*
- Authors, as listed on Zenodo: Gabriele De Canio (European Space Agency), Krzysztof Kotowski (KP Labs) and Christoph Haskamp (Airbus)
- Publisher: European Space Agency, 2025-04-17
- DOI: <https://doi.org/10.5281/zenodo.15237121>
- License: [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/legalcode.en)

The telemetry and the original label files are **not** in this repository. The results are **derived from the dataset and modified**. This is what they take from it:

- Event identifiers (`id_...`), classes, subclasses and length labels, and channel names.
- Event start and end times, in `pesos-eventos.csv`, `precedentes-eventos.csv`, `tspulse-eventos.csv` and `prueba-final/matches.csv`. `retraso-eventos.csv` and `descriptor-v2-dilucion.csv` hold the times of our alerts and decisions for some events.

These are the changes:

- The annotations of each channel are joined into one row per event, from the earliest start to the latest end.
- Categories are renamed, for example `Rare Event` to `rare`.
- Only some events are kept, depending on each table.
- Our own columns are added: alerts, decisions, distances, counts and summary statistics.

These tables in `docs/resultados/` name events, classes or channels:

- [`descriptor-v2-configuraciones.csv`](docs/resultados/descriptor-v2-configuraciones.csv)
- [`descriptor-v2-dilucion.csv`](docs/resultados/descriptor-v2-dilucion.csv)
- [`descriptor-v2-resumen.csv`](docs/resultados/descriptor-v2-resumen.csv)
- [`diagnostico-parecido-cambios.csv`](docs/resultados/diagnostico-parecido-cambios.csv)
- [`diagnostico-parecido-canales.csv`](docs/resultados/diagnostico-parecido-canales.csv)
- [`diagnostico-parecido-eventos.csv`](docs/resultados/diagnostico-parecido-eventos.csv)
- [`diagnostico-parecido-grupos.csv`](docs/resultados/diagnostico-parecido-grupos.csv)
- [`diagnostico-parecido-union.csv`](docs/resultados/diagnostico-parecido-union.csv)
- [`diagnostico-parecido-viabilidad.csv`](docs/resultados/diagnostico-parecido-viabilidad.csv)
- [`entrenamiento-configuraciones.csv`](docs/resultados/entrenamiento-configuraciones.csv)
- [`entrenamiento-resumen.csv`](docs/resultados/entrenamiento-resumen.csv)
- [`mission2-clases.csv`](docs/resultados/mission2-clases.csv)
- [`mission2-configuraciones.csv`](docs/resultados/mission2-configuraciones.csv)
- [`mission2-dejar-una-fuera.csv`](docs/resultados/mission2-dejar-una-fuera.csv)
- [`mission2-resumen.csv`](docs/resultados/mission2-resumen.csv)
- [`pesos-eventos.csv`](docs/resultados/pesos-eventos.csv)
- [`precedentes-clases.csv`](docs/resultados/precedentes-clases.csv)
- [`precedentes-eventos.csv`](docs/resultados/precedentes-eventos.csv)
- [`precedentes-paneles.csv`](docs/resultados/precedentes-paneles.csv)
- [`precedentes-resumen.csv`](docs/resultados/precedentes-resumen.csv)
- [`prueba-final/events.csv`](docs/resultados/prueba-final/events.csv), [`matches.csv`](docs/resultados/prueba-final/matches.csv), [`summary.csv`](docs/resultados/prueba-final/summary.csv) and [`run.json`](docs/resultados/prueba-final/run.json)
- [`recuperacion-canales.csv`](docs/resultados/recuperacion-canales.csv)
- [`recuperacion-eventos.csv`](docs/resultados/recuperacion-eventos.csv)
- [`retraso-clases.csv`](docs/resultados/retraso-clases.csv)
- [`retraso-eventos.csv`](docs/resultados/retraso-eventos.csv)
- [`sensibilidad-corte.csv`](docs/resultados/sensibilidad-corte.csv)
- [`sensibilidad-escala.csv`](docs/resultados/sensibilidad-escala.csv), with the mean and spread of each channel
- [`sensibilidad-margen.csv`](docs/resultados/sensibilidad-margen.csv)
- [`tspulse-cambios.csv`](docs/resultados/tspulse-cambios.csv)
- [`tspulse-clases.csv`](docs/resultados/tspulse-clases.csv)
- [`tspulse-decisiones.csv`](docs/resultados/tspulse-decisiones.csv)
- [`tspulse-eventos.csv`](docs/resultados/tspulse-eventos.csv)
- [`tspulse-mission2-diferencias.csv`](docs/resultados/tspulse-mission2-diferencias.csv)
- [`tspulse-mission2-eventos.csv`](docs/resultados/tspulse-mission2-eventos.csv)
- [`tspulse-mission2-grupos.csv`](docs/resultados/tspulse-mission2-grupos.csv)
- [`tspulse-mission2-paneles.csv`](docs/resultados/tspulse-mission2-paneles.csv)
- [`tspulse-mission2-resumen.csv`](docs/resultados/tspulse-mission2-resumen.csv)
- [`tspulse-silencios_clase.csv`](docs/resultados/tspulse-silencios_clase.csv)

The reports, figures and research notes in `docs/` quote some of the same identifiers, classes and dates.

This project is independent. It is not affiliated with or endorsed by ESA or the authors of the dataset.

## TSPulse (not redistributed)

- Model: [`ibm-granite/granite-timeseries-tspulse-r1`](https://huggingface.co/ibm-granite/granite-timeseries-tspulse-r1/tree/b12164578f7b893ada0028c00d292ba10383d25a), revision `b12164578f7b893ada0028c00d292ba10383d25a`. Its model card declares Apache-2.0.
- Library: [`granite-tsfm` 0.3.12](https://pypi.org/project/granite-tsfm/0.3.12/), which declares Apache-2.0.
- [`tools/tspulse`](tools/tspulse/README.md) downloads both. Neither the weights nor the library are copied here.
- Paper: V. Ekambaram, S. Kumar, A. Jati, S. Mukherjee, T. Sakai, P. Dayama, W. M. Gifford and J. Kalagnanam, *TSPulse: Dual Space Tiny Pre-Trained Models for Rapid Time-Series Analysis*, 2025, <https://arxiv.org/abs/2505.13033v1>.
