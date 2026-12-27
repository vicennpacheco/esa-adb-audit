# Cuándo se puede conocer de verdad cada `1` de Telemanom-ESA

- **Repositorios leídos (commits fijados):**
  - `kplabs-pl/ESA-ADB` @ [`c0b6b7273e3700c22a2fc02187bf2ae293e7027d`](https://github.com/kplabs-pl/ESA-ADB/tree/c0b6b7273e3700c22a2fc02187bf2ae293e7027d)
  - `khundman/telemanom` @ [`2e6c5b6c3558e7835601519b7bdef37c649bdbdc`](https://github.com/khundman/telemanom/tree/2e6c5b6c3558e7835601519b7bdef37c649bdbdc)
- **Paso temporal de referencia:** `30 s` por celda en Mission 1 (en Mission 2 el remuestreo oficial es de `18 s`, ver nota en parámetros).

## Respuesta corta

**Sí: usar las marcas `0/1` publicadas de Telemanom-ESA (y Telemanom-ESA-Pruned) tal cual es mirar el futuro**, aunque **menos de lo que sugería `70 + 100` en régimen estacionario** y **mucho más en el primer bloque del test**:

1. **En régimen estacionario** (pasadas las primeras `2350` celdas = `19 h 35 min` en Mission 1), cada celda `t` pertenece a un lote fijo de `batch_size = 70` pasos (`35 min`). El umbral dinámico `epsilon`, el margen retrospectivo `-error_buffer` (`-100` pasos) y la poda (`prune_anoms`) operan dentro de la ventana deslizante que cierra al final de ese lote, y el filtro de lote recorta `-error_buffer` para que **no invada lotes anteriores**. El retraso queda acotado a **69 pasos (`34 min 30 s`)**, salvo en la última celda de cada lote, donde un *slice* semiabierto (`start_idx:end_idx`) hace depender su `1` de que el lote siguiente continúe la racha: **70 pasos (`35 min 0 s`)**.
2. **En la primera ventana (`window_num == 0`)**, las celdas `j ∈ [500, 2099]` (`t ∈ [750, 2349]`) se deciden todas de golpe al llegar `j = 2099` (`t = 2349`), con un retraso máximo de **1.599 pasos (`13 h 19 min 30 s`)**.
3. **Ni el umbral ni la poda miran la serie entera:** ambos trabajan estrictamente sobre la ventana local de `30 × 70 = 2.100` pasos (`17 h 30 min`).

---

## Recorrido de una celda `t` (índice `0..N-1` en el CSV de test)

Sea `t` el índice de fila (`0`-indexado) en el test remuestreado (`84_months.test.csv` en Mission 1) y `j = t - 250` su índice interno en `e_s` para `t ≥ 250` (`L = N - 250`).

| Paso | Fichero y líneas (commit fijado) | Qué hace con la celda `t` | ¿Usa datos posteriores a `t`? |
| --- | --- | --- | --- |
| 1. Entrada y remuestreo | [`Mission1_semisupervised_prep_from_raw.py#L59`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py#L59), [`L124-L142`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py#L124-L142), [`L184-L185`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py#L184-L185); [`channel.py#L86-L91`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/channel.py#L86-L91) | Remuestrea a `30 s` con `reindex(..., method="ffill")`, restaura muestras anotadas del propio bloque en `timestamp + 30 s` y rellena cabeceras vacías con `ffill().bfill()`. Normaliza con `train_means`/`train_stds` del entrenamiento. | **Solo en el prefijo inicial** si un canal arranca después de `start_time` (`bfill()`, sin cota fija en el código). Tras la primera muestra del canal, `0` pasos (las etiquetas restauradas solo miran `[t-30s, t)`). |
| 2. Predicción LSTM | [`generators.py#L27-L30`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/generators.py#L27-L30), [`L54-L56`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/generators.py#L54-L56); [`modeling.py#L81-L96`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/modeling.py#L81-L96), [`L185-L192`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/modeling.py#L185-L192) | Para `j = t - 250`, alimenta `[t-250, t-1]` a dos capas LSTM sin estado y toma solo el primer horizonte `[:, 0, :]` (no llama a `aggregate_predictions`, a diferencia de [`khundman/telemanom/modeling.py#L155-L171`](https://github.com/khundman/telemanom/blob/2e6c5b6c3558e7835601519b7bdef37c649bdbdc/telemanom/modeling.py#L155-L171), que con `method='first'` también usaba 1 paso). Desnormaliza con estadísticas de `train`. | **No (`0` pasos).** Cada muestra del lote de GPU se predice de forma independiente a partir de `t-250..t-1`. |
| 3. Error bruto | [`errors.py#L42-L49`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L42-L49), [`L64`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L64) | `e[j] = abs(y_hat[j] - channel_data[j])`. (`normalization_ptp = np.ptp(channel_data)` en L47 usa todo el test, pero solo se registra en `self.normalized` para el log, no entra en detección). | **No (`0` pasos)** para `e[j]`. |
| 4. Suavizado EWMA | [`errors.py#L51-L60`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L51-L60) (heredado de [`khundman/telemanom/errors.py#L51-L64`](https://github.com/khundman/telemanom/blob/2e6c5b6c3558e7835601519b7bdef37c649bdbdc/telemanom/errors.py#L51-L64)) | Aplica `ewm(span=105).mean()` (causal). **Parche inicial (L58-L60):** sobrescribe `e_s[:250]` con la media de `e_s[:500]`. (En [`thresholding.py#L839-L840`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L839-L840) este parche no existe). | **Solo para `j < 250` (`t < 500`):** usa hasta `j = 499` (hasta `499` pasos). Para `j ≥ 250`: **`0` pasos**. |
| 5. Ventana y umbral `epsilon` | [`errors.py#L116-L128`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L116-L128), [`L229-L246`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L229-L246), [`L250-L313`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L250-L313) | Recorre ventanas `i = 0..n_windows-1` con `prior_idx = 70*i`, `idx = 2100 + 70*i` (recortado al final de `e_s`). Calcula `mean_e_s`, `sd_e_s`, `e_s_inv`, percentiles de `y_test` y `find_epsilon` (normal e inverso) sobre todo `[prior_idx, idx)`. | **Sí:** usa toda la ventana hasta `idx - 1`. En `i = 0`: hasta `j = 2099` (`0..1599` pasos para `j ∈ [500, 2099]`). En `i ≥ 1`: hasta `idx - 1` (`0..69` pasos para el lote emitido `[idx-70, idx-1]`). |
| 6. Margen (`error_buffer`) y filtro de lote | [`errors.py#L327-L368`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L327-L368) | Marca `e_s >= epsilon` y expande cada índice en `±100` (`buffer = 1..100`). **Justo después (L346-L349):** si `window_num == 0`, conserva `i_anom >= 500`; si `window_num >= 1`, conserva **solo `i_anom >= len(e_s) - 70`**. | **Sí, pero acotado a la ventana actual:** en `i = 0`, un pico en `k` marca hasta `k - 100` (dentro de `[500, 2099]`). En `i ≥ 1`, el recorte `>= len(e_s) - 70` impide modificar lotes anteriores: el alcance hacia atrás queda limitado a **`69` pasos** (`idx - 1` sobre `idx - 70`). |
| 7. Poda (`prune_anoms`) | [`errors.py#L357-L364`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L357-L364), [`L375-L427`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L375-L427) | Compara el máximo de cada secuencia `E_seq` de la ventana con la siguiente y con `non_anom_max` (máximo fuera de `errors_all.i_anom` pasadas y `i_anom` actuales **dentro de esa ventana**). Descarta si la caída relativa es `< p` (`0.13`). | **Sí, dentro de la misma ventana** (mismo horizonte `idx - 1` que el paso 5: `0..1599` en `i = 0`, `0..69` en `i ≥ 1`). **No mira la serie entera.** |
| 8. Agrupación y archivo final | [`errors.py#L147-L151`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L147-L151); [`detector.py#L212-L221`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/detector.py#L212-L221); [`experiments.py#L68-L85`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/core/experiments.py#L68-L85), [`L124-L126`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/core/experiments.py#L124-L126) | Agrupa `self.i_anom` en rangos cerrados `(g[0], g[-1])` (`g[0] != g[-1]`), pero al escribir aplica **slice semiabierto** `thresholded_scores[start_idx:end_idx] = 1` (deja `end_idx` a `0`), antepone `250` ceros y guarda en `docker-algorithm-scores.csv`. TimeEval aplica `MinMaxScaler` y escribe `anomaly_scores.ts`. | **Sí, en la celda frontera de lote:** si un lote termina en `1` (`j = idx - 1`), esa celda solo queda a `1` si el lote `i + 1` marca `idx` y se fusionan (**`70` pasos**). `MinMaxScaler` sobre `{0, 1}` con ceros iniciales garantizados (`t < 750`) es la identidad (**`0` pasos**). |

*(Nota de implementación: en [`errors.py#L239`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L239), `self.y_test` corta `data[0, start_idx:end_idx]` sin sumar `window_size = 250`, quedando desplazado 250 pasos hacia el pasado respecto a `e_s`; no añade fuga al futuro. En la cola final, porque `n_windows = ceil(L / 70)` en vez de `(L - 2100) // 70` como en [`khundman/telemanom/errors.py#L40-L42`](https://github.com/khundman/telemanom/blob/2e6c5b6c3558e7835601519b7bdef37c649bdbdc/telemanom/errors.py#L40-L42), las últimas ~30 iteraciones encogen la ventana hasta el final `L` y reevalúan siempre `[L-70, L-1]`, manteniendo el horizonte acotado a `≤ 69` pasos).*

---

## Parámetros reales usados en ESA-ADB (frente a `khundman/telemanom`)

Los experimentos oficiales se definen en [`mission1_experiments.py#L75-L76`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/mission1_experiments.py#L75-L76) y [`mission2_experiments.py#L74-L75`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/mission2_experiments.py#L74-L75); los parámetros no fijados allí heredan los valores de [`timeeval_experiments/algorithms/telemanom_esa.py#L9-L132`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval_experiments/algorithms/telemanom_esa.py#L9-L132) y [`TimeEval-algorithms/telemanom_esa/algorithm.py#L21-L48`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/algorithm.py#L21-L48).

| Parámetro | `khundman/telemanom` (`config.yaml`) | `ESA-ADB` (`mission1/2_experiments.py`) | Origen en `ESA-ADB` |
| --- | --- | --- | --- |
| `batch_size` | `70` | **`70`** | Defecto en `algorithm.py#L23` y `telemanom_esa.py#L11` |
| `smoothing_window_size` (`window_size` orig.) | `30` | **`30`** | Defecto en `algorithm.py#L24` y `telemanom_esa.py#L92` |
| `smoothing_perc` | `0.05` | **`0.05`** | Defecto en `algorithm.py#L25` y `telemanom_esa.py#L86` |
| `error_buffer` | `100` | **`100`** | Defecto en `algorithm.py#L26` y `telemanom_esa.py#L41` |
| `window_size` (`l_s` orig.) | `250` | **`250`** | Defecto en `algorithm.py#L38` y `telemanom_esa.py#L111` |
| `prediction_window_size` (`n_predictions` orig.) | `10` | **`10`** | Defecto en `algorithm.py#L39` y `telemanom_esa.py#L72` |
| `p` (umbral de poda) | `0.13` | **`0.13`** | Defecto en `algorithm.py#L40` y `telemanom_esa.py#L60` |
| `threshold_scores` | *(siempre umbraliza)* | **`1` (`True`)** | Explícito en `mission1_experiments.py#L75-L76` y `mission2_experiments.py#L74-L75` |
| `min_error_value` | `0.05` (fijo en `errors.py#L334`) | **`0`** en `mission*_experiments.py`; ver nota **`0.05/7`** en `reevaluate.py` | `mission1_experiments.py#L75-L76`; línea comentada [`scripts/reevaluate.py#L397`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L397) (`TelemanomThresholding(min_error_value=0.05/7)`) |
| `epochs` / `early_stopping_patience` | `35` / `10` | **`1000` / `20`** | Explícito en `mission1_experiments.py#L75-L76` y `mission2_experiments.py#L74-L75` |
| `layers` | `[80, 80]` | **`[80, 80]`** (light), **`[134, 134]`** (M1 full), **`[147, 147]`** (M2 full) | Explícito en `mission1_experiments.py#L75-L76` y `mission2_experiments.py#L74-L75` |
| Paso temporal del remuestreo | *(N/A)* | **`30 s`** (M1) / **`18 s`** (M2) | [`Mission1_semisupervised_prep_from_raw.py#L59`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py#L59), [`Mission2_semiunsupervised_prep_from_raw.py#L59`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission2_semiunsupervised_prep_from_raw.py#L59) |

*(Aunque [`timeeval_experiments/param-config.json#L223-L228`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval_experiments/param-config.json#L223-L228) lista `p: 0.17` para el `Telemanom` genérico de TimeEval, ni `mission1_experiments.py` ni `mission2_experiments.py` cargan ese fichero).*

---

## Peor retraso posible (acotado vs. no acotado)

### Parte acotada (en el detector binario)

Con `batch_size = 70`, `smoothing_window_size = 30`, `window_size = 250` y paso `Δt = 30 s` (Mission 1):

1. **Primera ventana (`window_num == 0`, celdas `j ∈ [500, 2099]`, es decir `t ∈ [750, 2349]`):**
   - La ventana termina en `j_fin = smoothing_window_size × batch_size - 1 = 30 × 70 - 1 = 2099`.
   - La primera celda marcable es `j_min = 2 × window_size = 500`.
   - **Peor retraso absoluto:** `2099 - 500 = 1599 pasos` → `1599 × 30 s = 47.970 s = 799,5 min = 13 h 19 min 30 s`.
   - *(En Mission 2 a `18 s/paso`: `1599 × 18 s = 28.782 s = 7 h 59 min 42 s`).*
2. **Régimen estacionario (`window_num ≥ 1`, `j ≥ 2100`, es decir `t ≥ 2350`):**
   - Cada ventana `i` emite solo su último lote `[idx - 70, idx - 1]` usando datos hasta `idx - 1`:
     - Peor retraso por lote + `find_epsilon` + `-error_buffer` + `prune_anoms`: `batch_size - 1 = 70 - 1 = 69 pasos` → `69 × 30 s = 2.070 s = 34 min 30 s` *(M2: `20 min 42 s`)*.
   - Por el *slice* semiabierto `thresholded_scores[start_idx:end_idx] = 1` ([`detector.py#L215`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/detector.py#L215) y [`thresholding.py#L891`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L891)), la celda frontera `j = idx - 1` depende de que el lote `i + 1` (que cierra en `idx + 69`) marque `idx`:
     - **Peor retraso en régimen estacionario:** `(idx + 69) - (idx - 1) = 70 pasos` → `70 × 30 s = 2.100 s = 35 min 0 s` *(M2: `21 min 0 s`)*.

### Parte no acotada (o dependiente de toda la serie)

- **Dentro de la umbralización y poda binarias (`threshold_scores=True`):** **ninguna**. Ni `find_epsilon` ni `prune_anoms` miran fuera de `[prior_idx, idx)`. `Experiment.scale_scores` (`MinMaxScaler`) sobre `{0, 1}` no introduce fuga porque `t < 750` garantiza al menos un `0` en cada canal (si el canal tiene algún `1`, `min=0, max=1`).
- **Fuera de la umbralización binaria (a vigilar):**
  - `bfill()` en el preprocesado ([`Mission1_semisupervised_prep_from_raw.py#L184-L185`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py#L184-L185)) rellena cualquier hueco inicial de un canal con su primera muestra futura (no acotado a priori, solo en el arranque del canal).
  - Si se usaran los scores continuos (`-no-threshold.csv` o `threshold_scores=False`), `MinMaxScaler` sí dependería del mínimo y máximo global de todo el test (no acotado).

---

## Propuesta de datado causal a partir del CSV publicado (sin implementar)

**Se puede datar de forma causal cuándo habría podido emitirse cada `1`, pero NO se puede reconstruir el instante exacto del pico original `e_s >= epsilon`.**

1. **Qué se pierde de forma irreversible:** el CSV binario funde en una misma racha de `1`s el pico real, el margen `-error_buffer` hacia atrás (hasta 69 pasos dentro del lote) y `+error_buffer` hacia delante (hasta 100 pasos), y omite las secuencias podadas. No es posible "deshacer" el margen para recuperar el instante exacto del cruce de `epsilon`.
2. **Cómo datar causalmente cada aviso (cota exacta por rejilla de lotes):**
   - Si se confirma que el CSV proviene de `TimeEval-algorithms/telemanom_esa` (desplazamiento inicial `offset = 250`):
     - Para `t ∈ [750, 2349]`: `t_conocido(t) = 2349` (fin de la ventana 0).
     - Para `t ≥ 2350`: redondear `t` al cierre de su lote de 70 celdas: `t_lote(t) = min(N - 1, 2349 + 70 × (⌊(t - 2350) / 70⌋ + 1))`. Si `t` es justo el último índice de un lote (`(t - 2350) mod 70 == 69`), sumar `70` más por el *slice* semiabierto (capado en `N - 1`).
   - Si proviene de `scripts/reevaluate.py` + `TelemanomThresholding` (`offset = 0`, ventana 0 en `[500, 2099]`): misma fórmula sustituyendo `2349`/`2350` por `2099`/`2100`.
   - **Cota conservadora agnóstica a la ruta (válida para ambas rejillas sin asumir `offset`):** para cualquier episodio que comience en `t_0`, asignar como instante de conocimiento `t_conocido = max(t_0, 2349)` si `t_0 < 2350`, y `t_conocido = min(N - 1, t_0 + 70)` si `t_0 ≥ 2350` (`+35 min` en Mission 1). Al desplazar el inicio del aviso (o cada celda `1`) a `t_conocido`, ninguna decisión posterior (memoria del operador o evaluación de reacción) usa información del futuro.

---

## Qué es leído vs. deducido, y qué no se ha podido confirmar

- **Leído directamente en el código:** toda la tabla de recorrido, líneas citadas, parámetros de `mission1_experiments.py`, `mission2_experiments.py`, `algorithm.py`, `telemanom_esa.py`, `errors.py`, `detector.py`, `modeling.py`, `generators.py`, `thresholding.py`, `reevaluate.py` y `experiments.py`.
- **Deducido por análisis del código:** los límites exactos de retraso (`1599`, `69` y `70` pasos), el recorte efectivo de `-error_buffer` al límite del lote en `window_num ≥ 1`, la neutralidad de `MinMaxScaler` sobre `{0, 1}` con prefijo nulo, y las fórmulas de datado causal.
- **No confirmado (requiere comprobar artefactos o paper fuera del código leído):**
  1. **Ruta exacta que generó los CSV publicados de `Telemanom-ESA-Pruned`** (no se han descargado ni abierto los ZIP de SharePoint en [`results/README.md`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/results/README.md) porque son datos de test): el repositorio contiene `mission*_experiments.py` con `min_error_value: 0` y una línea comentada en `scripts/reevaluate.py#L397` con `TelemanomThresholding(min_error_value=0.05/7)`. Sin inspeccionar `hyper_params.json` del paquete publicado (o confirmar con el paper DMLR), no podemos asegurar cuál de las dos rutas produjo el CSV final ni si `offset` es `250` o `0`. Ambas comparten exactamente la misma lógica de ventanas, lotes, margen y poda.
  2. **Si existe algún posprocesado adicional fuera del repositorio `kplabs-pl/ESA-ADB`** bajo el nombre `Telemanom-ESA-Pruned` (por ejemplo, fusión global de alarmas o filtrado adicional sobre toda la serie): en el código del repositorio no aparece ninguno.
  3. **Si algún canal de Mission 1 o Mission 2 tiene huecos iniciales afectados por `bfill()`** en el test: depende de los timestamps reales de los datos crudos, no inspeccionados aquí.
