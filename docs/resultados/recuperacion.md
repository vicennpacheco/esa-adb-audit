# Cuánto ayuda a GlobalSTD la recuperación de muestras anotadas

> **Es ENTRENAMIENTO, no test.** Mission1, solo con datos anteriores a 2007-01-01. No predice el test: allí hay otras averías, y no se ha medido.

**Conclusión: en el entrenamiento no ayuda nada.** GlobalSTD detecta las mismas averías con y sin recuperación: gana 0 de 53 con los 58 canales y 0 de 19 con los 6 de *light*. Solo se recuperan 8 muestras en más de seis años, y todas repiten una avería o un raro que la rejilla ya enseñaba.

Al pasar la telemetría a una rejilla de 30 s, el código oficial devuelve a la rejilla las muestras anotadas que se perderían, también en el test. Los autores lo explican en el [paper](https://data.mlr.press/assets/pdf/v03-23.pdf) (apéndice C.3, paso 3). Queríamos saber cuántas detecciones dependen de eso, porque un detector en operación no sabe qué muestras están anotadas. Las reglas se escribieron antes de medir, en el [protocolo](recuperacion-protocolo.md).

## Resultado
Salen los mismos números en las tres variantes: sin recuperación, solo al puntuar y oficial (al ajustar y al puntuar).

| | 58 canales (principal) | 6 canales |
|---|---:|---:|
| **Averías ganadas, criterio oficial** | **0/53** | 0/19 |
| Averías ganadas, criterio de la rejilla | 0/53 | 0/19 |
| Averías perdidas, con los dos criterios | 0/53 | 0/19 |
| Raros ganados o perdidos, con los dos criterios | 0/37 | 0/26 |

El *criterio oficial* pide que una alarma coincida en el tiempo con la anotación original. El *criterio de la rejilla* pide una alarma en una celda anotada del evento, y es el más favorable a la recuperación.

Lo que se detecta, igual en las tres variantes:

| | 58 canales, oficial | 58 canales, rejilla | 6 canales, oficial | 6 canales, rejilla |
|---|---:|---:|---:|---:|
| Averías | 47/53 | 33/53 | 5/19 | 11/19 |
| De ellas, puntuales | 0/3 | 3/3 | 0/3 | 3/3 |
| Raros | 34/37 | 22/37 | 4/26 | 4/26 |

**Las dos columnas de los 58 canales no miden lo mismo.** En 17 de las 47 averías que cuenta el criterio oficial, la alarma coincide en el tiempo pero ninguna celda anotada de la avería la tiene. Con 11.384 alarmas fuera de anotaciones, algunas coincidencias pueden ser casualidad. No lo hemos comprobado.

## Por qué no cambia nada
**Casi no hay nada que recuperar.** Son 8 muestras: 5 de averías y 3 de raros, en 4 de los 58 canales (43, 44, 46 y 74) y en 5 eventos. En los 6 canales de *light* son 5.

**En las 8, el punto anterior de la rejilla ya era del mismo evento.** El paper solo pide recuperar cuando los dos puntos vecinos están sin anotar. El código no lo comprueba y actúa también al final de un evento que ya se veía. Con la regla del paper habría 0 recuperaciones.

**Las alarmas casi no se mueven:**
- Cambian 2 celdas con alarma, las dos en el canal 74, entre 20.037.744.
- El número de alarmas es el mismo: 13.111 con 58 canales y 1.630 con 6. También el de alarmas fuera de anotaciones: 11.384 y 6.
- Al ajustar, la media y la desviación cambian como mucho 0,000004 desviaciones.

![Una avería puntual que la rejilla ya enseña, y una recuperación que repite lo visto](recuperacion-esquema.svg)

*Esquema con los tiempos reales de dos casos. Arriba, una avería puntual llega a la rejilla sin ayuda, pero 11 s después de acabar su anotación. Abajo, una recuperación alarga 30 s una avería que ya se veía.*

## Qué predijimos
| Esperábamos | Salió |
|---|---|
| 0 averías ganadas con el criterio oficial | Sí: 0/53 y 0/19 |
| Pocas con el criterio de la rejilla, como mucho las 3 puntuales y alguna muy corta | Ninguna. Las 3 puntuales ya se veían sin recuperación. |
| Alguna falsa alarma más | Ninguna |
| «Solo al puntuar» y «oficial» casi iguales | Sí: las detecciones y las alarmas salen idénticas |

## Lo que encontramos sin buscarlo
**Es una observación hecha después de medir, no una de las medidas previstas.**

El criterio oficial puede no contar averías que el detector sí ve. Si una anotación cabe entera entre dos puntos de la rejilla, su valor llega al punto siguiente, cuando la anotación ya ha terminado. La alarma empieza tarde y no coincide. No depende de la recuperación: viene de repetir la última medida y puntuar con los tiempos originales.

| Averías sin ningún punto de la rejilla dentro de su anotación | Cuántas | Las cuenta el criterio oficial | GlobalSTD da alarma en su celda |
|---|---:|---:|---:|
| 58 canales | 3/53 | 0/3 | 3/3 |
| 6 canales | 7/19 | 0/7 | 6/7 |

La que falta, id_12, tiene en esos canales la misma anotación que id_90. La rejilla solo guarda una etiqueta por celda y se queda con id_90.

**No sabemos si en el test pasa lo mismo.** La cifra publicada, 7/29, se calcula con ese criterio y esos 6 canales, pero no hemos mirado qué averías faltan ni por qué. Decir que en el test se pierden detecciones por esto sería una hipótesis.

**También afecta a nuestra evaluación.** `episodes.py` asocia avisos y eventos por coincidencia exacta en el tiempo. Por eso GlobalSTD no puede sumar esas 3 averías en los informes de la memoria, aunque las vea. No se ha cambiado nada: es una decisión para antes de congelar el protocolo.

## Qué no demuestra
- **No dice que la recuperación sobre en el test.** Solo hay 3 averías puntuales en estas ventanas. Con otras averías puede actuar más.
- **No dice nada de otros detectores,** ni de Mission2.
- **No critica al benchmark.** El paso está documentado y su fin es razonable. Aquí ni ayuda ni estorba.

## Cómo se comprobó
- **Frente al código oficial:** 20 canales sintéticos al azar dan lo mismo que una copia literal de sus líneas y que la réplica del proyecto. El canal 1 de la figura 16 del paper también sale igual; el paper no escribe la hora de uno de sus puntos y se tomó 8:10:45.
- **Las 8 recuperaciones** salen igual contándolas directamente desde las muestras, en los 6 canales de *light* y el 74.
- **Con los 6 canales,** la métrica de la réplica da las mismas 5/19 averías, 4/26 raros y 6 alarmas fuera de anotaciones.

## Cómo se repite
```
uv run python -m esa_audit.recovery --data data/mission1 --out data/recuperacion
```
Commit `0a95b1b`, 6 minutos, un canal cada vez. Repetido en `e0818d1`, después de corregir los fallos de la [revisión independiente](../revisiones/medicion-neon.md): las dos tablas salen idénticas. No hay azar. El detalle está en [recuperacion-canales.csv](recuperacion-canales.csv) y [recuperacion-eventos.csv](recuperacion-eventos.csv).

La evaluación de la memoria sigue **sin** recuperación.
