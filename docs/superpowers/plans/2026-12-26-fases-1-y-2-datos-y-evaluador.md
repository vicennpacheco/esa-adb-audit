# Fases 1 y 2: datos y evaluador. Plan de implementación

> **Plan histórico, ya ejecutado.** Se conserva para que se vea cómo se decidió. El estado actual está en el [README](../../../README.md).

> **Para agentes:** cada tarea va en su rama y su PR contra `fase1/base`. No hay que fusionar nada. Implementa solo tu tarea.

**Objetivo:** convertir las etiquetas y la telemetría de ESA en tablas fiables, y medir avisos sin contar de más ni mirar el futuro.

**Arquitectura:** módulos independientes en `src/esa_audit/` que se comunican solo mediante las tablas definidas aquí. Ninguno importa a otro salvo donde se indica, para poder escribirlos en paralelo.

**Herramientas:** Python 3.12, pandas 3, NumPy, PyArrow, inflate64, pytest, ruff.

**Diseño:** `docs/superpowers/specs/2026-12-26-esa-adb-audit-design.md` (secciones 3, 5.2, 5.4, 6 y 7).

## Restricciones globales
- No se añaden ni actualizan dependencias. No se tocan `pyproject.toml`, `uv.lock` ni ficheros de otra tarea.
- Test primero: ver que falla y después implementar.
- Código, nombres y comentarios en inglés. Funciones públicas con tipos y una docstring corta.
- Las funciones no modifican las tablas que reciben.
- Nunca se cambia una etiqueta ni una regla para que cuadre un número. Si no cuadra, se informa.
- Nadie ejecuta detectores sobre el test.

## Tablas comunes
Las horas son `datetime64` sin zona (UTC). No se asume resolución de nanosegundos. Los intervalos son **cerrados**: `start == end` es un evento de un instante y cuenta.

| Tabla | Columnas |
|---|---|
| `events` | `event_id`, `category` (`anomaly`, `rare`, `gap`, `invalid`), `event_class`, `subclass`, `start`, `end`, `split` (`train`, `test`) · una fila por ID |
| `intervals` | `event_id`, `channel`, `start`, `end` · una fila por anotación |
| `active` | `start`, `end` · tramos en los que un detector avisa, de cualquier canal; pueden venir desordenados y solaparse |
| `notifications` | `notification_id` (entero desde 0), `episode_id` (entero desde 0), `window_start`, `decision_time` · ordenada por `decision_time` |
| `matches` | `notification_id`, `event_id` · sin duplicados |

## Puntos de atención
1. Tablas vacías (un detector que nunca avisa) → se devuelve una tabla vacía con sus columnas; las tasas sin denominador son `None`, no 0 ni error.
2. Eventos de un instante → cuentan como cualquier otro.
3. Un evento en muchos canales o con varios intervalos → se cuenta una vez, por ID.
4. Categoría desconocida o ID sin tipo → `ValueError` que nombra el valor; nunca se descarta en silencio.
5. ZIP incompleto o con hash distinto → se para antes de abrir ningún pickle.

---

### Tarea 1.1: manifiesto de eventos · rama `fase1/manifiesto`
**Ficheros:** `src/esa_audit/manifest.py`, `tests/test_manifest.py`

**Interfaces:**
```python
@dataclass(frozen=True)
class Manifest:
    events: pd.DataFrame
    intervals: pd.DataFrame

TEST_START = {"mission1": pd.Timestamp("2007-01-01"), "mission2": pd.Timestamp("2001-10-01")}
LIGHT_CHANNELS = {"mission1": range(41, 47), "mission2": range(18, 29)}

def build_manifest(labels, anomaly_types, channels, *, mission: str, subset: str) -> Manifest
def known_rare_ids(events: pd.DataFrame) -> set[str]
def rare_ids_overlapping_anomalies(manifest: Manifest) -> set[str]
```
- Entradas con las columnas originales: `labels.csv` (`ID, Channel, StartTime, EndTime`), `anomaly_types.csv` (`ID, Class, Subclass, Category, Dimensionality, Locality, Length`), `channels.csv` (`Channel, Subsystem, Physical Unit, Group, Target, Categorical`).
- `subset="light"` usa `LIGHT_CHANNELS`; `"full"`, los canales con `Target == "YES"`. `start` y `end` del evento son el mínimo y el máximo de sus intervalos **en ese subconjunto**.
- `split="test"` si `start > TEST_START[mission]`. Categorías de origen: `Anomaly`, `Rare Event`, `Communication Gap`, `Invalid Segment`.
- `known_rare_ids`: raros de test cuya clase tuvo antes otro raro, de train o test, con `end` anterior al `start` de este.
- `rare_ids_overlapping_anomalies`: raros con algún intervalo que se solapa en el tiempo con un intervalo de avería, en cualquier canal.

**Tests con datos sintéticos:** los cinco puntos de atención que aplican, borde exacto del corte (igual al corte es train), mismo ID en dos canales, y raro cuya clase solo se había visto como avería (no es conocido).

**Test con datos reales** (`pytest.mark.skipif` si no existen): los CSV se buscan en la carpeta de la variable `ESA_LABELS_DIR`, con nombres `M1_labels.csv`, `M1_anomaly_types.csv`, `M1_channels.csv` y lo mismo con `M2_`. Valores contados por el director de forma independiente, solo test:

| | averías | raros | conocidos | raros que solapan avería | conocidos sin solape |
|---|---:|---:|---:|---:|---:|
| mission1 light | 29 | 36 | 34 | 1 | 33 |
| mission1 full | 55 | 36 | 34 | 6 | 28 |
| mission2 light | 1 | 349 | 342 | 0 | 342 |
| mission2 full | 6 | 356 | 349 | 1 | 348 |

### Tarea 1.2: lectura del ZIP y conversión a Parquet · rama `fase1/datos`
**Ficheros:** `src/esa_audit/archive.py`, `tests/test_archive.py`

**Interfaces:**
```python
MISSION_MD5 = {"mission1": "9770ad12ed730238f37c42d5c27ab436", "mission2": "bfc72012691427d9327eb41f726ce45e"}

class ArchiveError(Exception): ...
def verify_md5(path: Path, expected: str) -> None
def read_member(archive: zipfile.ZipFile, name: str) -> bytes
def extract_labels(zip_path: Path, out_dir: Path) -> list[Path]
def convert_channels(zip_path: Path, out_dir: Path, *, expected_md5: str, channels: list[str] | None = None) -> list[Path]
```
- El ZIP oficial usa **Deflate64** (método 9), que `zipfile` no abre. `read_member` lee los bytes comprimidos y usa `inflate64`; admite también los métodos 0 y 8. Comprueba siempre CRC y tamaño.
- Dentro hay `ESA-Mission1/channels/channel_N.zip`: cada uno es un ZIP con un pickle de pandas. `convert_channels` verifica el MD5 del ZIP exterior **antes** de abrir ningún pickle, y escribe `channel_N.parquet` con las columnas `timestamp` y `value`, sin redondear ni remuestrear.
- Escritura atómica: fichero temporal y renombrado. Si el Parquet ya existe, no se rehace.
- Un canal en memoria cada vez.

**Tests** (con ZIP pequeños creados en el propio test): Deflate64, 0 y 8; CRC incorrecto; hash incorrecto, comprobando que no se abre ningún pickle; interrupción a mitad que no deja un Parquet corrupto; canal inexistente.

### Tarea 2.1: episodios y notificaciones · rama `fase2/episodios`
**Ficheros:** `src/esa_audit/episodes.py`, `tests/test_episodes.py`

**Interfaces:**
```python
def merge_intervals(active: pd.DataFrame) -> pd.DataFrame            # une solapes y contactos
def build_notifications(active, *, gap: pd.Timedelta, wait: pd.Timedelta, max_duration: pd.Timedelta) -> pd.DataFrame
def match_notifications(notifications, active, intervals) -> pd.DataFrame
```
- Tramos separados por un hueco **menor o igual** que `gap` forman un episodio.
- La primera notificación empieza con el episodio. Si el episodio sigue en `window_start + max_duration`, se abre otra en ese instante; si cae en un hueco, en el siguiente instante activo del episodio. `decision_time = window_start + wait`, aunque el aviso termine antes.
- Se exige `gap >= 0`, `wait >= 0` y `max_duration > wait`; si no, `ValueError`.
- `match_notifications`: una notificación se asocia a un evento si existe un instante que esté a la vez en un tramo activo **original**, en `[window_start, decision_time]` y en un intervalo anotado. Un hueco fusionado nunca asocia.

**Tests:** aviso de dos días que empieza en una maniobra y una avería al día siguiente (no se asocia a la primera notificación); evento dentro de un hueco fusionado; evento de un instante; aviso de un instante; hueco exactamente igual a `gap`; episodio de duración exacta `max_duration`; entrada desordenada; entrada vacía.

### Tarea 2.2: métricas · rama `fase2/metricas`
**Ficheros:** `src/esa_audit/evaluation.py`, `tests/test_evaluation.py`

**Interfaces:**
```python
@dataclass(frozen=True)
class Rate:
    hits: int
    total: int
    @property
    def value(self) -> float | None: ...   # None si total == 0

@dataclass(frozen=True)
class Report:
    anomaly_recall: Rate
    repetition: Rate
    novel_rare_alerted: Rate
    overlapping_rare_alerted: Rate
    unannotated_notifications: int
    unannotated_per_1000h: float | None
    alarm_hours: float
    alarm_fraction: float | None
    alerted_anomaly_ids: frozenset[str]
    alerted_known_rare_ids: frozenset[str]

def evaluate(events, notifications, matches, emitted_ids: set[int], *, known_rare: set[str],
             overlapping_rare: set[str], valid_hours: float, alarm_hours: float) -> Report

@dataclass(frozen=True)
class Comparison:
    lost_anomaly_ids: frozenset[str]
    baseline_repetition: Rate
    policy_repetition: Rate
    repetition_reduction: float | None

def compare(baseline: Report, policy: Report) -> Comparison
```
- Solo cuentan eventos de `split == "test"` y notificaciones en `emitted_ids`. Un ID de `emitted_ids` que no exista es `ValueError`.
- `repetition`: raros conocidos que no solapan averías. `novel_rare_alerted`: raros no conocidos que no solapan averías. Los que solapan van solo a `overlapping_rare_alerted`.
- Notificación sin anotación: no aparece en `matches` con **ninguna** categoría, tampoco `gap` ni `invalid`.
- `alarm_fraction = alarm_hours / valid_hours`: delata al detector que avisa siempre y que, contando avisos, parecería tener pocos.

**Tests:** detector que avisa siempre; que no avisa nunca; dos notificaciones sobre la misma avería (cuenta una); una notificación sobre avería y raro a la vez; evento de train con aviso (no cuenta); denominador cero; memoria que calla la única avería.

### Tarea 2.3: operador simulado · rama `fase2/operador`
**Ficheros:** `src/esa_audit/replay.py`, `tests/test_replay.py`

**Interfaces:**
```python
@dataclass(frozen=True)
class Decision:
    emit: bool
    reason: str | None = None

class Policy(Protocol):
    def decide(self, notification_id: int, time: pd.Timestamp) -> Decision: ...
    def learn(self, notification_id: int, label: Literal["normal", "anomaly"], time: pd.Timestamp) -> None: ...

class AlwaysEmit: ...
class Cooldown:                       # calla durante `duration` tras el último aviso emitido
    def __init__(self, duration: pd.Timedelta) -> None: ...

def replay(notifications, matches, events, policy: Policy, *, unannotated_is_normal: bool = False) -> pd.DataFrame
```
- Devuelve `notification_id, emitted, reason`, en el orden de `notifications`.
- Solo las notificaciones emitidas reciben respuesta. Alguna avería asociada → `anomaly`; si no, algún raro → `normal`; solo `gap` o `invalid` → sin respuesta. Sin asociación → sin respuesta, o `normal` en `decision_time` si `unannotated_is_normal`.
- La respuesta llega en `max(decision_time, end de los eventos asociados)`. Se entregan antes de decidir solo las respuestas con hora **estrictamente anterior** a la de la decisión.
- A igual hora, orden por `notification_id`.
- `Cooldown` se mide desde el último aviso **emitido**, no desde el último callado; exactamente al cumplirse `duration` vuelve a emitir.

**Tests:** una respuesta nunca influye en su propia notificación; empate exacto de hora; notificación callada sin respuesta; avería y raro a la vez; y la prueba de causalidad: con al menos 200 casos aleatorios con semilla, cambiar o añadir eventos y notificaciones posteriores a `t` no altera ninguna decisión tomada en `t` o antes.

---

## Investigación en paralelo (solo documentos en `docs/investigacion/`)

| Tarea | Rama | Salida |
|---|---|---|
| I1. Trabajos previos | `investigacion/trabajos-previos` | `trabajos-previos.md` |
| I2. Código externo: métricas de ESA, SMED y predicciones de Telemanom | `investigacion/codigo-externo` | `codigo-externo.md` |
| I3. Prueba desechable de TSPulse en CPU | `investigacion/tspulse` | `tspulse.md` |
