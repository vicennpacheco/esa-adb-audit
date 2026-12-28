# Guía de estudio para defender ESA-ADB Audit

Esta guía está pensada para repasar el proyecto antes de una entrevista técnica y poder explicarlo pieza a pieza, con palabras sencillas y cifras comprobadas. Todas las cifras de resultados corresponden a **entrenamiento** (antes del `2007-01-01` en Mission1 y del `2001-10-01` en Mission2). El conjunto de test sigue cerrado.

---

## 1. El proyecto para decirlo en voz alta

### En 30 segundos

> Los detectores de anomalías en satélites avisan muchas veces de cosas raras pero normales, como maniobras planificadas. En **ESA-ADB Audit** añadí una **memoria del operador** encima de cualquier detector para que aprenda de las respuestas «normal» o «avería» y no repita avisos ya vistos, junto con un evaluador estricto para comprobar que no oculta averías reales. En los datos de entrenamiento del benchmark de la ESA, **ninguna memoria cumplió el listón que nos pusimos antes de medir** (evitar al menos la mitad de las repeticiones perdiendo como mucho una avería). El valor del proyecto está en haber medido bien ese límite sin hacer trampas y en dejar una herramienta reproducible que enseña tanto el beneficio como el riesgo.

### En 2 minutos

> En operaciones de satélites, la ESA tiene un requisito claro: cuando un evento raro es normal, el detector debería avisar solo la primera vez y callar en las siguientes. Sin embargo, su benchmark oficial (*ESA Anomaly Detection Benchmark*) no mide eso.
>
> **ESA-ADB Audit** construye las dos piezas que faltan. Por un lado, una **herramienta local** con interfaz web donde el operador revisa avisos agrupados en episodios, ve la señal y responde «normal» o «avería»; si un aviso nuevo se parece a un caso normal pasado —y no se parece más a una avería conocida—, la memoria lo retiene en una lista revisable junto al caso que lo justifica. Por otro lado, un **evaluador causal** con un operador simulado que solo contesta a los avisos que realmente se muestran y solo cuando el evento ya ha terminado.
>
> Antes de ejecutar nada en telemetría real escribimos protocolos cerrados, fijamos un listón exigente (reducir al menos 1/2 de las repeticiones, perder como mucho 1 avería y ser igualada por menos de 100/2.000 silencios al azar, menos del 5 %) y bloqueamos el periodo de test por código. Probamos varios descriptores en el entrenamiento de Mission1 —todos los canales, solo los canales que destacan, pesos aprendidos, el modelo preentrenado TSPulse— y también un plan B que nunca silencia y solo sugiere 3 casos pasados, además de transferir la memoria a un segundo satélite (Mission2).
>
> **Ninguna variante cumplió el listón principal.** En Mission1, la memoria sencilla evitó 5/25 repeticiones perdiendo 2/48 averías; la versión enfocada evitó 11/25 pero perdió 4/48; TSPulse solo evitó 0/25; y al transferir la memoria sencilla a Mission2 evitó 2/183. En el plan B, la memoria con límite solo acertó 3/24 cuando hacían falta 12/24. Aun así, el proyecto cumple lo que promete: demuestra con números verificables dónde falla este enfoque y deja el código, las pruebas y las salvaguardas listas para no engañarnos.

### Con sus límites

> Hay cuatro límites que siempre conviene decir de frente:
> 1. **El test todavía no se ha ejecutado.** Todas las cifras son de entrenamiento (y ya se han mirado varias veces), así que son optimistas y no predicen el test.
> 2. **Pocas averías para probar seguridad.** En el entrenamiento de Mission1 SMED avisa de 48/53 averías; en Mission2 solo avisa de 13/23 (y en el test de Mission2 solo hay 6 averías en total). Con 13 averías, incluso perder 0/13 es compatible con una tasa real de pérdida de hasta el 20,6 % (límite superior unilateral al 95 %).
> 3. **Operador simulado ideal.** Nuestro operador simulado casi no se equivoca (salvo en las pruebas de ruido del 5 % y 10 %) y nunca contesta a avisos sin anotación, algo que en una sala real sí ocurre.
> 4. **No es software de vuelo.** Es una herramienta de investigación y auditoría en local, no un sistema conectado a satélites reales.

### Por qué sigue siendo un buen proyecto aunque ninguna memoria haya cumplido

No hay que maquillar el resultado: **la memoria no funcionó al nivel que exigíamos**. Eso no arruina el proyecto por cuatro razones concretas:

1. **Responde a una pregunta real con rigor.** En ingeniería, demostrar que una solución sencilla no llega al listón de seguridad ahorra tiempo y evita desplegar un filtro peligroso. Otros trabajos previos mencionaban la idea de la memoria del operador pero no la habían medido de forma cuantitativa ([fases-1-y-2.md](fases-1-y-2.md)).
2. **El resultado se puede creer.** Un resultado negativo no demuestra por sí solo que se haya hecho bien. Lo que da confianza es poder comprobar las reglas, escritas antes de medir. Aquí descartamos variantes, mantuvimos el test cerrado y rechazamos filas secundarias que sí cumplían porque violaban el protocolo ([descriptor-v2.md](../resultados/descriptor-v2.md), [mission2.md](../resultados/mission2.md)).
3. **La ingeniería detrás es sólida y verificable.** Incluye verificación MD5 antes de abrir pickles, réplica exacta de una cifra oficial (GlobalSTD en Mission1 light: 7/29 averías y F0,5 de 0,211), evaluación causal por evento, controles justos (azar, enfriamiento, calendario, memoria perfecta por clase), guardia de congelación del test y una aplicación web que usa exactamente el mismo código de memoria que el evaluador.
4. **Los errores encontrados se corrigieron y documentaron.** Desde una alarma de SMED cortada con información futura (1/525 tramos, [sensibilidad.md](../resultados/sensibilidad.md)) hasta una hipótesis equivocada sobre los canales 64 y 65 que se corrigió tras una revisión independiente ([entrenamiento.md](../resultados/entrenamiento.md)).

---

## 2. Recorrido por el código siguiendo UN aviso

Imaginemos un aviso real de SMED en una ventana de entrenamiento de Mission1 (hueco `gap = 1 h`, espera `wait = 6 h`, duración máxima `max_duration = 24 h`, ventana de descriptor `window = 9 h`, referencia `reference = 7 días`, umbral `threshold = 0,5`, con contraste). Este es su viaje paso a paso:

| Paso | Archivo y función (líneas) | Qué entra | Qué sale | Qué error evita |
|---|---|---|---|---|
| **1. Unir alarmas activas** | [`episodes.py` — `merge_intervals`](../../src/esa_audit/episodes.py#L39-L75) | Tabla `active` con tramos `[start, end]` de todos los canales en UTC sin zona. | Tramos ordenados y sin solapes (`start`, `end`). | Evita duplicar tiempo de alarma cuando varios canales avisan a la vez o se tocan, y rechaza fechas con zona horaria, `NaT` o `start > end`. |
| **2. Crear episodios y avisos** | [`episodes.py` — `build_notifications`](../../src/esa_audit/episodes.py#L78-L164) | Tramos activos ya unidos, más `gap`, `wait` y `max_duration`. | Tabla `notifications` con `notification_id`, `episode_id`, `window_start` y `decision_time = window_start + wait`. | Agrupa tramos separados por `<= gap` en un mismo episodio, decide tras una espera fija (sin mirar cuándo acabará el episodio) y abre un aviso nuevo si la alarma sigue tras `max_duration`, evitando que un silencio tape el futuro indefinidamente. |
| **3. Asociar el aviso con eventos** | [`episodes.py` — `match_notifications`](../../src/esa_audit/episodes.py#L167-L308) | `notifications`, tramos `active` originales e `intervals` anotados del manifiesto. | Parejas `(notification_id, event_id)` solo si hubo alarma activa dentro de un intervalo del evento durante `[window_start, decision_time]`. | Evita dar por detectada una avería que ocurrió durante un hueco sin alarma o después de `decision_time`. |
| **4. Recortar la ventana y el histórico** | [`experiment.py` — `prepare_window`](../../src/esa_audit/experiment.py#L132-L177) y [`event_examples`](../../src/esa_audit/experiment.py#L49-L82) | Alarmas `active`, `Manifest`, `Config`, bordes `[start, end)` y `test_start`. | Objeto `Window` listo para puntuar y lista de `Example` históricos de eventos terminados antes de `start`. | Exige `start < end <= test_start` (línea 149), recorta las alarmas antes de `end`, solo construye ejemplos con eventos terminados (`end < before`, línea 61) y nunca etiqueta como normal un raro solapado con una avería (líneas 63 y 69). |
| **5. Resumir la señal en un vector** | [`descriptors.py` — `simple_descriptor`](../../src/esa_audit/descriptors.py#L13-L47) | Rejilla `grid`, instante `time` (`decision_time`), `window`, `reference` y escala por canal `scale`. | Vector 1D con 3 números por canal: cambio medio, pico y cambio de dispersión (en escala logarítmica). | Usa `searchsorted(..., side="right")` hasta `time` (líneas 29–31) para no leer jamás datos futuros, y divide por la escala de cada canal para que un sensor con números grandes no aplaste a los demás. |
| **6. Decidir si emitir o silenciar** | [`memory.py` — `NearestMemory.decide`](../../src/esa_audit/memory.py#L101-L121) y [`_distances`](../../src/esa_audit/memory.py#L87-L99) | `notification_id`, `time`, el vector del aviso y los ejemplos guardados (`self._examples`). | `Decision(emit=True)` o `Decision(emit=False, reason=clave_del_normal)`. | Si el vector tiene valores no finitos, no hay ejemplos, o en la variante F no destaca ningún canal (`stands_out`, líneas 16–18), siempre emite. Solo silencia si el normal más cercano está `<= threshold` (línea 116) y, con contraste, estrictamente más cerca que cualquier avería con margen `TIE = 1e-9` (líneas 13 y 119), evitando que un empate de redondeo calle una avería. |
| **7. Simular el orden cronológico y la respuesta** | [`replay.py` — `replay`](../../src/esa_audit/replay.py#L123-L208) y [`_resolve_feedback`](../../src/esa_audit/replay.py#L92-L120) | `notifications`, `matches`, `events` y la política (`policy`). | Tabla con `notification_id`, `emitted` y `reason`, tras ejecutar `decide` y `learn` en orden temporal estricto. | Usa una cola de prioridad (`heapq`) para entregar solo respuestas con `fb_time < decision_time` (línea 182). Solo genera respuesta si `emitted` es `True` (línea 190): si el aviso se silenció, el operador no responde. Si coinciden avería y raro, gana `"anomaly"` (líneas 115–116) y la respuesta no llega antes del fin de esos eventos (`latest_end`, línea 113). |
| **8. Aprender de la respuesta** | [`memory.py` — `NearestMemory.learn`](../../src/esa_audit/memory.py#L123-L129) | `notification_id`, etiqueta (`"normal"` o `"anomaly"`) y `time`. | Añade un `Example` nuevo a `self._examples` (si `learning=True` y el vector es finito). | Evita guardar vectores corruptos (`NaN`/`inf`), etiquetas desconocidas o claves duplicadas (`_add`, líneas 74–80). |
| **9. Evaluar y comparar con controles** | [`evaluation.py` — `evaluate`](../../src/esa_audit/evaluation.py#L99-L158), [`compare`](../../src/esa_audit/evaluation.py#L161-L176) y [`controls.py`](../../src/esa_audit/controls.py#L11-L41) | `events`, `notifications`, `matches` y el conjunto de `emitted_ids`. | `Report` (con tasas `Rate(hits, total)` por evento), `Comparison` (`lost_anomaly_ids`, reducción de repetición) y controles (`random_silence`, `PerfectClassMemory`). | Cuenta por `event_id` en vez de filas, separa raros conocidos, raros nuevos y solapados con averías, obliga a arrastrar numerador y denominador y contrasta contra silencios al azar del mismo tamaño. |
| **10. Proteger el periodo de test** | [`protocol.py` — `authorize_run`](../../src/esa_audit/protocol.py#L212-L231), [`require_frozen`](../../src/esa_audit/protocol.py#L120-L145) y [`claim_run`](../../src/esa_audit/protocol.py#L148-L193) | Fechas `[start, end]`, misión, subconjunto, detector y ruta al protocolo congelado. | `None` si es entrenamiento, o `RunAuthorization` con commit, hash SHA-256 y fichero de reclamación único si toca el test. | Impide tocar el test sin un protocolo congelado en un commit limpio de Git y crea un fichero exclusivo (`open("x")`, línea 185) para que la ejecución principal ocurra una sola vez (o quede registrada con motivo si hubo un error). |

El pegamento que une los pasos 4 a 9 en una ventana de entrenamiento es [`experiment.py` — `run_window`](../../src/esa_audit/experiment.py#L180-L200), que prepara la ventana, calcula un vector por aviso, instancia `NearestMemory` y devuelve el `WindowResult` con el detector sin memoria, la memoria y su comparación.

---

## 3. Veintisiete preguntas de entrevista (de fácil a difícil)

### Nivel fácil

#### 1. ¿Qué problema intenta resolver este proyecto en una frase?
Intenta reducir los avisos repetidos sobre eventos raros pero normales (como maniobras de un satélite) aprendiendo de las respuestas del operador, sin ocultar averías reales. Responde al requisito R7 de los operadores de la ESA, que el benchmark oficial describe pero no mide. La herramienta y la evaluación comparten el mismo código de memoria para que lo medido corresponda a lo que ve el usuario.
*Dónde comprobarlo:* [README.md](../../README.md) y [diseño, sección 1](../superpowers/specs/2026-12-26-esa-adb-audit-design.md).

#### 2. ¿Por qué agrupáis las anotaciones por evento en lugar de contar filas o muestras?
Porque una misma avería puede durar horas y aparecer en muchos canales, generando decenas de filas en el archivo de etiquetas. Si contáramos filas, unas pocas averías grandes dominarían toda la métrica y el resultado saldría falseado. Por ejemplo, en el test de Mission1 las 55 averías ocupan 570 filas, y solo las 8 más grandes suman 293/570 (más de la mitad).
*Dónde comprobarlo:* [fases-1-y-2.md](fases-1-y-2.md) y [`evaluation.py` — `evaluate`](../../src/esa_audit/evaluation.py#L99-L158).

#### 3. ¿Por qué no basta con decir que la memoria redujo las repeticiones un 100 %?
Porque una regla trivial que silencie todos los avisos reduce las repeticiones al 100 %, pero pierde el 100 % de las averías. Por eso el proyecto siempre presenta dos cifras juntas: cuántas repeticiones de raros conocidos se evitan y cuántas averías avisadas por el detector se pierden por culpa de la memoria. Además, cada porcentaje lleva su numerador y denominador para ver cuántos casos reales hay detrás.
*Dónde comprobarlo:* [fases-1-y-2.md](fases-1-y-2.md) y [README.md](../../README.md).

#### 4. ¿Por qué comprobáis el MD5 del ZIP antes de abrir los canales originales?
Porque los canales del dataset oficial de la ESA vienen en formato pickle de pandas, y abrir un archivo pickle puede ejecutar código arbitrario en tu ordenador. Verificar el MD5 oficial antes de abrirlos demuestra que el archivo coincide byte a byte con el que publicó la ESA, evitando abrir un fichero corrupto o manipulado. Aun así, el MD5 solo prueba procedencia, no inocuidad: confiamos en la ESA y convertimos los canales una sola vez a Parquet.
*Dónde comprobarlo:* [AGENTS.md](../../AGENTS.md), [README.md](../../README.md) y [fases-1-y-2.md](fases-1-y-2.md).

#### 5. ¿Por qué empezasteis replicando el resultado oficial de GlobalSTD antes de probar la memoria?
Porque si intentamos reproducir una cifra publicada y no nos sale igual, sabemos enseguida que hemos preparado mal los datos, las particiones o las métricas. Replicar GlobalSTD en Mission1 light nos dio 7/29 averías y F0,5 de 0,211, exactamente la cifra publicada en el benchmark. Eso confirma que nuestra base de datos y nuestra lectura de etiquetas son correctas antes de construir nada encima.
*Dónde comprobarlo:* [fases-1-y-2.md](fases-1-y-2.md) y [README.md](../../README.md).

#### 6. ¿Qué pasa si la memoria silencia una avería por error? ¿Puede darse cuenta sola?
No puede darse cuenta durante la operación automática, porque el aviso silenciado no interrumpe al operador y por tanto no genera respuesta. En el simulador (`replay.py`), solo los avisos emitidos reciben etiqueta de vuelta, para reflejar ese coste real. Por eso en la herramienta web los avisos retenidos nunca se borran: quedan en una lista aparte junto al caso pasado que los silenció para poder auditarlos y recuperarlos.
*Dónde comprobarlo:* [fases-1-y-2.md](fases-1-y-2.md), [README.md](../../README.md) y [`replay.py`](../../src/esa_audit/replay.py#L190-L199).

#### 7. ¿Por qué no guardáis los datos del satélite en Git y para qué sirve `uv.lock`?
Los datos pesan varios gigabytes (unos 3,8 GB descargados y 4,5 GB convertidos solo en Mission1), tienen su propia licencia (CC BY 3.0 IGO) y lo que entra en el historial de Git es difícil de borrar. Por eso `data/` está ignorado y el proyecto ofrece una demo sintética que corre sin descargar nada. Por su parte, `uv.lock` fija las versiones exactas de todas las dependencias para que las pruebas y mediciones sean reproducibles en cualquier equipo.
*Dónde comprobarlo:* [fase-0.md](fase-0.md), [AGENTS.md](../../AGENTS.md) y [README.md](../../README.md).

---

### Nivel medio

#### 8. Mission1 da solo un aviso cada 17 o 18 días con SMED: ¿qué problema resuelve entonces el proyecto?
En las cuatro ventanas de entrenamiento de Mission1 (6,5 años, 2.375 días), SMED con hueco de 1 h y espera de 6 h produce 134 avisos (135 antes de corregir un tramo cortado), es decir, uno cada 17,7 días del tiempo anonimizado del dataset. **Con eso nadie se cansa, y conviene decirlo antes de que lo pregunten.** Mission1, con 48 averías avisadas, sirve sobre todo para medir el riesgo de esconderlas. El problema de las repeticiones se ve en Mission2: un aviso cada 1,9 días, y 183 de los 296 son solo repeticiones conocidas. Además, el evaluador funciona con cualquier detector: con GlobalSTD en esas mismas ventanas hay 7.244 avisos, de los cuales 6.571/7.244 no corresponden a ningún evento.
*Dónde comprobarlo:* [entrenamiento.md](../resultados/entrenamiento.md), [sensibilidad.md](../resultados/sensibilidad.md) y [diseño, sección 1](../superpowers/specs/2026-12-26-esa-adb-audit-design.md).

#### 9. ¿Cómo resume la señal el descriptor sencillo y qué papel cumple el contraste en la memoria?
El descriptor sencillo (`simple_descriptor`) compara la ventana reciente con un periodo de referencia anterior (por ejemplo, 7 días) y resume cada canal en 3 números en escala logarítmica: cambio medio, pico máximo y cambio de dispersión, divididos por la escala del canal. Para decidir, la memoria calcula la distancia a los casos guardados y solo silencia si el caso normal más cercano está dentro del umbral. El contraste añade una segunda barrera: si hay una avería conocida igual o más cerca (con margen `TIE = 1e-9`), la memoria no silencia; con SMED en Mission1 (1 h / 6 h), el contraste mantuvo las 5/25 repeticiones evitadas y bajó las averías perdidas de 8/48 a 2/48.
*Dónde comprobarlo:* [`descriptors.py`](../../src/esa_audit/descriptors.py#L13-L47), [`memory.py`](../../src/esa_audit/memory.py#L101-L121) y [entrenamiento.md](../resultados/entrenamiento.md).

#### 10. ¿Por qué decidís tras una espera fija en lugar de esperar a que termine el episodio de alarma?
Porque en tiempo real nadie sabe cuándo va a terminar una alarma que acaba de empezar, y esperar al final avisaría al operador demasiado tarde. Usar el final del episodio para resumir la señal o decidir sería mirar el futuro (*data leakage*). Por eso `build_notifications` decide siempre tras una espera fija (`wait`, 1 h o 6 h) y, si la alarma dura más de 24 h (`max_duration`), abre una decisión nueva cada día.
*Dónde comprobarlo:* [fases-1-y-2.md](fases-1-y-2.md) y [`episodes.py` — `build_notifications`](../../src/esa_audit/episodes.py#L78-L164).

#### 11. ¿Qué es mirar el futuro (*data leakage*) en este proyecto y cómo lo evitáis?
Mirar el futuro es usar en una decisión cualquier dato que todavía no existía en ese instante: el final de un evento, telemetría posterior, escalas calculadas con datos futuros o respuestas del operador antes de que acabe el evento. Lo evitamos en cuatro capas: `simple_descriptor` corta la señal en `decision_time`, `event_examples` solo incluye eventos terminados antes de la ventana (`end < before`), `replay` entrega respuestas solo cuando `fb_time < decision_time`, y una prueba automática comprueba que cambiar el futuro no altera ninguna decisión pasada. Incluso cuando detectamos que SMED cortaba una alarma mirando un corte posterior de telemetría (1/525 tramos), lo corregimos y medimos su sensibilidad.
*Dónde comprobarlo:* [`descriptors.py`](../../src/esa_audit/descriptors.py#L29-L31), [`experiment.py`](../../src/esa_audit/experiment.py#L61), [`replay.py`](../../src/esa_audit/replay.py#L182-L199) y [sensibilidad.md](../resultados/sensibilidad.md).

#### 12. ¿Qué pasó al probar la variante enfocada (F), los pesos aprendidos (P), TSPulse y el plan B?
Ninguna alcanzó el listón fijado antes de medir en el entrenamiento de Mission1 con SMED (1 h / 6 h). F (comparar solo canales que destacan) evitó 11/25 repeticiones pero perdió 4/48 averías (el límite era 1/48). Los pesos aprendidos (P) no pasaron el primer filtro porque su mejora de 1 avería menos confundida (12/48 frente a 13/48) desaparecía al quitar 2003–2004; TSPulse solo (3b) mejoró el reconocimiento de vecinos (10/24 frente a 7/24) pero evitó 0/25 repeticiones; y el plan B (enseñar hasta 3 casos pasados con límite de parecido) solo acertó en 3/24 raros cuando hacían falta 12/24.
*Dónde comprobarlo:* [descriptor-v2.md](../resultados/descriptor-v2.md), [pesos.md](../resultados/pesos.md), [tspulse.md](../resultados/tspulse.md) y [precedentes.md](../resultados/precedentes.md).

#### 13. ¿Por qué falló también la memoria perfecta por clase en Mission1?
Porque en Mission1 hay clases que contienen tanto eventos raros normales como averías reales (en entrenamiento, las clases 2 y 22; en todo Mission1, las clases 2, 14, 15 y 22). Una memoria perfecta que conociera la clase real de cada evento y callara toda clase ya vista como normal evitaría 25/25 repeticiones, pero perdería 12/48 averías (11 de ellas en la clase 22). Ese control demuestra que el límite no es solo de nuestro descriptor: en Mission1, agrupar únicamente por clase es peligroso por naturaleza de los datos.
*Dónde comprobarlo:* [entrenamiento.md](../resultados/entrenamiento.md), [diseño, sección 3](../superpowers/specs/2026-12-26-esa-adb-audit-design.md) y [`controls.py`](../../src/esa_audit/controls.py#L19-L41).

#### 14. ¿Qué pasó al transferir la memoria de Mission1 a Mission2 sin tocar nada?
Como F había fallado en Mission1, el protocolo fijaba transferir la memoria sencilla A (referencia de 7 días, umbral 0,5, con contraste). En el entrenamiento de Mission2 con SMED (1 h / 6 h), A solo evitó 2/183 repeticiones (hacían falta 92/183), perdió 0/13 averías y el azar la igualó o superó en 1.271/2.000 sorteos (63,6 %). Ni siquiera eligiendo umbrales dentro del propio Mission2 se llegó a la mitad: A subió a 5/183 y F quedó en 54/183, mientras que una memoria perfecta por clase habría evitado 173/183 sin perder ninguna de las 13 averías.
*Dónde comprobarlo:* [mission2.md](../resultados/mission2.md) y [mission2-protocolo.md](../resultados/mission2-protocolo.md).

---

### Nivel difícil

#### 15. ¿Por qué los eventos en rachas engañan tanto al evaluar una memoria o un recomendador?
Cuando eventos de la misma clase llegan muy seguidos, reglas tontas que no entienden la telemetría parecen funcionar muy bien. Por ejemplo, en el entrenamiento de Mission1, callar 1 día tras cada aviso (enfriamiento) evita 6/25 repeticiones y pierde 1/48 en 1 h / 1 h solo porque los raros de la clase 22 llegan en racha en la primera ventana. Y en el plan B, 21/24 raros puntuables pertenecen a las clases 14 y 22, y 15/23 llegan justo después de otro de su misma clase: así, enseñar simplemente los 3 normales más recientes acierta 16/24 en Mission1 y 117/160 en Mission2 sin mirar un solo sensor.
*Dónde comprobarlo:* [entrenamiento.md](../resultados/entrenamiento.md), [precedentes.md](../resultados/precedentes.md) y [tspulse-mission2-protocolo.md](../resultados/tspulse-mission2-protocolo.md).

#### 16. ¿Por qué comparáis la memoria con el silencio aleatorio y, en el plan B, con los 3 casos más recientes?
El silencio aleatorio (2.000 sorteos callando el mismo número de avisos que la memoria) comprueba que no estamos ganando solo por callar mucho: como los raros duran mucho tiempo, callar avisos al azar también evita repeticiones. Por ejemplo, en Mission1 con A (1 h / 6 h), callar 17 avisos al azar ya evitaría 2,1 repeticiones de media perdiendo 4,6 averías, mientras que A evita 5 y pierde 2 (solo 25/2.000 sorteos la igualan). En el plan B sin límite, el control de los 3 normales más recientes («el calendario») detecta el efecto racha: iguala los 16/24 aciertos de TSPulse sin mirar la señal, pero delata su peligro porque en las averías muestra solo normales en 45/48 casos en Mission1 y en 13/13 en Mission2.
*Dónde comprobarlo:* [entrenamiento.md](../resultados/entrenamiento.md), [precedentes.md](../resultados/precedentes.md), [tspulse-mission2-protocolo.md](../resultados/tspulse-mission2-protocolo.md) y [`controls.py`](../../src/esa_audit/controls.py#L11-L16).

#### 17. ¿Por qué Mission2 no puede demostrar que una memoria es segura?
Porque tiene muy pocas averías: en todo el periodo de test de Mission2 full solo hay **6 averías** (y 1 en Mission2 light), por lo que el diseño ya avisaba de que sirve para medir repeticiones a gran escala (345 raros de clase vista), no recall ni seguridad. Incluso en su entrenamiento, SMED solo avisa de 13/23 averías (12 en la primera ventana y 0 en la tercera). Con un denominador de 13, perder 0/13 sigue siendo estadísticamente compatible con perder hasta un 20,6 % de averías reales (límite superior exacto unilateral al 95 %; 24,7 % bilateral), y al dejar fuera la primera ventana al elegir umbral, las pérdidas saltan de 0/13 a 8/12 en A y 4/12 en F.
*Dónde comprobarlo:* [diseño, secciones 3 y 6](../superpowers/specs/2026-12-26-esa-adb-audit-design.md), [mission2.md](../resultados/mission2.md) y [tspulse-mission2-protocolo.md](../resultados/tspulse-mission2-protocolo.md).

#### 18. ¿Por qué el test solo se puede abrir una vez y cómo lo garantiza el código?
Si ejecutas en el test, ves qué ha fallado y cambias un umbral o un descriptor, el test queda contaminado: ya no mide cómo funciona el método en datos desconocidos, sino lo bien que se ha adaptado a esos casos concretos. Para impedirlo, el diseño exige congelar el protocolo en un commit limpio antes de ejecutar el test. En [`protocol.py`](../../src/esa_audit/protocol.py#L120-L231), `authorize_run` rechaza cualquier ejecución que toque el test si el protocolo o el código protegido tienen cambios sin confirmar, y `claim_run` crea un registro exclusivo en disco (`open("x")`) para impedir una segunda ejecución silenciosa; si hubiera un fallo real, se documenta el motivo y se conservan los dos resultados.
*Dónde comprobarlo:* [AGENTS.md](../../AGENTS.md), [diseño, sección 7](../superpowers/specs/2026-12-26-esa-adb-audit-design.md) y [`protocol.py`](../../src/esa_audit/protocol.py#L120-L231).

#### 19. Hubo comparaciones secundarias que sí cumplieron los tres criterios: ¿por qué no elegir una de ellas?
En la segunda ronda de Mission1, F con GlobalSTD y hueco de 6 h cumplió en 2/16 comparaciones (7/13 y 8/15 sin perder averías), y en Mission2 transferida, F con GlobalSTD 6 h / 6 h cumplió en 1/32 comparaciones (56/104, 1/12 perdida y 0/2.000 al azar). No se eligen por tres motivos: primero, los protocolos fijaron antes de medir que ninguna secundaria sustituye a la principal (hacerlo después sería *cherry-picking*); segundo, son aciertos aislados entre decenas de comparaciones sobre los mismos eventos; y tercero, con hueco de 6 h GlobalSTD solo detecta 21/53, 28/53 o 12/23 averías, así que no perder las pocas que ve no arregla las muchas que deja escapar.
*Dónde comprobarlo:* [descriptor-v2.md](../resultados/descriptor-v2.md) y [mission2.md](../resultados/mission2.md).

#### 20. En este proyecto has dirigido agentes de IA que escribieron el código: ¿qué hizo la IA y qué hiciste tú?
Los agentes de IA escribieron el código, las pruebas unitarias, los borradores de protocolos e informes, y se revisaron entre sí con modelos de distintos proveedores (por ejemplo, revisiones cruzadas en evaluador, memoria y operador). Yo elegí el tema, aprobé el diseño, tomé las decisiones importantes y reservé las que no se podían tomar sin mí, como abrir el test. Un modelo dirigía el trabajo, me explicaba cada pieza y yo la estudio para poder defenderla. **Ajusta esta respuesta a lo que hayas hecho de verdad, y no digas que revisaste algo que no has revisado.** Si no puedes explicar una parte, es mejor reconocerlo.
*Dónde comprobarlo:* [AGENTS.md](../../AGENTS.md), [diseño, secciones 2, 4 y 9](../superpowers/specs/2026-12-26-esa-adb-audit-design.md) y [fase-0.md](fase-0.md).

### Resultados añadidos después de escribir la guía

#### 21. ¿Silenciar avisos solo retrasa al operador o también puede hacerle perder averías?
En Mission1 con SMED, A vio a tiempo 46/48 averías, retrasó 0/48 y perdió 2/48, mientras que F vio a tiempo 43/48, retrasó 1/48 (5:32) y perdió 4/48. En Mission1 con GlobalSTD, A vio a tiempo 31/35, retrasó 1/35 (24:00) y perdió 3/35, y F vio a tiempo 34/35, retrasó 0/35 y perdió 1/35. El informe compara además con silencios al azar: en Mission1 con SMED el azar retrasó 3.138/96.000 casos con A y 4.451/96.000 con F, y recuerda que un retraso bajo puede coexistir con muchas pérdidas. Todo este análisis es exploratorio y solo de entrenamiento.
*Dónde comprobarlo:* [retraso.md](../resultados/retraso.md).

#### 22. ¿Cuánto baja el volumen de avisos por semana con cada memoria?
En Mission1 con GlobalSTD, A baja de 21,37 a 12,34 avisos por semana (sin anotación de 6.571 a 3.760) y F de 21,37 a 18,23 (de 6.571 a 5.835). En Mission2 con SMED, F baja de 3,78 a 1,98 avisos por semana (sin anotación de 70 a 50) y A de 3,78 a 3,59 (de 70 a 68). Una semana equivale a `valid_hours / 168` y los avisos sin anotación se dan como recuento, no como falsas alarmas seguras. Todo es exploratorio y de entrenamiento.
*Dónde comprobarlo:* [operador.md](../resultados/operador.md).

#### 23. ¿Cuántas repeticiones evitadas compensan una avería perdida?
El cociente repeticiones evitadas / averías perdidas es el máximo precio tolerable: compensa solo si una avería vale menos de ese número de repeticiones. En Mission1 con SMED, A evita 5/25 repeticiones avisadas y pierde 2/48 averías avisadas (cociente 2,50), y F evita 11/25 y pierde 4/48 (cociente 2,75); con GlobalSTD, A evita 1/17 y pierde 3/35 (cociente 0,33) y F evita 7/17 y pierde 1/35 (cociente 7,00). Cuando no se pierde ninguna (`k = 0`) no se divide: para A en Mission2 el límite superior unilateral exacto al 95 % es 28,3 % con GlobalSTD (0/9) y 20,6 % con SMED (0/13), y el informe no propone un precio para una avería.
*Dónde comprobarlo:* [operador.md](../resultados/operador.md) y [operador-punto-equilibrio.csv](../resultados/operador-punto-equilibrio.csv).

#### 24. ¿El techo por clase publicado infla lo que se podría evitar en Mission2?
El control publicado `perfect_class` supone conocer una clase en cuanto termina su primer evento raro, aunque no haya recibido respuesta; el control estricto empieza con las clases del archivo previo y solo incorpora después las clases de raros ya terminados y las respuestas «normal» que llegaron a avisos emitidos, y emite si el aviso contiene clases no conocidas o no hay anotación. En la pareja principal (1 h / 6 h) el estricto con archivo coincide con el publicado en 173/183 repeticiones evitadas y no pierde ninguna de las 13 averías avisadas (0/13). Sin archivo se queda en 169/183, y si además olvidara todo al empezar cada una de las tres ventanas evitaría 155/183 (64, 46 y 45). Este techo solo se calcula para Mission2, no para Mission1.
*Dónde comprobarlo:* [operador.md](../resultados/operador.md) y [operador-mission2-estricto.csv](../resultados/operador-mission2-estricto.csv).

#### 25. ¿Por qué los 183 avisos repetidos de Mission2 no son 183 casos independientes?
Porque muchos eventos raros de la misma clase llegan en racha: una racha continúa si el inicio de un evento está a D días o menos del inicio anterior de esa clase, y al agruparlos en Mission2 los 183 avisos repetidos pasan a 164 rachas con D = 1 día, 123 con D = 3, 76 con D = 7 y 24 con D = 30. Las averías avisadas de Mission2 pasan de 13 eventos a 13, 12, 8 y 7 rachas para D = 1, 3, 7 y 30, y en Mission1 las 25 repeticiones pasan a 19, 18, 18 y 17 (y las 48 averías a 47, 43, 42 y 35). El informe no calcula rachas evitadas por A o F porque los resultados publicados no incluyen decisiones por evento, y avisa de que tratar cada aviso de una misma racha como independiente cuenta varias veces un mismo episodio y deja la incertidumbre artificialmente estrecha.
*Dónde comprobarlo:* [operador.md](../resultados/operador.md) y [operador-rachas.csv](../resultados/operador-rachas.csv).

#### 26. ¿Cuánto tarda y cuánta memoria ocupa la memoria sencilla, y demuestra eso que sirve a bordo?
Esta medición es **solo con datos sintéticos**: no ha leído telemetría real, no ha tocado el test y no demuestra que funcione a bordo de un satélite. Con 58 canales cada 30 s, describir un aviso tardó una mediana de 10,27 ms (p95 17,93 ms) y decidir con 10.000 casos 13,681 ms (p95 15,991 ms), con un pico de `tracemalloc` de 28.001.088 B; con 47 canales cada 18 s fue 11,25 ms (p95 13,82 ms) describir y 12,779 ms (p95 15,560 ms) decidir con 10.000 casos. Cada vector ocupa 1.392 B con 58 canales y 1.128 B con 47 (tres `float64` por canal), y 10.000 casos ocupan 13.920.000 B y 11.280.000 B respectivamente; el pico de `tracemalloc` mide una operación con los casos ya construidos y no incluye todo el proceso ni la rejilla. Para hablar de a bordo habría que medir en el hardware de vuelo real y con el proceso completo, y TSPulse no se midió aquí.
*Dónde comprobarlo:* [coste-memoria.md](../resultados/coste-memoria.md).

#### 27. ¿En qué orden se hicieron los protocolos y qué demuestra el registro?
El registro enlaza cada protocolo con su informe y sus commits: entrenamiento, descriptor v2 (F), transferencia a Mission2, diagnóstico de casos parecidos, pesos aprendidos, paneles de casos pasados, recuperación de muestras anotadas, sensibilidad, TSPulse en Mission1 y TSPulse en Mission2, que aún no se ha medido. Las fechas son fechas de commit de Git en CET, y el registro avisa de que es interno y no es una preinscripción pública ni un registro de sello de tiempo confiable. Git confirma la ascendencia de reglas e informes en varios casos, pero no prueba por sí solo cuándo se ejecutó cada análisis, y el registro anota comparaciones exploratorias y cambios de regla como el veredicto `700dcd4` de los paneles de casos pasados.
*Dónde comprobarlo:* [protocol/README.md](../protocol/README.md).

---

## 4. Cinco ejercicios cortos para comprobar que lo entiendes

Intenta resolverlos en papel antes de mirar las soluciones al final.

### Ejercicio 1: Seguir a mano una decisión de `NearestMemory`
Tienes una memoria con `threshold = 0,5` y `TIE = 1e-9`. Llegan los resultados de `_distances` para un aviso nuevo frente a tres ejemplos guardados:
- `ex_1` (`normal`): distancia `0,42`
- `ex_2` (`normal`): distancia `0,55`
- `ex_3` (`anomaly`): distancia `0,42`

Responde:
1. Con `contrast = False`, ¿la memoria emite o silencia? Si silencia, ¿qué `reason` devuelve?
2. Con `contrast = True`, ¿la memoria emite o silencia? ¿Por qué?
3. Si `ex_3` (`anomaly`) estuviera a distancia `0,4200000005` (`0,42 + 5e-10`), ¿qué pasaría con `contrast = True`?

### Ejercicio 2: Episodios y avisos en `build_notifications`
Tienes `gap = 1 h`, `wait = 6 h` y `max_duration = 24 h`. El detector produce tres tramos activos ya unidos:
- Tramo A: `00:00` a `00:30`
- Tramo B: `01:15` a `02:00`
- Tramo C: `03:30` a `04:00`

Responde:
1. ¿Cuántos episodios se forman?
2. ¿Cuáles son `window_start` y `decision_time` de cada aviso?
3. Si el tramo C en vez de terminar a las `04:00` terminara a las `28:00` (24 horas y media después de empezar), ¿cuántos avisos generaría ese episodio?

### Ejercicio 3: Causalidad en `replay`
Hay dos avisos y un evento real `E1` de categoría `rare` que va de `10:00` a `14:00`:
- Aviso 1: `decision_time = 12:00`, asociado a `E1`.
- Aviso 2: `decision_time = 13:30`, asociado a `E1`.

Responde:
1. Cuando se decide el Aviso 2 a las `13:30`, ¿ha aprendido ya la memoria la respuesta del Aviso 1? ¿Por qué?
2. Si el Aviso 1 hubiera sido **silenciado** por la memoria, ¿aprendería la memoria algo a las `14:00`?
3. Si el Aviso 1 estuviera asociado a `E1` (`rare`, acaba a las `14:00`) y a la vez a `E2` (`anomaly`, acaba a las `16:00`), ¿qué etiqueta aprendería la memoria y a qué hora llegaría?

### Ejercicio 4: Aplicar el veredicto de tres criterios
En un experimento, el detector sin memoria avisa de `20/30` averías y `16/20` raros conocidos. Con la memoria, avisa de `19/30` averías y `8/20` raros conocidos. En `n = 2.000` silencios aleatorios, `k = 98` igualan o mejoran a la memoria a la vez en repeticiones evitadas y averías perdidas.

Comprueba paso a paso:
1. ¿Es evaluable?
2. ¿Cumple el criterio (a) de reducción de repeticiones?
3. ¿Cumple el criterio (b) de averías perdidas?
4. ¿Cumple el criterio (c) de control aleatorio usando `(k + 1) / (n + 1) < 0,05`? ¿Cuál es el veredicto final?

### Ejercicio 5: Detectar tres trampas metodológicas
Indica qué falla en cada afirmación y cómo se evita en este proyecto:
1. *«En Mission2, la variante F con GlobalSTD (6 h / 6 h) evitó 56/104 repeticiones, perdió solo 1/12 averías y ningún silencio al azar de 2.000 la igualó. Por tanto, hemos encontrado una memoria que funciona.»*
2. *«En el entrenamiento de Mission2, la memoria A perdió 0/13 averías, así que demuestra que no oculta averías.»*
3. *«En Mission1 sin límite de distancia, TSPulse acertó 16/24 raros (frente a 6,46/24 al azar y 0/2.000 repartos iguales), así que la forma de la señal resuelve el problema.»*

---

### Soluciones

#### Solución del Ejercicio 1
1. Con `contrast = False`, **silencia** y devuelve `Decision(False, "ex_1")`, porque `ex_1` es el normal más cercano (`0,42 <= 0,5`) y sin contraste no se miran las averías ([`memory.py`](../../src/esa_audit/memory.py#L114-L121)).
2. Con `contrast = True`, **emite** (`Decision(True)`), porque `0,42 >= 0,42 - 1e-9`: el aviso está igual de cerca de una avería conocida que del normal más cercano ([`memory.py`](../../src/esa_audit/memory.py#L118-L120)).
3. También **emite**, porque `0,4200000005 - 1e-9 = 0,4199999995`, y `0,42 >= 0,4199999995`. El margen `TIE = 1e-9` hace que, ante una diferencia tan pequeña que podría deberse al redondeo, la memoria opte por emitir y no silenciar.

#### Solución del Ejercicio 2
1. **2 episodios.** Entre el tramo A (acaba `00:30`) y el B (empieza `01:15`) hay `45 min <= 1 h`, así que se unen en el episodio 0. Entre el B (acaba `02:00`) y el C (empieza `03:30`) hay `1 h 30 min > 1 h`, así que C abre el episodio 1 ([`episodes.py`](../../src/esa_audit/episodes.py#L126-L128)).
2. Episodio 0: `window_start = 00:00`, `decision_time = 06:00`. Episodio 1: `window_start = 03:30`, `decision_time = 09:30` ([`episodes.py`](../../src/esa_audit/episodes.py#L144-L148)).
3. **2 avisos** en el episodio 1: el primero abre a las `03:30` (`decision_time = 09:30`); como el episodio sigue activo más allá de `03:30 + 24 h = 27:30` (termina a las `28:00`), se abre un segundo aviso en `window_start = 27:30` con `decision_time = 33:30` ([`episodes.py`](../../src/esa_audit/episodes.py#L150-L156)).

#### Solución del Ejercicio 3
1. **No.** Aunque el Aviso 1 se emitió a las `12:00`, la respuesta del operador simulado llega cuando termina `E1`, es decir, a las `14:00`. A las `13:30` todavía no se cumple `fb_time < decision_time`, así que la memoria aún no ha llamado a `learn` ([`replay.py`](../../src/esa_audit/replay.py#L182-L184)).
2. **No.** En `replay`, si `emitted` es `False` no se genera ninguna respuesta (`if emitted:`, [`replay.py`](../../src/esa_audit/replay.py#L190)), porque el operador nunca vio ese aviso.
3. Aprendería `"anomaly"` (ante cualquier mezcla de avería y raro siempre manda la avería) y la respuesta llegaría a las `16:00`, que es el `latest_end` de los eventos asociados ([`replay.py`](../../src/esa_audit/replay.py#L113-L116)).

#### Solución del Ejercicio 4
1. **Sí es evaluable:** el detector sin memoria avisa de `20 >= 10` averías y `16 >= 10` raros conocidos ([`verdict.py`](../../src/esa_audit/verdict.py#L18-L19)).
2. **Sí cumple (a):** evita `16 - 8 = 8` repeticiones de `16` (`8/16 = 50 %`, y `2 * 8 >= 16`).
3. **Sí cumple (b):** pierde `20 - 19 = 1` avería (`1/20`), y el máximo permitido es `1`.
4. **Sí cumple (c):** `(k + 1) / (n + 1) = 99 / 2.001 = 4,948 % < 5 %` (comprobado en enteros: `20 * 99 = 1.980 < 2.001`). Como es evaluable y cumple (a), (b) y (c), el veredicto es **`useful`** ([`verdict.py`](../../src/esa_audit/verdict.py#L116-L135)).

#### Solución del Ejercicio 5
1. **Elección a posteriori de una secundaria (*cherry-picking*).** El protocolo fijó antes de medir que la comparación principal era A transferida con SMED (1 h / 6 h) y que F ya estaba abandonada tras fallar en Mission1. Además, es 1 sola de 32 comparaciones y con hueco de 6 h GlobalSTD solo avisa de `12/23` averías ([mission2.md](../resultados/mission2.md)).
2. **Denominador demasiado pequeño.** Perder `0/13` averías no demuestra seguridad: su límite superior exacto al 95 % unilateral es del `20,6 %`, y además `12/13` averías estaban en una sola ventana ([mission2.md](../resultados/mission2.md)).
3. **Fila exploratoria y efecto racha sin control de calendario.** Esa fila era exploratoria sobre datos ya vistos varias veces y, sin mirar la señal, enseñar los 3 normales más recientes también acierta `16/24` porque los raros llegan en rachas (aunque en averías falle en `45/48`). Por eso no cambia el veredicto y motivó la comprobación con protocolo cerrado frente al calendario en Mission2 ([precedentes.md](../resultados/precedentes.md), [tspulse-mission2-protocolo.md](../resultados/tspulse-mission2-protocolo.md)).
