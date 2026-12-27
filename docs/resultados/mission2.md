# Mission2: la memoria transferida tampoco sirve

> **Son resultados de ENTRENAMIENTO de Mission2, no del test.** Todo es anterior a 2001-10-01. Las reglas se escribieron [antes de medir](mission2-protocolo.md). Son 32 comparaciones, y solo una es la principal.

**Conclusión, la que fijaba el protocolo: ni A ni F sirven con este descriptor.** F no cumplió en Mission1, así que se transfirió A, y A falla en Mission2. Con SMED solo evita 2 de 183 repeticiones, cuando hacían falta 92. No pierde ninguna avería, pero casi no calla nada, y callar al azar lo hace igual o mejor 1.271 veces de 2.000.

A compara todos los canales. F compara solo los que se salen de lo normal ([segunda ronda](descriptor-v2.md)).

## Resultado principal
Memoria A transferida de Mission1, sin elegir nada en Mission2: SMED, hueco 1 h, espera 6 h, referencia de 7 días, umbral 0,5, con contraste, histórico y aprendizaje.

| Criterio | Hacía falta | Salió | ¿Cumple? |
|---|---:|---:|---|
| Repeticiones evitadas | al menos 92/183 | 2/183 | **No** |
| Averías perdidas | como mucho 1 | 0/13 | Sí |
| Azar que lo iguala | menos del 5 % | 1.271/2.000 (63,6 %) | **No** |

**Se puede juzgar:** SMED avisa sin memoria de 13/23 averías y 183/185 raros conocidos, y el mínimo era 10 de cada. La memoria calla 15 de 296 avisos. Callando 15 al azar se evitarían de media 8,4 repeticiones y se perderían 0,4 averías.

![Las cuatro memorias frente a callar al azar, SMED, hueco 1 h y espera 6 h](mission2-smed.svg)

*Barra: la memoria. Rombo: la media de 2.000 silencios al azar. Las líneas discontinuas son los límites del criterio. Con SMED y esta pareja, ninguna de las cuatro se separa mucho del azar.*

## Las 16 transferidas
Las configuraciones elegidas en Mission1, sin tocar nada. «Azar» es cuántos de 2.000 silencios al azar igualan a la memoria. «No evaluable»: el detector avisa de menos de 10 averías. Se dan los recuentos, pero no cuentan ni como éxito ni como fallo.

| Hueco / espera | Detector | A: evita | A: pierde | A: azar | F: evita | F: pierde | F: azar | ¿Cumple? |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 h / 1 h | SMED | 0/177 | 0/11 | 1.886 | 91/177 | 3/11 | 550 | No |
| 1 h / 1 h | GlobalSTD | 0/112 | 0/8 | 1.940 | 62/112 | 1/8 | 0 | No evaluable |
| **1 h / 6 h** | **SMED** | **2/183** | **0/13** | **1.271** | 97/183 | 4/13 | 515 | No |
| 1 h / 6 h | GlobalSTD | 1/143 | 0/9 | 1.597 | 80/143 | 1/9 | 0 | No evaluable |
| 6 h / 1 h | SMED | 1/154 | 0/9 | 1.676 | 85/154 | 3/9 | 144 | No evaluable |
| 6 h / 1 h | GlobalSTD | 1/84 | 0/5 | 775 | 50/84 | 1/5 | 0 | No evaluable |
| 6 h / 6 h | SMED | 2/173 | 0/12 | 1.620 | 96/173 | 4/12 | 394 | No |
| 6 h / 6 h | GlobalSTD | 1/104 | 0/12 | 816 | 56/104 | 1/12 | 0 | A: No. F: **Sí** |

En negrita, la principal. Las otras 15 son secundarias.

**F con GlobalSTD, hueco y espera de 6 h, cumple los tres criterios:** evita 56/104, pierde 1/12 y ningún silencio al azar la iguala. **No cambia la conclusión:**
- El protocolo decía de antemano que ninguna secundaria sustituye a la principal, y F ya se había abandonado en Mission1.
- Es la única de 32 comparaciones, 16 de ellas evaluables.
- GlobalSTD solo avisa de 12/23 averías, y perder 1 de 12 es compatible con perder hasta un 33,9 %.

**F con SMED pierde demasiado.** En la pareja principal evita 97/183, pero pierde 4/13 averías: id_60, id_619, id_621 e id_625. Las cuatro son de la primera ventana, donde SMED avisa de 12 de las 13.

## Las 16 elegidas dentro de Mission2
Aquí la configuración se elige con los mismos datos en que se mide, así que **son optimistas**. Se probaron 128, y solo se podía elegir entre las 64 con contraste. Las cuatro parejas eligen lo mismo: A, referencia de 24 h y umbral 0,5; F, 7 días y 0,5.

| Hueco / espera | Detector | A: evita | A: pierde | A: azar | F: evita | F: pierde | F: azar | ¿Cumple? |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 1 h / 1 h | SMED | 4/177 | 0/11 | 1.483 | 49/177 | 0/11 | 79 | No |
| 1 h / 1 h | GlobalSTD | 2/112 | 0/8 | 1.474 | 37/112 | 0/8 | 0 | No evaluable |
| 1 h / 6 h | SMED | 5/183 | 0/13 | 927 | 54/183 | 0/13 | 359 | No |
| 1 h / 6 h | GlobalSTD | 4/143 | 0/9 | 1.427 | 48/143 | 0/9 | 0 | No evaluable |
| 6 h / 1 h | SMED | 6/154 | 0/9 | 515 | 47/154 | 0/9 | 3 | No evaluable |
| 6 h / 1 h | GlobalSTD | 3/84 | 0/5 | 603 | 31/84 | 0/5 | 0 | No evaluable |
| 6 h / 6 h | SMED | 5/173 | 0/12 | 1.195 | 53/173 | 0/12 | 254 | No |
| 6 h / 6 h | GlobalSTD | 3/104 | 0/12 | 1.304 | 35/104 | 0/12 | 0 | No |

**Ni eligiendo dentro se llega a la mitad.** En la pareja principal, adaptar A sube las evitadas de 2 a 5 de 183. Adaptar F baja las pérdidas de 4/13 a 0/13, pero también las evitadas, de 97/183 a 54/183.

### Ese «0 perdidas» depende de haber visto la primera ventana
Al dejar fuera la primera ventana y elegir con las otras dos, las cuatro parejas eligen umbral 1, con A y con F. Al medir en la ventana que no se vio, vuelven las pérdidas. Pareja principal:

| Memoria | Ventana fuera | Se elige | SMED: pierde | SMED: evita | GlobalSTD: pierde | GlobalSTD: evita |
|---|---|---|---:|---:|---:|---:|
| A | **2000-04 a 2000-10** | 24 h, **umbral 1** | **8/12** | 18/77 | 5/7 | 14/48 |
| A | 2000-10 a 2001-04 | 24 h, 0,5 | 0/1 | 2/53 | 0/2 | 2/46 |
| A | 2001-04 a 2001-10 | 24 h, 0,5 | 0/0 | 2/53 | 0/0 | 1/49 |
| F | **2000-04 a 2000-10** | 7 días, **umbral 1** | **4/12** | 15/77 | 1/7 | 7/48 |
| F | 2000-10 a 2001-04 | 7 días, 0,5 | 0/1 | 23/53 | 0/2 | 20/46 |
| F | 2001-04 a 2001-10 | 7 días, 0,5 | 0/0 | 29/53 | 0/0 | 27/49 |

Sumando las tres, con SMED, A pierde 8/13 y evita 22/183, y F pierde 4/13 y evita 67/183. En la pareja principal, las dos ventanas que quedan para elegir solo tienen 3 averías avisadas entre los dos detectores, y la configuración de umbral 1 que sale elegida no pierde ninguna de ellas. Todas las parejas están en [mission2-dejar-una-fuera.csv](mission2-dejar-una-fuera.csv).

## Por clase
Pareja principal con SMED. De los 183 raros conocidos avisados, 102 son de la clase 19.

| Clase | Avisados | A transferida | F transferida | A elegida | F elegida |
|---|---:|---:|---:|---:|---:|
| **19** | 102 | 2 | 74 | 4 | 45 |
| 30 | 34 | 0 | 10 | 0 | 5 |
| 20 | 22 | 0 | 4 | 0 | 1 |
| 18 | 11 | 0 | 3 | 1 | 1 |
| Otras 8 | 14 | 0 | 6 | 0 | 2 |
| **Todas menos la 19** | 81 | 0 | 23 | 1 | 9 |

**¿Decide la 19 el total?** En la principal no: A falla con ella (2/102) y sin ella (0/81). **En F transferida sí decide el primer criterio:** evita 97/183, más de la mitad, solo gracias a la 19 (74/102). En las demás clases evita 23/81. De todos modos F falla, por las averías.

| Averías avisadas | Avisadas | Pierde F transferida | Pierden las otras tres |
|---|---:|---:|---:|
| Clase 2 | 9 | 3 | 0 |
| Clase 31 | 1 | 1 | 0 |
| Clase 16 | 1 | 0 | 0 |
| «unknown» | 2 | 0 | 0 |

A las cuatro las calló un raro de otra clase: a id_619, id_441 (clase 20); a id_621, id_92 (18); a id_625, id_316 (3); a id_60, id_552 (14). No puede ser de otra forma: en Mission2 ninguna clase mezcla averías y raros.

Con GlobalSTD no se da el reparto por clase, porque sus alarmas no se guardaron y habría que volver a medir. Las clases de sus averías perdidas sí constan: siempre id_619, de la clase 2.

## Cuánto se puede perder de verdad
Límites superiores unilaterales exactos al 95 %, con las averías que SMED avisa de verdad:

| Pareja principal | Averías perdidas | Podría perder hasta |
|---|---:|---:|
| A transferida, A elegida y F elegida | 0/13 | 20,6 % |
| F transferida | 4/13 | 57,3 % |

El protocolo daba un 12 % para 0/23, si SMED avisaba de todas. Avisa de 13, así que **no perder ninguna demuestra menos de lo previsto**. En las dos elegidas el límite no corrige que se eligieron con esos mismos datos.

## Qué predijimos y en qué fallamos

| Esperábamos | Salió con la transferida, A |
|---|---|
| Evitar una parte mayor que en Mission1 (5/25), seguramente más de la mitad | **Fallo.** Evita 2/183, mucho menos. |
| Fallar por perder más de 1 avería | **Fallo.** No pierde ninguna (0/13). Falla porque casi no calla y no gana al azar. |
| Que las pérdidas, si las había, fueran por raros de otra clase | A no pierde ninguna. En F sí ocurre, aunque en Mission2 era obligado. |

Acertamos en que no cumpliría, pero por el motivo contrario. Lo que describimos se parece a F, que no se transfirió: pasa de la mitad (97/183) y pierde 4/13, todas en la primera ventana. Eso no salva la predicción.

## Qué se ha visto por dentro
**Exploratorio: son recuentos hechos después de ver el resultado.** El resto está en [mission2-resumen.csv](mission2-resumen.csv).

- **El histórico no le sirve a A transferida.** Empezando vacía hace lo mismo: 2/183 y 0/13. Sin aprender durante la ventana no calla nada. El contraste tampoco cambia los recuentos.
- **Las clases sí llevan información.** La memoria perfecta por clase, que conoce la clase real, evita 173/183 sin perder ninguna de 13. El margen existe, pero este descriptor no lo aprovecha.
- **El umbral pesa mucho.** Con A y 7 días, pasar de 0,5 a 1 sube las evitadas de 2/183 a 60/183 y las pérdidas de 0/13 a 4/13.
- **En F, pocos avisos salen por no reconocer nada:** 5 de los 155 emitidos con la transferida.
- **Las respuestas equivocadas no cambian las averías perdidas de A.** Con un 5 % y un 10 % de errores sigue en 0/13 en las 20 semillas.

**Hipótesis, sin comprobar.** A quizá calla tan poco porque su umbral no encaja con las distancias de Mission2. Allí la referencia de 7 días incluye restos de otros eventos y el evento ocupa una parte pequeña de la ventana, como avisaba el protocolo. No hemos medido esas distancias, así que no sabemos si es la causa.

## Qué no demuestra
- **No predice el test** de ninguna de las dos misiones.
- **No dice que una memoria no pueda funcionar.** Dice que estas dos, con este descriptor, no llegan en dos satélites.
- **13 averías avisadas son pocas,** 12 están en la primera ventana y la última no tiene ninguna.
- **El control aleatorio no corrige la búsqueda** entre 128 configuraciones ni las 32 comparaciones.
- **El operador simulado es casi perfecto,** y sigue pendiente el [límite de la máscara](mission2-protocolo.md#límites).

Mission2 ya está vista. Como decía el protocolo, no se prueban otras ventanas, umbrales ni detectores para mejorar el resultado.

## Comprobaciones
**Decisiones en el límite: 0 en las cuatro mediciones.** El redondeo no ha podido cambiar nada. Son las decisiones a menos de 10⁻¹² del umbral, del contraste o, en F, del límite de un canal:

| Medición | Decisiones examinadas | En el límite | Duración |
|---|---:|---:|---:|
| A transferida | 355.555 | 0 | 327 s |
| F transferida | 355.555 | 0 | 407 s |
| A elegida dentro | 411.130 | 0 | 360 s |
| F elegida dentro | 411.130 | 0 | 491 s |

**Lo que consta en los cuatro `run.json`:** commit `a5e5f2d` sin cambios pendientes, las mismas versiones, semilla 0 y las mismas tres huellas SHA-256 de las alarmas de SMED. Las hemos vuelto a calcular y coinciden con los ficheros. Las cuatro rejillas de telemetría también son idénticas entre sí.

**Lo que no consta:** las huellas de la telemetría original y de las etiquetas, y con qué commit y opciones se ejecutó SMED. El recuento de decisiones en el límite tampoco está en `run.json`, solo en el registro de cada medición.

El director recontó la pareja principal de las cuatro con código propio y le salió lo mismo.

## Cómo se repite
Los pasos están en el [protocolo](mission2-protocolo.md#cómo-se-ejecuta). El resultado por clase sale de las decisiones guardadas, sin volver a medir:
```
uv run python docs/resultados/mission2_clases.py --data data/mission2 --runs data --out docs/resultados/mission2-clases.csv
```
Tablas: [resumen de las cuatro](mission2-resumen.csv), [las 128 configuraciones](mission2-configuraciones.csv), [dejar una ventana fuera](mission2-dejar-una-fuera.csv) y [clases](mission2-clases.csv).
