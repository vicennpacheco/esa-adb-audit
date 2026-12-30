# Estudio de viabilidad: IBM TSPulse como descriptor de similitud

**Fecha:** 2026-12-26 · **Veredicto:** **usar combinado** (TSPulse + estadísticas causales sencillas; no usar TSPulse solo).

> **Aviso importante:** todos los experimentos de este documento usan **señales sintéticas** generadas con semilla fija. Los resultados sirven para descartar bloqueos técnicos y entender el comportamiento del modelo, pero **no demuestran que vaya a funcionar en telemetría real de satélites** (ESA-ADB).

---

## 1. Compatibilidad, versiones y modelo

Se creó un entorno virtual `uv` aislado fuera del repositorio con PyTorch solo-CPU (`--index-url https://download.pytorch.org/whl/cpu`) y sin tocar `pyproject.toml` ni `uv.lock`.

| Componente | Versión probada | ¿Compatible con el repo? |
|---|---|---|
| Python | `3.12.13` | Sí (`>=3.12,<3.13`) |
| `granite-tsfm` | `0.3.12` | Sí |
| `torch` | `2.11.0+cpu` (el proyecto usa `2.13.0+cpu` desde el 30-12-2026) | Sí |
| `transformers` | `5.27.1` | Sí |
| `numpy` | `2.5.5` | Sí (`>=2.5.5`) |
| `pandas` | `3.1.2` | Sí (`>=3.1.2`) |
| `pyarrow` / `scikit-learn` / `safetensors` | `27.0.0` / `1.7.2` / `0.8.0` | Sí |

- **Modelo:** [`ibm-granite/granite-timeseries-tspulse-r1`](https://huggingface.co/ibm-granite/granite-timeseries-tspulse-r1), rama `tspulse-hybrid-dualhead-512-p8-r1` (recomendada para búsqueda por similitud).
- **Commit exacto (SHA):** `b12164578f7b893ada0028c00d292ba10383d25a`.
- **Licencia:** `Apache-2.0`.
- **Tamaño de pesos:** `model.safetensors` ocupa **4,374,640 bytes (4,17 MiB)** (`1,084,330` parámetros `float32` en disco; `1,068,958` activos al cargar con `mask_type="user"`).
- **Seguridad:** cargado siempre con `use_safetensors=True` y `trust_remote_code=False`.
- **Nota práctica en Windows:** rutas de entorno virtual muy largas (>260 caracteres) provocan `WinError 206` al cargar DLLs de PyTorch; conviene mantener `.venv` en una ruta corta.

---

## 2. Contrato de entrada y extracción de embeddings

Verificado en la ficha del modelo (`README.md` y `config.json` del commit fijado), en el cuaderno oficial [`notebooks/hfdemo/tspulse_search_simple_example.ipynb`](https://github.com/ibm-granite/granite-tsfm/blob/main/notebooks/hfdemo/tspulse_search_simple_example.ipynb) y en el código fuente de `granite-tsfm==0.3.12` (`tsfm_public/models/tspulse/modeling_tspulse.py` y `utils/helpers.py`):

- **Longitud fija (`L = 512`):** la entrada es un tensor `float32` de forma `[B, 512, C]`. Pasar otra longitud (p. ej. `256`) lanza `ValueError`.
- **Canales (`C`):** `config.json` usa `mode="common_channel"` y `decoder_mode="common_channel"`, así que cada canal se procesa con los mismos pesos. Aun así, `num_input_channels` al instanciar el modelo **debe coincidir con `C`** (pasar 58 canales a un modelo cargado con `num_input_channels=1` lanza `IndexError`). Alternativamente, se puede aplanar `[B, 512, C]` a `[B*C, 512, 1]`.
- **Normalización interna (RevIN):** `TSPulseLearnableMaskRevIN` (`scaling="revin"`, `revin_affine=True`, `minimum_scale=0.001`) resta la media y divide por la desviación típica de **cada ventana y canal por separado** (con varianza mínima `0,001`, evitando `NaN` en señales planas). Comprobado: multiplicar una ventana por `10` y sumarle `500` cambia el embedding como máximo en **`0,00024`**.
- **Valores faltantes (`NaN`):** pasar `NaN` sin máscara produce embeddings con `NaN`. Cargando con `mask_type="user"` y pasando `past_observed_mask` booleano (`True` observado, `False` ausente) el modelo sustituye los huecos por un token de máscara sin generar `NaN` (también funciona rellenando `NaN` con `0.0` junto a la máscara).
- **Cómo obtener el embedding:** `get_embeddings(model, past_values, past_observed_mask=..., component="decoder", mode="register")` devuelve `[B, C, 240]` (10 *register tokens* × `d_model=24`). Para comparar ventanas multicanal se aplana a `C × 240` (`1,440` dimensiones con 6 canales; `13,920` con 58) y se mide distancia euclídea (L2), como en el ejemplo oficial.

---

## 3. Coste en CPU y memoria pico

Medido en portátil (CPU, `OMP_NUM_THREADS=4`, `MKL_NUM_THREADS=4`, `torch.set_num_threads(4)`). Cada configuración se ejecutó en un subproceso limpio para aislar el pico de memoria (`peak_wset` en Windows) tras 1 pasada de calentamiento (5 repeticiones, salvo `64×58` con 3 repeticiones).

| Lote (`B`) | Canales (`C`) | Mediana por lote (ms) | Mediana por ventana (ms) | Pico RAM (MiB) |
|---:|---:|---:|---:|---:|
| 1 | 6 | 17,06 | 17,06 | 433,3 |
| 16 | 6 | 116,60 | 7,29 | 449,0 |
| 64 | 6 | 527,81 | 8,25 | 498,8 |
| 1 | 58 | 72,65 | 72,65 | 442,7 |
| 16 | 58 | 1.411,18 | 88,20 | 587,9 |
| 64 | 58 | 4.591,11 | 71,74 | 1.159,0 |

El coste escala de forma casi lineal con el número de canales (~9,7× al pasar de 6 a 58 canales). Incluso con lotes de 64 ventanas y 58 canales, el pico de memoria es **1,16 GiB** (muy por debajo del límite de 4 GB) y el tiempo es **~72 ms por ventana**, totalmente asumible en CPU para una memoria de episodios.

---

## 4. Comportamiento con telemetría sintética

Se generaron ventanas de 6 canales (`L = 512`, semilla `2026`) con el evento inyectado en 2 canales y ruido gaussiano en los otros 4. Se evaluó recuperación de vecino más cercano *leave-one-out* (1-NN, distancia L2) comparando tres descriptores:

1. **TSPulse (`register`):** vector de `1.440` floats.
2. **Baseline estadístico causal:** 5 rasgos por canal comparando la segunda mitad (últimos 256 puntos) frente a la primera (pasado reciente): cambio de media, desviación absoluta máxima, pico con signo, `log` del cociente de desviaciones típicas y `log1p` de la desviación global (comprimidos con `sign(x)·log1p(|x|)` sin estandarización global que amplifique canales en reposo).
3. **Combinado:** concatenación de ambos bloques reescalados por su norma L2 mediana.

### Experimento A: 6 tipos de evento (`N = 180`, 30 por clase)

Se variaron magnitud (`2–8`), posición (`260–440`), ruido (`0,2–0,8`) y signo (`±1`) sobre `noise`, `step`, `spike`, `drift`, `reset` y `flat`.

| Descriptor | Aciertos 1-NN | `flat` | `noise` | `reset` | `spike` | `step` | `drift` |
|---|---:|---:|---:|---:|---:|---:|---:|
| **TSPulse (`register`)** | **129/180 (71,7 %)** | 30/30 | 27/30 | 22/30 | 22/30 | 18/30 | 10/30 |
| Baseline estadístico | 105/180 (58,3 %) | 29/30 | 19/30 | 14/30 | 17/30 | 15/30 | 11/30 |
| Combinado | 118/180 (65,6 %) | 30/30 | 24/30 | 15/30 | 19/30 | 17/30 | 13/30 |

TSPulse supera claramente al baseline en distinguir **formas** (`reset`, `spike`, `noise`), aunque le cuesta separar `drift` de `step` cuando el evento ocurre al final de la ventana.

### Experimento B: misma forma, magnitud 10× distinta («rutina» vs «avería»)

Primero, en un par limpio sin ruido (`step` de amplitud `2` vs `step` de amplitud `20`), la distancia L2 de TSPulse fue **`0,000008`** (prácticamente idénticos), frente a **`9,64`** entre `step` y `spike` de amplitud `2`. Esto confirma que RevIN borra la escala absoluta.

Después se probaron 6 clases (`step`, `spike`, `drift` × `{rutina, avería}`, `N = 180`, 30 por clase) en tres regímenes de ruido:

| Escenario (`N = 180`) | TSPulse (aciertos / confusiones rutina↔avería) | Baseline estadístico | Combinado |
|---|---:|---:|---:|
| **B1:** ruido fijo `0,3–0,5`, mag `2` vs `20` (distinto SNR: 5 vs 50) | 147/180 (81,7 %) · `1/180` | 148/180 (82,2 %) · `0/180` | 145/180 (80,6 %) · `0/180` |
| **B2:** mismo SNR = 50, mag `5` vs `50` | **66/180 (36,7 %) · `79/180`** | **169/180 (93,9 %) · `0/180`** | **162/180 (90,0 %) · `0/180`** |
| **B3:** sensor limpio (`ruido = 0,05`), mag `5` vs `50` | **77/180 (42,8 %) · `71/180`** | **180/180 (100,0 %) · `0/180`** | **166/180 (92,2 %) · `0/180`** |

**Conclusión clave:** en B1 TSPulse solo separa rutina y avería porque cambia la relación señal/ruido (SNR). Cuando el ruido es bajo (B3) o proporcional (B2), TSPulse confunde **71–79 de 180** eventos con su pareja de magnitud 10× distinta. El descriptor **combinado** reduce esas confusiones a **`0/180`** (90–92 % de acierto) conservando la capacidad de distinguir formas.

---

## 5. Determinismo

Probado con un tensor fijo `[4, 512, 6]` en `model.eval()`:

- **Con `mask_type="user"`:** diferencia absoluta máxima **`0.0`** en la misma ejecución y **`0.0`** entre dos procesos Python distintos (determinismo exacto bit a bit).
- **Trampa crítica:** si se omite `mask_type="user"`, el modelo usa por defecto `mask_type="var_hybrid"` y aplica enmascaramiento aleatorio del 70 % incluso en `eval()`, produciendo una diferencia máxima de **`6,814`** entre dos llamadas seguidas con la misma entrada.

---

## 6. Script mínimo reproducible

```python
import os, time, numpy as np, torch
os.environ["OMP_NUM_THREADS"] = "4"
os.environ["MKL_NUM_THREADS"] = "4"
torch.set_num_threads(4)

from tsfm_public.models.tspulse import TSPulseForReconstruction
from tsfm_public.models.tspulse.utils.helpers import get_embeddings

MODEL_ID = "ibm-granite/granite-timeseries-tspulse-r1"
COMMIT_SHA = "b12164578f7b893ada0028c00d292ba10383d25a"

model = TSPulseForReconstruction.from_pretrained(
    MODEL_ID,
    revision=COMMIT_SHA,
    num_input_channels=6,
    mask_type="user",          # obligatorio para determinismo
    use_safetensors=True,
    trust_remote_code=False,
).eval()

rng = np.random.default_rng(2026)
x = torch.from_numpy(rng.normal(0, 0.5, size=(16, 512, 6)).astype(np.float32))
with torch.no_grad():
    t0 = time.perf_counter()
    emb1 = get_embeddings(model, x, mode="register")  # [16, 6, 240]
    ms = (time.perf_counter() - t0) * 1000
    emb2 = get_embeddings(model, x, mode="register")

print("shape:", tuple(emb1.shape), f"ms/ventana: {ms / 16:.2f}")
print("max_abs_diff:", float((emb1 - emb2).abs().max()))
```

---

## 7. Veredicto para el diseño (sección 5.3)

**Usar combinado.** TSPulse es ligero, rápido en CPU, determinista con `mask_type="user"` y compatible con nuestras dependencias actuales, pero su normalización RevIN lo hace ciego a la magnitud absoluta cuando la señal tiene buen SNR. Mantener los tres descriptores previstos en la sección 5.3 (sencillo, TSPulse y combinado) está plenamente justificado: en producción real con ESA-ADB (fase 4b) habrá que comprobar en entrenamiento si el combinado aporta reducción real de repeticiones sin ocultar averías.
