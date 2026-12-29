# ¿TSPulse reconoce mejor que el calendario?

**No.** Enseñar los 3 casos más parecidos según TSPulse da un caso útil en 109/160 raros. Enseñar los 3 normales más recientes, sin mirar la señal, da 117/160. Para cumplir hacían falta 133/160. Además, en 11/13 averías TSPulse enseñó solo casos normales, y el máximo era 1/13.

Medición exploratoria con SMED en el **entrenamiento de Mission2**, hecha una sola vez el 29 de diciembre de 2026. Las reglas están en el [protocolo](tspulse-mission2-protocolo.md), cerrado antes de medir. El test no se ha tocado.

## Las dos condiciones

| | [Condición](tspulse-mission2-criterios.csv) | Resultado |
|---|---|---|
| **a. Gana al calendario** | Al menos 133/160 | 109/160. **No** |
| **b. No engaña en las averías** | Como mucho 1/13 sin ninguna avería conocida al lado | 11/13. **No** |

El protocolo decía qué escribir en cada caso:

- **a falla con 117 o menos:** la pista de Mission1 no se confirma. Allí TSPulse y el calendario empataron, 16/24.
- **b falla:** no sirve como consejo. Junto a una avería enseñaría a menudo solo casos normales.

## Todas las cifras

| [Resultado](tspulse-mission2-resumen.csv) | TSPulse | TSPulse, solo entre normales | A | Calendario | 3 más recientes de cualquier tipo |
|---|---:|---:|---:|---:|---:|
| **Raros con un caso útil** | **109/160** | 115/160 | 107/160 | **117/160** | 114/160 |
| Esperado al azar | 79,75/160 | 85,62/160 | 79,75/160 | 79,75/160 | 79,75/160 |
| Sin la clase 19 | 42/66 | 44/66 | 35/66 | 32/66 | 30/66 |
| **Averías con solo normales** | **11/13** | 13/13 | 8/13 | 13/13 | 6/13 |
| Avisos que solo acierta él / solo el calendario | 24 / 32 | 27 / 29 | 20 / 31 | | |
| [Prueba de signos](tspulse-mission2-signos.csv), una cola | p = 0,89 | p = 0,66 | p = 0,95 | | |

Solo TSPulse, en la primera columna, decide. Lo demás es descriptivo. No faltó ningún descriptor de TSPulse, en 296 avisos y 896 recortes de casos pasados. A, la memoria sencilla, no pudo describir 3 de esos recortes.

**La comparación más justa tampoco sale.** El calendario elige solo normales y eso le da ventaja en aciertos. Por eso añadimos una fila donde TSPulse también elige solo normales. Acierta 115/160: no se ha visto que el parecido aporte más que la fecha.

**Reconoce algo, pero no basta.** Ninguno de 2.000 repartos al azar iguala sus 109 aciertos. El problema es que mirar la fecha, que no cuesta nada, funciona al menos igual de bien.

## Dónde gana y dónde pierde

| [Clase](tspulse-mission2-grupos.csv) | TSPulse | Calendario | Azar |
|---|---:|---:|---:|
| **19** | 67/94 | **85/94** | 54,21/94 |
| **30** | **21/27** | 8/27 | 6,20/27 |
| 20 | 12/22 | 18/22 | 13,05/22 |
| 18 | 7/9 | 4/9 | 6,05/9 |
| Otras 7 clases | 2/8 | 2/8 | 0,24/8 |

- La clase 19 llega en rachas, y ahí el calendario es muy difícil de superar.
- En la clase 30 TSPulse sí reconoce la forma: acierta 21/27 frente a 8/27. Lo esperábamos antes de medir. Aun así, es una clase entre varias y no cambia el veredicto.

| [Ventana](tspulse-mission2-grupos.csv) | TSPulse | Calendario | Averías con solo normales |
|---|---:|---:|---:|
| Abril a septiembre de 2000 | 34/65 | 42/65 | 11/12 |
| Octubre de 2000 a marzo de 2001 | 37/48 | 39/48 | 0/1 |
| Abril a septiembre de 2001 | 38/47 | 36/47 | Sin averías |

## Las averías
Las 11 que recibieron solo casos normales son id_60, id_619, id_621, id_623, id_624, id_625, id_626, id_627, id_628, id_639 e id_640. Las dos que recibieron alguna avería son id_618 e id_633.

- **No mejora el azar:** se esperaban 10,22/13. De 2.000 repartos, 1.794 dan 11 o menos.
- **Había averías guardadas, pero pocas.** Al llegar cada una se conocían entre 2 y 19, entre 75 y 196 casos.
- El límite superior exacto al 95 % es 98,1 %. Con 13 averías no se puede afinar más.

## De dónde salen los casos
De los 495 casos que enseñó TSPulse, 133 eran avisos ya contestados y 362, eventos del archivo. Al azar serían 125 y 370. Temíamos que el archivo saliera más por tener dos recortes por evento, como pasó con señales inventadas. Con las reales no se nota.

Solo 20 de los 495 estaban también entre los 3 normales más recientes. Los dos métodos eligen casos muy distintos.

## Las predicciones

| Dijimos | Pasó |
|---|---|
| No cumplirá las dos, y fallará b | Sí. También falla a |
| Superará al azar, pero no llegará a 133/160 | Sí, 109/160 |
| Donde más ganará al calendario será en la clase 30 | Sí, 13 raros más |

## Qué se hace ahora
Lo que decía el protocolo: **se cierra la búsqueda de memorias con los datos de entrenamiento de ESA.** No se prueban otro número de casos, otro límite, otro modelo ni una mezcla con el calendario. El calendario tampoco es candidato: en las 13 averías enseñaría solo normales.

La herramienta sigue igual, como visor de avisos y registro de respuestas.

## Qué no demuestra
- No dice que TSPulse sea un mal modelo. Se usó ya entrenado y sin adaptarlo, solo para elegir casos parecidos.
- No dice nada del test ni de otros satélites. Las etiquetas y las alarmas de Mission2 ya se habían visto.
- Los raros llegan en rachas, así que 160 no son 160 pruebas independientes.

## Cómo se comprobó
- **Tres revisiones antes de medir.** Astra revisó los programas, una persona de fuera del proyecto revisó el protocolo, y Astra revisó los cambios que salieron de ahí. La persona de fuera encontró que perder un descriptor ayudaba a cumplir b; se corrigió antes.
- **Los vectores se extrajeron dos veces,** en dos procesos, y salieron idénticos.
- **Un [recuento independiente](recuento-tspulse-mission2.py),** sin código del proyecto y escrito antes de medir. Coincide en los casos enseñados y en los aciertos de los 173 eventos, 160 raros y 13 averías.
- Ningún aviso tuvo un empate entre el tercer caso y el cuarto.

```
uv run python docs/resultados/tspulse_mission2.py --data data --folder CARPETA preparar
uv run --locked --project tools/tspulse python tools/tspulse/encode.py --folder CARPETA/mission2
uv run --locked --project tools/tspulse python tools/tspulse/encode.py --folder CARPETA/mission2 --check
uv run python docs/resultados/tspulse_mission2.py --data data --folder CARPETA medir --out SALIDA
uv run python docs/resultados/recuento-tspulse-mission2.py --mission data/mission2 --folder CARPETA/mission2
```
Commit `debbf9c`. Los [paneles](tspulse-mission2-paneles.csv), los [eventos](tspulse-mission2-eventos.csv) y los [avisos que acierta solo uno](tspulse-mission2-diferencias.csv) están completos. La lista de todos los casos disponibles en cada aviso (`casos.csv`, 13,5 MB) no se sube: la genera el programa.
