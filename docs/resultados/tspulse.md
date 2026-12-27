# ¿Ayuda reconocer la forma de la señal con TSPulse?

**Sin candidato elegible.** Al combinar TSPulse con las estadísticas sencillas, la mejora depende de qué ventanas se incluyen. TSPulse solo reconoce más raros y confunde menos averías que las estadísticas, pero apenas calla avisos. No evita ninguna de las 25 repeticiones.

Medición exploratoria con SMED en el **entrenamiento de Mission1**. Elegimos estas variantes después de ver el [diagnóstico](diagnostico-parecido.md) de los mismos datos. El [protocolo](tspulse-protocolo.md) fijó los filtros y el orden antes de medir. Tras descartar los [tres pesos](pesos.md), quedaban dos opciones.

## Qué reconoce cada variante

A mide cambios de media, pico y dispersión. **3a** combina A y la forma de la señal con el mismo peso. **3b** usa solo la forma que describe TSPulse, sin entrenarlo.

R cuenta los raros conocidos cuyo vecino más cercano es un raro de su clase. C cuenta las averías cuyo vecino es un raro. Aquí aún no se decide si se calla un aviso. Una confusión no implica perder una avería.

![R y C en entrenamiento. Arriba y a la izquierda es mejor.](tspulse.svg)

| [Resultado](tspulse-resumen.csv) | A | 3a | 3b |
|---|---:|---:|---:|
| R, más es mejor | 7/24 | 11/24 | 10/24 |
| R esperado al azar | 1,76/24 | 1,76/24 | 1,76/24 |
| Permutaciones con R igual o mayor | 3/1.000 | 0/1.000 | 0/1.000 |
| R medio al permutar | 2,241 | 2,263 | 2,274 |
| C, menos es mejor | 13/48 | 12/48 | 6/48 |
| C esperado al azar | 14,54/48 | 14,54/48 | 14,54/48 |
| Abstenciones | 0/73 | 0/73 | 0/73 |
| A menos de 1e-12 del contraste | 0/73 | 0/73 | 0/73 |

El valor esperado exacto de R es 323501/184140 aciertos. De los 25 raros conocidos avisados, uno comparte aviso con varias clases. Por eso R cuenta 24 y la simulación de silencios cuenta 25. Con las 48 averías suman 73 consultas.

## Cuánto depende de cada ventana y de una sola clase

| [Ventana](tspulse-ventanas.csv) | R de A | R de 3a | R de 3b | C de A | C de 3a | C de 3b |
|---|---:|---:|---:|---:|---:|---:|
| Julio a diciembre de 2000 | 0/11 | 0/11 | 0/11 | 1/14 | 4/14 | 1/14 |
| 2001 y 2002 | 1/3 | 3/3 | 3/3 | 6/12 | 3/12 | 1/12 |
| 2003 y 2004 | 3/5 | 4/5 | 3/5 | 5/11 | 3/11 | 3/11 |
| 2005 y 2006 | 3/5 | 4/5 | 4/5 | 1/11 | 2/11 | 1/11 |

La **clase 14** aporta 7 de los 7 aciertos de A, 10 de los 11 de 3a y 10 de los 10 de 3b. Fuera de esa clase quedan 13 raros. Solo 3a reconoce uno, id_19, de la clase 16.

En la **clase 22**, las tres variantes reconocen 0/10 raros. A y 3b confunden 1/11 averías de esa clase y 3a confunde 2/11. La [tabla por clase](tspulse-clases.csv) recoge todas las demás.

## Primer filtro. ¿Se mantiene la mejora al quitar cada ventana?

Cada celda muestra cuánto cambian R y C frente a A, en ese orden. R debe subir sin que suba C, o mantenerse mientras C baja.

| [Ventana retirada](tspulse-filtro.csv) | 3a | 3b |
|---|---:|---:|
| Ninguna | +4, −1 | +3, −7 |
| Segundo semestre de 2000 | +4, −4 | +3, −7 |
| 2001 y 2002 | **+2, +2** | +1, −2 |
| 2003 y 2004 | **+3, +1** | +3, −5 |
| 2005 y 2006 | +3, −2 | +2, −7 |

**3a queda fuera.** Sin 2001 y 2002 confunde dos averías más que A. Sin 2003 y 2004 confunde una más. No se simularon sus silencios. **3b pasa** en las cuatro retiradas y supera el azar.

Ambas variantes ganan id_77, id_80 e id_100 en R. Solo 3a gana también id_19. Ninguna pierde aciertos de A. En C, 3b añade id_194 e id_110 y elimina nueve confusiones. La [lista de cambios](tspulse-cambios.csv) incluye todos los ID que entran y salen en las tres comparaciones.

## Segundo filtro. ¿Cuántas repeticiones evita 3b?

Con histórico, aprendizaje y contraste, el límite de distancia es una fracción de la mediana histórica de cada ventana.

| [Fracción](tspulse-silencios.csv) | Avisos callados | Repeticiones evitadas | Averías perdidas | Pérdidas de borde | Sorteos iguales o mejores |
|---|---:|---:|---:|---:|---:|
| 0,25 | 0/134 | 0/25 | 0/48 | 0 | 2.000/2.000 |
| 0,5 | 1/134 | 0/25 | 0/48 | 0 | 1.684/2.000 |

Se exigían al menos 13/25 repeticiones evitadas, como máximo una avería perdida en total y menos de 100/2.000 sorteos iguales o mejores. En ambos casos hubo cero pérdidas totales. Fallaron las otras dos condiciones. No hubo decisiones a menos de 1e-12 del umbral ni del contraste en ninguno de los dos grupos de 134 avisos.

El único silencio fue el aviso 44 de 2001 y 2002. Su vecino normal fue `id_22@30h`. La distancia fue 0,06435 al normal y 0,08599 a la avería más cercana. La forma aportó toda la distancia al cuadrado, 0,00414. Los [silencios por clase](tspulse-silencios_clase.csv) muestran que ninguna clase ganó una repetición.

**Aquí se para.** Probar ahora otros umbrales sería elegirlos después de ver el resultado.

## Escalas y aportaciones

| [Medianas históricas](tspulse-escalas.csv) | Bloque A | Bloque de forma | Final 3a | Final 3b |
|---|---:|---:|---:|---:|
| Segundo semestre de 2000 | 1,344424 | 0,143103 | 0,998128 | 0,143103 |
| 2001 y 2002 | 1,076834 | 0,140178 | 1,003472 | 0,140178 |
| 2003 y 2004 | 0,984613 | 0,146448 | 1,026166 | 0,146448 |
| 2005 y 2006 | 0,950677 | 0,145973 | 1,037373 | 0,145973 |

Para 3a se divide cada distancia por la escala de su bloque antes de combinarlas. La [tabla de vecinos](tspulse-eventos.csv) da la aportación de media, pico, dispersión y forma a la distancia al cuadrado para cada ganador. Las columnas `part_mean`, `part_peak`, `part_dispersion` y `part_shape` se dejan vacías cuando esa componente no se usa. La [tabla de decisiones](tspulse-decisiones.csv) incluye el desglose del silencio.

## Qué predijimos

- **Se cumplió** que 3a superaría 7/24 en R sin pasar de 13/48 en C. Llegó a 11/24 y 12/48.
- **Ocurrió al revés** de lo previsto para 3b. Esperábamos más confusiones que con 3a y hubo menos, 6/48 frente a 12/48.
- **Se cumplió** que ninguna variante pasaría los dos filtros.

La concentración de aciertos en una clase y el uso repetido de estos datos limitan lo que podemos concluir.

## Cómo se comprobó

La medición se ejecutó una vez en el commit `85cd214` limpio. En otro equipo se descargaron los ZIP oficiales y se repitieron las siete ventanas de SMED. Seis archivos coincidieron byte a byte. En Mission1, 2005 y 2006, solo cambió una alarma. La del 1 de septiembre de 2005 termina el día 2 a las 02:01:22 en vez de a las 01:01:22. Coincide con la [corrección manual](sensibilidad.md). Al recalcular A se conservaron los recuentos y los ID de los [antecedentes](tspulse-antecedentes.csv).

Dos procesos en CPU extrajeron los mismos vectores de TSPulse sin conexión. El [recuento independiente](recuento-tspulse.py) reutilizó esos vectores y la rejilla. Reconstruyó A y comprobó seis recortes por ventana. La primera ejecución falló porque comparaba el último ejemplo con una lista vacía. Se cambió `range(len(pr))` por `range(len(pr)-1)` y se repitió solo el recuento.

R, C y todos sus ID coincidieron para las tres variantes. La diferencia absoluta máxima fue de unos 2,31 × 10⁻⁹ en la escala de A y 2,78 × 10⁻¹⁷ en la de forma. El director fijó la tolerancia de 10⁻⁷ **después de ver las diferencias**. No confirmamos la causa. El recuento no comprueba la mediana final combinada de 3a.

La [comprobación de los silencios](cota3b.py) verificó el orden de apertura de los 134 avisos. Contó los que tenían cualquier ejemplo histórico o aviso anterior dentro del límite, aunque fuera una avería. Con 0,25 no hubo ninguno. Con 0,5 hubo 1, 5, 3 y 0 por ventana. Ese máximo de nueve es compatible con el único silencio observado, pero no lo confirma por sí solo.

## Cómo revisar las cifras

Desde la raíz, con los datos preparados y los descriptores guardados según las [instrucciones de extracción](../../tools/tspulse/README.md), se pueden repetir ambas comprobaciones sin ejecutar de nuevo la medición.

```sh
uv run python docs/resultados/recuento-tspulse.py
uv run python docs/resultados/cota3b.py
```

El [programa de la medición](tspulse.py) usó como antecedentes los [eventos de la ronda de pesos](pesos-eventos.csv).
