# ESA-ADB Audit: a technical report

**Draft. All operator-memory results are from training data only. No operator-memory result exists for the held-out test.**

## The problem

Satellite detectors can alert on an unusual event that is harmless, such as a planned manoeuvre. If the same kind of event happens again, an operator may receive the same alert again. Repeated alerts consume attention. Suppressing them, however, can hide a real fault.

ESA-ADB describes this as a missing capability in anomaly-detection benchmarks: learn from an operator's “normal” decision and avoid repeating alerts for similar known events. This project asks a narrower, measurable question: can a detector-independent operator memory reduce alerts about known harmless events without losing fault alerts? Prior work describes related ideas, including similarity-based suppression in satellite operations and memory modules in an ESA study, but the reviewed sources do not report this joint measurement on ESA-ADB ([literature review](../investigacion/trabajos-previos.md)).

The distinction matters. A system that suppresses many alerts but also suppresses faults is not a success. This project therefore reports avoided repetitions and lost faults together. It is research software, not a system for operating a spacecraft.

## What the memory does

The pipeline is:

```text
telemetry → detector → alert episodes → memory → emitted alerts → evaluation
                                              ↑                  │
                                              └─ operator reply ─┘
```

A detector flags telemetry. Nearby active intervals are grouped into alert episodes, then split into notifications at fixed limits. At its decision time, a causal descriptor summarizes only telemetry available up to that time. The memory compares it with stored examples labelled normal or fault. In the contrast mode, an alert is held only when a normal example is within the similarity threshold and is strictly closer than every known fault. The decision can name the example that caused a silence.

The main descriptor uses three per-channel summaries: change in mean, signed peak deviation, and change in variability. The project also tried comparing only channels that stand out, reweighting the three summary statistics, and using a frozen pretrained time-series model, TSPulse. The same memory implementation is used by the local operator tool and the evaluation. A held-back alert is retained for review; the past case that caused the alert to be held back is shown, and the alert is not deleted ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#5-cómo-funciona), [README](../../README.md)).

## How the evaluation works

The unit of counting is an annotated event ID, not an alarm sample. The two primary outcomes are:

- **Repeated known-rare alerts:** known rare events still alerted after the memory.
- **Faults lost:** faults alerted without memory but silenced by it.

Each rate is reported with its numerator and denominator. The evaluation also compares the memory with random silence of the same number of notifications, a cooldown rule, and an oracle that knows the true event class. The class oracle is not a safety ceiling: on Mission1 with SMED it loses 12/48 faults because some classes contain both faults and rare events. It is an unrealistic class-knowledge control, not a usable method ([first-round results](../resultados/entrenamiento.md#comparación-con-los-controles)). The random control asks whether the apparent improvement is better than silencing an equal number of alerts without using their signal.

The simulated operator labels only emitted notifications. A silenced alert receives no answer. Feedback waits until the associated event ends, so it cannot teach the memory before that information exists. Descriptors likewise use no future telemetry. Tests of this causal behavior use synthetic cases. Mission1 training ends before 2007-01-01 and Mission2 training ends before 2001-10-01. The project's test-period guard is intended to reject configurations that are not frozen ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#7-reglas-para-no-hacernos-trampas), [agent rules](../../AGENTS.md)).

The planned success rule requires an evaluable baseline, at least half of its known-rare repeats avoided, no more than one fault lost, and fewer than 100 of 2,000 random silences matching or beating both outcomes ([design, measurement criteria](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#6-cómo-se-mide)). This rule makes the safety cost visible; it does not make an otherwise weak result acceptable.

There is an important qualification to “closed test.” No exploratory detector or operator memory has been run on either test period. The event counts and classes in the test periods have been inspected, and the official GlobalSTD replica was run on Mission1 light test data; only its aggregate result was viewed. That aggregate is 7/29 anomalies detected. It is not a memory result and does not validate this project’s memory ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#3-lo-que-ya-sabemos-de-los-datos), [README](../../README.md#status)).

## What was tried, and what happened

Every result below is from **training data**, not the held-out test. Mission1 experiments reuse the same temporal windows and cases; several later ideas were prompted by earlier results. They are exploratory, not independent confirmation.

### First: simple memory with contrast

The first training measurement compared a simple descriptor with a fault-contrast rule. In its main SMED configuration, the memory avoided 5/25 repeated alerts, lost 2/48 fault alerts, and was matched or beaten by 25/2,000 equal-size random silences. The target was at least 13/25 repeats avoided, at most 1/48 fault lost, and fewer than 100/2,000 random silences equally good. It did not meet the target ([report](../resultados/entrenamiento.md), [summary CSV](../resultados/entrenamiento-resumen.csv)).

The trade-off was already visible in the threshold sweep: a looser threshold suppressed more repeats but also lost more faults. No tested threshold reached the required combination. For this reason, a favorable random comparison alone was not treated as success ([report](../resultados/entrenamiento.md#resultado-principal), [configuration CSV](../resultados/entrenamiento-configuraciones.csv)).

Two simple controls are worth noting. With a 1 h gap and 1 h wait, a one-day cooldown without memory avoided 6/25 repeats and lost 1/48 faults. In the 1 h / 6 h SMED comparison, learning during the window made no difference from frozen memory: both avoided 5/25 repeats and lost 2/48 faults ([first-round results](../resultados/entrenamiento.md#comparación-con-los-controles), [summary CSV](../resultados/entrenamiento-resumen.csv)).

![Memory versus random silence on Mission1 training data](../resultados/entrenamiento-smed.svg)

### Second: compare only channels that stand out

The next descriptor variant, F, compared only channels judged unusual relative to their past. This idea followed inspection of the first round, so it was an exploratory follow-up. In the main SMED comparison, F avoided 11/25 repeats, lost 4/48 faults, and was matched or beaten by 0/2,000 random silences. It missed both safety and repeat-reduction targets: at least 13/25 and at most 1/48. A avoided 5/25 and lost 2/48 in the corresponding row. Beating the random control did not repair the failure on the two primary outcomes ([report](../resultados/descriptor-v2.md), [summary CSV](../resultados/descriptor-v2-resumen.csv)).

F was not transferred as the primary configuration: the protocol therefore transferred A unchanged to Mission2. F was still run as a secondary comparison. In the primary SMED pair, transferred F avoided 97/183 repeated rare alerts, lost 4/13 faults, and was matched or beaten by random silence in 515/2,000 draws. One secondary result met all three criteria: F with GlobalSTD, 6 h gap and 6 h wait avoided 56/104 repeats, lost 1/12 faults, and was matched or beaten in 0/2,000 draws. It does not change the conclusion: it was secondary, one result among many comparisons, and F had already failed the Mission1 primary comparison ([Mission2 report](../resultados/mission2.md#las-16-transferidas), [Mission1 F report](../resultados/descriptor-v2.md)).

### Third: learn three descriptor weights

The weights experiment asked whether feedback could reweight mean, peak, and variability. It stopped at its first filter; it did **not** simulate silences. The nearest-neighbor diagnostic remained at 7/24 correctly matched known rares, while fault-to-rare confusions changed from 13/48 to 12/48. That one-fault difference failed the leave-one-window-out requirement. These figures describe nearest-neighbor matches, not suppressed alerts or lost faults ([report](../resultados/pesos.md), [summary CSV](../resultados/pesos-resumen.csv)).

### Fourth: add TSPulse

The TSPulse experiment compared the simple descriptor plus signal shape (3a) and signal shape alone (3b). These were also training-only, exploratory comparisons based on the same Mission1 cases. Their nearest-neighbor diagnostic results were 11/24 rare matches and 12/48 fault confusions for 3a, and 10/24 and 6/48 for 3b. All 10/10 nearest-neighbor hits for TSPulse alone came from one class, class 14. These are not memory outcomes.

When 3b was used to silence notifications, the two tested thresholds avoided 0/25 repeats and lost 0/48 faults; random silence matched or beat the result in 2,000/2,000 and 1,684/2,000 draws, respectively. It barely silenced alerts, so it did not qualify. The more promising nearest-neighbor counts did not translate into useful suppression ([report](../resultados/tspulse.md), [nearest-neighbor CSV](../resultados/tspulse-resumen.csv), [silencing CSV](../resultados/tspulse-silencios.csv)).

### Fifth: transfer A to Mission2

Mission2 tested whether the selected A configuration transferred without tuning. In its primary SMED comparison, it avoided 2/183 repeated rare alerts, lost 0/13 faults, and was matched or beaten by 1,271/2,000 random silences. The target required at least 92/183 repeats avoided and at most 1/13 fault lost, as well as beating the random control. The memory failed because it silenced very little and did not beat random selection ([report](../resultados/mission2.md), [summary CSV](../resultados/mission2-resumen.csv)).

Even choosing within Mission2 did not make the primary pair pass: A avoided 5/183 repeats and F avoided 54/183, each losing 0/13 faults; leaving out the first window, A lost 8/12 faults and F lost 4/12. These within-Mission2 choices are optimistic, not transfers. The class oracle avoided 173/183 repeated rare alerts and lost 0/13 faults, but it does not show that this descriptor can recover that class information ([Mission2 report](../resultados/mission2.md#las-16-elegidas-dentro-de-mission2)).

### Counting differences that can look contradictory

The result documents do not always use the same population. Mission1 has 30 known rare events in its training windows, but SMED alerts on 25; its silence metric uses those 25 alerted rare events. The nearest-neighbor diagnostic uses 24 rare events because one first alert contains multiple rare classes and is excluded from the unambiguous class-matching metric. In Mission2, 185 known rare events are eligible by label, SMED alerts on 183, and the transferred-memory comparison uses those 183 alerted rare events. The TSPulse precedent protocol scores 160 class-unambiguous rare events because 23 share their first alert with another class. These are different denominators, not interchangeable estimates. No source values have been reconciled by choosing one denominator over another ([Mission1 results](../resultados/entrenamiento.md), [Mission1 TSPulse results](../resultados/tspulse.md), [Mission2 protocol](../resultados/mission2-protocolo.md), [Mission2 results](../resultados/mission2.md), [Mission2 TSPulse protocol](../resultados/tspulse-mission2-protocolo.md)).

### Sixth: show precedents instead of suppressing alerts

After the suppression approaches failed, the project evaluated a safer fallback: always show the alert and put similar past cases beside it. With a similarity limit, the simple descriptor supplied a useful same-class normal case for 3/24 rare events; the agreed threshold was at least 12/24. Faults shown only normal cases were 2/48, within the safety limit of 7/48, but utility and the other criteria failed. The tool is therefore an alert viewer and response log, not a recommender ([report](../resultados/precedentes.md), [summary CSV](../resultados/precedentes-resumen.csv)).

With the similarity limit, TSPulse supplied a useful case for 0/24 rare events. Without the limit, it reached 16/24, but showed only normal cases beside 3/48 faults, no better than the random expectation of 3.19/48. The three most recent normal cases, which do not use the signal, also reached 16/24 rare events. This post hoc comparison is descriptive and cannot establish that TSPulse found the useful similarity ([report](../resultados/precedentes.md), [summary CSV](../resultados/precedentes-resumen.csv)).

## What the operator would notice

These checks were added after the main results were known. They describe the same training runs and do not change any verdict. All use the 1 h gap and 6 h wait.

**How many alerts there are.** Without memory, SMED sent 135 alerts in 56,960 valid hours of Mission1, about one every 17.6 days. In Mission2 it sent 296 alerts in 13,152 valid hours, about one every 1.9 days. Mission1 with SMED therefore has little alert fatigue to remove, but it has more alerted faults (48 against 13). We read Mission1 mainly as a test of risk and Mission2 mainly as a test of usefulness ([Mission1 CSV](../resultados/entrenamiento-resumen.csv), [Mission2 CSV](../resultados/mission2-resumen.csv)).

**How late a fault is seen.** Counting lost faults misses a second cost: the memory can silence the first alert of a fault and show a later one. The delay is measured from the first decision the detector alone would have produced.

| Mission and detector | Memory | On time | Late | Lost | Longest delay |
|---|---|---:|---:|---:|---:|
| Mission1, SMED | A | 46/48 | 0/48 | 2/48 | none |
| Mission1, SMED | F | 43/48 | 1/48 | 4/48 | 5 h 32 min |
| Mission1, GlobalSTD | A | 31/35 | 1/35 | 3/35 | 24 h |
| Mission1, GlobalSTD | F | 34/35 | 0/35 | 1/35 | none |
| Mission2, SMED | A | 13/13 | 0/13 | 0/13 | none |
| Mission2, SMED | F | 9/13 | 0/13 | 4/13 | none |
| Mission2, GlobalSTD | A | 8/9 | 1/9 | 0/9 | 1 h 54 min |
| Mission2, GlobalSTD | F | 7/9 | 1/9 | 1/9 | 1 h 54 min |

Delays were rare, but one lasted a full day. With 9 or 13 faults, a zero is weak evidence ([report](../resultados/retraso.md), [summary CSV](../resultados/retraso-resumen.csv)).

**Which repetitions disappear.** In Mission1 with SMED, 4 of the 5 repetitions avoided by A and 9 of the 11 avoided by F belong to one class, class 14. The benefit does not come from recognizing many kinds of event ([class CSV](../resultados/retraso-clases.csv)).

**How independent the repetitions are.** Repeated events often come in bursts, so they are not independent cases. If events of the same class that start within 7 days of the previous one count as one streak, Mission2's 183 repetitions become 76 streaks and its 13 alerted faults become 8. In Mission1, 25 become 18 and 48 become 42. The evidence is thinner than the raw counts suggest ([report](../resultados/operador.md#rachas-de-eventos)).

**Whether slow replies explain the failure.** They do not in Mission2. A class oracle that uses only the past archive and replies that had already arrived still avoids 173/183 repetitions and loses 0/13 faults, the same as the published oracle. Starting with an empty archive it avoids 169/183. The information arrives in time; the descriptor does not recover it. This was not computed for Mission1 ([report](../resultados/operador.md#techo-por-clase-solo-mission2)).

**What a decision costs.** On synthetic data of realistic size and a busy laptop, describing one alert took about 10 ms. Deciding took about 0.1 ms with 100 stored cases and 13 to 14 ms with 10,000 (medians of 200 repetitions). This says nothing about flight hardware ([report](../resultados/coste-memoria.md)).

## Errors found, checks, and what can be concluded

Independent reviews used synthetic inputs rather than the held-out test. They found and fixed bugs that could have affected scientific validity: future information could enter a descriptor threshold; path traversal could reach Mission2 data from a Mission1 run; an alarm could be retroactively shortened when a telemetry gap became visible; and an open multi-channel event could be treated as confirmed too early. The reviews added synthetic regression tests. Later runs recorded hashes for many inputs, though the Mission2 report notes that hashes for original telemetry, labels, and SMED origin were missing. These fixes address demonstrated software failures; they do not prove that every possible leakage path is absent ([measurement review](../revisiones/medicion-neon.md), [memory review](../revisiones/memoria-neon.md), [Mission2 report](../resultados/mission2.md#comprobaciones)).

The F measurement had to be repeated after a predeclared tie rule was violated: 27/2,535,056 decisions had silenced on a rounded distance tie. The invalid run was retained, and the corrected run produced the same headline counts and selected configuration. A separate SMED review found one alarm whose end depended on a later telemetry gap; the corrected boundary changed the notification count from 135 to 134 but left A at 5/25 repeats avoided and 2/48 faults lost, and F at 11/25 and 4/48. This sensitivity check did not change the conclusion ([F report](../resultados/descriptor-v2.md#la-primera-medición-se-anuló), [sensitivity report](../resultados/sensibilidad.md)).

The first explanation for lost faults—that two channels dominated the distance—was disproved by recalculating distances with and without those channels. A later diagnosis supports a narrower observation: some faults were silenced because their descriptors were closer to a normal example from another class. The proposed “event dilution” explanation remains a hypothesis, not a demonstrated general cause. The follow-up F variant did not confirm it ([first-round diagnosis](../resultados/entrenamiento.md#corrección-la-primera-explicación-era-errónea), [F diagnosis](../resultados/descriptor-v2.md#era-dilución)).

## What the results teach us

The memory can find some repeated patterns, but its threshold exposes the core trade-off: greater suppression can also hide faults. A good random-control score is not enough. The nearest-neighbor diagnostic can improve while full suppression still fails, as the TSPulse results show. Per-class performance can also dominate the aggregate; those post hoc patterns are warnings about fragility, not grounds for changing the metric or labels.

The evaluation itself has limits. The simulated operator is nearly perfect and replies only to emitted alerts. The main Mission1 training comparison contains 53 faults and 30 known rare events; Mission2's training windows contain 23 faults, of which SMED alerts 13 in the primary comparison. Mission1 has been inspected repeatedly. Random controls do not correct for trying multiple variants. The event labels and exact-time matching also have known boundary sensitivities. None of these results estimates operational safety or proves that no memory could work ([Mission1 protocol](../resultados/entrenamiento-protocolo.md), [Mission2 report](../resultados/mission2.md)).

The security review makes a related point: a false “normal” answer can poison the memory. In a synthetic example, one deliberately false answer cost 2/3 fault alerts with the simple memory and 1/3 with contrast. These are synthetic counts, not an estimate from satellite telemetry. Contrast, explanations for silences, reversible operator records, and test guards reduce some risks, but they do not make the tool suitable for operational use ([threat model](../seguridad/modelo-de-amenazas.md), [synthetic false-answer example](../seguridad/respuestas-falsas.md)).

## Work still pending

- **Final planned TSPulse experiment on Mission2 training data:** the protocol is written, with thresholds of at least 133/160 useful cases and at most 1/13 faults shown only normal cases. No measurement has been made. Mission2 has already been inspected, so this is exploratory, not a clean confirmation ([protocol](../resultados/tspulse-mission2-protocolo.md)).
- **Turbine data:** evaluating external turbine datasets remains future work. No turbine result is included here ([research note](../investigacion/otros-datos.md)).
- **Held-out test:** the project’s single final test evaluation, after freezing the complete protocol in a commit, remains pending. No exploratory detector or operator-memory result from that period belongs in this report, beyond the official GlobalSTD baseline replication noted above ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#7-reglas-para-no-hacernos-trampas)).

The current conclusion is limited and direct: **none of the primary memory measurements met the project's criteria on training data.** One secondary Mission2 comparison met them, but it cannot replace the failed primary comparison. The prototype can preserve decisions and show previous cases, but these measurements do not support a claim that it safely suppresses repeated alerts ([Mission2 report](../resultados/mission2.md#las-16-transferidas)).
