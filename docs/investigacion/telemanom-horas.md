# Cuándo se puede conocer de verdad cada `1` de Telemanom-ESA

- **Repositorios leídos (commits fijados):**
  - `kplabs-pl/ESA-ADB` @ [`c0b6b7273e3700c22a2fc02187bf2ae293e7027d`](https://github.com/kplabs-pl/ESA-ADB/tree/c0b6b7273e3700c22a2fc02187bf2ae293e7027d)
  - `khundman/telemanom` @ [`2e6c5b6c3558e7835601519b7bdef37c649bdbdc`](https://github.com/khundman/telemanom/tree/2e6c5b6c3558e7835601519b7bdef37c649bdbdc)
- **Paso temporal de referencia:** `30 s` por celda en Mission 1 (en Mission 2 el remuestreo oficial es de `18 s`, ver nota en parámetros).

## Respuesta corta

**Sí: usar las marcas `0/1` publicadas de Telemanom-ESA (y Telemanom-ESA-Pruned) tal cual es mirar el futuro**, aunque **menos de lo que sugería `70 + 100` en régimen estacionario** y **mucho más en el primer bloque del test**:

1. **En régimen estacionario** (pasadas las primeras `2.350` celdas = `19 h 35 min` en Mission 1), cada celda `t` pertenece a un lote fijo de `batch_size = 70` pasos (`35 min`). El umbral dinámico `epsilon`, el margen retrospectivo `-error_buffer` (`-100` pasos) y la poda (`prune_anoms`) operan dentro de la ventana deslizante que cierra al final de ese lote, y el filtro de lote recorta `-error_buffer` para que **no invada lotes anteriores**. En la ruta 1 (`TimeEval-algorithms/telemanom_esa`), el retraso queda acotado a **69 pasos (`34 min 30 s`)**, salvo en la última celda de cada lote y en `t = N - 71` al final de la serie, donde el *slice* semiabierto (`start_idx:end_idx`) hace depender su `1` de la celda siguiente: **70 pasos (`35 min 0 s`)**.
2. **En la primera ventana (`window_num == 0`)**, las celdas `j ∈ [500, 2099]` (`t ∈ [750, 2349]`) se deciden todas de golpe al llegar `j = 2099` (`t = 2349`), con un retraso máximo de **1.599 pasos (`13 h 19 min 30 s`)**.
3. **Al final de la serie en la ruta 2 (`scripts/reevaluate.py` + `TelemanomThresholding`)**, un fallo en el código oficial al no reiniciar `self.i_anom` entre canales permite que el retraso supere `70` pasos cuando `N mod 70 ≠ 0`, llegando hasta **139 pasos** en el peor caso (`91` pasos en Mission 1) dentro de `[N - 140, N - 71]`. Por eso el datado causal implementado descarta `t < 2.350` y `t ≥ N - 140`, y retrasa el resto `+70` pasos.
4. **Ni el umbral ni la poda miran la serie entera:** ambos trabajan estrictamente sobre la ventana local de `30 × 70 = 2.100` pasos (`17 h 30 min`).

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
| 7. Poda (`prune_anoms`) | [`errors.py#L357-L364`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L357-L364), [`L375-L427`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L375-L427) | Compara el máximo de cada secuencia `E_seq` de la ventana con la siguiente y con `non_anom_max` (máximo fuera de `errors_all.i_anom` pasadas y `i_anom` actuales **dentro de esa ventana**). Descarta si la caída relativa es `< p` (`0.13`). | **Sí, dentro de la misma ventana** en Ruta 1 (`0..1599` en `i = 0`, `0..69` en `i ≥ 1`). En Ruta 2 multicanal, `errors_all.i_anom` no se reinicia entre canales y en la cola final puede incluir datos de hasta **`N - 1`** (ver sección específica). |
| 8. Agrupación y archivo final | [`errors.py#L147-L151`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L147-L151); [`detector.py#L212-L221`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/detector.py#L212-L221); [`experiments.py#L68-L85`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/core/experiments.py#L68-L85), [`L124-L126`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/core/experiments.py#L124-L126) | Agrupa `self.i_anom` en rangos cerrados `(g[0], g[-1])` (`g[0] != g[-1]`), pero al escribir aplica **slice semiabierto** `thresholded_scores[start_idx:end_idx] = 1` (deja `end_idx` a `0`), antepone `250` ceros y guarda en `docker-algorithm-scores.csv`. TimeEval aplica `MinMaxScaler` y escribe `anomaly_scores.ts`. | **Sí, en la celda frontera de lote y en `t = N - 71`:** si una secuencia acaba en `j = idx - 1`, solo queda a `1` si el lote `i + 1` marca `idx` (**`70` pasos**); igualmente, en la cola, `t = N - 71` depende de que las ventanas finales marquen `N - 70` (**`70` pasos**). `MinMaxScaler` sobre `{0, 1}` con ceros iniciales garantizados (`t < 750`) es la identidad (**`0` pasos**). |

*(Nota de implementación: en [`errors.py#L239`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L239), `self.y_test` corta `data[0, start_idx:end_idx]` sin sumar `window_size = 250`, quedando desplazado 250 pasos hacia el pasado respecto a `e_s`; no añade fuga al futuro. En la cola final, porque `n_windows = ceil(L / 70)` en vez de `(L - 2100) // 70` como en [`khundman/telemanom/errors.py#L40-L42`](https://github.com/khundman/telemanom/blob/2e6c5b6c3558e7835601519b7bdef37c649bdbdc/telemanom/errors.py#L40-L42), las últimas ~30 iteraciones encogen la ventana hasta el final `L` y reevalúan siempre `[L - 70, L - 1]`. Para esas celdas el horizonte es `≤ 69` pasos, pero por el slice semiabierto la celda anterior `L - 71` —es decir `t = N - 71`, aunque no sea fin de lote si `L mod 70 ≠ 0`— puede depender de `L - 70` y alcanzar exactamente **`70` pasos** en Ruta 1; además, en Ruta 2 multicanal este solape de cola dispara el fallo descrito abajo.)*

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
2. **Régimen estacionario (`window_num ≥ 1`, `j ≥ 2100`, es decir `t ≥ 2350`) en Ruta 1 (`telemanom_esa`) y Ruta 2 monocanal:**
   - Cada ventana `i` emite solo su último lote `[idx - 70, idx - 1]` usando datos hasta `idx - 1`:
     - Peor retraso por lote + `find_epsilon` + `-error_buffer` + `prune_anoms`: `batch_size - 1 = 70 - 1 = 69 pasos` → `69 × 30 s = 2.070 s = 34 min 30 s` *(M2: `20 min 42 s`)*.
   - Por el *slice* semiabierto `thresholded_scores[start_idx:end_idx] = 1` ([`detector.py#L215`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/detector.py#L215) y [`thresholding.py#L891`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L891)), la celda frontera `j = idx - 1` depende de que el lote `i + 1` (que cierra en `idx + 69`) marque `idx`, y al final de la serie `t = N - 71` depende de que las ventanas de cola marquen `N - 70` (usando hasta `N - 1`):
     - **Peor retraso en Ruta 1 (y Ruta 2 monocanal):** **`70 pasos`** → `70 × 30 s = 2.100 s = 35 min 0 s` *(M2: `21 min 0 s`)*.
3. **Cola final en Ruta 2 multicanal (`scripts/reevaluate.py` + `TelemanomThresholding`):**
   - Cuando `r = N mod 70 ≠ 0`, el fallo descrito en la sección siguiente eleva el retraso de las celdas `t ∈ [N - r - 71, N - 71]` hasta **`70 + r` pasos** (máximo **139 pasos** = `69 min 30 s` en M1 / `41 min 42 s` en M2). Para `t ∈ [2350, N - 140)`, la cota de **70 pasos** sigue siendo válida en ambas rutas.

### Parte no acotada (o dependiente de toda la serie)

- **Dentro de la umbralización y poda binarias (`threshold_scores=True`):** **ninguna**. Ni `find_epsilon` ni `prune_anoms` miran fuera de `[prior_idx, idx)`. `Experiment.scale_scores` (`MinMaxScaler`) sobre `{0, 1}` no introduce fuga porque `t < 750` garantiza al menos un `0` en cada canal (si el canal tiene algún `1`, `min=0, max=1`).
- **Fuera de la umbralización binaria (a vigilar):**
  - `bfill()` en el preprocesado ([`Mission1_semisupervised_prep_from_raw.py#L184-L185`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py#L184-L185)) rellena cualquier hueco inicial de un canal con su primera muestra futura (no acotado a priori, solo en el arranque del canal).
  - Si se usaran los scores continuos (`-no-threshold.csv` o `threshold_scores=False`), `MinMaxScaler` sí dependería del mínimo y máximo global de todo el test (no acotado).

---

## Fallo en la ruta 2 (`scripts/reevaluate.py` + `TelemanomThresholding`)

Al revisar el código oficial del commit fijado para comprobar que `2.350` y `+70` fueran cotas seguras en las dos rutas, apareció un fallo en la ruta 2 que rompe la cota de `70` pasos al final de la serie cuando hay varios canales y `N mod 70 ≠ 0`:

- **Variable que no se reinicia:** `TelemanomThresholding.__init__` inicializa `self.i_anom = np.array([])` (junto con `self.E_seq` y `self.anom_scores`) una única vez en [`timeeval/metrics/thresholding.py#L820-L822`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L820-L822), pero `find_threshold` ([`thresholding.py#L830-L893`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L830-L893)) nunca la vacía antes de procesar el canal. Sin embargo, [`scripts/reevaluate.py#L204-L206`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L204-L206) llama a `self.threshold.find_threshold(...)` en bucle sobre todos los canales reutilizando la misma instancia creada en [`scripts/reevaluate.py#L397`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L397). *(En la ruta 1 esto no sucede porque [`Errors.process_batches`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L110-L112) sí reinicia `self.i_anom = np.array([])` al empezar cada canal.)*
- **Precisión importante:** en el commit fijado (`c0b6b7273e3700c22a2fc02187bf2ae293e7027d`), la línea que instancia `TelemanomThresholding` en [`scripts/reevaluate.py#L397`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L397) está comentada y [`L399`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L399) deja `threshold = None`. No afirmamos que los resultados publicados estén afectados: sin abrir los artefactos de test, no sabemos si esa ruta se llegó a activar.
- **Efecto más visible (copia de marcas entre canales):** al construir `self.E_seq` a partir de todo `self.i_anom` acumulado ([`thresholding.py#L882-L891`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L882-L891)), `find_threshold` devuelve para cada canal también las marcas de todos los canales anteriores. Esta copia no cambia el aviso global (OR entre canales), pero sí altera cualquier métrica por canal. Ejemplo mínimo reproducible:

  ```python
  import numpy as np
  from timeeval.metrics import TelemanomThresholding

  n = 3000
  y_true = np.zeros(n)
  ch0_pred = np.zeros(n)
  ch0_pred[2500] = 50.0  # un pico en el canal 0
  ch1_pred = np.zeros(n)  # canal 1 completamente tranquilo

  shared = TelemanomThresholding(min_error_value=0.05 / 7)
  s0 = shared.find_threshold(y_true, ch0_pred)
  s1 = shared.find_threshold(y_true, ch1_pred)
  # Instancia compartida: 209 y 209 celdas marcadas

  f0 = TelemanomThresholding(min_error_value=0.05 / 7).find_threshold(y_true, ch0_pred)
  f1 = TelemanomThresholding(min_error_value=0.05 / 7).find_threshold(y_true, ch1_pred)
  # Instancia nueva por canal: 209 y 0 celdas marcadas
  ```
- **Cómo produce una fuga mayor de 70 pasos:** sea `r = N mod 70` con `1 ≤ r ≤ 69`. La última ventana completa `i*` cierra en `idx = N - r` y emite `[N - r - 70, N - r - 1]`. Las ventanas de cola (`i > i*`, recortadas a `N` mientras `len(e_s) ≥ 100`) usan datos hasta `N - 1` y emiten `[N - 70, N - 1]`, solapándose con `i*` en `[N - 70, N - r - 1]` (`70 - r ≥ 1` celdas). Cuando el canal 0 termina, sus índices de cola quedan en `self.i_anom`. Al procesar el canal 1, `compare_to_epsilon(self)` ([`thresholding.py#L698-L704`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L698-L704)) resta `errors_all.i_anom` al calcular `non_anom_max`: eso altera la poda `prune_anoms` en la ventana `i*` del canal 1 para `t = N - r - 70` (retraso `69 + r`) y, por el *slice* semiabierto en [`thresholding.py#L882-L891`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L882-L891), puede cambiar también `t = N - r - 71` (retraso `70 + r`, hasta **139 pasos**). Como `(N - r - 71) + 70 = N - r - 1 < N - 1`, un retraso de `+70` sin recorte extra en la cola no descartaría esas celdas.
- **Ejemplo numérico verificado (`N = 5.039`, `r = 69`, 2 canales):**
  - La ventana `i* = 41` cubre `[2.870, 4.969]` y emite `[4.900, 4.969]`; la ventana de cola `i = 42` cubre `[2.940, 5.038]` y emite `[4.969, 5.038]` (solape en `{4.969}`).
  - Con el canal 0 plano (`y_true = 0`, `y_pred = 0,01`) y el canal 1 con un pico en `4.801` (cuyo margen `+100` alcanza `4.901`) más un valor en `4.969` con `e_s[4969] = 0,95 × e_s[4900] < epsilon`, cambiar **únicamente `y_pred_0[5038]`** de `0,01` a `500,0` hace que el canal 0 deje `4.969` en `self.i_anom`, excluyéndolo de `non_anom_max` en la ventana 41 del canal 1.
  - Resultado: el OR de ambos canales cambia de `0` a `1` en `t = 4.900` (retraso real **`138` pasos**) y, al fusionarse con la racha de la ventana 40 en `4.899`, también en `t = 4.899` (retraso real **`139` pasos**). Con un simple `+70`, `4.899` se fecharía en `4.969 < 5.038` (**69 pasos en el futuro**).
- **Caso de Mission 1 (`N = 7.364.161`, `step = 30 s`, 6 canales en light / 58 en full):**
  - `7.364.161 = 105.202 × 70 + 21` (`r = 21`). La ventana `i* = 105.172` cierra en `7.364.140` y emite `[7.364.070, 7.364.139]`; la cola emite `[7.364.091, 7.364.160]` (solape de 49 celdas).
  - Así, `t = 7.364.070` puede depender de `7.364.160` (**90 pasos** = `45 min 0 s`) y `t = 7.364.069` puede depender de `7.364.160` (**91 pasos** = `45 min 30 s`). Con `+70`, `7.364.069` caería en `7.364.139 < 7.364.160`, **21 pasos (`10 min 30 s`) antes de conocerse**.
- **Alcance exacto:** la fuga queda confinada a `[N - r - 71, N - 71] ⊆ [N - 140, N - 71]` (comprobado simbólicamente con múltiples canales para todos los restos `r = 0..69`). Para todo `t ∈ [2.350, N - 140)`, la cota de `+70` pasos sí es segura en ambas rutas.

---

## Datado causal implementado en `read_scores`

**Se puede datar de forma causal cuándo habría podido emitirse cada `1`, pero NO se puede reconstruir el instante exacto del pico original `e_s >= epsilon`.**

1. **Qué se pierde de forma irreversible:** el CSV binario funde en una misma racha de `1`s el pico real, el margen `-error_buffer` hacia atrás (hasta 69 pasos dentro del lote) y `+error_buffer` hacia delante (hasta 100 pasos), y omite las secuencias podadas. No es posible «deshacer» el margen para recuperar el instante exacto del cruce de `epsilon`.
2. **Qué hace `read_scores` (`src/esa_audit/telemanom.py`):**
   - Usa tres constantes en número de pasos (independientes de `step`, por lo que valen tanto para `30 s` en Mission 1 como para `18 s` en Mission 2):
     - `INITIAL_DISCARD_STEPS = 2_350`: descarta las celdas con índice `t < 2.350` (primera ventana, `250 + 30 × 70`).
     - `FINAL_DISCARD_STEPS = 140`: descarta las celdas con índice `t ≥ N - 140` (`2 × 70`: las últimas `70` saldrían del periodo tras sumar el retraso, y las `70` anteriores `[N - 140, N - 71]` quedan expuestas al fallo multicanal de la ruta 2 cuando `N mod 70 ≠ 0`).
     - `CAUSAL_DELAY_STEPS = 70`: desplaza cada celda conservada de `t` a `t + 70`, devolviendo tramos cerrados `[start + (t_ini + 70) · step, start + (t_fin + 71) · step - 1 µs]`.
   - Si la serie tiene `N ≤ 2.490` filas (sin celdas válidas), devuelve una tabla vacía con las columnas `start` y `end` y el mismo tipo `datetime64` que en el caso no vacío.
   - Esta regla es **segura en las dos rutas posibles** sin tener que suponer si el CSV publicado salió de `telemanom_esa` o de `scripts/reevaluate.py`.
3. **Nota sobre la cota exacta por rejilla de lotes (referencia teórica):**
   - En la ruta 1 (`offset = 250`) o en la ruta 2 monocanal (`offset = 0`), la rejilla de lotes da `t_lote(t) = min(N - 1, 2349 + 70 × (⌊(t - 2350) / 70⌋ + 1))` (o con `2099`/`2100` si `offset = 0`), sumando `+70` (capado en `N - 1`) tanto si `t` es la última celda de un lote (`(t - 2350) mod 70 == 69`) como si **`t = N - 71`** cuando `L mod 70 ≠ 0`, porque las ventanas de cola pueden marcar `N - 70` usando datos hasta `N - 1` y activar `N - 71` vía el *slice* semiabierto.
   - Una versión anterior de este documento daba `+70` (sin recorte final en `N - 140`) por válida para ambas rutas y omitía el caso `t = N - 71` en la fórmula por lotes; queda corregido aquí y en `read_scores`.

### Coste del datado causal (Mission 1 y Mission 2)

| Concepto | Pasos | Mission 1 (`30 s/paso`) | Mission 2 (`18 s/paso`) |
| --- | ---: | ---: | ---: |
| Descarte al principio (`t < 2.350`) | `2.350` | `19 h 35 min 0 s` (`19,58 h`) | `11 h 45 min 0 s` (`11,75 h`) |
| Descarte al final (`t ≥ N - 140`) | `140` | `1 h 10 min 0 s` (`1,17 h`) | `0 h 42 min 0 s` (`0,70 h`) |
| **Total de celdas de entrada descartadas** | **`2.490`** | **`20 h 45 min 0 s` (`20,75 h`)** | **`12 h 27 min 0 s` (`12,45 h`)** |
| **Retraso añadido a cada aviso (`t → t + 70`)** | **`+70`** | **`+35 min 0 s` (`+0,58 h`)** | **`+21 min 0 s` (`+0,35 h`)** |

- **En el reloj de salida de la evaluación:** los avisos llegan **hasta 35 min más tarde** de lo que marca el archivo en Mission 1 (`21 min` en Mission 2); no puede haber ningún aviso emitido en las primeras `20 h 10 min` (`2.420` pasos) ni en los últimos `35 min` (`70` pasos, pues `N - 141` se fecha en `N - 71`) en Mission 1, y en las primeras `12 h 06 min` ni en los últimos `21 min` en Mission 2.
- En Mission 1 (`7.364.161` filas en 7 años de test), las `2.490` celdas de entrada descartadas suponen `2.490 / 7.364.161 = 0,034 %` del periodo.

---

## Qué es leído vs. deducido, y qué no se ha podido confirmar

- **Leído directamente en el código:** toda la tabla de recorrido, líneas citadas, parámetros de `mission1_experiments.py`, `mission2_experiments.py`, `algorithm.py`, `telemanom_esa.py`, `errors.py`, `detector.py`, `modeling.py`, `generators.py`, `thresholding.py`, `reevaluate.py` y `experiments.py`, incluido que `TelemanomThresholding` no reinicia `self.i_anom` en `find_threshold` mientras `scripts/reevaluate.py` reutiliza la instancia entre canales.
- **Deducido por análisis y comprobado en código sintético:** los límites exactos de retraso (`1.599`, `69`, `70` y hasta `139` pasos en Ruta 2 multicanal), el recorte efectivo de `-error_buffer` al límite del lote en `window_num ≥ 1`, el caso `t = N - 71` por el solape de las ventanas de cola con el *slice* semiabierto, la neutralidad de `MinMaxScaler` sobre `{0, 1}` con prefijo nulo, y la validez de descartar `t < 2.350` y `t ≥ N - 140` con desplazamiento `+70` en ambas rutas.
- **No confirmado (requiere comprobar artefactos o paper fuera del código leído):**
  1. **Ruta exacta que generó los CSV publicados de `Telemanom-ESA-Pruned`** (no se han descargado ni abierto los ZIP de SharePoint en [`results/README.md`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/results/README.md) porque son datos de test): el repositorio contiene `mission*_experiments.py` con `min_error_value: 0` y una línea comentada en `scripts/reevaluate.py#L397` con `TelemanomThresholding(min_error_value=0.05/7)`. Sin inspeccionar los artefactos publicados no podemos asegurar qué ruta los generó; la regla implementada en `read_scores` cubre ambas.
  2. **Si existe algún posprocesado adicional fuera del repositorio `kplabs-pl/ESA-ADB`** bajo el nombre `Telemanom-ESA-Pruned` (por ejemplo, fusión global de alarmas o filtrado adicional sobre toda la serie): en el código del repositorio no aparece ninguno.
  3. **Si algún canal de Mission 1 o Mission 2 tiene huecos iniciales afectados por `bfill()`** en el test: depende de los timestamps reales de los datos crudos, no inspeccionados aquí.

---

## Borrador para avisar a los autores de `kplabs-pl/ESA-ADB` (sin abrir issue)

*(No se ha abierto ninguna issue en el repositorio oficial; el usuario decidirá si enviarla.)*

> **Title:** `TelemanomThresholding.find_threshold` does not reset `self.i_anom` across channels in `scripts/reevaluate.py`
>
> **Body:**
>
> While reviewing `TelemanomThresholding` at commit `c0b6b7273e3700c22a2fc02187bf2ae293e7027d`, I noticed a stateful bug when the same instance is reused across channels:
>
> - `TelemanomThresholding.__init__` initializes `self.i_anom = np.array([])`, `self.E_seq = []`, and `self.anom_scores = []` ([`timeeval/metrics/thresholding.py#L820-L822`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L820-L822)), but `find_threshold` ([`thresholding.py#L830-L893`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L830-L893)) never resets them.
> - `scripts/reevaluate.py` reuses one `TelemanomThresholding` instance in a loop over all channels ([`scripts/reevaluate.py#L204-L206`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L204-L206), [`L397`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L397)). Note that line 397 is commented out and `threshold = None` at [`L399`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/scripts/reevaluate.py#L399) in this commit, so I am not claiming published results are affected—this only triggers if `TelemanomThresholding` is enabled or reused across channels.
>
> **Effects:**
> 1. **Cross-channel alarm copying (per-channel metrics):** `find_threshold` builds `self.E_seq` from the accumulated `self.i_anom` ([`thresholding.py#L882-L891`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L882-L891)), so every channel receives all detections from earlier channels. That leaves the global channel-OR unchanged, but alters any per-channel metric:
>
>    ```python
>    import numpy as np
>    from timeeval.metrics import TelemanomThresholding
>
>    n = 3000
>    y_true = np.zeros(n)
>    ch0_pred = np.zeros(n)
>    ch0_pred[2500] = 50.0  # spike on channel 0
>    ch1_pred = np.zeros(n)  # quiet channel 1
>
>    shared = TelemanomThresholding(min_error_value=0.05 / 7)
>    s0 = shared.find_threshold(y_true, ch0_pred)
>    s1 = shared.find_threshold(y_true, ch1_pred)
>    print(int(s0.sum()), int(s1.sum()))  # 209 209
>
>    f0 = TelemanomThresholding(min_error_value=0.05 / 7).find_threshold(y_true, ch0_pred)
>    f1 = TelemanomThresholding(min_error_value=0.05 / 7).find_threshold(y_true, ch1_pred)
>    print(int(f0.sum()), int(f1.sum()))  # 209 0
>    ```
>
> 2. **Cross-channel `non_anom_max` and tail future leakage:** `ErrorWindow.compare_to_epsilon` subtracts `errors_all.i_anom` when computing `non_anom_max` ([`thresholding.py#L698-L704`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/thresholding.py#L698-L704)). Whenever `len(y_true) % batch_size != 0`, tail windows (`[N - 70, N - 1]`) overlap the last full window (`idx = N - (N % 70)`), so channel 0's tail detections can change channel 1's pruning decision up to `70 + (N % 70)` steps earlier (up to 139 steps, vs. 70 with a fresh instance per channel).
>
> **Suggested fix:** Reset `self.i_anom = np.array([])`, `self.E_seq = []`, and `self.anom_scores = []` at the start of `TelemanomThresholding.find_threshold`, matching `Errors.process_batches` in [`TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L110-L112`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/TimeEval-algorithms/telemanom_esa/telemanom/errors.py#L110-L112).
