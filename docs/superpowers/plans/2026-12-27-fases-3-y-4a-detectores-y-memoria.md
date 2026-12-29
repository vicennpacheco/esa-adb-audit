# Fases 3 y 4a: detectores y memoria sencilla. Plan de implementación

> **Plan histórico, ya ejecutado.** Se conserva para que se vea cómo se decidió. El estado actual está en el [README](../../../README.md).

> **Para agentes:** cada tarea va en su rama, creada desde `origin/fase3/base`, y su PR contra `fase3/base`. No hay que fusionar nada. Implementa solo tu tarea.

**Objetivo:** obtener avisos de detectores reales en el formato común y callar los que se parecen a algo ya confirmado como normal.

**Arquitectura:** los detectores producen la tabla `active`. `episodes.py` la convierte en notificaciones. `descriptors.py` resume la telemetría en el momento de decidir y `memory.py` decide con vecino más cercano, como una `Policy` de `replay.py`.

**Diseño:** `docs/superpowers/specs/2026-12-26-esa-adb-audit-design.md` (secciones 5 a 8). Tablas comunes: plan `2026-12-26-fases-1-y-2-datos-y-evaluador.md`. Código externo: rama `investigacion/codigo-externo`, `docs/investigacion/codigo-externo.md`.

## Restricciones globales
- **Nadie ejecuta un detector ni la memoria sobre el test** (Mission1 después de 2007-01-01, Mission2 después de 2001-10-01). Los tests usan datos sintéticos. Tampoco se publican métricas de entrenamiento: eso se hace después, con el director.
- No se tocan `pyproject.toml`, `uv.lock`, `evaluation.py`, `manifest.py`, `episodes.py`, `replay.py` ni `archive.py`.
- Test primero: ver que falla y después implementar.
- Código, nombres y comentarios en inglés. Funciones públicas con tipos y docstring corta. No se modifican las tablas recibidas.
- Horas `datetime64` sin zona (UTC); no se asume resolución de nanosegundos. Intervalos **cerrados**: un tramo semiabierto `[a, b)` se guarda con `end = b - 1 µs`.
- Ningún umbral se elige aquí: todos son parámetros obligatorios, salvo los que fija la fuente oficial.
- Antes del PR: `uv run ruff check .`, `uv run ruff format --check .` y `uv run pytest`.

## Puntos de atención
1. Un canal sin datos al principio del periodo → esas celdas quedan `NaN` y nunca generan aviso; no se rellenan con datos futuros.
2. Canal constante en entrenamiento (desviación 0) → se usa 1, como el código oficial; sin división por cero.
3. Descriptor con `NaN` o infinito → la memoria **emite**. Ante la duda, no se calla.
4. Empate de distancia entre un caso normal y una avería → se emite.
5. Memoria vacía → se emite todo.

---

### Tarea 3.1: rejilla de 30 s y GlobalSTD · rama `fase3/globalstd` · Gemini Neon
**Ficheros:** `src/esa_audit/grid.py`, `src/esa_audit/global_std.py`, `tests/test_grid.py`, `tests/test_global_std.py`

```python
# grid.py
STEP = pd.Timedelta("30s")
def resample_channel(channel: pd.DataFrame, index: pd.DatetimeIndex) -> pd.Series
def load_grid(directory: Path, channels: Sequence[str], *, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame
def annotated_mask(intervals: pd.DataFrame, index: pd.DatetimeIndex, channels: Sequence[str]) -> pd.DataFrame
def flags_to_active(flags: pd.DataFrame, *, step: pd.Timedelta = STEP) -> pd.DataFrame

# global_std.py
@dataclass(frozen=True)
class GlobalStdModel:
    mean: pd.Series
    std: pd.Series
def fit_global_std(grid: pd.DataFrame, annotated: pd.DataFrame) -> GlobalStdModel
def detect(model: GlobalStdModel, grid: pd.DataFrame, *, tol: float) -> pd.DataFrame
```
- Un canal es una tabla `timestamp`, `value` (lo que escribe `archive.convert_channels`, un `<canal>.parquet` por canal). `resample_channel` toma en cada instante el último valor con `timestamp <= t` y devuelve `float32`. Entrada con timestamps desordenados → `ValueError`; repetidos → vale el último.
- `load_grid`: índice de `start` a `end`, ambos incluidos, cada 30 s; una columna por canal en el orden pedido. Lee los canales de uno en uno. Un valor anterior a `start` sirve para la primera celda.
- `annotated_mask`: `True` en cada celda y canal cuyo instante cae dentro de un intervalo anotado de ese canal, de cualquier categoría.
- `fit_global_std`: media y desviación por canal (`ddof=0`) sobre celdas no anotadas y no `NaN`. Acumula en `float64`. Canal sin ninguna celda válida → `ValueError` con su nombre. Desviación 0 → 1.
- `detect`: `value > mean + tol*std` o `value < mean - tol*std`, estrictos. `NaN` → `False`. Canales distintos de los del modelo → `ValueError`.
- `flags_to_active`: OR entre canales; cada racha de celdas `True` consecutivas da `start` = primera celda y `end` = última celda + `step` - 1 µs.
- Docstring del módulo: esto no incluye la restauración oficial de muestras, porque usa etiquetas del test. La réplica oficial será otra tarea.

**Tests:** los puntos 1 y 2; valor exactamente en el umbral (no avisa); cambiar el futuro no cambia celdas pasadas; una avería anotada enorme no altera la media ni la desviación; dos canales con rachas solapadas; una racha que llega al final; tabla sin avisos.

### Tarea 3.2: SMED en entorno aislado · rama `fase3/smed` · Gemini Neon
**Ficheros:** `tools/smed/pyproject.toml`, `tools/smed/uv.lock`, `tools/smed/README.md`, `tools/smed/run_smed.py`, `tools/smed/test_run_smed.py`

Proyecto `uv` independiente, porque sus versiones de numpy y pandas chocan con las nuestras. Depende de `https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking` en el commit `ba095353913465c9974c3999ad26fdb3ca93cef9`.

```
uv run --project tools/smed python tools/smed/run_smed.py --channels-dir DIR --channels channel_41 ... \
  --mission mission1 --max-gap 10min --warmup-start T --score-start T --score-end T --labels labels.csv --out active.parquet
```
- Importa y usa solo `run_algorithm` y las funciones de distancia del repo externo. **Nunca** `run_smed`, `metrics_light` ni nada que calcule métricas. No copiar su código.
- Repite el filtrado de `warm_up` (excluir ventanas que solapan una etiqueta, usando solo etiquetas anteriores a `score-start`) y el umbral de Tukey de `eval_channel`, con los parámetros publicados: `query_length=100`, `reference_length=750`, `slide_length=5`, `k=1.5`, `p=0.1`.
- `score-end` obligatorio. Si es posterior al corte del test de `--mission` (`mission1` o `mission2`, obligatorio), el programa termina con error antes de leer canales. No hay opción para saltárselo: se añadirá al congelar el protocolo.
- Salida: Parquet con `start` y `end` cerrados, unión de canales. Un tramo no se extiende más allá de `score-end`. Si hay un hueco de telemetría mayor que `--max-gap` (obligatorio), el tramo termina en la última muestra antes del hueco.
- Los tests de `tools/smed` se ejecutan aparte; comprobar que `uv run pytest` en la raíz no los recoge ni falla por ellos y que `ruff check .` pasa.

**Tests sintéticos:** señal periódica con una forma rara inyectada → se avisa cerca y no en todas partes; el guardián del test; cambiar datos posteriores no cambia avisos anteriores; hueco de telemetría.

### Tarea 3.3: predicciones de Telemanom · rama `fase3/telemanom` · DeepSeek
**Ficheros:** `src/esa_audit/telemanom.py`, `tests/test_telemanom.py`

```python
def published_channel_names(target_channels: Sequence[str]) -> list[str]
def read_scores(scores: BinaryIO, hyper_params: Mapping[str, object], *, start: pd.Timestamp, end: pd.Timestamp, step: pd.Timedelta = pd.Timedelta("30s"), chunk_rows: int = 500_000) -> pd.DataFrame
```
- `published_channel_names`: `channel_N` (desde 0) → `channel_{N+1}` (desde 1). Nombre con otro formato o repetido → `ValueError`.
- `read_scores`: CSV sin cabecera ni horas, una columna por elemento de `hyper_params["target_channels"]`, valores `0` o `1`. Se lee por trozos. Devuelve `active` con el OR de los canales: `start` = primera fila de la racha, `end` = última fila + `step` - 1 µs. Una racha que cruza dos trozos es una sola.
- Número de filas distinto del que dan `start`, `end` (incluidos) y `step`, número de columnas distinto, o valor que no sea 0 o 1 → `ValueError` con lo esperado y lo encontrado.
- **No descargar las predicciones reales**: son del test.

**Tests:** cada error; racha que cruza trozos con `chunk_rows=2`; racha en la primera y la última fila; sin avisos.

### Tarea 4.1: descriptor sencillo y memoria · rama `fase4/memoria` · Astra
**Ficheros:** `src/esa_audit/descriptors.py`, `src/esa_audit/memory.py`, `src/esa_audit/controls.py` y sus tres ficheros de test

```python
# descriptors.py
def simple_descriptor(grid: pd.DataFrame, time: pd.Timestamp, *, window: pd.Timedelta, reference: pd.Timedelta, scale: pd.Series) -> np.ndarray

# memory.py
@dataclass(frozen=True)
class Example:
    key: str
    vector: np.ndarray
    label: FeedbackLabel          # de replay.py
class NearestMemory:              # cumple el protocolo Policy
    def __init__(self, vectors: Mapping[int, np.ndarray], *, threshold: float, contrast: bool, learning: bool = True, examples: Sequence[Example] = ()) -> None
    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision
    def learn(self, notification_id: int, label: FeedbackLabel, time: pd.Timestamp) -> None

# controls.py
def random_silence(notification_ids: Sequence[int], *, silenced: int, seed: int) -> set[int]   # IDs emitidos
```
- `grid`: índice regular de instantes y una columna `float32` por canal; puede tener `NaN` iniciales. El descriptor solo lee filas con instante `<= time`. Ventana: `(time - window, time]`. Referencia: `(time - window - reference, time - window]`.
- Tres números por canal, concatenados en este orden: cambio de media; desviación de mayor valor absoluto respecto a la media de referencia, con su signo; logaritmo del cociente de desviaciones típicas. Los dos primeros se dividen por `scale[canal]` (desviación de entrenamiento, positiva y finita o `ValueError`) y las desviaciones del cociente se suavizan con `+ 0.01 * scale`. A los dos primeros se aplica `sign(x) * log1p(|x|)` para que un canal extremo no tape al resto.
- Si a un canal le falta la ventana o la referencia, sus tres números son `NaN`.
- Distancia: euclídea dividida por la raíz del número de componentes, para que el umbral no dependa de cuántos canales haya.
- Memoria simple (`contrast=False`): calla si el normal más cercano está a distancia `<= threshold`. Con contraste, además exige que esté **estrictamente** más cerca que la avería más cercana.
- `reason` al callar: la `key` del ejemplo normal que lo causa. Al aprender, `key = f"notification:{notification_id}"`. Empate entre normales → el añadido antes.
- `learning=False`: `learn` no hace nada (histórico congelado).
- Dimensiones distintas, claves repetidas, `threshold` negativo o ID sin vector → `ValueError`. Ejemplo con valores no finitos → `ValueError` al construir; al aprender, se ignora.
- `random_silence` calla exactamente `silenced` notificaciones, reproducible por semilla e independiente del orden de entrada.

**Tests:** puntos 3, 4 y 5; cambiar el futuro no cambia el descriptor; misma forma con magnitud 10 veces mayor da vectores distintos; de punta a punta con `replay` (segundo aviso igual callado, `reason` correcto, avería parecida emitida con contraste y callada sin él).

## Después, con el usuario
Conectar todo en entrenamiento, elegir parámetros con ventanas temporales (diseño, sección 7) y hacer la réplica oficial de GlobalSTD. No se delega esta noche.
