# ESA-ADB Audit: a technical report

**Status: draft. Training results only. No operator-memory result exists for the held-out test.**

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

The main descriptor uses three per-channel summaries: change in mean, signed peak deviation, and change in variability. The project also tried channel weighting and a frozen pretrained time-series model, TSPulse. The same memory implementation is used by the local operator tool and the evaluation. A held-back alert is retained for review; it is not deleted ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#5-cómo-funciona), [README](../../README.md)).

## How the evaluation works

The unit of counting is an annotated event ID, not an alarm sample. The two primary outcomes are:

- **Repeated known-rare alerts:** known rare events still alerted after the memory.
- **Faults lost:** faults alerted without memory but silenced by it.

Each rate is reported with its numerator and denominator. The evaluation also compares the memory with random silence of the same number of notifications, a cooldown rule, and an oracle that knows the true event class. The oracle is only an upper-bound control, not a usable method. The random control asks whether the apparent improvement is better than silencing an equal number of alerts without using their signal.

The simulated operator labels only emitted notifications. A silenced alert receives no answer. Feedback waits until the associated event ends, so it cannot teach the memory before that information exists. Descriptors likewise use no future telemetry. Tests of this causal behavior use synthetic cases. Selection uses training data; Mission1 ends before 2007-01-01 and Mission2 before 2001-10-01. The project's test-period guard is intended to reject configurations that are not frozen ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#7-reglas-para-no-hacernos-trampas), [agent rules](../../AGENTS.md)).

The planned success rule requires an evaluable baseline, at least half of its known-rare repeats avoided, no more than one fault lost, and fewer than 100 of 2,000 random silences matching or beating both outcomes ([design, measurement criteria](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#6-cómo-se-mide)). This rule makes the safety cost visible; it does not make an otherwise weak result acceptable.

There is an important qualification to “closed test.” No operator memory or exploratory detector has been run on either test period. The event counts and classes in the test periods have been inspected, and the official GlobalSTD replication was run on Mission1 test data; only its aggregate result was viewed. That aggregate is 7/29 anomalies detected. It is not a memory result and does not validate this project’s memory ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#3-lo-que-ya-sabemos-de-los-datos), [README](../../README.md#how-it-is-evaluated)).

## What was tried, and what happened

Every result below is from **training data**, not the held-out test. Mission1 experiments reuse the same temporal windows and cases; several later ideas were prompted by earlier results. They are exploratory, not independent confirmation.

### First: simple memory with contrast

The first training measurement compared a simple descriptor with a fault-contrast rule. In its main SMED configuration, the memory avoided 5/25 repeated alerts, lost 2/48 fault alerts, and was matched or beaten by 25/2,000 equal-size random silences. The target was at least 13/25 repeats avoided, at most 1/48 fault lost, and fewer than 100/2,000 random silences equally good. It did not meet the target ([report](../resultados/entrenamiento.md), [summary CSV](../resultados/entrenamiento-resumen.csv)).

The trade-off was already visible in the threshold sweep: a looser threshold suppressed more repeats but also lost more faults. No tested threshold reached the required combination. For this reason, a favorable random comparison alone was not treated as success ([report and source table](../resultados/entrenamiento.md#resultado-principal), [configuration CSV](../resultados/entrenamiento-configuraciones.csv)).

![Memory versus random silence on Mission1 training data](../resultados/entrenamiento-smed.svg)

### Second: compare only channels that stand out

The next descriptor variant, F, compared only channels judged unusual relative to their past. This idea followed inspection of the first round, so it was an exploratory follow-up. In the main SMED comparison, F avoided 11/25 repeats, lost 4/48 faults, and was matched or beaten by 0/2,000 random silences. It missed both safety and repeat-reduction targets: at least 13/25 and at most 1/48. A avoided 5/25 and lost 2/48 in the corresponding row. Beating the random control did not repair the failure on the two primary outcomes ([report](../resultados/descriptor-v2.md), [summary CSV](../resultados/descriptor-v2-resumen.csv)).

F therefore was not transferred. In its place, the training protocol transferred A unchanged to Mission2. This is the predeclared decision, not a new Mission2 choice.

### Third: learn three descriptor weights

The weights experiment asked whether feedback could reweight mean, peak, and variability. It stopped at its first filter; it did **not** simulate silences. The nearest-neighbor diagnostic remained at 7/24 correctly matched known rares, while fault-to-rare confusions changed from 13/48 to 12/48. That one-fault difference failed the leave-one-window-out requirement. These figures describe nearest-neighbor matches, not suppressed alerts or lost faults ([report](../resultados/pesos.md), [summary CSV](../resultados/pesos-resumen.csv)).

### Fourth: add TSPulse

The TSPulse experiment compared the simple descriptor plus signal shape (3a) and signal shape alone (3b). These were also training-only, exploratory comparisons based on the same Mission1 cases. Their nearest-neighbor results were 11/24 rare matches and 12/48 fault confusions for 3a, and 10/24 and 6/48 for 3b. These are not memory outcomes.

When 3b was used to silence notifications, the two tested thresholds avoided 0/25 repeats and lost 0/48 faults; random silence matched or beat the result in 2,000/2,000 and 1,684/2,000 draws, respectively. It barely silenced alerts, so it did not qualify. The more promising nearest-neighbor counts did not translate into useful suppression ([report](../resultados/tspulse.md), [nearest-neighbor CSV](../resultados/tspulse-resumen.csv), [silencing CSV](../resultados/tspulse-silencios.csv)).

### Fifth: transfer A to Mission2

Mission2 tested whether the selected A configuration transferred without tuning. In its primary SMED comparison, it avoided 2/183 repeats, lost 0/13 faults, and was matched or beaten by 1,271/2,000 random silences. The target required at least 92/183 repeats avoided and at most 1/13 fault lost, as well as beating the random control. The memory failed because it silenced very little and did not beat random selection ([report](../resultados/mission2.md), [summary CSV](../resultados/mission2-resumen.csv)).

An oracle that knew the true class would avoid 173/183 repeats and lose 0/13 faults. That gap suggests useful class information exists in the data, but it does not show that this descriptor can recover it.

### Counting differences that can look contradictory

The result documents do not always use the same population. Mission1 has 30 known rare events in its training windows, but SMED alerts on 25; its silence metric uses those 25 alerts. Nearest-neighbor class matching uses 24 rare events because one first alert contains multiple rare classes and is excluded from the unambiguous class-matching metric. In Mission2, 185 known rare events are eligible by label, SMED alerts on 183, and the transferred-memory comparison uses those 183 alerts. The TSPulse precedent protocol scores 160 class-unambiguous rare events because 23 share their first alert with another class. These are different denominators, not interchangeable estimates. No source values have been reconciled by choosing one denominator over another ([Mission1 results](../resultados/entrenamiento.md), [Mission1 TSPulse results](../resultados/tspulse.md), [Mission2 protocol](../resultados/mission2-protocolo.md), [Mission2 results](../resultados/mission2.md), [Mission2 TSPulse protocol](../resultados/tspulse-mission2-protocolo.md)).

### Sixth: show precedents instead of suppressing alerts

After the suppression approaches failed, the project evaluated a safer fallback: always show the alert and put similar past cases beside it. With a similarity limit, the simple descriptor supplied a useful same-class normal case for 3/24 rare events; the agreed threshold was at least 12/24. Faults shown only normal cases were 2/48, within the safety limit of 7/48, but utility and the other criteria failed. The tool is therefore an alert viewer and response log, not a recommender ([report](../resultados/precedentes.md), [summary CSV](../resultados/precedentes-resumen.csv)).

Without a similarity limit, TSPulse showed a useful case for 16/24 rare events. The three most recent normal cases, which do not use the signal, also reached 16/24. This post hoc comparison is descriptive and cannot establish that TSPulse found the useful similarity ([report](../resultados/precedentes.md), [summary CSV](../resultados/precedentes-resumen.csv)).

## Errors found, checks, and what can be concluded

Independent reviews used synthetic inputs rather than the held-out test. They found and fixed bugs that could have affected scientific validity: future information could enter a descriptor threshold; path traversal could reach Mission2 data from a Mission1 run; an alarm could be retroactively shortened when a telemetry gap became visible; and an open multi-channel event could be treated as confirmed too early. The reviews added synthetic regression tests. Later runs recorded hashes for many inputs, though the Mission2 report still notes missing hashes for its labels and SMED origin. These fixes address demonstrated software failures; they do not prove that every possible leakage path is absent ([measurement review](../revisiones/medicion-neon.md), [memory review](../revisiones/memoria-neon.md), [Mission2 report](../resultados/mission2.md#comprobaciones)).

The F measurement had to be repeated after a predeclared tie rule was violated: 27/2,535,056 decisions had silenced on a rounded distance tie. The invalid run was retained, and the corrected run produced the same headline counts and selected configuration. A separate SMED review found one alarm whose end depended on a later telemetry gap; the corrected boundary changed the notification count from 135 to 134 but left A at 5/25 repeats avoided and 2/48 faults lost, and F at 11/25 and 4/48. This sensitivity check did not change the conclusion ([F report](../resultados/descriptor-v2.md#la-primera-medición-se-anuló), [sensitivity report](../resultados/sensibilidad.md)).

The first explanation for lost faults—that two channels dominated the distance—was disproved by recalculating distances with and without those channels. A later diagnosis supports a narrower observation: some faults were silenced because their descriptors were closer to a normal example from another class. The proposed “event dilution” explanation remains a hypothesis, not a demonstrated general cause. The follow-up F variant did not confirm it ([first-round diagnosis](../resultados/entrenamiento.md#corrección-la-primera-explicación-era-errónea), [F diagnosis](../resultados/descriptor-v2.md#era-dilución)).

## What the results teach us

The memory can find some repeated patterns, but its threshold exposes the core trade-off: greater suppression can also hide faults. A good random-control score is not enough. The feature-neighbor diagnostic can improve while full suppression still fails, as the TSPulse results show. Per-class performance can also dominate the aggregate; those post hoc patterns are warnings about fragility, not grounds for changing the metric or labels.

The evaluation itself has limits. The simulated operator is nearly perfect and replies only to emitted alerts. The main Mission1 training comparison contains 53 faults and 30 known rare events; Mission2 has 23 faults in total, of which SMED alerts 13 in the primary comparison. Mission1 has been inspected repeatedly. Random controls do not correct for trying multiple variants. The event labels and exact-time matching also have known boundary sensitivities. None of these results estimates operational safety or proves that no memory could work ([Mission1 protocol](../resultados/entrenamiento-protocolo.md), [Mission2 report](../resultados/mission2.md)).

The security review makes a related point: a false “normal” answer can poison the memory. In a synthetic example, incorrect answers cost 2/3 fault alerts with the simple memory and 1/3 with contrast. These are synthetic counts, not an estimate from satellite telemetry. Contrast, explanations for silences, reversible operator records, and test guards reduce some risks, but they do not make the tool suitable for operational use ([threat model](../seguridad/modelo-de-amenazas.md), [synthetic false-answer example](../seguridad/respuestas-falsas.md)).

## Work still pending

- **Final planned TSPulse experiment on Mission2 training data:** the protocol is written, with thresholds of at least 133/160 useful cases and at most 1/13 faults shown only normal cases. No measurement has been made. Mission2 has already been inspected, so this is exploratory, not a clean confirmation ([protocol](../resultados/tspulse-mission2-protocolo.md)).
- **Turbine data:** evaluating external turbine datasets remains future work. No turbine result is included here ([research note](../investigacion/otros-datos.md)).
- **Held-out test:** the project’s single final test evaluation, after freezing the complete protocol in a commit, remains pending. No detector or memory result from that period belongs in this report ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#7-reglas-para-no-hacernos-trampas)).

The current conclusion is limited and direct: **the tested memories do not meet the project's criteria on training data.** The prototype can preserve decisions and show previous cases, but these measurements do not support a claim that it safely suppresses repeated alerts.
