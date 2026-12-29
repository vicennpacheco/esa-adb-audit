# ¿Reconoce la memoria lo que ya ha visto?

> **Diagnóstico exploratorio de ENTRENAMIENTO.** Son cinco comparaciones sobre los mismos 24 raros y 48 averías de Mission1, que ya se habían mirado tres veces, sin corregir por haber hecho cinco. No elige ningún candidato y no dice nada del test. Reglas y predicciones: [protocolo](diagnostico-parecido-protocolo.md), subido antes de calcular.

**Conclusión: la memoria actual (A) reconoce algo, pero poco, y confunde averías con rutinas casi tanto como el azar.** En Mission1 acierta 7 de 24 raros, todos de una sola clase, y el vecino de 13 de 48 averías es un raro. En Mission2 acierta 53 de 160 y confunde 10 de 13.

**No faltan precedentes.** En las dos misiones, todos los raros conocidos tienen algún normal con el que compararse en todos sus avisos. Eso no impide llegar a la mitad de repeticiones evitadas.

**De las cinco hipótesis, cuatro quedan debilitadas.** Solo la quinta, que los canales útiles pesan poco, queda apoyada con la regla fijada. Esa máscara ya se midió como memoria completa y [no cumplió](descriptor-v2.md): perdía 4/48 averías.

## El banco
Cada evento avisado por SMED pregunta una vez, con su primer aviso, a un archivo congelado al inicio de su ventana. No hay umbral ni aprendizaje.

- **R:** raros conocidos cuyo vecino más cercano es un raro de su clase. Más es mejor.
- **C:** averías cuyo vecino más cercano es un raro. Menos es mejor. **No son averías perdidas:** no hay umbral, y para perder una hay que callar todos sus avisos.

| | Mission1, A | Mission2, A |
|---|---:|---:|
| **R** | **7/24** | **53/160** |
| R entre los que tienen un raro de su clase en el archivo | 7/23 | 53/145 |
| R esperado al azar | 1,8/24 | 30,8/160 |
| Permutaciones de clases con R igual o mayor | 3/1.000 (media 2,2) | 3/1.000 (media 33,6) |
| Media de R por clase, con igual peso | 0,13 (5 clases) | 0,14 (11 clases) |
| Media del inverso del puesto del primer acierto | 0,45 | 0,47 |
| **C** | **13/48** | **10/13** |
| C esperado al azar | 14,5/48 | 12,5/13 |
| Abstenciones y consultas sin contraste | 0 | 0 |

- **R supera al azar, pero depende de una clase.** En Mission1 los 7 aciertos son de la clase 14 (7/11). Las otras cuatro suman 0/13. En Mission2, 37 de los 53 son de la clase 19 (37/94, 19,1 al azar). Sin ella quedan 16/66, con 11,7 al azar.
- **C apenas mejora el azar en ninguna misión.** Mission2 parte con desventaja: en su primera ventana, donde están 12 de las 13 averías, el archivo tiene 57 raros y 2 averías.

| Ventana de Mission1 | Archivo: raros / averías | R | C |
|---|---:|---:|---:|
| 2000-07 a 2000-12 | 1 / 10 | 0/11 | 1/14 |
| 2001 y 2002 | 16 / 24 | 1/3 | 6/12 |
| 2003 y 2004 | 24 / 38 | 3/5 | 5/11 |
| 2005 y 2006 | 31 / 50 | 3/5 | 1/11 |

| Ventana de Mission2 | Archivo: raros / averías | R | C |
|---|---:|---:|---:|
| 2000-04 a 2000-09 | 57 / 2 | 15/65 | 10/12 |
| 2000-10 a 2001-03 | 142 / 19 | 21/48 | 0/1 |
| 2001-04 a 2001-09 | 198 / 25 | 17/47 | 0/0 |

El detalle por clase está en [grupos](diagnostico-parecido-grupos.csv) y cada consulta con su vecino en [eventos](diagnostico-parecido-eventos.csv).

**Lo que queda fuera.** Ninguna avería avisada. De los raros conocidos avisados, los que comparten su primer aviso con raros de otra clase: 1/25 en Mission1 (id_60) y 23/183 en Mission2.

| Fuera de R | Mission1 | Mission2 |
|---|---:|---:|
| Conocidos con primer aviso de varias clases | 1 | 23 |
| Solapados con una avería, avisados | 1 | 4 |
| De clase aún desconocida, avisados | 3 | 11 |

Además, 7 raros conocidos de Mission2 comparten su primer aviso con una avería. En Mission1, ninguno.

**Los casos no son independientes.** Los 24 raros de Mission1 salen de 20 avisos distintos, porque un mismo aviso cubre a veces varios. Los 160 de Mission2, de 157.

## Las cinco comparaciones, solo en Mission1

![R y C de cada variante](diagnostico-parecido.svg)

*Cada punto es una variante y cada flecha una comparación. Lo bueno está arriba a la izquierda.*

| | De → a | R | C | Al quitar una ventana o la clase más frecuente | Lectura |
|---|---|---:|---:|---|---|
| 1. Una hora se diluye en nueve | A → H | 7 → 4 | 13 → 13 | R nunca sube | Debilitada |
| 2. El aviso llega desplazado | H → U | 4 → 3 | 13 → 10 | Cambia de dirección en R | Debilitada |
| 3. Otros eventos alteran la referencia | A → A24 | 7 → 9 | 13 → 10 | Aguanta | Debilitada: mejora, pero no por ese motivo |
| 4. Se pierde el orden | S → O | 5 → 5 | 5 → 7 | R nunca sube, C nunca baja | Debilitada |
| 5. Los canales útiles pesan poco | A → M | 7 → 9 | 13 → 5 | Aguanta | Apoyada, con reservas |

H es la primera hora del aviso. U, la hora que acaba en la última muestra activa. A24, A con 24 h de referencia. S y O, las dos medias horas de H, sin orden y con orden. M, A comparando solo los canales que sobresalen. Los ID que cambian están en [cambios](diagnostico-parecido-cambios.csv).

### 1. Una hora se diluye en nueve
**Los eventos cortos no ganan nada.** Con menos de 1/9 del recorte anotado, R es 0/10 con A y 0/10 con H, y C pasa de 4/16 a 3/16. H pierde aciertos justo en los largos: de 7/14 a 4/14.

Usando un solo número por canal:

| | R con A | R con H | C con A | C con H |
|---|---:|---:|---:|---:|
| Solo cambio de media | 7/24 | 6/24 | 8/48 | 5/48 |
| Solo pico | 4/24 | 4/24 | 15/48 | 13/48 |
| Solo dispersión | 7/24 | 6/24 | 8/48 | 15/48 |

Ninguno gana aciertos con el recorte corto.

### 2. El aviso llega desplazado
En 6/24 raros y 3/48 averías la primera hora no ve ninguna muestra anotada del evento. H falla en los 6 raros desplazados, pero también en 14 de los otros 18. Mover la consulta tampoco los arregla: U sigue en 0/6.

**Esos 6 raros no son avisos lentos.** Los seis comparten su primer aviso con otro evento anterior, que está anotado antes que ellos.

### 3. Otros eventos alteran la referencia
**Con 24 h mejoran las dos medidas, pero no donde decía la hipótesis.** De los 15 cambios (4 en R y 11 en C), 13 son de avisos cuya semana de referencia no tenía ningún evento confirmado. En las ocupadas, R sigue en 1/8. Y suelen estar muy poco ocupadas: 21/72 lo están algo, y 17 de esas 21 menos del 1 %.

Acortar la referencia cambia también el ruido y los ciclos que ve. No hemos medido cuál de las dos cosas explica la mejora.

### 4. Se pierde el orden
Guardar el orden de las dos medias horas no añade aciertos y añade dos confusiones (id_3 e id_25). El ejemplo sintético de subida y bajada sí los distingue, así que el código ve el orden. Solo se ha probado con dos mitades de una hora.

### 5. Los canales útiles pesan poco
- **La mejora no viene solo de abstenerse.** De las 10 confusiones que desaparecen, 2 son por abstención (id_6 e id_92) y 8 porque cambia el vecino. M se abstiene en 8/48 averías y en ningún raro.
- **Tampoco se acercan las averías en conjunto,** aunque aparecen dos confusiones nuevas: id_7 e id_194. Son dos de las cuatro averías que perdía esa memoria completa.
- **El peso de los canales da una imagen mixta:**

| Pareja, con A | Casos | Canales que sobresalen, de 58 (mediana) | Parte de la distancia al cuadrado que ponen (mediana) |
|---|---:|---:|---:|
| Raro y su vecino, cuando acierta | 7 | 7 | 8 % |
| Raro y el raro correcto más cercano, cuando falla | 16 | 6,5 | 66 % |
| Raro y su vecino equivocado, cuando falla | 17 | 5 | 70 % |
| Avería y su vecino, cuando se confunde | 13 | 5 | 54 % |

Al acertar, casi toda la distancia viene de canales tranquilos, y eso encaja con la hipótesis. Al fallar, los canales que sobresalen ya ponían la mayor parte, y eso no encaja.

**La reserva principal:** la ganancia en R (+3 y −1) desaparece si se quita la ventana de 2001 y 2002. La bajada de C aguanta en todas.

## Viabilidad
Suponiendo que siempre se avisa y el operador siempre responde:

| Raros conocidos avisados | Mission1 | Mission2 |
|---|---:|---:|
| Con algún normal utilizable en **todos** sus avisos | 25/25 | 183/183 |
| Con un raro de su clase en todos sus avisos | 24/25 | 183/183 |
| Que comparten algún aviso con una avería | 0/25 | 8/183 |
| Cuyo silencio completo dejaría sin aviso a una avería | 0/25 | 5/183 |
| Hacía falta: la mitad | 13 | 92 |

**El archivo no impide llegar a la mitad en ninguna misión.** Que se pueda no demuestra que alguna distancia lo consiga. El que falta en Mission1 es id_59.

En Mission2, callar por completo esos 5 raros perdería 4 de las 13 averías (id_618, id_623, id_626 e id_639), con cualquier distancia. Callar a la vez los otros 178 no perdería ninguna: se ha comprobado con todos juntos, ventana a ventana ([unión](diagnostico-parecido-union.csv)). En Mission1, callar los 25 a la vez tampoco.

## Algo que no buscábamos: la clase 22
*Esto no estaba en el protocolo.*

**En Mission1, A encuentra la clase más a menudo de lo que dice R.** Si no miramos si el vecino es raro o avería, comparte clase en 17/24 raros (7,2 al azar) y en 27/48 averías (10,0 al azar).

La diferencia es la clase 22, que mezcla raros y averías. Sus 10 raros tienen como vecino una avería de la clase 22. Los 10 son de la primera ventana, cuyo archivo tenía 6 averías y 1 raro de esa clase. Ahí la memoria avisa, que es el error seguro.

*Hipótesis, sin medir:* si los raros y las averías de la clase 22 se parecen de verdad, reconocer mejor el tipo no bastará para separarlos.

**Dos raros atraen 8 de las 13 confusiones:** id_22 (6) e id_23 (2), los dos de la clase 16. No sabemos por qué. En 9 de las 13, la avería más cercana estaba menos de un 10 % más lejos que el raro.

## Qué predijimos

| | Esperábamos | Salió | |
|---|---|---|---|
| Banco, Mission1, R | De 8 a 13 | 7 | Fallo |
| Banco, Mission1, C | De 12 a 24 | 13 | Acierto |
| Banco, Mission2, R | Menos de la mitad | 53/160 | Acierto |
| Banco, Mission2, C | De 3 a 8 | 10 | Fallo |
| 1. Diluida | R sube al menos 2, C no baja | R −3, C igual | Fallo |
| 2. Desplazado | Como mucho 2 en R | −1 | Acierto |
| 3. Referencia | Como mucho 2 en R | +2 | Acierto |
| 4. Orden | Como mucho 2 en R | 0 | Acierto |
| 5. Canales | R sube y C también | R +2, C −8 | Fallo a medias |
| Viabilidad | Casi todos, y más de la mitad con su clase | 25/25 y 183/183, 24/25 y 183/183 | Acierto |

## Lo que no cuadra o hay que saber
- **Un exceso nuestro en Mission2.** La primera versión de la tabla de grupos calculó también ahí los cortes por desfase, por fracción anotada y por referencia ocupada, y se vieron una vez. Solo tocaban el banco y la viabilidad. Se han quitado del código y de las tablas, y no se usan en este informe. No se calculó ningún descriptor alternativo en Mission2.
- **«Confirmado al abrir la ventana» era ambiguo.** Con la ventana de validación, la referencia ocupada sale 0/72. Se usó la apertura del aviso, como decía el protocolo.
- **El protocolo hablaba de 25 raros y R va sobre 24,** por el aviso de varias clases de id_60. A lo habría acertado.
- **S y M tienen la C más baja (5/48), y S no se comparaba con A.** Mirar trece variantes y quedarse con la mejor sería elegir por suerte.
- **«Ver una muestra anotada» se aplicó con manga ancha.** El código aceptaba una anotación que cae entre dos puntos de la rejilla, sin ninguna muestra. Con la regla estricta sale un solo recorte (`id_78@8h`) de los archivos de H, U, S y O: 1 de 123 en 2003-2004 y 1 de 174 en 2005-2006. Ningún aviso cambia entre desplazado y no desplazado. Todos los R, C y vecinos ganadores quedan iguales. El [resumen](diagnostico-parecido-resumen.csv) da las dos versiones: las estrictas acaban en «muestra».
- **Un recorte de cada archivo de Mission2 no tiene descriptor válido** y se descarta, como en la memoria. Su evento conserva otros.

## Qué no demuestra
- **Que M o A24 sirvan para callar.** Falta el umbral, el aprendizaje y contar averías perdidas. M ya falló ahí.
- **Que las hipótesis debilitadas sean falsas.** Con 24 raros, un cambio de dos o tres casos puede ser casualidad.
- **Por qué falla cada caso.** Los cortes de cada hipótesis dicen dónde cambian las cifras, no la causa.

## Cómo se comprobó
- 33 pruebas sintéticas con resultados calculados a mano. Todas menos la de la rejilla guardada se escribieron antes que el código. Tres se corrigieron después porque el error estaba en la prueba. Una compara el vecino ganador con la decisión de la memoria real en 100 casos aleatorios.
- R y C de A se recontaron con otro código, sin usar el banco: 7 y 13, 53 y 10.
- En los 7 silencios de la memoria congelada de Mission1 que caen en un primer aviso, el vecino es el mismo que da el banco. En Mission2 no hay ninguno con el que comparar.

## Cómo se repite
Hace falta la rejilla que guardó una ejecución anterior de cada misión. No se vuelve a ejecutar SMED.
```
uv run python -m esa_audit.bench --mission mission1 --data data/mission1 --run data/entrenamiento-f2
uv run python -m esa_audit.bench --mission mission2 --data data/mission2 --run data/m2-a-transferida
uv run python docs/resultados/diagnostico_parecido.py --data data --out data/diagnostico-tablas
```
El primer paso guarda los descriptores en `data/diagnostico-parecido/` y, si se corta, sigue donde iba. Las tablas son [resumen](diagnostico-parecido-resumen.csv), [grupos](diagnostico-parecido-grupos.csv), [cambios](diagnostico-parecido-cambios.csv), [canales](diagnostico-parecido-canales.csv), [viabilidad](diagnostico-parecido-viabilidad.csv), [unión](diagnostico-parecido-union.csv) y [eventos](diagnostico-parecido-eventos.csv).

## Correcciones tras la revisión
Otro modelo revisó el código. Ninguna cifra de este informe ha cambiado.

- Se añadió la comprobación de callar varios raros a la vez, que antes solo estaba hecha aparte.
- Se añadió la regla estricta de «muestra anotada».
- La tabla de canales incluía id_60 en el CSV, pero no en el texto. Ahora los dos lo excluyen.
- El azar de «misma clase» contaba también las abstenciones. En el CSV, el de las averías con M baja de 10,0 a 8,8 de 48. El informe solo citaba el de A, que no se abstiene.
