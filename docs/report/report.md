# ESA-ADB Audit: can an operator memory safely silence repeated alerts?

**Draft. Training data only: the memory has not been run on the held-out test.**

## Summary

A satellite detector can alert many times about harmless events, such as a manoeuvre. We built a memory that learns from the operator's answers and holds back an alert when it resembles a past harmless one. We then measured, on the ESA Anomaly Detection Benchmark (ESA-ADB), how many repeated alerts it avoids **and how many real faults it hides**.

**None of the main configurations met the goal** we had set: avoid at least half of the repeated alerts, lose at most one fault, and do better than silencing the same number of alerts at random.

- On Mission1 the first memory avoided 5/25 repeats and lost 2/48 faults. A second one avoided 11/25 but lost 4/48.
- Moved unchanged to Mission2, the first memory avoided 2/183 repeats and lost 0/13 faults.
- Showing similar past cases instead of silencing also failed: 3/24 useful cases, with 12/24 required.

The software is therefore an alert viewer and decision log. It is not a safe silencer or a recommender, and it is not meant for operating a spacecraft.

## Why publish a negative result

1. Counting avoided alerts alone would have looked like progress. Counting lost faults beside them shows the price.
2. Beating chance was not enough. The second memory beat all 2,000 random controls and still lost 4/48 faults.
3. A better intermediate score did not mean a better memory. TSPulse, a pretrained time-series model, found the right past case more often, yet avoided 0/25 repeats.

ESA-ADB describes this missing ability: learning from an operator's "normal" answer to avoid similar alerts. The sources we reviewed propose related ideas but do not report this joint measurement on ESA-ADB ([literature review](../investigacion/trabajos-previos.md)).

## Method

**Data.** Real telemetry from two satellites, with events labelled by experts. We use only the training part.

| | Channels, time step | Periods where the memory is evaluated |
|---|---|---|
| **Mission1** | 58, every 30 s | Four, from 2000-07 to the end of 2006 |
| **Mission2** | 47, every 18 s | Three, from 2000-04 to the end of 2001-09 |

Within each period, the memory starts with the cases from before it and keeps learning.

```text
telemetry → detector → alert episodes → memory → shown alerts → evaluation
                                          ↑            │
                                          └── answer ──┘
```

| Term | Meaning |
|---|---|
| **SMED** | The main detector. It compares short pieces of signal with a reference and flags bad matches. |
| **GlobalSTD** | A simple detector. It flags values more than 5 standard deviations from the mean. |
| **Gap / wait** | Flags less than 1 h apart form one episode. The memory decides 6 h after it opens. We also tried 6 h and 1 h. A long episode asks again at least every 24 h. |
| **Known rare event** | A harmless event whose class had already happened. Alerting on it again is a "repeat". |
| **Memory A** | Describes each alert by how the mean, peak and variability of every channel differ from the 7 days before. |
| **Memory F** | The same, but compares only channels that change more than in 99 % of earlier quiet moments. |

**Decision.** The memory holds an alert only if a past normal case is close enough and closer than every known fault. It names the case that caused the silence, and held alerts are kept for review. It uses only telemetry and answers available at that moment.

**Simulated operator.** It answers only alerts that were shown, and only once the event has ended. It always knows the right label and does not answer alerts without an annotation, so it is kinder than reality.

**Success rule.** Without memory, the detector must alert on at least 10 faults and 10 known rare events. The memory must then avoid at least half of the repeats, lose at most one fault, and be matched or beaten by fewer than 100 of 2,000 random silences of the same size ([design](../superpowers/specs/2026-12-26-esa-adb-audit-design.md#6-cómo-se-mide)). The main comparison is always SMED with a 1 h gap and a 6 h wait.

**The Mission1 figures are optimistic.** The similarity threshold and the reference (24 h or 7 days) were chosen on the same periods where we report the result. When each period was left out of the choice in turn, A fell from 5/25 to 2/25 repeats and lost 1/48 faults; F stayed at 11/25 and 4/48. Mission2 used the Mission1 settings unchanged.

**Is the test really closed?** No memory has been run on it. We have seen the number and classes of its events, and the aggregate result of the official GlobalSTD replica on Mission1 light, a standard subset of channels: 7/29 anomalies detected. The code that will refuse an unfrozen test run exists but is not connected yet. It must be connected before anyone runs the test.

## Results on training data

![Repeats avoided and faults lost by each memory, a one-day cooldown and random silence](../resultados/figura-principal.svg)

A and F are the two memories, R-A and R-F the average of equally sized random silences, 1d a rule that stays silent for a day after each alert, and True class an ideal memory that knows every event's class. Even that one loses 12/48 faults on Mission1, because some classes contain both faults and harmless events ([report](../resultados/entrenamiento.md#comparación-con-los-controles)).

### Silencing alerts

| Main comparison | Repeats avoided | Faults lost | Random as good or better | Goal met |
|---|---:|---:|---:|---|
| Mission1, A ([report](../resultados/entrenamiento.md)) | 5/25 | 2/48 | 25/2,000 | No |
| Mission1, F ([report](../resultados/descriptor-v2.md)) | 11/25 | 4/48 | 0/2,000 | No |
| Mission1, TSPulse only ([report](../resultados/tspulse.md)) | 0/25 | 0/48 | at least 1,684/2,000 | No |
| Mission2, A unchanged ([report](../resultados/mission2.md)) | 2/183 | 0/13 | 1,271/2,000 | No |
| Mission2, F unchanged, secondary | 97/183 | 4/13 | 515/2,000 | No |

F had already failed on Mission1, so on Mission2 the main memory was A and F is shown only for comparison.

In general, a looser similarity threshold avoids more repeats and loses more faults. In the main Mission1 comparison, none of the four thresholds we tried (0.125, 0.25, 0.5 and 1) met the goal, for A or for F ([A](../resultados/entrenamiento-configuraciones.csv), [F](../resultados/descriptor-v2-configuraciones.csv)).

**Three secondary comparisons did meet it,** all with F, GlobalSTD and a 6 h gap. In Mission1 it avoided 7/13 repeats and lost 0/21 faults with a 1 h wait, and avoided 8/15 and lost 0/28 with a 6 h wait. In Mission2, with a 6 h wait, it avoided 56/104 and lost 1/12. They do not change the conclusion. They were not the main comparison. They are 3 of the 48 comparisons we ran, or 3 of the 32 where the detector alerted on enough events to judge. And GlobalSTD alerted on only 21/53, 28/53 and 12/23 faults.

### Showing past cases

Here every alert is shown, with up to three similar past cases beside it ([report](../resultados/precedentes.md)).

| Mission1, SMED | Useful case for a known rare event | Only normal cases beside a fault |
|---|---:|---:|
| Memory A, with a similarity limit | 3/24 | 2/48 |
| TSPulse only, with a limit | 0/24 | 0/48 |
| TSPulse only, without a limit | 16/24 | 3/48 |
| Three most recent normal cases, ignoring the signal | 16/24 | 45/48 |

The rule, set for the first row, required at least 12/24 useful cases. The third row looks better, but it was exploratory, and chance alone would show only normal cases beside 3.19/48 faults.

## What the operator would notice

These checks came after the main results and do not change them. They use the 1 h gap and 6 h wait, and the corrected 134 alerts for the Mission1 delays.

**Few alerts in Mission1, many in Mission2.** SMED sent 135 alerts in 56,960 hours with valid data in Mission1, about one every 17.6 days (134 after the fix described below). In Mission2 it sent 296 in 13,152 hours, about one every 1.9 days. Looking back, Mission1 mostly tells us about risk and Mission2 about usefulness ([report](../resultados/operador.md)).

**A fault can be delayed, not only lost.** The memory may hold the first alert of a fault and show a later one.

| Mission and detector | Memory | Same time as without memory | Later | Lost | Longest delay |
|---|---|---:|---:|---:|---:|
| Mission1, SMED | A | 46/48 | 0/48 | 2/48 | none |
| Mission1, SMED | F | 43/48 | 1/48 | 4/48 | 5 h 32 min |
| Mission1, GlobalSTD | A | 31/35 | 1/35 | 3/35 | 24 h |
| Mission1, GlobalSTD | F | 34/35 | 0/35 | 1/35 | none |
| Mission2, SMED | A | 13/13 | 0/13 | 0/13 | none |
| Mission2, SMED | F | 9/13 | 0/13 | 4/13 | none |
| Mission2, GlobalSTD | A | 8/9 | 1/9 | 0/9 | 1 h 54 min |
| Mission2, GlobalSTD | F | 7/9 | 1/9 | 1/9 | 1 h 54 min |

Delays were rare, but one lasted a full day. This is on top of the normal time to a decision. In Mission1 with SMED, the median time from the start of the fault to the first decision was 6.5 h, and that includes the 6 h wait we chose. In 30/48 cases the fault was already over ([report](../resultados/retraso.md)).

**The benefit comes mostly from one class.** In Mission1 with SMED, class 14 gives 11 of the 25 repeats, 4 of the 5 that A avoids and 9 of the 11 that F avoids.

**Slow answers do not explain Mission2.** The ideal memory in the figure knows a class as soon as its first event ends. A stricter one, which must also wait for the operator's answer, would still avoid 173/183 repeats and lose 0/13 faults. The labels arrive in time. Our description of the signal and matching rule do not use them well enough. This was not computed for Mission1.

**A decision is cheap on a laptop.** On synthetic data of realistic size, describing an alert took 10 to 11 ms. Deciding took about 0.1 ms with 100 stored cases and 13 to 14 ms with 10,000. Describing an alert with TSPulse took 41 to 45 ms, and each stored case is 40 times larger (55,680 against 1,392 bytes with 58 channels). This says nothing about flight hardware ([report](../resultados/coste-memoria.md)).

## Limits

- **Few faults.** With 0/13 lost, the true loss rate could still be up to 20.6 % (one-sided 95 % bound, assuming independent faults). Of those 13 faults, 12 fall in the first of three periods.
- **Events come in bursts.** Joining events of one class that start within 7 days of each other, and keeping harmless events and faults apart, Mission2's 183 repeats become 76 groups and its 13 faults become 8.
- **Many attempts on the same data.** We tried 64 configurations of A and 64 of F on Mission1, and later ideas came from looking at earlier results. The random control does not correct for that.
- **A wrong answer can poison the memory.** In a synthetic example, one false "normal" cost 2/3 faults, and 1/3 with the check against known faults ([details](../seguridad/respuestas-falsas.md)). On Mission1 training data with 10 % of answers wrong at random, over 20 draws, A lost a median of 3/48 faults and at worst 6/48; F lost 6.5/48 and at worst 15/48. On Mission2, A stayed at 0/13.
- **Imperfect labels.** An alert without an annotation is not always a false alarm.
- **Lost faults are only partly explained.** Some were closer to a harmless event of another class. Our first explanation, two dominant channels, turned out to be wrong ([diagnosis](../resultados/entrenamiento.md#corrección-la-primera-explicación-era-errónea)).

## Errors we found

- Independent reviews with synthetic cases found and fixed ways in which future information could enter: in a descriptor threshold, in the end of an alarm at a telemetry gap, and in an event confirmed too early ([measurement review](../revisiones/medicion-neon.md), [memory review](../revisiones/memoria-neon.md)). The tests now cover them. This does not prove that no other leak exists.
- The alarm fix changed one Mission1 alert count from 135 to 134. The repeats and faults stayed the same, and random silences as good as A went from 25 to 23 of 2,000. The main table keeps the first published figures ([sensitivity report](../resultados/sensibilidad.md)).
- The first measurement of F was discarded because 27 of 2,535,056 decisions broke a rule about ties, written before reading the results. Both runs are kept. The main counts did not change, although 74 of the 512 rows in the table of every configuration, period and detector did ([report](../resultados/descriptor-v2.md#la-primera-medición-se-anuló)).

## What is left

- **One last TSPulse experiment** on Mission2 training data. The rules are written: at least 133/160 useful cases (showing the three most recent normal cases already gives 117/160) and at most 1/13 faults shown with only normal cases. It has not been measured ([protocol](../resultados/tspulse-mission2-protocolo.md)).
- **The single test run.** Since no memory met the goal in training, we must first decide what question the test should answer, or leave it closed. Any protocol must be frozen in a commit before the run.

When each set of rules was written, and what Git can prove about it, is in the [protocol register](../protocol/README.md).

## Appendix

**Learned weights.** We tried to learn how much the mean, peak and variability should count. The nearest past case was right for 7/24 known rare events, as before, and faults closest to a harmless event went from 13/48 to 12/48. The gain vanished when one period was left out, so we did not simulate silences ([report](../resultados/pesos.md)).

**TSPulse as a nearest-case search.** Here we only look at the nearest past case, without silencing anything. Together with A, it was right for 11/24 rare events, and a harmless event was nearest for 12/48 faults. Alone, 10/24 and 6/48, but all 10 hits belong to class 14 ([report](../resultados/tspulse.md)).

**Choosing inside Mission2.** Tuning on Mission2 itself, A avoided 5/183 repeats and F 54/183, both with 0/13 faults lost. When the first period was left out of the choice, A lost 8/12 of its faults and F lost 4/12 ([report](../resultados/mission2.md#las-16-elegidas-dentro-de-mission2)).

**Why the totals differ.** Mission1 has 30 known rare events and SMED alerts on 25. One shares its first alert with another class, so the nearest-case search uses 24. In Mission2 the figures are 185, 183 and 160.
