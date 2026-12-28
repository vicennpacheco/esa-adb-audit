# Aprender tres pesos con respuestas de normal o avería

> **Medición exploratoria de ENTRENAMIENTO, Mission1.** La idea se eligió después de ver el [diagnóstico](diagnostico-parecido.md) de estos mismos datos. No dice nada del test. Reglas y predicciones: [protocolo](pesos-protocolo.md), cerrado antes de medir. Se ejecutó una sola vez.

**Conclusión: los tres pesos (P) no pasan el primer filtro y se abandonan.** P reconoce los mismos 7 de 24 raros que la memoria actual (A) y confunde una avería menos: 12 de 48 en vez de 13. Todo depende de esa avería, id_12. Sin la ventana de 2003 y 2004 no queda ninguna mejora, y el protocolo exigía que aguantara.

**No se simularon silencios.** Por eso no hay cifras de repeticiones evitadas ni de averías perdidas con P.

## Resultado
R son los raros conocidos cuyo vecino más cercano es un raro de su clase: más es mejor. C son las averías cuyo vecino es un raro: menos es mejor. C no son averías perdidas, porque aquí no hay umbral.

| | A | P |
|---|---:|---:|
| **R** | 7/24 | 7/24 |
| R esperado al azar | 1,8/24 | 1,8/24 |
| Permutaciones de clases con R igual o mayor | 3/1.000 | 3/1.000 |
| **C** | 13/48 | 12/48 |
| C esperado al azar | 14,5/48 | 14,5/48 |
| Abstenciones | 0/73 | 0/73 |
| Vecinos decididos a menos de 1e-12 del contraste | 0/73 | 0/73 |

Las 73 consultas son las 24, las 48 y un raro que no cuenta en R porque su aviso cubre varias clases.

### El filtro

| | Cambio en R | Cambio en C | ¿Mejora? |
|---|---:|---:|---|
| Las cuatro ventanas | 0 | −1 | Sí, y R supera al azar |
| Sin 2000-07 a 2000-12 | 0 | −1 | Sí |
| Sin 2001 y 2002 | 0 | −1 | Sí |
| **Sin 2003 y 2004** | 0 | 0 | **No** |
| Sin 2005 y 2006 | 0 | −1 | Sí |

Al quitar la clase más frecuente (la 14 en raros, la 7 en averías), el cambio sigue siendo 0 y −1.

## Los pesos aprendidos

| Ventana | Averías / normales que enseñan | Media | Pico | Dispersión |
|---|---:|---:|---:|---:|
| 2000-07 a 2000-12 | 3 / 0 | 1 | 1 | 1 |
| 2001 y 2002 | 17 / 15 | 0,86 | 0,81 | 0,88 |
| 2003 y 2004 | 31 / 23 | 1,28 | 0,90 | 1,02 |
| 2005 y 2006 | 43 / 30 | 1,24 | 0,93 | 1,01 |

- **La primera ventana usó A,** como avisaba el protocolo: ningún normal tenía otro anterior.
- **Los pesos se quedan cerca de 1.** Pueden ir de 0 a 2 y van de 0,81 a 1,28. Solo importa la proporción entre los tres.
- **En 2001 y 2002 los tres bajan de 1.** Quiere decir que las averías de su archivo se parecían más a los normales que los normales entre sí, en las tres componentes.

## Qué cambió
**Casi nada: el evento vecino solo cambia en 1 de 73 consultas.** En otra, id_101, cambia el recorte pero no el evento.

| id_12, avería de clase 11 | A | P |
|---|---:|---:|
| Distancia al normal más cercano | 0,603 (id_22) | 0,588 |
| Distancia a la avería más cercana | 0,607 | 0,561 (id_25) |
| Vecino ganador | El normal | La avería |

Con A estaban casi empatados. Bastó un cambio pequeño.

### Qué parte de la distancia pone cada componente
Mediana de cada grupo, con la distancia al cuadrado a su vecino ganador:

| | Casos con A / P | Media, A → P | Pico, A → P | Dispersión, A → P |
|---|---:|---:|---:|---:|
| Raros acertados | 7 / 7 | 3 % → 4 % | 67 % → 64 % | 32 % → 35 % |
| Raros fallados | 17 / 17 | 8 % → 8 % | 62 % → 62 % | 26 % → 26 % |
| Averías confundidas | 13 / 12 | 6 % → 6 % | 47 % → 48 % | 44 % → 43 % |
| Averías no confundidas | 35 / 36 | 5 % → 5 % | 59 % → 58 % | 35 % → 36 % |

El peso que más sube es el de la media, que pone menos del 10 % de la distancia típica. Eso encaja con que casi nada cambie, pero no hemos probado que sea la causa.

### La clase 22

| | A | P |
|---|---:|---:|
| Raros reconocidos | 0/10 | 0/10 |
| Averías confundidas | 1/11 | 1/11 |

Los 10 raros están en la primera ventana, donde P es A. Sus vecinos siguen siendo averías de la clase 22. **Esta medición no dice si los pesos ayudarían ahí.**

## Qué predijimos

| Esperábamos | Salió | |
|---|---|---|
| C baja de 13/48 | 12/48 | Acierto, por una avería |
| R no supera 7/24 | 7/24 | Acierto |
| P no cumple las condiciones de los silencios | No se midió | Sin comprobar: paró antes |

## Límites
- **Una avería de 48 puede ser casualidad.** No demuestra que los pesos bajen las confusiones.
- **Tampoco demuestra que aprender no sirva.** Solo se probó esta fórmula, con tres pesos y pocos eventos.
- **En 11 de los 24 raros P no podía cambiar nada,** porque caen en la primera ventana.
- **Los mismos datos se han mirado ya varias veces.** No es una validación independiente.

## Cómo se comprobó
- Pesos, escalas, R y C se recontaron con otro código, sin usar el del programa. Los pesos y recuentos coinciden, y las escalas también salvo el último redondeo.
- El código tiene 45 pruebas sintéticas.
- La ejecución salió del commit `b07903c`, sin cambios pendientes y con CI en verde.

## Cómo se repite
```
uv run python docs/resultados/pesos.py --data data --saved data/diagnostico-parecido --out data/pesos-p
```
La carpeta de salida tiene que ser nueva. No abre telemetría: usa los descriptores guardados por el [diagnóstico](diagnostico-parecido.md). Tablas: [ajuste](pesos-ajuste.csv), [resumen](pesos-resumen.csv), [filtro](pesos-filtro.csv) y [eventos](pesos-eventos.csv).
