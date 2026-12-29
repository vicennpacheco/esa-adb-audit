# ¿Ayuda enseñar casos parecidos al lado de cada aviso?

**El plan B no cumple.** Con el límite de parecido fijado, la memoria sencilla enseña un caso correcto en 3/24 raros. Hacían falta 12/24. Casi nunca encuentra algo bastante parecido: calla en 20 de los 24 raros, pero enseña casos en 22 de las 48 averías.

Medición exploratoria con SMED en el **entrenamiento de Mission1**, hecha una sola vez. Las reglas están en el [protocolo](precedentes-protocolo.md), escrito antes del código y corregido antes de medir. El test no se ha tocado.

## Qué se probó
La herramienta avisa siempre. Al lado enseña hasta 3 casos pasados con la respuesta del operador, «normal» o «avería», y añade una avería parecida si los 3 son normales. Solo enseña casos dentro de un **límite de parecido**. Si no hay ninguno, no enseña nada.

- **Acierto:** entre los 3 hay un caso normal de la clase del raro.
- **Solo normales:** el aviso es una avería y los casos enseñados son todos normales. Es el fallo peligroso.

![Raros con un caso correcto, de 24](precedentes.svg)

| [Resultado](precedentes-resumen.csv) | A con límite | A sin límite | 3b con límite | 3b sin límite |
|---|---:|---:|---:|---:|
| **Acierto** | **3/24** | 14/24 | 0/24 | 16/24 |
| Acierto esperado al azar | 0,49/24 | 6,46/24 | 0/24 | 6,46/24 |
| Repartos con acierto igual o mayor | 189/2.000 | 148/2.000 | 2.000/2.000 | 0/2.000 |
| **Solo normales** | **2/48** | 3/48 | 0/48 | 3/48 |
| Solo normales esperados al azar | 3,69/48 | 3,19/48 | 1,88/48 | 3,19/48 |
| Repartos con solo normales iguales o menos | 510/2.000 | 1.282/2.000 | 194/2.000 | 1.329/2.000 |
| Solo normales al añadir el contraste | 2/48 | 0/48 | 0/48 | 0/48 |
| Enseña algo en los raros | 4/24 | 24/24 | 0/24 | 24/24 |
| Enseña algo en las averías | 22/48 | 48/48 | 5/48 | 48/48 |
| Enseña algo en avisos sin anotación | 10/16 | 16/16 | 2/16 | 16/16 |

A es la memoria sencilla y 3b usa solo TSPulse. **Solo A con límite decide.** Lo demás es descriptivo. El límite superior al 95 % de los solo normales de A es 14,3 %.

## Las cuatro condiciones

| | [Condición](precedentes-criterios.csv) | Resultado |
|---|---|---|
| **a. Útil** | Al menos 12/24 | 3/24. **No** |
| | 15 puntos sobre el azar, 3,6 raros | 2,51 por encima. **No** |
| | Mejor que el azar sin la clase 14 | 0/13 frente a 0,01. **No** |
| **b. Seguro** | Como mucho 7/48 | 2/48. Sí |
| | Menos que el azar | 2 frente a 3,69. Sí |
| **c. No es casualidad** | Menos de 100/2.000 en acierto | 189/2.000. **No** |
| | Menos de 100/2.000 en solo normales | 510/2.000. **No** |
| **d. Sabe callarse** | Enseña algo en al menos 12/24 raros | 4/24. **No** |
| | No enseña más en avisos sin anotación | 10/16 frente a 4/24. **No** |
| | El límite quita tantos fallos como aciertos | Quita 1/48 y 11/24. **No** |

Los 3 aciertos son de la clase 14. Las 2 averías que recibieron solo normales son id_89 e id_199.

## Lo que llama la atención, sin cambiar el veredicto
**Sin límite, TSPulse acierta 16/24.** Ningún reparto de 2.000 lo iguala. Desde 2001 acierta los 13 de 13, y de las otras clases que no son la 14 ni la 22 acierta 3/3. No es una prueba:

- Se dijo antes de medir que esta fila era exploratoria. La idea de incluirla salió de ver estos mismos datos.
- Sin límite siempre enseña algo, también cuando nada se parece.
- **Los 3 normales más recientes también aciertan 16/24, sin mirar la señal.** De los 24 raros, 21 son de dos clases, la 14 y la 22, y 15 de 23 llegan justo después de otro de su clase. Ese control no sirve para decidir: en las 48 averías enseñaría solo normales. *(Corregido el 29 de diciembre: decía 45. En las otras 3 solo había un normal conocido, y un panel con un solo caso normal también cuenta como fallo.)*
- En las averías, sus 3/48 paneles de solo normales no mejoran el azar, 3,19/48. Que queden en 0/48 con el contraste es por construcción: sin límite siempre se puede añadir una avería.

Los dos aciertan raros distintos: 9 en común y 23/24 entre ambos. Es una observación hecha después de medir. Habría que comprobarla con otros datos y un protocolo nuevo.

## Dónde falla

| [Ventana](precedentes-ventanas.csv) | A con límite | A sin límite | 3b sin límite | Más recientes |
|---|---:|---:|---:|---:|
| Julio a diciembre de 2000 | 0/11 | 5/11 | 3/11 | 9/11 |
| 2001 y 2002 | 0/3 | 2/3 | 3/3 | 1/3 |
| 2003 y 2004 | 2/5 | 3/5 | 5/5 | 3/5 |
| 2005 y 2006 | 1/5 | 4/5 | 5/5 | 3/5 |

| [Clase](precedentes-clases.csv) | A con límite | A sin límite | 3b sin límite |
|---|---:|---:|---:|
| 14 | 3/11 | 9/11 | 10/11 |
| **22** | 0/10 | 5/10 | 3/10 |
| 4, 6 y 16, una vez cada una | 0/3 | 0/3 | 3/3 |

En la clase 22 hay raros y averías parecidos. Ahí A con límite no enseña nada en 10/10 raros, y sí en 7/11 averías.

## Las predicciones

| Dijimos | Pasó |
|---|---|
| A no cumplirá las cuatro | Sí |
| El acierto de A subirá de 7/24 | **No con el límite: 3/24.** Sin él, 14/24 |
| Los aciertos dependerán casi solo de la clase 14 | Sí, los 3 |
| La clase 22 seguirá siendo la difícil | Sí |
| 3b, con límite, enseñará algo en 9 de los 134 avisos como mucho | Sí, en 7/134 |

El 7/24 era el vecino más cercano sin ningún límite. Por eso no es la misma cuenta.

## Qué se hace ahora
Lo que decía el protocolo: **no se prueba otro límite, otro número de casos ni otra variante con estos datos.** La herramienta queda como visor de avisos y registro de respuestas. No debe presentarse como un recomendador que funciona.

## Cómo se comprobó
- **Dos revisiones de Astra antes de medir.** Encontraron tres errores en el programa y uno en el recuento, corregidos antes.
- **Ensayo** con las ventanas reales y vectores inventados.
- **[Recuento independiente](recuento-precedentes.py),** con código propio y escrito antes de medir. Coinciden todos los recuentos, los ID y los límites. Los repartos usan otro sorteo y salen parecidos: 173 frente a 189 en acierto, 473 frente a 510 en solo normales.
- Se usaron los mismos descriptores que en la [medición de TSPulse](tspulse.md), comprobados por huella. No hubo casos a menos de 1e-12 del límite.

```
uv run python docs/resultados/precedentes.py --data data --folder data/tspulse-descriptores \
  --previous data/tspulse-medicion/run.json --out data/precedentes-medicion
uv run python docs/resultados/recuento-precedentes.py
```
Commit `4b22c9c`. Los [paneles](precedentes-paneles.csv) y los [eventos](precedentes-eventos.csv) están completos. La lista de todos los casos disponibles en cada aviso (`casos.csv`, 1,4 MB) no se sube: la genera el programa.
