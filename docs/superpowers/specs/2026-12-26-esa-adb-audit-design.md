# ESA-ADB Audit: diseño

Fecha: 2026-12-26 · Estado: **aprobado por el usuario el 2026-12-26** · Repo: `esa-adb-audit` (privado)

Las decisiones marcadas con **[propuesta]** son del director (Claude) y se pueden corregir. El dossier original sigue siendo la referencia de fuentes; si algo lo contradice, manda este documento.

## 1. Qué hacemos y por qué

Los operadores de satélites reciben avisos de cosas raras que son normales: maniobras, reinicios planificados. ESA pide que un detector avise **solo la primera vez** que aparece un tipo de evento raro y calle en las siguientes (requisito R7 de sus operadores; apéndice C.2.5 del paper DMLR 2026). Su benchmark no lo implementa.

**Pregunta principal:** ¿puede un detector aprender de «esto es normal» y dejar de repetir avisos, sin callarse averías reales?

1. ¿Cuántas veces repite cada detector un aviso sobre un tipo de evento ya conocido?
2. ¿Cuánto lo reduce una memoria del operador, y cuántas averías cuesta?
3. ¿Cuánto aporta el histórico y cuánto seguir aprendiendo de las respuestas del operador?

**Qué entregamos:** una herramienta open source que recibe los avisos de cualquier detector, deja que el operador los marque como «normal» o «avería», y no repite los que se parecen a algo ya confirmado como normal, enseñando el caso que lo justifica. La evaluación es la prueba de que no oculta averías.

**Para quién:** equipos que vigilan telemetría y quien evalúa detectores antes de usarlos en operaciones. **Para el autor:** un proyecto de portfolio que pueda defender en una entrevista técnica.

## 2. Objetivos y límites

**Objetivos**
- Reproducir al menos una cifra oficial, o explicar con pruebas por qué no sale.
- Un evaluador probado que separe averías, raros conocidos, raros nuevos y avisos sin anotación.
- Una memoria del operador, con una versión sencilla y otra con un modelo preentrenado, comparadas con controles justos.
- Una herramienta que se pueda instalar y probar con telemetría real.
- Un informe que se regenere con comandos.

**Fuera de alcance:** entrenar una red desde cero, cloud, usuarios y permisos, conexión con sistemas reales de satélites, Mission3, afirmar que sirve para satélites en operación.

**Sería un fracaso aunque funcionase:** ajustar algo mirando el test, dar porcentajes sin numerador y denominador, o que el autor no sepa explicar una parte.

## 3. Lo que ya sabemos de los datos

Contado el 2026-12-26 con las etiquetas de Zenodo v2 (test: Mission1 desde 2007-01-01, Mission2 desde 2001-10-01; tiempo anonimizado).

| Test | Averías | Raros | Raros de clase vista en entrenamiento | Primera aparición | Repetición de clase nueva |
|---|---:|---:|---:|---:|---:|
| Mission1 light | 29 | 36 | 27 | 2 | 7 |
| Mission1 full | 55 | 36 | 27 | 2 | 7 |
| Mission2 light | 1 | 349 | 339 | 7 | 3 |
| Mission2 full | 6 | 356 | 345 | 7 | 4 |

Consecuencias:

- **Mission2 no coincide con la tabla 22 del paper** (4/345 y 9/352). Causa desconocida. Se documenta y se publican los IDs; no se corrige nada a mano.
- **La misma clase puede ser avería o rutina.** En Mission1 hay cuatro clases con ambas categorías (2, 14, 15 y 22), y 4 de las 55 averías del test pertenecen a ellas. Una memoria que calle «por tipo» puede callar averías: es el riesgo central.
- **La ventana oficial de validación no basta** para ajustar la memoria: en Mission1 tiene 4 averías y 1 raro. Se ajusta con validación temporal dentro del entrenamiento (59 averías, 41 raros).
- **Los raros duran mucho** (mediana de 31 h en Mission1, máximo de 569 h). Un aviso al azar puede caer dentro, así que hace falta un control aleatorio.
- **Seis averías del test de Mission1 se solapan en el tiempo con un raro.** Se tratan aparte.

Ya hemos visto los recuentos y las clases del test. Ningún resultado de detectores propios sobre el test se ha visto todavía. El informe lo dirá.

## 4. Enfoques considerados

| Enfoque | A favor | En contra |
|---|---|---|
| A. Solo auditoría de detectores | Menor riesgo | Brancato y Lucchetti ya cubren gran parte |
| **B. Auditoría corta + memoria del operador (elegido)** | Responde a una petición explícita de ESA; más propio | Pocos eventos; puede salir negativo |
| C. Entrenar desde cero un modelo que distinga raros de averías | Más vistoso | Pocos ejemplos, sobreajuste probable, difícil de defender |

El usuario eligió B el 2026-12-26 y pidió que el resultado fuera algo real y utilizable, y usar un modelo preentrenado en lugar de entrenar uno.

## 5. Cómo funciona

```text
telemetría → detector → episodios de aviso → memoria → avisos emitidos → evaluador
                                               ↑                │
                                               └─ operador simulado
```

### 5.1 Detectores
1. **GlobalSTD** (5σ), implementación propia. Sirve para la réplica: Mission1 light, solo averías, recall publicado de 0,241.
2. **SMED**, ejecutado desde el repo de sus autores con commit fijo.
3. **Telemanom-ESA-Pruned**, usando las predicciones publicadas, sin entrenar. Si la descarga no está disponible, se usa Robust OOL del repo de SMED.

Isolation Forest es opcional y solo entra cuando lo anterior esté cerrado. Un detector no se modifica para favorecer a la memoria.

### 5.2 Episodios y notificaciones **[propuesta]**
- Un **episodio** es un tramo de aviso, uniendo todos los canales objetivo. Los tramos separados por menos de un hueco fijo se agrupan, pero se conservan los intervalos activos originales: un hueco nunca cuenta como detección.
- El operador recibe **notificaciones**. Cada episodio genera una decisión tras una espera fija: emitir o callar. No se cambia después.
- Si el episodio supera una duración máxima, se abre una decisión nueva. Así, un silencio largo no tapa indefinidamente lo que ocurra después.
- Hueco, espera y duración máxima se fijan con entrenamiento y son iguales para todos los detectores.

### 5.3 Memoria **[propuesta]**
- El **descriptor** resume la telemetría de todos los canales objetivo en la ventana de decisión. No depende del detector, así que sirve igual para predicciones publicadas. Se comparan tres:
  1. **Sencillo:** magnitud, dirección y variabilidad frente al pasado reciente.
  2. **Preentrenado:** la representación de [TSPulse](https://huggingface.co/ibm-granite/granite-timeseries-tspulse-r1) (IBM, Apache-2.0, 1 M de parámetros), en su variante para búsqueda por similitud, con revisión fija y sin reentrenar.
  3. **Combinado:** los dos. TSPulse busca ser robusto a cambios de magnitud, y aquí la magnitud puede distinguir una avería.
- El descriptor del resultado principal se elige con entrenamiento, junto con los demás parámetros. En el test se informan los tres.
- **Es causal:** solo usa datos hasta el momento de decidir. La espera se informa como retraso del aviso.
- **Memoria simple:** calla si la notificación se parece lo bastante a algo confirmado como normal.
- **Memoria con contraste:** además guarda averías confirmadas, y no calla si se parece más a una avería.
- La similitud es vecino más cercano: cada silencio se explica enseñando el ejemplo que lo causó.

### 5.4 Operador simulado **[propuesta]**
- Responde con la etiqueta real **solo a notificaciones emitidas**. Si la memoria calla, no hay respuesta.
- La respuesta se refiere a lo anotado en la ventana de decisión, no a lo que ocurra después. Llega cuando terminan esos eventos y nunca antes de la emisión.
- Decisiones y respuestas se procesan en orden cronológico. Una prueba obligatoria comprueba que cambiar el futuro no altera decisiones pasadas.
- Si coinciden una avería y un raro, responde «avería».
- Si no hay ninguna anotación, no responde. Como análisis secundario, responde «normal».
- Es un operador perfecto. Es una limitación y se declara.

### 5.5 Variantes de memoria
- **Histórico + aprendizaje (principal):** empieza con todos los eventos raros y averías etiquetados antes del test, los avisara o no el detector. De cada uno se toman descriptores en varios momentos fijos.
- **Histórico congelado:** igual, pero no aprende durante el test. La diferencia con la principal es lo que aporta aprender.
- **Vacía:** solo aprende durante el test.

### 5.6 Controles
- Sin memoria.
- **Silencio aleatorio:** calla al azar el mismo número de notificaciones que la memoria, muchas repeticiones con semilla. Se cuentan notificaciones porque es lo que la memoria decide: un episodio largo genera varias.
- **Enfriamiento:** calla durante un tiempo fijo tras cada aviso.
- **Memoria perfecta por clase:** usa la clase real. No es un método; muestra cuánto se podría ganar y cuántas averías se callarían agrupando por clase.

### 5.7 Herramienta **[propuesta]**
- API y página web sencilla en local: lista de avisos, gráfica de la señal, botones «normal» y «avería», y avisos silenciados con el caso que lo justifica.
- Los silenciados se pueden consultar siempre y recuperar; nunca se borran.
- Las respuestas se guardan en SQLite.
- Incluye una demostración que reproduce un tramo de Mission1 del entrenamiento, con su atribución.
- Usa **el mismo código** de memoria que la evaluación. Si fueran dos, las pruebas no demostrarían nada sobre la herramienta.

## 6. Cómo se mide

Todo se cuenta por ID de evento y con numerador y denominador. Un evento está **avisado** si una notificación emitida estaba activa dentro de uno de sus intervalos anotados durante la ventana de decisión. Una maniobra que dispara un aviso de dos días no cuenta como detección de las averías que ocurran después.

Como análisis secundario se da también el solape completo del episodio, que es lo habitual en otros trabajos. Las cifras de ambos no se mezclan.

| Métrica | Definición |
|---|---|
| Recall de averías | averías avisadas / averías |
| **Averías perdidas por la memoria** | avisadas sin memoria y calladas con ella, con sus IDs |
| **Tasa de repetición** | raros conocidos avisados / raros conocidos |
| Raros nuevos avisados | informativo; no penaliza |
| Avisos sin anotación | notificaciones fuera de toda anotación por 1.000 h válidas del dataset |

- **Raro conocido:** su clase ya tuvo un evento raro terminado antes, en entrenamiento o en test. Se define con las etiquetas, así que el denominador es igual para todos los detectores (hasta 34 en Mission1).
- La tasa se desglosa según si la memoria había recibido o no una confirmación de esa clase: «conocido» no siempre significa «aprendido».
- Se repite el análisis con clase + subclase para ver si cambia la conclusión.
- Los raros solapados con una avería salen de la tasa de repetición y se informan aparte.
- La métrica oficial (corrected event-wise) se calcula con el código de ESA y solo se usa para la réplica.

**Resultado principal:** Mission1 full, memoria con contraste, histórico + aprendizaje. Mission2 full mide la reducción de repeticiones a gran escala; con 6 averías no permite concluir nada sobre recall.

**Criterio fijado antes del test [propuesta].** Un detector es evaluable si, sin memoria, avisa de al menos 10 averías y 10 raros conocidos. Entonces la memoria es útil si cumple las tres:

- (a) reduce la tasa de repetición al menos a la mitad;
- (b) pierde como mucho 1 avería;
- (c) menos del 5 % de los silencios aleatorios iguala a la vez su reducción y sus pérdidas.

Si no se cumple, o ningún detector es evaluable, se publica igual.

## 7. Reglas para no hacernos trampas
- El protocolo y los parámetros se congelan en un commit antes de ejecutar el test.
- El código se niega a evaluar el test si la configuración no coincide con la congelada.
- El test principal se ejecuta una vez. Si aparece un error, se corrige, se documenta y se conservan ambos resultados.
- Ningún descriptor, umbral ni hueco se decide mirando el test.
- Mission1 light está dentro de full: se desarrolla solo con su parte de entrenamiento. La réplica oficial muestra únicamente cifras agregadas hasta que el protocolo esté congelado.

**Cómo se eligen los parámetros [propuesta]:** hay una sola configuración para todos los detectores y las dos misiones. Se elige con ventanas temporales sucesivas dentro del entrenamiento de Mission1, usando GlobalSTD y SMED. Entre las que pierden como mucho el 10 % de las averías avisadas, sumando ventanas, gana la que menos repite; en empate, la que menos calla. Telemanom y Mission2 la reciben sin ajustar nada, lo que además prueba si se generaliza.

## 8. Software y equipos
- Python con `uv`, pandas, PyArrow, scikit-learn, PyTorch, matplotlib, pytest y ruff. CLI sencilla. FastAPI para la herramienta.
- MLflow en local para registrar experimentos. Docker solo para empaquetar la entrega final.
- Módulos separados: datos, manifiesto de eventos, detectores, episodios, memoria, operador, evaluación, informe y herramienta. Cada uno se prueba por separado.
- Los canales del dataset vienen como pickles de pandas, que pueden ejecutar código al abrirse. Solo se abren tras comprobar el MD5 oficial del ZIP, y se convierten a Parquet.
- Datos fuera de Git. Cada ejecución guarda configuración, commit, versiones, semilla, tiempo y memoria.
- Portátil (14 GB de RAM): código, tests y pruebas pequeñas. PC (32 GB): ejecuciones completas. WSL y Docker solo si hacen falta para el código oficial.

## 9. Forma de trabajar
- Los agentes escriben el código. Claude dirige e integra. El usuario revisa y decide.
- Exigente: Astra (esfuerzo medio) u Opus. Media: Gemini Neon (esfuerzo medio). Básica: DeepSeek por OpenCode. Mínima: Copilot.
- Una rama y un PR por tarea. Evaluador, memoria y operador los revisa un modelo de otro proveedor.
- **Puerta de comprensión:** antes de fusionar, Claude explica al usuario qué hace el cambio y por qué. El estudio a fondo se hace al terminar, antes de las entrevistas (decisión del usuario del 2026-12-27). Las preguntas y respuestas se guardan en `docs/entrevista/`.
- `AGENTS.md` contiene las reglas; `CLAUDE.md` remite a él. Los skills se crean cuando un proceso se repita.
- Las decisiones importantes se anotan en `docs/decisiones/`.

## 10. Fases

Sin fechas. Cada fase se cierra cuando se cumple su salida.

| Fase | Salida | Qué aprende el usuario |
|---|---|---|
| 0. Repo y agentes | Repo privado, reglas, CI en verde | Git, PR, CI |
| 1. Datos y manifiesto | Recuentos de la sección 3 regenerados por código | Series temporales, etiquetas, versiones |
| 2. Evaluador | Pasa casos sintéticos hechos a mano | Métricas, fugas de datos |
| 3. Detectores | Réplica de GlobalSTD; tres salidas en formato común | Detección de anomalías |
| 4a. Memoria sencilla | Funciona de punta a punta en entrenamiento | Aprendizaje con pocos ejemplos |
| 4b. Memoria con TSPulse | Tres descriptores comparados; configuración elegida solo con entrenamiento | Modelos preentrenados, embeddings, MLOps |
| 5. Test | Protocolo congelado y ejecución única | Validez experimental, estadística |
| 6. Herramienta | Demo que funciona en un equipo limpio | API, producto, empaquetado |
| 7. Informe | Informe, README en inglés, repaso de entrevista | Comunicar resultados |

En la fase 1 se hace también una búsqueda a fondo de trabajos previos. Si alguien ya ha publicado esta evaluación, se replantea la aportación antes de seguir.

**Ampliación opcional, después de la fase 7:** ajustar TSPulse con los datos de entrenamiento y ver si mejora. No es necesaria para terminar el proyecto.

## 11. Decisiones del constructor
Nombres, formato de ficheros, detalles de la CLI, tamaño exacto de la rejilla de parámetros y estilo de las figuras.
