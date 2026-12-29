# Can a satellite alert system learn when to stay quiet?

A planned manoeuvre can trigger the same warning every time. Can a detector remember that an operator marked it as normal and skip the next warning without hiding a fault?

**No memory met the goal in a main comparison.** In the final test, run once on years not used to design it, the first memory avoided 13/17 repeats but hid 2/36 detected faults. The limit was one. We used the European Space Agency (ESA) [Anomaly Detection Benchmark](https://zenodo.org/records/15237121): years of real telemetry from two satellites, called Mission1 and Mission2, with events labelled by experts. We replayed the alerts with a simulated operator. The goal was to avoid at least half the repeats while losing at most one fault and beating random suppression. On training data, three of 48 comparisons met it, all secondary runs with a detector that missed many faults even before adding memory. On Mission1, the memory that focused on unusual sensor readings avoided 11/25 repeats but hid 4/48 detected faults. On Mission2, the memory chosen for transfer hid 0/13 faults but avoided just 2/183 repeats.

We also kept every alert visible and showed similar past cases. On Mission2, TSPulse, a pretrained time series model, found a useful example for 109/160 rare events. The three most recent normal cases found 117/160. TSPulse showed only normal examples beside 11/13 faults.

**What is new.** ESA asks that a detector [stop alerting on a harmless event after its first occurrence](https://arxiv.org/abs/2406.17826). The idea of a memory is not ours. [DLR](https://elib.dlr.de/218257/) described one in development, and [KP Labs](https://web.archive.org/web/20250427030442/https://nebula.esa.int/sites/default/files/2024-10/C4000141301ESR.pdf) tried one for ESA without measuring its effect. Security teams have [measured this trade-off](https://arxiv.org/abs/2505.09843) on computer alerts. We found no earlier study on this benchmark that counted both the repeats avoided and the faults lost after operator feedback.

**This closes the evaluation.** The [prototype](../../src/esa_audit/tool/README.md#recommend-only-mode-experimental) runs the same memory code, but it has not been validated for spacecraft operations.

[Check the published numbers](#how-to-check-the-numbers) · [See the rules and their history](../protocol/README.md)

The linked reports are in Spanish. The tables are plain CSV files.

## What counted as a win

We call an event a **fault** when ESA labels it an anomaly. A **rare event** is unusual but expected, such as a manoeuvre or a reset. We counted **events**, even when one event triggered several alerts. A rare but harmless event counted as a repeat if the detector flagged it and a previous harmless event of the same class had ended before it began. We excluded rare events overlapping faults. Avoiding a repeat or losing a fault means hiding **every alert** for that event. Both denominators count events the detector caught without memory. An event counts as caught only if the detector was active during both the event and the alert's decision window. Long episodes open a new decision every 24 h.

SMED, the main detector, flags signal shapes unlike anything in the recent past. GlobalSTD, a simpler one, flags values more than five standard deviations from normal. For the main comparisons, we [grouped](../../src/esa_audit/episodes.py) flags from the SMED detector up to 1 h apart and waited 6 h from the start of an episode to decide. Each training period started with earlier labelled cases. The simulated operator answered only visible alerts, once the events ended. It gave the correct label and ignored unannotated alerts. Real operators make mistakes. When each event had a 1 in 10 chance of being mislabelled, including those in the starting archive, F [lost a median of 6.5/48 faults](../resultados/descriptor-v2.md) across 20 runs, up from 4/48.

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

*A and F are the two memories. R-A and R-F are the average of random trials of the same size, 1d stays silent for a day after each alert shown, and True class is a memory that is told the real class of every event. The horizontal axis counts repeated events.*

**Knowing the class is not enough.** The True class memory knows the class of each event and when that class first occurred, even without an answer from the operator. It still lost 12/48 faults on Mission1, because some classes contain both faults and harmless events. On Mission2 it avoided 173/183 repeats and lost 0/13 faults, so better matching could still help there.

F failed on Mission1, so the [transfer rule](../resultados/mission2-protocolo.md#qué-memoria-se-transfiere) made A the main comparison on Mission2. Across two memories, two detectors, four timing settings and, on Mission2, both transferred and re-tuned versions, we made 48 comparisons. Of these, 32 had enough events to judge. Only three passed, all secondary runs with F and GlobalSTD. That detector caught just [21/53 and 28/53 faults on Mission1](../resultados/descriptor-v2.md#las-ocho-comparaciones) and [12/23 on Mission2](../resultados/mission2.md#las-16-transferidas). The protocols ruled out replacing the main comparison with a secondary one.

**Learning from new answers did not clearly help.** On Mission1, A got the same counts with its [starting archive alone](../resultados/entrenamiento.md#comparación-con-los-controles), and F did better without learning (12/25 repeats avoided, 2/48 faults lost). On Mission2, learning gave A its only two avoided repeats. It raised the transferred F from 85/183 to 97/183, but faults lost also rose from 3/13 to 4/13. [TSPulse alone](../resultados/tspulse.md) found a past case of the right class for 10/24 rare events, against 7/24 for A. All ten belong to one class, and it avoided 0/25 repeats at both thresholds.

## The final test

We froze [memory A, the goal and every setting](../resultados/prueba-final-protocolo.md) in a commit and ran the test once. Mission1 decided the verdict. Mission2 has six faults in this period, too few to judge, so it was descriptive.

| SMED, final test | Repeats avoided | Faults lost | Random trials as good or better |
|---|---:|---:|---:|
| Goal, Mission1 only | at least half | at most 1 | fewer than 100/2,000 |
| [**Mission1, 2007 to 2013**](../resultados/prueba-final/summary.csv) | **13/17** | **2/36** | **0/2,000** |
| Mission1, silent for 7 days after each alert | 4/17 | 3/36 | |
| Mission1, True class | 17/17 | 3/36 | |
| Mission2, October 2001 to June 2003 | 8/343 | 0/3 | 1,706/2,000 |

![The memory against 2,000 random trials in the final test](../resultados/prueba-final/verdict.svg)

*Final test, Mission1. Each circle counts random trials. To pass, the diamond had to be on or left of the vertical dashed line, and on or above the horizontal one.*

**It failed by one fault.** One of the two lasted an instant, inside a harmless event that the memory recognised. A single alert covered both. The other looked closer to a harmless event than to any known fault.

**No random trial or cooldown did as well on Mission1, but the gain comes mostly from one kind of event.** The three cooldowns avoided at most 4/17. Class 14 accounts for 13 of the 17 repeats and 11 of the 13 avoided.

**The Mission1 result comes from the archive, not from learning on the job.** Each held-back alert names the past case that justified it. On Mission1, 19/19 named a case from before the test. On Mission2, 17/21 named an alert answered during the test. We did not run the memory without learning here, so we cannot say what the new answers added.

**Part of the gain over training is a different mix of events.** In training, 11 of the 25 repeats belonged to class 22, and A avoided none of them. The test had no class 22 repeats. But A also improved on class 14, from 4/11 to 11/13, and we have not tested why. The [full report](../resultados/prueba-final.md) has the details.

## What happened when we showed past cases

We scored up to three cases beside each event's first alert. A useful case was a past normal event of the same class. We excluded rare events whose first alert covered multiple rare classes. That left 24 of 25 repeats on Mission1 and 160 of 183 on Mission2. A panel of normal examples beside a fault could mislead an operator. We did not measure how people responded.

On [Mission1](../resultados/precedentes.md), A with a similarity limit found a useful case for 3/24 events, below the required 12/24. Without a limit, TSPulse and the three most recent normal cases tied at 16/24. That exploratory result prompted one last comparison.

| Mission2, no distance limit | Rare events with a useful case | Faults shown no past fault |
|---|---:|---:|
| [Required for TSPulse](../resultados/tspulse-mission2-criterios.csv) | At least 133/160 | At most 1/13 |
| [TSPulse, closest cases](../resultados/tspulse-mission2.md) | 109/160 | 11/13 |
| TSPulse, closest normal cases | 115/160 | 13/13 |
| Most recent normal cases | 117/160 | 13/13 |

**TSPulse failed both criteria.** Only the search across all cases determined the verdict. The last two rows choose from the same normal cases, so by design neither can show a past fault.

TSPulse did recognise something. Choosing cases at random would find about 80/160. In a separate check, none of 2,000 shuffles of the class labels reached 109. But beside faults, random choice would show only normal cases in about 10/13, and TSPulse did so in 11/13. One event class explains the lead of the date rule. [Without it](../resultados/tspulse-mission2-grupos.csv), TSPulse found 42/66 and the date rule 32/66. This was a side result and does not change the verdict.

## What the results can tell us

- **Limited evidence of safety.** In the final test, losing 2/36 is compatible with a true loss rate of up to 16.5% on Mission1 (one-sided 95% limit, treating faults as independent). In training, SMED caught 48/53 faults on Mission1 and 13/23 on Mission2. On Mission2, 12/13 were in the first period. Losing 0/13 is still compatible with a true loss rate of up to 20.6% (one-sided 95% limit, treating faults as independent). Rare events also [came in bursts](../resultados/operador.md#rachas-de-eventos), so treating them as independent would overstate the evidence.
- **The two missions answer different questions.** SMED alerts only once every 17.6 days on Mission1, so that mission mainly tests the risk of hiding faults. On Mission2 it alerts every 1.9 days, and 183 known rare events repeat, against 25 on Mission1.
- **Timing matters.** Even before adding memory, the first SMED decision came after the fault ended in [30/48 Mission1 cases and 10/13 Mission2 cases](../resultados/latencia.csv). Our own 6 h wait is part of that delay. For one fault, F [added a further delay](../resultados/retraso.md) of 5 h 32 min.
- **Repeated use of training data.** We tested 64 settings per memory on Mission1 and chose separately for each timing setting, from 16 candidates for A and 8 for F. We scored them on the same periods, which favours the memory. We already knew the Mission2 labels and SMED alerts before trying TSPulse there. These exploratory results say little about other satellites or a model trained for this task.
- **One final test, already used.** Before it, we had seen event counts and classes, some dates and published results for Mission2 events, plus the aggregate result of a separate [GlobalSTD reproduction on Mission1 light](../../README.md#why-you-can-trust-the-numbers). The [program](../../src/esa_audit/final_test.py) accepted only the frozen protocol. Any memory changed after seeing these results would need new data.

## Lessons for other evaluations

- **Try a cheap baseline.** Choosing from the same normal cases, sorting by date did as well as TSPulse: 117/160 against 115/160, too close to call.
- **Report the cost beside the benefit, and chance beside both.** On Mission2, the transferred F avoided 97/183 repeats but hid 4/13 faults. Hiding as many alerts at random avoided about 94 and hid about 3.
- **Never let missing data help a system pass.** Before the Mission2 run, a [review](../resultados/tspulse-mission2-protocolo.md#cambios-tras-una-revisión-independiente-antes-de-medir) caught a loophole. An empty panel beside a fault now counts as a failure. No TSPulse descriptors were missing.

## How to check the numbers

**Final test.** [Another program](../resultados/recuento-prueba-final.py), by a different AI model, was finished before the result existed. It does not import the project's code, although its author read that code to settle details that the written rules left open. From SMED's alarms, it matched all 3,090 decisions, the summary and the random trials. It does not repeat SMED.

**Training.** A [second program](../resultados/recuento-principal.md) that does not import the project's code recounted the SMED results for A on both missions and for F on Mission1. It starts from the detector's corrected alarms and reproduces the repeats and losses in the table. Its first version gave different counts. On Mission1 a written rule was ambiguous, and on Mission2 the new program mishandled missing reference data. The counts matched after its author checked the project's code, the rule was clarified and the bug was fixed. It does not cover the transferred F on Mission2, the detector itself or the random trials.

The [reproduction guide](../reproduce.md#1-recalculate-published-summary-and-threshold-tables-from-committed-csvs-no-download) shows how to check the main comparisons without telemetry.

The table keeps the original Mission1 results. One SMED alarm originally ended using information from the future. [Correcting it](../resultados/sensibilidad-corte.csv) changed 135 alerts to 134 and no count of repeats or faults. Random trials as good as A fell from 25/2,000 to 23/2,000.

## Authorship

The idea of the memory was mine. AI agents developed the workflow and did the heavy work under my supervision: they wrote the code, ran the measurements, reviewed each other and drafted this report. I also decided to try a pretrained model from Hugging Face, TSPulse, on my own computer.

I learned that a complex project does not always end with a positive result. On the technical side, I take away three things:

- **Measure the harm together with the benefit.** A memory that silences everything avoids every repeat, and also hides every real fault.
- **Count events, not rows.** One fault can fill many rows of annotations. Counting rows would count the same fault many times and distort the result.
- **Compare with something simple first.** TSPulse looked promising until we saw that showing the most recent cases, without looking at the signal, helped more often.
