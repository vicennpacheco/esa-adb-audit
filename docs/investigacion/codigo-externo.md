# Estudio de código externo: ESA-ADB, SMED y Telemanom-ESA-Pruned

Fecha: 2026-12-26  
Repositorios leídos (sin ejecutar código ni descargar el dataset):

- **`kplabs-pl/ESA-ADB`** (`ESA-ADB`), commit `c0b6b7273e3700c22a2fc02187bf2ae293e7027d`
- **`Alessandro-Lucchetti/esa-adb-benchmarking`** (`tsadbench`), commit `ba095353913465c9974c3999ad26fdb3ca93cef9`

En cada sección se separa **lo que dice el código** de **lo que inferimos**.

---

## 1. `kplabs-pl/ESA-ADB` (`c0b6b7273e3700c22a2fc02187bf2ae293e7027d`)

### 1.1 Métrica corrected event-wise (`precision`, `recall`, `F0.5`)

**Lo que dice el código:**

- **Entrada** (`timeeval/metrics/ESA_ADB_metrics.py:52-58`, `timeeval/core/experiments.py:114-120,154-155,336-353`):
  - `y_true`: `DataFrame` de `labels.csv` sin `"Channel"`, filtrado a `target_channels` y al rango temporal del test (`StartTime >= test_min`, `EndTime <= test_max`), con las 4 últimas columnas de `anomaly_types.csv` (`Category`, `Dimensionality`, `Locality`, `Length`).
  - `y_pred`: pares `(timestamp, is_anomaly)` binarios `0`/`1`. Si hay varios canales, `TimeEval` escala a `[0, 1]` por canal (`experiments.py:67-82`) y agrega con `y_scores.max(axis=1).astype(np.uint8)` (`experiments.py:154`, OR lógico).
- **Intervalos predichos** (`ESA_ADB_metrics.py:60-73`, `timeeval/metrics/utils.py:11-65`):
  - Si `full_range` es `None`, usa `(min(y_true.StartTime, y_pred_t), max(y_true.EndTime, y_pred_t))` y extiende el primer/último valor de `y_pred` hasta los extremos.
  - `convert_time_series_to_events` convierte cada racha de valores `> 0` en índices `[x, y)` en `P.closedopen(t[x], t[y])` (o `P.closed(t[x], t[y-1])` si toca el final).
- **TP, FN y redundancias** (`ESA_ADB_metrics.py:75-112`):
  - `filtered_y_true` aplica `select_labels` (para «solo anomalías», `{"Category": ["Anomaly"]}` en `mission1_experiments.py:33`).
  - Por cada `ID` único en `filtered_y_true`, une sus intervalos `P.closed(StartTime, EndTime)`. Si algún intervalo predicho interseca al menos uno, suma **1 TP** y marca esos intervalos predichos como emparejados; si ninguno interseca, suma **1 FN**.
- **FP y corrección TNR** (`ESA_ADB_metrics.py:114-161`, `mission1_experiments.py:31`):
  - `events_gt` se construye con **todas las filas de `y_true` sin filtrar** (`lines 114-117`).
  - Un intervalo predicho es **FP** solo si no fue emparejado **y** `(pred & events_gt).empty` (`lines 119-121`).
  - Precisión bruta: `precision = TP / (TP + FP)`. Si `precision > 0`, aplica la corrección de Sehili et al. (2023): `nominal_interval = P.closed(*full_range) - events_gt`, `false_positives_interval = nominal_interval & events_pred`, `tnr = 1 - false_positive_seconds / nominal_seconds`, `EW_precision = precision * tnr`.
  - `EW_recall = TP / (TP + FN)` y `EW_F_0.50 = (1.25 * EW_precision * EW_recall) / (0.25 * EW_precision + EW_recall)`.
- **Eventos raros y huecos en «solo anomalías»**: al usar el `y_true` completo para `events_gt`, cualquier fila de `labels.csv` con `Category != "Anomaly"` (eventos raros y, si aparecen, huecos) queda fuera de `TP`/`FN`, **no cuenta como FP** (`line 120`) y **se resta de `nominal_interval`** en TNR (`line 137`).

**Lo que inferimos:**

- Si los huecos figuran en `labels.csv` (como prevé el `else` para `AnnotationLabel.GAP` en `Mission1_semisupervised_prep_from_raw.py:111-112`), reciben el mismo trato que los raros; si no están en `labels.csv`, `ESAScores` los trata como tiempo nominal.
- Atención: `esa-adb-benchmarking` (`src/tsadbench/eval/orchestrator.py:65-72`, `src/tsadbench/io/misc.py:76-81`) prefiltra `gt_df` a `Category == "Anomaly"` antes de llamar a `ESAScores` sin `select_labels`, por lo que ahí los raros sí contarían como FP. Para la réplica oficial debemos seguir `ESA-ADB`.

### 1.2 GlobalSTD y preprocesado para Mission1 light (recall publicado 0,241 = 7/29)

**Lo que dice el código:**

- **GlobalSTD** (`TimeEval-algorithms/std/algorithm.py:14-138`, `timeeval_experiments/algorithms/std.py:9-47`, `mission1_experiments.py:24,45`):
  - Semi-supervisado y multivariante. En Mission1 light usa `subset_channels = ["channel_41", ..., "channel_46"]` y `tol` en `[3, 5]` (5σ es `tol=5`).
  - Lee datos en `np.float32` y etiquetas en `np.uint8` (`algorithm.py:64-67`). Filtra solo las columnas de `target_channels` ordenadas (`lines 37-49`), ignorando telecomandos.
  - Entrenamiento (`lines 100-103`): por cada canal `i`, `mean = np.mean(data[:, i][labels[:, i] == 0])` y `std = np.std(data[:, i][labels[:, i] == 0])` (`ddof=0`, `float32`; si `std == 0`, usa `1`). Al pedir `labels[:, i] == 0`, **excluye todos los puntos anotados** (anomalías=1, raros=2 y huecos=3 según `notebooks/data-prep/utils.py:4-9`).
  - Ejecución (`lines 121-122`): `(data > mean + tol * std) | (data < mean - tol * std)` en `uint8`; `TimeEval` combina canales con `max(axis=1)`.
- **Preprocesado** (`notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py`):
  - Cortes (`lines 27-32,117-121`): `84_months` entrena con `index <= 2007-01-01`; test con `index > 2007-01-01`.
  - Derivada de canales monótonos (`lines 97-99`): solo `channel_4..11`; **no afecta** a `channel_41..46` ni a los 58 canales objetivo (`12..76`).
  - Etiquetado previo al remuestreo (`lines 102-114`) y remuestreo 30 s ZOH (`lines 59,124-128`, `reindex(..., method="ffill")`).
  - **Restauración de muestras anotadas** (`lines 131-141`): si una cubeta de 30 s tuvo >1 muestra, la última era nominal (`0`) y alguna anterior era Anomalía (`1`) o Raro (`2`) —no hueco—, copia esa última muestra anotada en `timestamp + 30s`.
  - Telecomandos (`lines 69-70,143-168`, `utils.py:12-23`): `Priority >= 3`, codificados como pulsos 0-1 y remuestreados a 30 s.
  - Alineación (`lines 171-184`): `full_index` con inicio mínimo y fin máximo de canales y telecomandos (`find_full_time_range`), rellenando con `.ffill().bfill()`.

**Lo que inferimos:**

- Para reproducir `0,241` (7/29) importan: (1) corte `<=`/`> 2007-01-01`, (2) remuestreo 30 s ZOH + restauración en `timestamp + 30s`, (3) exclusión de `label != 0` en entrenamiento, y (4) `float32` con `ddof=0`. Los telecomandos no entran en GlobalSTD salvo un posible efecto marginal en los bordes de `full_index`.

---

## 2. `Alessandro-Lucchetti/esa-adb-benchmarking` (`ba095353913465c9974c3999ad26fdb3ca93cef9`)

### 2.1 Ejecutar entrenamiento y test por separado sin ver resultados de test

**Lo que dice el código:**

- `scripts/run.py` -> `run_smed` (`src/tsadbench/detectors/smed/core.py:185-332`) **siempre** llama a `eval_channel` (warm-up `<= test_period[0]` + evaluación `>= test_period[0]`, `lines 150-182`) y luego a `metrics_light` (`line 317`), escribiendo métricas del test en `config.json`.
- El núcleo numérico en `core.py` tiene tres piezas separables:
  1. `run_algorithm(values, slide_length, query_length, reference_length, threshold, dist_fn)` (`lines 25-68`): función pura sobre `float32` contiguo que devuelve `(labels, query_starts, distances)`.
  2. `warm_up(channel, config)` (`lines 71-133`): corre `run_algorithm` solo en `<= test_period[0]` y descarta ventanas que solapan `labels.csv` (`lines 124-130`).
  3. `eval_channel(channel, config)` (`lines 136-182`): calcula el umbral Tukey (`p_h + k * (p_h - p_l)`, `lines 165-168`) y ejecuta `run_algorithm` en test, devolviendo `(channel, timestamps, labels, distances, thresholds, warmup_time, eval_time)` **sin llamar a `metrics_light`**.

**Lo que inferimos:**

- Para validación temporal **dentro del entrenamiento**, llamaremos a `run_algorithm` directamente en cada pliegue (replicando el filtrado de `warm_up:113-130` y el umbral de `eval_channel:165-168`), sin leer datos de test.
- Para el **test** (una sola vez tras congelar el protocolo), llamaremos directamente a `eval_channel` (o `SMEDDetector.score`, `src/tsadbench/detectors/smed/detector.py:24-36`), evitando `metrics_light`.

### 2.2 Archivos escritos, columnas y campos de configuración

**Lo que dice el código:**

- **Archivos** (`core.py:214-224,260-273,308-323`, `src/tsadbench/io/misc.py:295-312`) en `smed/predictions/<run_name>/` (o `smed/experiments/<exp_id>/<run_name>/` si `experimental_mode=true`):
  - `labels/channel_NN.parquet`: `timestamp` (`datetime64[ns]`, `times[query_starts]`), `label` (`int8`, `0`/`1`).
  - `scores/channel_NN.parquet`: `timestamp`, `score` (`float32`), `threshold` (`float32`).
  - `labels/event.parquet` (creado por `build_predictions_event`): `StartTime`, `EndTime` (unión de intervalos activos entre canales).
  - `config.json`: parámetros, canales, tiempos y bloques de métricas.
- **Configuración** (`src/tsadbench/runner/config.py:19-63`, `configs/base/smed.yaml:1-12`, `data/metadata.json:1-37`):
  - `algo_name` (`"smed"`), `mission` (`"ESA-Mission1"` | `"ESA-Mission2"`), `channels_mode` (`"light"` | `"full"` | `"manual"` | `"dev"`), `signal_mode` (`"raw"` | `"resampled"`).
  - `phase` (`"1"`..`"5"`): duración de warm-up (`[3,10,21,42,84]` meses en M1; `[1,5,10,21]` en M2, donde `"5"` baja a `"4"`).
  - `warm_up_mode`: `"forward"` (desde inicio) o `"backward"` (hacia atrás desde `test_period[0]`).
  - `query_length` (`100`), `reference_length` (`750`, `>= query_length`), `slide_length` (`5`) en muestras.
  - `k` (`1.5`, multiplicador Tukey); `p` (`0.1`, percentil en porcentaje: 0,1 % y 99,9 %, igual a `p=0.001` del paper, `README.md:107-109`).
  - `plot` (`false`), `experimental_mode` (`false` todas las métricas; `true` solo event-wise), `exp_id`, `run_id`.

### 2.3 Versiones, conflictos, Windows, tiempo y memoria

**Lo que dice el código:**

- **Pines** (`pyproject.toml:10,18-32`, `setup/environment.yml:5`, `reproduce/Dockerfile:6`, `reproduce/requirements.txt:3-9`): `requires-python = ">=3.10"` (Conda/Docker fijan Python `3.10` / `3.10.21`), `numpy==2.2.6`, `pandas==2.3.3`, `pyarrow==23.0.0`, `numba==0.63.1`, `rocket-fft==0.3.1`.
  - **Conflicto directo** con `esa-audit` (`pyproject.toml:9-15`): nosotros usamos Python `>=3.12,<3.13`, `numpy>=2.5.5`, `pandas>=3.1.2`, `pyarrow>=27.0.0`. Requiere entorno aislado.
- **Windows**: `setup/setup_env.ps1:1-4` soporta Conda nativo y `docs/reproduce.md:45-64` documenta Docker Desktop + WSL2 + Git Bash (`memory=8GB` en `.wslconfig`, fuera de OneDrive). En `src/tsadbench/runner/workers.py:25-54`, `available_memory()` devuelve `None` en Windows nativo (solo lee `/proc/meminfo` y cgroups), así que hay que fijar `TSADBENCH_WORKERS` para evitar OOM. El cálculo MASS acumula en `float64` (`src/tsadbench/detectors/smed/distance.py:39-57`) para resultados idénticos entre SO.
- **Tiempo y memoria declarados** (`docs/reproduce.md:39-43,68-83`, `workers.py:42-46`, `smed-benchmark/README.md:9`): ~1 GB por canal full (reserva 1,5 GB/worker); en Docker con 8 GB, SMED full corre 4 procesos con pico de **5 GB**; toda la etapa `smed` (light fases 1-5 + full fase 5) tarda **13 min** en 8 núcleos / 8 GB (~30 min en 1 núcleo i9-14900 en `smed-benchmark`).

---

## 3. Predicciones publicadas de Telemanom-ESA-Pruned

**Comprobación de enlaces (solo cabeceras HTTP y `Range: bytes=0-0`, sin descargar):**

Los enlaces de `ESA-ADB/results/README.md:7-11` responden sin cuenta:

- **Lightweight subsets**: HTTP 200 (vista) / HTTP 206 (`&download=1`), `Telemanom-ESA-lightweight-subsets.zip`, `783.477.313` bytes (~747 MiB).
- **Full sets**: HTTP 200 (vista) / HTTP 206 (`&download=1`), `Telemanom-ESA-full-sets.zip`, `5.915.619.153` bytes (~5,51 GiB).

**Lo que dice el código** (`esa-adb-benchmarking`: `scripts/ingest_telemanom.py:1-36`, `src/tsadbench/io/telemanom.py:1-106`, `scripts/reproduce.py:124-138`, `src/tsadbench/reproduce/download.py:98-137`):

- Al aceptar HTTP Range (con cookie de sesión de la URL de vista), se puede leer solo el miembro de Mission 1 (~40 MB) sin bajar los 5,9 GB.
- Ruta en `Telemanom-ESA-full-sets.zip`: `Full-set/Telemanom-ESA/f81ddbb7f1c4198051347bcf01e3f3ac/ESA-Mission1/84_months/1/` (`hyper_params.json` y `anomaly_scores.ts`).
- **Formato**: `anomaly_scores.ts` es un CSV sin cabecera ni timestamps; columnas en el orden de `hyper_params.json["target_channels"]`, ya binarizado (`threshold_scores=1`) como flotantes fijos (`0.000000000000000000e+00` / `1.000000000000000000e+00`).
- **Resolución y periodo**: rejilla fija de **30 s** cubriendo **solo el test** (Mission 1: `2007-01-01 00:00:00` a `2014-01-01 00:00:00`, ambos inclusive = `7.364.161` filas). No existen predicciones de entrenamiento.
- **Nombres de canal** (`telemanom.py:9-10,73-74`): `hyper_params.json` es 0-based (`channel_0..75`) y Zenodo v2 es 1-based (`channel_1..76`), mapeando `channel_N -> channel_{N+1}`.

**Lo que inferimos:**

- Encaja con la sección 7 del diseño: Telemanom recibe los parámetros congelados sin participar en el ajuste. Al ingerirlo habrá que comprobar si el ZIP incluye Mission 2; si no, para Mission 2 se usará Robust OOL.

---

## 4. Licencias

| Componente | Licencia | Referencia |
|---|---|---|
| `kplabs-pl/ESA-ADB` (`ESAScores`, preprocesado) | **MIT** | `LICENSE:1-23` |
| `affiliation_based_metrics_repo` | **MIT** | `timeeval/metrics/affiliation_based_metrics_repo/LICENSE:1-21` |
| `TimeEval-algorithms/std` | **MIT** | `TimeEval-algorithms/std/LICENSE:1-21` |
| `TimeEval-algorithms/telemanom_esa` (solo referencia) | **BSD-3-Clause** | `TimeEval-algorithms/telemanom_esa/LICENSE:1-13` |
| `Alessandro-Lucchetti/esa-adb-benchmarking` | **MIT** | `LICENSE:1-21`, `THIRD_PARTY_NOTICES.md:1-70` |
| Dataset ESA-ADB (Zenodo 12528696) | **CC BY 3.0 IGO** | `THIRD_PARTY_NOTICES.md:65-69` |
| Predicciones Telemanom en SharePoint | **No declarada** (inferimos MIT del repo o CC BY 3.0 IGO) | `ESA-ADB/results/README.md:1-11` |

---

## 5. Recomendación de integración como tablas de tramos activos (`start`, `end`)

> **Nota del director (Claude): conversión al contrato del proyecto.** El código externo usa tramos semiabiertos `[start, end)`; nuestras tablas usan intervalos **cerrados**. Al ingerir se guarda `end = fin_semiabierto - 1 µs`. Si se guardara el fin tal cual, un aviso que acaba justo cuando empieza un evento contaría como detección. En SMED puede pasar de verdad, porque sus marcas de tiempo son las de las muestras originales.

Contrato común (antes de agrupar episodios de la sección 5.2): Parquet con columnas `start` y `end` (`datetime64[ns]`, sin zona horaria o UTC uniforme), intervalos semiabiertos `[start, end)` ordenados y fusionados (unión OR de los canales objetivo).

1. **GlobalSTD (5σ)**: implementarlo en `esa-audit` (sin conflictos de dependencias). Replicar el preprocesado de `Mission1_semisupervised_prep_from_raw.py` (30 s ZOH + restauración en `timestamp + 30s` + `float32` + exclusión `label != 0` + `ddof=0`) para validar el `0,241` en Mission1 light. Unir canales con OR y convertir cada racha de `1` en `[t_inicio, t_fin + 30s)`. En entrenamiento, ajustar en cada pliegue pasado y puntuar el siguiente.
2. **SMED**: ejecutarlo en un **entorno aislado** (Conda/venv Python 3.10 o Docker) con `esa-adb-benchmarking` fijado en `ba095353913465c9974c3999ad26fdb3ca93cef9` y sus pines exactos. Un script puente llamará a `run_algorithm` en pliegues de entrenamiento y a `eval_channel` (nunca `run_smed` ni `metrics_light`) en el test congelado. Unir `labels/channel_NN.parquet` con `build_union_labels` + `convert_time_series_to_events` (`misc.py:242-312`) y exportar `StartTime -> start`, `EndTime -> end`.
3. **Telemanom-ESA-Pruned**: leer por HTTP Range solo el miembro necesario del ZIP (como `HTTPRangeFile`), verificar el mapeo 0-based -> 1-based con `hyper_params.json`, hacer OR entre canales objetivo en la rejilla de 30 s y convertir rachas de `1` en `[start, end)`. Si fallan los enlaces o falta Mission 2, usar Robust OOL desde el entorno de `tsadbench`.

---

## 6. Riesgos abiertos (ordenados por importancia)

> **Nota del director (Claude): el preprocesado oficial mira las etiquetas del test.** La restauración de muestras (`Mission1_semisupervised_prep_from_raw.py:131-141`) se aplica también al test: si al remuestrear se pierde una muestra anotada, se recupera **porque está etiquetada**. Un detector en operación no tendría esa ayuda. Se reproduce solo en la réplica oficial; nuestra evaluación no lo hará, y el informe lo explicará.

1. **Fuga accidental de resultados de test en SMED**: `run_smed` evalúa el test y calcula métricas automáticamente. *Mitigación*: no invocar `run_smed`; usar `run_algorithm` en entrenamiento y `eval_channel` solo tras congelar el protocolo.
2. **Conflicto de dependencias y OOM en Windows nativo para SMED**: `numpy`/`pandas`/`pyarrow` chocan con `esa-audit`, y `workers.py` no detecta RAM en Windows (`available_memory() -> None`). *Mitigación*: entorno aislado (Docker o Conda Python 3.10) con `TSADBENCH_WORKERS=4`.
3. **Sensibilidad de la réplica de GlobalSTD (7/29) al preprocesado**: variar `float32`, `ddof=0`, la exclusión de raros/huecos o la restauración en `timestamp + 30s` puede cambiar el recall. *Mitigación*: validar cada paso con tests unitarios antes del test.
4. **Fragilidad de los enlaces de SharePoint de Telemanom-ESA-Pruned y ausencia de entrenamiento**: están en una cuenta personal (`kkotowski_kplabs_pl`), usan canales 0-based y solo cubren el test. *Mitigación*: guardar hash/procedencia al ingerir y mantener Robust OOL como plan B.
5. **Diferencia en «solo anomalías» entre `ESA-ADB` y `tsadbench`**: `tsadbench` prefiltra raros antes de `ESAScores` (penalizándolos como FP). *Mitigación*: usar la lógica de `ESA-ADB/timeeval/metrics/ESA_ADB_metrics.py` para la réplica.
6. **Tramos de SMED sobre muestreo irregular (`raw`)**: cada etiqueta en `times[query_starts]` se extiende hasta la siguiente ventana; si hay un hueco largo de telemetría, `[start, end)` puede cruzarlo. *Mitigación*: revisar este borde al construir episodios.
