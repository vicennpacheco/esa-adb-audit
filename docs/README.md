# Documentation

Most of these documents are in Spanish, the working language of the project. The code, the main [README](../README.md) and the files marked **English** below are in English.

## Where to start

1. The main [README](../README.md): what the project does and what it found.
2. The [reproduction guide](reproduce.md): how to check it, with or without the ESA data.
3. The [protocol register](protocol/README.md): each question, its rules and its result.
4. For the detail, the reports in [`resultados/`](resultados) that the register links to (Spanish).

## What is in each folder

| Path | What it holds | Language |
|---|---|---|
| [`report/report.md`](report/report.md) | Technical report: method, training results and limits | **English** |
| [`training-results.md`](training-results.md) | Training results in detail | **English** |
| [`reproduce.md`](reproduce.md) | How to reproduce the results | **English** |
| [`protocol/`](protocol/README.md) | Register that links each protocol to its result | **English** |
| [`resultados/`](resultados) | Results on training data: protocols, reports, tables, figures and their scripts | Spanish. Code, column names and some figures in English |
| [`superpowers/specs/`](superpowers/specs) | The [design](superpowers/specs/2026-12-26-esa-adb-audit-design.md) and its later amendments | Spanish |
| [`superpowers/plans/`](superpowers/plans) | Implementation plans | Spanish |
| [`decisiones/`](decisiones) | Decision records | Spanish |
| [`investigacion/`](investigacion) | Research notes: earlier work, external code and other datasets | Spanish |
| [`revisiones/`](revisiones) | Independent reviews of the code | Spanish |
| [`seguridad/`](seguridad) | Threat model, and the cost of false answers from the operator | Spanish |
| [`entrevista/`](entrevista) | The author's study notes | Spanish |
| [`referencias/`](referencias) | The initial project brief | Spanish |
| [`equipos.md`](equipos.md) | How to set up a computer and place the data | Spanish |
| [`tool/`](tool) | Screenshots of the operator tool, with synthetic telemetry | **English** |

## Reading the tables: `split` is not the final test

In [`pesos-eventos.csv`](resultados/pesos-eventos.csv), [`precedentes-eventos.csv`](resultados/precedentes-eventos.csv) and [`tspulse-eventos.csv`](resultados/tspulse-eventos.csv), every row has `split` = `test`. It means **"event scored in this validation window"**, not the final test period.

The evaluator calls the events it scores "test". For each validation window, [`experiment.py`](../src/esa_audit/experiment.py) gives that name to the events that start inside it, and "train" to the earlier ones.

The dates show it. All the rows are from Mission1, whose test period starts on 2007-01-01:

| Table | Rows whose event starts and is decided inside its window | Last decision |
|---|---:|---|
| `pesos-eventos.csv` | 146/146 | 2006-12-10 21:10:49 |
| `precedentes-eventos.csv` | 292/292 | 2006-12-10 21:10:49 |
| `tspulse-eventos.csv` | 219/219 | 2006-12-10 21:10:49 |

An event can take several rows, one per variant compared.

In `diagnostico-parecido-grupos.csv` and `tspulse-mission2-grupos.csv`, `split` is something else: how the rows are grouped, for example by window or by class.
