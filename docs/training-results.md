# Training results in detail

The [README](../README.md#results) gives the main comparisons. This page holds the other measurements. Everything here uses training data. The linked reports are in Spanish.

**A** compares all channels. **F** compares only the channels that stand out.

## Three comparisons met the goal, and why they do not count

Across two memories, two detectors, four timing settings and, on Mission2, both transferred and re-tuned versions, we made 48 comparisons. In 32 of them the detector alerted on at least 10 faults and 10 known rare events, the minimum we set to judge a result. Three met the goal, none of them a main one. All use F with GlobalSTD and a 6 h gap: two in [Mission1](resultados/descriptor-v2.md) and one in [Mission2](resultados/mission2.md). That detector alerted on only 21/53, 28/53 and 12/23 faults. Picking the best of many attempts afterwards would not be a fair test.

## What a looser threshold costs

The threshold says how alike two alerts must be for the memory to hold one back. A looser one avoids more repeats and loses more faults. This is the first memory on Mission1 training data (SMED, 1 h gap, 6 h wait, seven days of reference), with the check against known faults:

![Repeats avoided and faults lost at each threshold](resultados/umbrales.svg)

| Threshold | Alerts held back | Repeats avoided | Faults lost |
|---:|---:|---:|---:|
| 0.125 | 0/135 | 0/25 | 0/48 |
| 0.25 | 2/135 | 0/25 | 1/48 |
| 0.5 | 17/135 | 5/25 | 2/48 |
| 1 | 55/135 | 13/25 | 9/48 |

No threshold avoids 13/25 repeats and loses at most 1/48 faults. The figures come from the [published table](resultados/entrenamiento-configuraciones.csv), measured before a [small fix to one SMED alarm](resultados/sensibilidad.md), so they count 135 alerts instead of 134.

## Other ways to compare signals

On Mission1 training data, neither [learned weights](resultados/pesos.md) nor [TSPulse](resultados/tspulse.md) met the selection criteria. TSPulse alone recognised 10/24 known rare events, up from 7/24, but avoided 0/25 repeats at both preset thresholds.

## Showing past cases instead of silencing

The fallback plan never silences. It shows up to three similar past cases beside each alert, with the operator's answers. It does **not** meet its rules either ([report](resultados/precedentes.md), Mission1 training data, measured once):

| Panel | Known rare events with a useful case | Faults shown only harmless cases |
|---|---:|---:|
| Required | at least 12/24 | at most 7/48 |
| **First memory, with a similarity limit** | **3/24** | **2/48** |
| TSPulse, no limit (exploratory) | 16/24 | 3/48 |

For this reason, the tool's `--recommend` mode is marked as experimental.

The exploratory row does not change the verdict. It was included after seeing related results on the same data. Showing the three most recent harmless cases, without looking at the signal, also reaches 16/24. But it would show only harmless cases in 48/48 faults.

We tested that hint once more, on Mission2 training data, with rules fixed beforehand ([report](resultados/tspulse-mission2.md)). It did not hold:

| Panel without a limit, Mission2 | Known rare events with a useful case | Faults shown only harmless cases |
|---|---:|---:|
| Required | at least 133/160 | at most 1/13 |
| **TSPulse, most similar cases** | **109/160** | **11/13** |
| Three most recent harmless cases | 117/160 | 13/13 |

This closes the search for a memory on the training data.
