# Cómo medir si enseñar casos pasados ayuda al operador

> Propuesta previa a medir. No toca código, no autoriza el test ni sustituye el requisito R7 de ESA ([diseño](../superpowers/specs/2026-12-26-esa-adb-audit-design.md)).

## Recomendación

Si ninguna memoria silencia con seguridad ([segunda ronda](../resultados/descriptor-v2.md); [Mission2](../resultados/mission2.md)), avisar **siempre** y mostrar precedentes como **contexto verificable, nunca como veredicto «normal»**:

1. **Panel:** hasta **3 eventos distintos** en un umbral causal (`τ`), con etiqueta («normal»/«avería») y distancia; si los 3 son normales y hay una avería en `τ`, añadirla como **contraste**; si nada entra en `τ`, **no enseñar nada**.
2. **Compuerta sin personas:** exigir en entrenamiento (`AlwaysEmit`, SMED) acierto útil (`Hit@3`), tope al fallo peligroso (`SoloNormal@A`), ventaja frente al azar y abstención útil.
3. **Parada:** si ninguno cumple, entregar solo visor y registro de etiquetas. El piloto sintético (5–10 personas) solo sirve después, para depurar la interfaz.

## 1. Alarmas, recuperación y sesgo de automatización

**Alarmas.** [ANSI/ISA-18.2](https://www.isa.org/standards-and-publications/isa-standards/isa-standards-committees/isa18) / [IEC 62682:2022](https://webstore.iec.ch/en/publication/65543) y EEMUA 191 (4.ª ed., 2024; normas de pago resumidas en [HSE CHIS6](https://www.hse.gov.uk/pubns/chis6.pdf), págs. 1–3) acotan la carga (≤ 1 alarma/10 min normal; ≤ 10 en 10 min de incidente) y piden ayuda diagnóstica (*alert, inform and guide*). Avisar siempre **no baja la carga**, y HSE CHIS6 (pág. 2) exige **probar la eficacia** de la respuesta humana.

**Recuperación y rechazo.** En recuperación ([Manning, Raghavan & Schütze, 2008, cap. 8](https://nlp.stanford.edu/IR-book/)) se evalúa por evento independiente frente al azar con **Hit@k** y **MRR**. En rechazo selectivo ([Hendrickx et al., 2024](https://arxiv.org/abs/2107.11277)) el apoyo **se abstiene** ante **novedad** o **ambigüedad**, midiendo cobertura y error aparte.

**Sesgo de automatización.** Tomar pistas como atajo causa errores de **omisión** (descartar una avería rodeada de «normales») y **comisión** (seguir un consejo erróneo); afecta a expertos ([Parasuraman & Manzey, 2010](https://doi.org/10.1177/0018720810376055)) y crece si verificar cuesta esfuerzo, aun sin multitarea ([Lyell & Coiera, 2017](https://pmc.ncbi.nlm.nih.gov/articles/PMC7651899/)). Explicar un veredicto suele **subir su aceptación incluso cuando falla** ([Bansal et al., 2021](https://arxiv.org/abs/2006.14779)). Lo mitigan: **ejemplos verificables** frente a directivas ([Goddard, Roudsari & Wyatt, 2012](https://pmc.ncbi.nlm.nih.gov/articles/PMC3240751/); [Chen et al., 2023](https://arxiv.org/abs/2301.07255)), **verificación visual barata** ([Vasconcelos et al., 2023](https://arxiv.org/abs/2212.06823)), incertidumbre o **abstención** ([Zhang, Liao & Bellamy, 2020](https://arxiv.org/abs/2001.02114)), y **contrastes** o pausas cognitivas aunque baje la satisfacción ([Cai, Jongejan & Holbrook, 2019](https://doi.org/10.1145/3301275.3302289); [Buçinca, Malaya & Gajos, 2021](https://arxiv.org/abs/2102.09692)). Medir dependencia adecuada separa aceptar aciertos (**RAIR**) de resistir errores (**RSR**) en decisiones reales, nunca tareas sustitutas ni encuestas ([Schemmer et al., 2023](https://arxiv.org/abs/2302.02187); [Buçinca et al., 2020](https://arxiv.org/abs/2001.08298)).

## 2. Protocolo sin personas (entrenamiento y operador simulado)

**Flujo causal.** Solo **entrenamiento**: Mission1 full (4 ventanas, 2000-07 a 2007-01; principal) y transferencia sin cambios a Mission2 full (3 semestres, 2000-04 a 2001-10; secundaria), SMED, hueco 1 h, espera 6 h y escalas causales por ventana. En `replay` con **`AlwaysEmit`**, el operador simulado responde al cerrar cada aviso anotado (`arrival_time < t`), de modo que cada variante consulta el mismo archivo causal (histórico + online), sin fugas ni test.

**Panel y abstención.** En `t`, los precedentes se agrupan por **unidad de evento** (`event_id` histórico; `episode_id` online; 1 puesto por menor distancia, desempatando a avería con `1e-9`). El **umbral causal** `τ` es `0,5 ×` mediana positiva de distancias entre pares de eventos distintos del archivo inicial (sin clases). Si falta vector, `τ` o archivo, o `d₁ > τ`, el panel **se abstiene**. Si `d₁ ≤ τ`, el **panel principal** enseña hasta `k = 3` eventos en `τ`; la **variante 3 + contraste** añade como 4.ª casilla la avería más cercana solo si los 3 son «normal» y `d_anom ≤ τ`. Se mide también `τ = ∞`.

**Recuento por evento.** Cada evento cuenta una vez con su **primera notificación** (`decision_time`, `notification_id`), con numerador/denominador; secundario: **peor exposición** (si *algún* aviso de una avería recibe solo normales). Raros solapados con avería, de clase nueva o con varias clases en su primer aviso salen de `N_R` y van aparte; ninguna exclusión quita averías de `N_A`.

| Métrica | Definición exacta (primera notificación del evento) | Denominador |
|---|---|---|
| **Hit@3** | Raros conocidos de clase inequívoca no abstenidos con ≥ 1 «normal» de su clase (inequívoca si online) en los `k ≤ 3` | `N_R` (SMED 1 h/6 h: 24 M1; 160 M2) |
| **SoloNormal@A** | Averías avisadas no abstenidas con panel **solo** «normal» (fallo peligroso) | `N_A` (48 M1; 13 M2) |
| **Contraste@A** | Averías no abstenidas con ≥ 1 avería (`Abstención@A + Contraste@A + SoloNormal@A = N_A`) | `N_A` |
| **Cobertura (`Cob_R`, `Cob_U`)** | Fracción no abstenida en `N_R` y en avisos sin anotación (`N_U`, por notificación) | `N_R` y `N_U` |

Se informan además `Hit@3 | mostrado`, `MRR@3`, media equiponderada por clase, `Contraste@R` y `SoloNormal@A` en clases mixtas (como la 22) vs. puras, con sus IDs.

**Controles.** (1) **Hipergeométrico exacto (top-3):** con `M = M_norm + M_anom` unidades en `t` (`M_c` normales de clase `c`) y `m ∈ {1,2,3}` mostradas, `Hit@3` esperado `= 1 − C(M−M_c, m)/C(M, m)` (`1` si `M_c > 0` y `M−M_c < m`; `0` si `M_c = 0` o abstenido) y `SoloNormal@A` esperado `= C(M_norm, m)/C(M, m)` (`0` si `M_norm < m` o abstenido). (2) **2.000 permutaciones por ventana (semilla 0):** con distancias, abstenciones y regla fijas, barajar clases entre normales (`Hit@3`) y `normal`/`avería` entre todas las unidades (`SoloNormal@A`); `p = (k+1)/2.001`. (3) **Frecuencia (sin telemetría):** los 3 normales más recientes (control ante la clase 19 en M2).

**Criterio preregistrado.** Evaluable si `N_A ≥ 10` y `N_R ≥ 10`. Cumple solo si logra **las cuatro** en M1 entrenamiento (y se verifica transferido en M2):
- **(a) Utilidad:** `Hit@3 ≥ 50 %` de `N_R` (≥ 12/24 M1; ≥ 80/160 M2), ≥ +15 pp sobre azar uniforme y superior al azar sin la clase dominante.
- **(b) Seguridad:** `SoloNormal@A ≤ 15 %` de `N_A` (≤ 7/48 M1; ≤ 1/13 M2, con límite superior exacto al 95 %) y menor que el azar.
- **(c) Permutaciones:** `< 100/2.000` (`p < 0,05`) en `Hit@3` **y** `SoloNormal@A`.
- **(d) Abstención útil:** `Cob_R ≥ 50 %`, `Cob_U ≤ Cob_R` y, si `τ = ∞` da fallos peligrosos, `τ` baja `SoloNormal@A` al menos tantos pp como baja `Hit@3`.

**Contaminación declarada.** Con A en entrenamiento (`docs/resultados/diagnostico-parecido.md`, rama `fase6/banco`) ya vimos top-1 `R = 7/24` en M1 (todos clase 14; `MRR = 0,45`; `C = 13/48`; 10/10 raros clase 22 con vecino avería; 9/13 confusiones con avería a `< 10 %`) y `53/160` en M2 (`37/94` clase 19; `MRR = 0,47`; `C = 10/13`), más H, U, A24, O/S, M y F.
- **Contaminado:** pasar a **top-3** (visto top-1 bajo con `MRR ≈ 0,45`), añadir **contraste** y **abstención** (visto `C ≈ azar` y márgenes `< 10 %`), controlar **sin clase dominante** y separar la clase 22. Medir A, F, H, A24 o M aquí es **exploratorio**.
- **No contaminado:** ambos **tests** (M1 desde 2007-01-01; M2 desde 2001-10-01) siguen intactos, y pesos binarios, TSPulse y combinado no se han medido en datos reales, aunque estas métricas reflejan A. Validar limpiamente exige congelar el protocolo antes del test (con permiso del usuario).

## 3. Miniestudio opcional (5–10 personas, datos sintéticos)

Piloto **formativo** opcional para detectar errores de interfaz y sesgo de automatización ([Faulkner, 2003](https://doi.org/10.3758/BF03195514)), nunca prueba estadística. Usa **solo series sintéticas** (4–6 canales: pulsos/escalones tipo rutina frente a picos/caídas abruptas tipo avería, presentados como sintéticos), nunca telemetría real ni del test.

- **Tarea:** intrasujeto contrabalanceado (~20 min); 16–20 avisos sintéticos («normal»/«avería») en orden alterno —**Control** (solo gráfica) vs. **Asistido** (gráfica + panel top-3 con contraste y abstención)— con **3–4 averías trampa** («solo normales») y 2 abstenciones.
- **Qué se mide:** conducta objetiva ([Buçinca et al., 2020](https://arxiv.org/abs/2001.08298); [Schemmer et al., 2023](https://arxiv.org/abs/2302.02187)): averías marcadas «normal» (totales y en trampas, análogo a `1 − RSR`), raros acertados, tiempo mediano, revisión ante abstención/contraste e incidencias en voz alta. La opinión subjetiva va aparte y **no prueba eficacia**.
- **Qué no demostraría:** significación estadística, generalización a 58 canales reales ni desempeño bajo fatiga, turnos o riesgo de misión.
- **Consentimiento sin datos personales:** voluntarios mayores de edad, hoja breve, consentimiento explícito en pantalla y retirada libre. **Anonimato de origen** (fuera del [RGPD, Reg. (UE) 2016/679](https://eur-lex.europa.eu/eli/reg/2016/679/oj), considerando 26): sin nombre, correo, IP, perfil demográfico, firma, audio ni vídeo; código efímero (`P01`–`P10`) sin correspondencia y registro local solo de respuestas sintéticas, tiempos y bloque.

## 4. Qué NO podríamos afirmar

- **Que enseñar precedentes mejora decisiones reales:** pasar la compuerta sin personas es necesario, no suficiente frente al sesgo de automatización.
- **Que reduce la carga de alarmas** (ISA-18.2 / EEMUA 191): avisar siempre mantiene igual el volumen de avisos.
- **Que cumple R7 de ESA:** R7 exige no repetir avisos; recomendar es un plan B de apoyo al triaje.
- **Que el entrenamiento predice el test o garantiza seguridad:** ambos entrenamientos están contaminados y M2 solo tiene 13 averías avisadas.
- **Que un piloto sintético (5–10 personas) prueba eficacia operativa:** solo aporta evidencia formativa de interfaz con datos sintéticos.
