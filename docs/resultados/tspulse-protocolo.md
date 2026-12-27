# Protocolo: añadir la forma de la señal con TSPulse congelado

[Resultado de la medición](tspulse.md) · El texto que sigue se escribió antes de medir.

Escrito el 27 de diciembre de 2026, antes del código y antes de medir. Son las filas 3a y 3b de la [enmienda de la fase 6](../superpowers/specs/2026-12-27-enmienda-fase6.md). La fila 2, los [tres pesos](pesos.md), no pasó el primer filtro.

**Será una medición exploratoria de ENTRENAMIENTO, solo en Mission1 y con SMED.** La lista se decidió después de ver el [diagnóstico](diagnostico-parecido.md) de estos datos. **No se extrae ni se mide nada hasta que Astra revise el código y el director lo ordene.**

**Alarmas y control.** Para esta medición se regenerarán las cuatro ventanas de SMED de Mission1 con las correcciones de los fallos 6 y 10 de la revisión independiente del PR 70. Se recalculará A desde cero con esas mismas alarmas. A, 3a y 3b compartirán exactamente las mismas notificaciones, aperturas, instantes de decisión, anotaciones, canales ordenados y ejemplos históricos de partida. Se comprobará la procedencia de todos los archivos antes de medir. No se reutilizarán los descriptores del diagnóstico anterior. Sus resultados y los de P se conservan como mediciones anteriores.

Los recuentos 7/24, 13/48 y 13/25 proceden de las alarmas anteriores y quedan como antecedentes y predicciones. La recuperación se compara con el A recalculado. Si cambian los denominadores, se exige evitar al menos la mitad de las repeticiones avisadas sin memoria, redondeando hacia arriba, y perder como máximo una avería en total, incluidas las de borde. No cambian los demás requisitos, umbrales ni condiciones de parada. Se publicarán las diferencias de recuentos y sus ID.

SMED se lanza como la primera vez, con `--max-gap 1h` y `--warmup-start 2000-01-01`. Sus archivos pueden venir de un commit distinto del de la medición, siempre que no tuviera cambios sin confirmar. Se comprueban los tres datos y se anota el commit.

La entrada se construye sobre la misma rejilla causal de 30 segundos de A, incluido su relleno previo con el último valor conocido. Las celdas sin valores finitos de esa rejilla se enmascaran sin relleno adicional. Las escalas de 3a se calculan sobre el primer recorte conjuntamente válido de cada ID confirmado antes del inicio de la ventana.

El modelo se ejecuta desde la revisión fijada en caché, sin conexión. Una salida no finita con entrada válida, o una discrepancia entre las dos extracciones, impide medir.

*Los párrafos desde «Alarmas y control» y la redacción del filtro 2 se añadieron tras la revisión de Astra, antes de extraer o medir nada.*

## Qué se compara

| Fila | Variante | Qué describe |
|---|---|---|
| Control | A | Cambio de media, pico y dispersión de cada canal |
| **3a** | **A y TSPulse, con igual peso** | Lo mismo que A, más la forma de la señal |
| **3b** | **Solo TSPulse** | Solo la forma |

TSPulse es un modelo ya entrenado por IBM. No se entrena ni se ajusta. **Normaliza cada canal, así que casi no ve la amplitud.** Por eso 3a conserva A al lado.

Se mide todo lo de esta lista y nada más. Quedan fuera A24, M, los pesos de la fila 2, otras entradas, otras salidas del modelo y cualquier sustituto.

## La entrada del modelo
Hay una sola, igual para los avisos y para los ejemplos del archivo:

1. El recorte de A: 9 h, (s − 3 h, s + 6 h], donde s es la apertura.
2. Se divide en 512 celdas iguales, de 63,28125 s, abiertas por la izquierda y cerradas por la derecha.
3. En cada canal, cada celda vale la media de sus muestras válidas de la rejilla de 30 s.
4. Una celda vacía va marcada con la máscara `user`. No se añade ningún relleno al que ya trae la rejilla.
5. Si un canal entero está vacío, no hay descriptor: el aviso se emite y el ejemplo se descarta.

La media de una celda puede rebajar un pico corto. A lo conserva en 3a.

**La salida.** Modelo `ibm-granite/granite-timeseries-tspulse-r1`, revisión `b12164578f7b893ada0028c00d292ba10383d25a`, en CPU y modo evaluación, con `mask_type="user"`. Se toma `decoder/register`: 240 valores por canal, 13.920 con los 58. Se usa el entorno aparte de `tools/tspulse`, sin cambiarlo.

**Comprobación antes de medir.** La extracción se hace dos veces, en dos procesos. Si algún valor difiere, no se mide.

## Las distancias
- **3b:** la misma distancia de siempre, sobre los valores de TSPulse.
- **3a:** cada bloque se divide por su mediana histórica y los dos cuentan igual. La distancia es la raíz de la media de los dos cuadrados.

La mediana histórica es la de las distancias positivas entre las parejas de eventos del archivo, con el primer recorte válido de cada evento. Se calcula en cada ventana, solo con su archivo, y no cambia durante la ventana. **Si a un bloque le falta la escala, 3a no compara nada en esa ventana y avisa siempre.**

## Filtros
Son los mismos que con los tres pesos ([protocolo](pesos-protocolo.md)), siempre contra A.

**Filtro 1, recuperación.** Pasa si R supera al azar en fracciones exactas; si R sube sin que suba C, o R queda igual y C baja; y si al quitar cada ventana sigue mejorando una de las dos sin empeorar la otra.

**Filtro 2, silencios.** Todos los avisos, con histórico, aprendizaje y contraste, y umbrales de 0,25 y 0,5 de la mediana de la distancia final. Se exige a la vez:

- Al menos 10 averías y 10 raros conocidos avisados sin memoria.
- Evitar al menos la mitad de las repeticiones avisadas sin memoria, redondeando hacia arriba. Con 25 serían 13; con 24, 12.
- Perder como máximo una avería en total, sumando las ordinarias y las de borde.
- Menos de 100/2.000 sorteos iguales o mejores.

Entre umbrales aptos: menos pérdidas en total, más repeticiones evitadas, menos silencios y menor umbral.

## Orden y parada

| Qué pasa | Qué se hace |
|---|---|
| 3a no pasa el filtro 1 | No se simulan sus silencios. Se sigue con 3b. |
| 3a pasa el 1 y no el 2 | Se publica y se sigue con 3b. |
| **3a cumple los dos** | **Es la elegida y se para.** De 3b se dan solo R y C, como descripción. No puede sustituirla. |
| 3b, si 3a no fue elegida | Mismos filtros, en el mismo orden. |
| Ninguna cumple | «Sin candidato elegible». No se prueba nada más y la herramienta avisa siempre. |

**R y C de 3b se miden siempre.** Es una fila de la lista y también la comparación descriptiva prevista en el diseño. La transferencia a Mission2, si hay elegida, será otro paso. El test sigue sin autorizarse.

## Qué se publica
Para 3a y 3b, pase lo que pase:

- Qué recuentos de A cambian con las alarmas corregidas, y sus ID.
- R y C con numerador y denominador, azar, 1.000 permutaciones y abstenciones.
- Resultados por ventana y por clase, con la 22 aparte.
- Los ID que cambian frente a A, y los de 3b frente a 3a.
- Las escalas de cada ventana.
- Cuánto ponen en cada vecino ganador, y en cada silencio, la media, el pico, la dispersión y la forma.
- Decisiones a menos de 1e-12 del umbral o del contraste.
- Si hay silencios: repeticiones evitadas, pérdidas ordinarias, de borde y totales, y sorteos.

## Qué predecimos
Son las predicciones de la enmienda:

- **3a:** R supera 7/24 y C no supera 13/48, con los recuentos de las alarmas anteriores.
- **3b:** C es mayor que la de 3a, porque pierde la amplitud.
- **Ninguna de las dos cumplirá los dos filtros.**

En la primera ventana el archivo tiene un solo normal y los 10 raros de la clase 22 tienen como vecino una avería con A. Ahí es difícil que R suba.
