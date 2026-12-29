# Can a satellite alert system learn when to stay quiet?

A planned manoeuvre can trigger the same warning every time. Can a detector remember that an operator marked it as normal and skip the next warning without hiding a fault?

**No memory met the main criteria on training data.** We used the [ESA Anomaly Detection Benchmark](https://zenodo.org/records/15237121): years of real telemetry from two satellites, called Mission1 and Mission2, with events labelled by experts. We replayed the alerts with a simulated operator. The goal was to avoid at least half the repeats while losing at most one fault and beating random suppression. On Mission1, the memory that focused on unusual sensor readings avoided 11/25 repeats but hid 4/48 detected faults. On Mission2, the memory chosen for transfer hid 0/13 faults but avoided just 2/183 repeats.

We also kept every alert visible and showed similar past cases. On Mission2, TSPulse, a pretrained time series model, found a useful example for 109/160 rare events. The three most recent normal cases did better at 117/160. TSPulse showed only normal examples beside 11/13 faults.

**This closes the search on training data.** Use the [prototype](../../src/esa_audit/tool/README.md#recommend-only-mode-experimental) to inspect alerts and log decisions. Its default mode can hide alerts. The experimental `--recommend` mode keeps them visible and shows the closest case. Neither mode has been validated for spacecraft operations.

[Check the published numbers](#how-to-check-the-numbers) · [See the rules and their history](../protocol/README.md)

## What counted as a win

We counted **events**, even when one event triggered several alerts. A rare but harmless event counted as a repeat if the detector flagged it and a previous harmless event of the same class had ended before it began. We excluded rare events overlapping faults. Avoiding a repeat or losing a fault means hiding **every alert** for that event. Both denominators count events the detector caught without memory.

For the main comparisons, we [grouped](../../src/esa_audit/episodes.py) flags from the SMED detector up to 1 h apart and waited 6 h from the start of an episode to decide. Each training period started with earlier labelled cases. The simulated operator answered only visible alerts, once the events ended. It gave the correct label and ignored unannotated alerts.

[Memory A](../resultados/entrenamiento.md) compared changes in mean, peak and variability across all channels. [Memory F](../resultados/descriptor-v2.md) used only channels that stood out in the current alert or the past case. Both held an alert only when a normal case was close enough and closer than any known fault.

The [rules](../resultados/mission2-protocolo.md#qué-se-considera-éxito) required at least 10 detected faults and 10 repeats. To beat chance, fewer than 100 of 2,000 random trials could match or beat the memory on both counts. Each trial hid as many alerts as the memory in each period.

## What happened when we hid alerts

| SMED, training data | Repeats avoided | Faults lost | Random trials as good or better |
|---|---:|---:|---:|
| [Mission1, A](../resultados/entrenamiento-resumen.csv) | 5/25 | 2/48 | 25/2,000 |
| [Mission1, F](../resultados/descriptor-v2-resumen.csv) | 11/25 | 4/48 | 0/2,000 |
| [Mission2, A transferred unchanged](../resultados/mission2-resumen.csv) | 2/183 | 0/13 | 1,271/2,000 |
| [Mission2, F transferred for comparison](../resultados/mission2.md#las-16-transferidas) | 97/183 | 4/13 | 515/2,000 |

![Repeats avoided and faults lost by each memory, a one-day cooldown and random silence](../resultados/figura-principal.svg)

*A and F are the two memories. R-A and R-F are the average of random trials of the same size, 1d stays silent for a day after each alert, and True class is an ideal memory that knows the class of every event.*

F failed on Mission1, so the [transfer rule](../resultados/mission2-protocolo.md#qué-memoria-se-transfiere) made A the main comparison on Mission2. Of 48 comparisons of A and F, 32 had enough events to judge. Only three passed, all secondary runs with F and GlobalSTD. That detector caught just [21/53 and 28/53 faults on Mission1](../resultados/descriptor-v2.md#las-ocho-comparaciones) and [12/23 on Mission2](../resultados/mission2.md#las-16-transferidas). The protocols ruled out replacing the main comparison with a secondary one.

On Mission1, A got the same counts with its [starting archive alone](../resultados/entrenamiento.md#comparación-con-los-controles). Learning during replay added no benefit there. [TSPulse alone](../resultados/tspulse.md) found a past case of the right class more often than A, but avoided 0/25 repeats at both thresholds.

## What happened when we showed past cases

We scored up to three cases beside each event's first alert. A useful case was a past normal event of the same class. We excluded rare events whose first alert covered multiple rare classes. That left 24 of 25 repeats on Mission1 and 160 of 183 on Mission2. A panel of normal examples beside a fault could mislead an operator. We did not measure how people responded.

On [Mission1](../resultados/precedentes.md), A with a similarity limit found a useful case for 3/24 events, below the required 12/24. Without a limit, TSPulse and the three most recent normal cases tied at 16/24. That exploratory result prompted one last comparison.

| Mission2, no distance limit | Rare events with a useful case | Faults shown only normal cases |
|---|---:|---:|
| [Required for TSPulse](../resultados/tspulse-mission2-criterios.csv) | At least 133/160 | At most 1/13 |
| [TSPulse, closest cases](../resultados/tspulse-mission2.md) | 109/160 | 11/13 |
| TSPulse, closest normal cases | 115/160 | 13/13 |
| Most recent normal cases | 117/160 | 13/13 |

**TSPulse failed both criteria.** Only the search across all cases determined the verdict. The last two rows compare similarity and date using the same pool of normal cases. By design, neither can show a past fault.

## What the results can tell us

- **Limited evidence of safety.** SMED caught 48/53 faults on Mission1 and 13/23 on Mission2. On Mission2, 12/13 were in the first period. Rare events also [came in bursts](../resultados/operador.md#rachas-de-eventos), so treating them as independent would overstate the evidence.
- **Timing matters.** Even before adding memory, the first SMED decision came after the fault ended in 30/48 Mission1 cases. For one fault, F [added a further delay](../resultados/retraso.md) of 5 h 32 min.
- **Repeated use of training data.** We chose settings on the same Mission1 periods we scored. We already knew the Mission2 labels and SMED alerts before trying TSPulse there. These exploratory results say little about other satellites or a model trained for this task.
- **The final test is still closed.** No memory has run on it. Whether to do so is undecided. We have seen event counts and classes, plus the aggregate result of a separate [GlobalSTD reproduction on Mission1 light](../../README.md#status). The [protocol guard](../../src/esa_audit/protocol.py) exists, but no final evaluation command calls it.

## Lessons for other evaluations

- **Try a cheap baseline.** With the same normal cases to choose from, sorting by date beat TSPulse by two events.
- **Report the cost beside the benefit.** On Mission2, F avoided more than half the repeats but hid 4/13 detected faults.
- **Never let missing data help a system pass.** Before the Mission2 run, a [review](../resultados/tspulse-mission2-protocolo.md#cambios-tras-la-revisión-externa-antes-de-medir) caught a loophole. An empty panel beside a fault now counts as a failure. No TSPulse descriptors were missing.
- **Write the rules first.** A rounding tie should leave an alert visible. The first F run broke that rule, so the team [kept both runs](../resultados/descriptor-v2.md#la-primera-medición-se-anuló) and used the corrected one.

## How to check the numbers

A [second program](../resultados/recuento-principal.md) that does not import the project's code recounted the SMED results for A on both missions and for F on Mission1. It starts from the detector's corrected alarms and reproduces the repeats and losses in the table. It does not cover the transferred F on Mission2, the detector itself or the random trials.

The [reproduction guide](../reproduce.md#1-recalculate-published-summary-and-threshold-tables-from-committed-csvs-no-download) shows how to check the main comparisons without telemetry. Repeats avoided are `(baseline_known_rares - alerted_known_rares) / baseline_known_rares`. Faults lost are `lost_anomalies / alerted_anomalies`. For Mission2 panels, compare the [summary](../resultados/tspulse-mission2-resumen.csv) with the [individual events](../resultados/tspulse-mission2-eventos.csv). Count `hit` for clear rare events and `only_normal` for faults, separately for each variant.

### One detail to watch

The table preserves the original Mission1 results. [Correcting an alarm that used future information](../resultados/sensibilidad-corte.csv) reduced the alert count from 135 to 134 and A's random matches from 25/2,000 to 23/2,000. Repeats and losses stayed the same.

## Authorship

Several AI models helped with implementation, review and writing. **[Author to complete in your own words. Describe your contribution and the decisions you made.]**
