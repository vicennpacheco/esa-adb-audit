# Protocolo: cuánto ayuda a GlobalSTD la recuperación de muestras anotadas

Escrito antes del código y de medir. Antes solo se han leído el paper, el código oficial y las etiquetas anteriores a 2007. No se ha contado todavía ninguna muestra recuperada.

**Es una medición de ENTRENAMIENTO.** Usa Mission1, solo con telemetría y etiquetas anteriores a 2007-01-01. Su resultado no predice el del test: allí hay otras averías y otra proporción de puntuales. En el test no se mide ahora. Se haría con la réplica oficial, después de congelar el protocolo y solo si el usuario lo aprueba.

## Qué hace el preprocesado oficial
La telemetría llega a ritmo irregular y se pasa a una rejilla de 30 s repitiendo la última medida. Si en un intervalo de 30 s hay una muestra anotada y después otra normal, la anotada no llega a la rejilla. Para que no se pierda, el código oficial la copia en el punto siguiente, con su valor y su etiqueta. Lo hace también en el test.

**No es una trampa oculta.** Los autores lo explican en el [paper](https://data.mlr.press/assets/pdf/v03-23.pdf) (apéndice C.3, paso 3, y figura 16) y dicen para qué sirve: que el remuestreo no borre ninguna avería puntual. Lo que medimos es otra cosa: un detector en operación no sabe qué muestras están anotadas, así que no tendría esa ayuda.

Fuentes, comprobadas el 2026-12-27: el paper y [`Mission1_semisupervised_prep_from_raw.py`, líneas 124-142](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py#L124-L142), commit `c0b6b72`.

### La regla exacta del código
En cada canal, para cada intervalo `[t, t+30 s)`:

1. Si la última muestra no es normal, no hace nada.
2. Si alguna anterior es avería o raro, copia la última de ellas en `t+30 s`. Los huecos de comunicación no se recuperan.

Solo cambia ese punto de la rejilla.

### Dos detalles que hemos visto al leerlo
- **El código recupera más de lo que dice el paper.** El paper pide que los dos puntos de la rejilla, `t` y `t+30 s`, estén sin anotar. El código no lo mira: también actúa al final de una avería larga que ya se veía. Seguimos el código, porque es lo que produce las cifras publicadas, y contaremos cuántas veces se da cada caso.
- **La métrica oficial no usa la etiqueta recuperada.** Puntúa con los intervalos originales de `labels.csv` ([`ESA_ADB_metrics.py`, líneas 84-104](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/ESA_ADB_metrics.py#L84-L104), y [`mission1_experiments.py`, líneas 39-56](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/mission1_experiments.py#L39-L56)). El valor se copia en `t+30 s`, pero la anotación acabó antes, porque después hubo una muestra normal. Una alarma en ese punto empieza cuando la anotación ya ha terminado.

## Qué se compara
Tres variantes idénticas salvo en la recuperación:

| Variante | Al ajustar la media y la desviación | Al puntuar |
|---|---|---|
| **Sin** | No | No |
| **Solo al puntuar** | No | Sí |
| **Oficial** | Sí | Sí |

- **Detector:** GlobalSTD con 5 desviaciones, el de la réplica. Se ajusta en cada canal con las celdas sin anotar.
- **Ventanas:** las cuatro de siempre, con cortes en 2000-07-01, 2001-01-01, 2003-01-01, 2005-01-01 y 2007-01-01. Cada una se ajusta con todo lo anterior.
- **Canales:** los 58 objetivo y los 6 de *light* (41 a 46), por separado. Los 58 son el conjunto principal, porque tienen más averías. Los 6 son los de la cifra publicada, 7/29.

| Averías en las cuatro ventanas | Puntuales | Largas | Total |
|---|---:|---:|---:|
| 58 canales | 3 | 50 | 53 |
| 6 canales | 3 | 16 | 19 |

«Puntual» es lo que dice la columna `Length` de `anomaly_types.csv`. Ningún evento cruza el borde entre dos ventanas. Hay además 37 raros en los 58 canales y 26 en los 6.

## Qué cuenta como detectar
La definición decide el resultado, así que se dan siempre dos:

- **Criterio oficial (principal).** Una alarma de cualquier canal del conjunto coincide en el tiempo con algún intervalo original del evento. Cada alarma dura desde su primer punto hasta el punto siguiente al último, sin incluirlo.
- **Criterio de la rejilla (el más favorable a la recuperación).** Hay alarma en una celda cuya etiqueta en la rejilla es la de ese evento, en ese canal. La celda recuperada cuenta como del evento.

El principal es el oficial porque es el de las cifras publicadas. El otro responde a si la recuperación pone el valor anómalo delante del detector, aunque la métrica no lo cuente.

## Qué se mide
**Medida principal:** averías que detecta la variante oficial y no la variante sin recuperación, sobre las averías de las cuatro ventanas, con los 58 canales y el criterio oficial.

**Secundarias,** todas en los dos conjuntos de canales:
- Lo mismo con el criterio de la rejilla, con raros y solo con las averías puntuales.
- Averías que se dejan de detectar, si las hay.
- Muestras recuperadas, por canal y categoría, y en cuántas el punto `t` ya estaba anotado.
- Eventos que sin recuperación no dejan ninguna celda anotada en la rejilla.
- Celdas con alarma que cambian, por canal.
- Alarmas que no coinciden con ninguna anotación. Con el criterio oficial son falsas alarmas.
- Cuánto cambian la media y la desviación al ajustar con recuperación.

Es una medición descriptiva. No se elige ningún parámetro y no hay un umbral de éxito.

## Qué esperamos, escrito antes de medir
- **Criterio oficial: 0 averías ganadas.** Es casi una consecuencia de la regla: la anotación de ese canal ya ha terminado. Solo podría ganarse alguna si otro intervalo del mismo evento, casi siempre en otro canal, cubre el punto recuperado.
- **Criterio de la rejilla: pocas,** como mucho las 3 puntuales y alguna muy corta.
- **Alguna falsa alarma más** con el criterio oficial, cuando el valor recuperado queda solo fuera de su anotación.
- **«Solo al puntuar» y «Oficial» casi iguales.** Al ajustar, la recuperación solo quita unas pocas celdas entre cientos de miles.

Si sale otra cosa, se dirá.

## Diferencias con el código oficial
Son iguales en las tres variantes, así que no afectan a la comparación:
- Cuatro ventanas de entrenamiento en lugar de un solo corte en 2007.
- La media y la desviación se calculan con 64 bits. El oficial usa 32.
- La rejilla empieza el 2000-01-01, y antes de la primera medida de un canal no se rellena con valores futuros.
- Si una medida cae justo antes del corte, su recuperación pasa a la ventana siguiente. La del 2007-01-01 no se usa.

La evaluación de la memoria no cambia: sigue **sin** recuperación.

## Cambios del protocolo
Ninguno.
