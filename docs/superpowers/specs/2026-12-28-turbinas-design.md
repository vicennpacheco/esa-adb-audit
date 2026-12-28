# Diseño: memoria de avisos para turbinas eólicas

Fecha: 2026-12-28 · Estado: propuesta para decisión del usuario · Datos inspeccionados: solo Kelmarsh 2020

## 1. Alcance y hechos

La ampliación pregunta si una memoria puede reducir avisos repetidos sobre sucesos normales en turbinas, sin ocultar averías. Esta fase es solo investigación y diseño: no se ha ejecutado ningún detector ni memoria. Solo se descargó el ZIP oficial de Kelmarsh 2020 y se comprobó su MD5 antes de leer sus CSV.

**Comprobado en la muestra:** hay seis turbinas. Al agrupar por turbina los registros de estado contiguos (hueco de hasta una hora), salen 66 episodios IEC `Forced outage` y 98 episodios candidatos a parada normal, de `Scheduled Maintenance`, `Requested Shutdown` y `Out of Electrical Specification`. Diez pares de episodios de distinta etiqueta se solapan en una misma turbina. Con la regla de viento descrita abajo, la AUC es 0,737 (53 averías y 97 normales puntuables de 66 y 98). No reproduce exactamente el 0,735 apuntado; faltan 13 ventanas de avería y una normal por no tener seis medidas válidas. Estos números describen una regla de agrupación, no una verdad universal sobre cada parada.

**Pendiente:** comprobar en más años si las categorías y los códigos representan sucesos normales repetidos con suficiente consistencia. `Technical Standby` no se incluye todavía: agrupa varios tipos de operación y no debe etiquetarse todo como normal sin revisar sus códigos. El viento previo es un control fuerte; su AUC se define y se informa en el inventario, no se usa para elegir etiquetas.

## 2. Etiquetas y señales

- **Avería:** un episodio con `IEC category = Forced outage`. Se conserva su código y turbina. No se concluye que toda avería tenga una etiqueta completa ni que los registros solapados sean eventos independientes.
- **Raro normal:** un episodio de un código IEC revisado previamente como operación normal y que reaparece. La clase es `(turbina, IEC category, Code)`; es conocida si un episodio de esa clase terminó antes de que empiece el actual. Una clase que solo apareció como avería no se considera normal conocida. La etiqueta no se deduce de que el evento sea frecuente ni de que la turbina haya parado. Como primera lista candidata se revisan `Scheduled Maintenance`, `Requested Shutdown` y `Out of Electrical Specification`; las categorías ambiguas se dejan sin etiqueta hasta que el usuario las decida.
- **No usar para detectar ni describir el evento:** `Power`, producción/energía, potencia teórica o perdida, estados y códigos de `Status_*.csv`, y cualquier indicador derivado de parada. Potencia cero y las banderas de estado delatan la respuesta que se quiere predecir. Las etiquetas se usan solo para evaluar y para respuestas del operador simulado.
- **Control de viento:** el viento medido antes del inicio se permite como control, no como evidencia de la memoria. La señal debe tener definición fija, causal y compartida por turbinas; se compara a igual número de silencios.
- **Detector propuesto:** detector no supervisado y sencillo sobre sensores físicos continuos disponibles y estables (por ejemplo, vibración y temperaturas de componentes). Se ajusta por turbina solo con entrenamiento, usa estadísticas robustas del pasado y entrega intervalos de aviso. Las variables y el umbral se fijan con entrenamiento; si no hay señales físicas suficientes, se para en vez de sustituirlas por potencia o estados.

La memoria solo describe datos disponibles hasta la decisión. Una ventana de aviso que incluye una avería posterior no puede usarla para decidir un silencio anterior.

## 3. Seis turbinas y partición

**Partición principal propuesta:** las seis turbinas juntas por fecha UTC: entrenamiento/desarrollo hasta `2020-12-31 23:59:59`; test cerrado desde `2021-01-01 00:00:00`. El ZIP de 2020 queda solo en entrenamiento/desarrollo. No se han descargado ni inspeccionado otros años ni datos de Penmanshiel. Antes de obtener el test se fijan categorías, sensores, detector, huecos, espera, memoria y métricas en un commit; el código debe negarse a evaluar si la configuración no coincide.

Se mantiene una memoria y una calibración separadas por turbina para no mezclar diferencias de máquina. La métrica principal agrupa resultados de las seis, pero se publican también seis filas por turbina y numerador/denominador; seis turbinas no son seis experimentos independientes. No se ajusta nada tras ver resultados de test. Una prueba de transferencia entre turbinas puede ser secundaria, siempre que se congele con entrenamiento y no sustituya el test temporal.

## 4. Evaluación y controles

Un adaptador transforma cada registro confirmado en evento/intervalo y cada salida del detector en intervalos activos. Los identificadores incluyen turbina. Se invocan `episodes.py`, `replay.py` y `evaluation.py` sin modificarlos: los episodios se construyen por turbina y luego se combinan con IDs únicos; el replay conserva el orden temporal global y una memoria separada por turbina.

Se comparan el detector sin memoria y la memoria con el mismo flujo de avisos. Son obligatorios:

1. **Viento previo:** una regla fijada con entrenamiento que ordene avisos por viento anterior, con el mismo presupuesto de silencios que la memoria. En el inventario, la AUC de la muestra se calcula sin umbral: avería como clase positiva, viento medio de los seis registros de `Wind speed Sensor 2` en los 60 minutos anteriores al inicio, y AUC por rangos con empates promediados. Solo entran eventos con seis valores válidos.
2. **Normales más recientes:** callar el mismo número de avisos que la memoria usando los ejemplos normales confirmados más recientes disponibles en ese instante. No se consultan etiquetas futuras.
3. **Azar:** callar el mismo número de avisos en 2.000 repartos, semilla 0. Se informa la fracción de repartos que iguala o mejora la reducción de repetición sin aumentar las averías perdidas.

**Éxito propuesto, antes de abrir el test:** la tasa de repetición es episodios normales conocidos avisados / episodios normales conocidos sin solape con averías; la memoria debe reducirla al menos a la mitad frente al detector sin memoria. Puede perder como máximo 1 avería de las que el detector base avisó. A igual número de silencios, debe reducir más repeticiones que los controles de viento y de normales más recientes; menos del 5 % de los 2.000 repartos aleatorios puede igualar a la vez su reducción y sus averías perdidas. Se publican todos los numeradores y denominadores, incluidos avisos sin etiqueta, solapes y resultados por turbina. Si el test no permite evaluar suficientes averías o sucesos normales repetidos, el resultado es inconcluso, no éxito. El protocolo se congela antes de una única ejecución del test.

## 5. Decisiones del usuario y salida «no seguir»

**Recomiendo:** tratar 2020 como desarrollo, cerrar el test desde 2021, mantener memoria por turbina y no silenciar `Technical Standby` ni códigos sin revisión. El diseño del detector debe limitarse a sensores físicos no derivados de estado ni potencia; el viento queda como control explícito.

El usuario debe decidir: (1) aprobar la lista de categorías y códigos normales, (2) confirmar el corte 2021-01-01, (3) aprobar el límite de una avería perdida y la comparación a igual presupuesto de silencios, y (4) aceptar seis memorias independientes frente a una memoria compartida. No se debe iniciar código antes de esas decisiones.

Se abandona la ampliación si las etiquetas no permiten distinguir clases normales de averías, si quedan pocos eventos repetidos tras excluir solapes, si no hay sensores físicos utilizables sin fuga, o si la memoria no supera el viento y los casos normales más recientes sin ocultar más averías que el límite. Un resultado negativo se conserva; no se cambian etiquetas ni reglas para rescatarlo.
