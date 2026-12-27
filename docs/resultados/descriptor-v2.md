# Segunda ronda: comparar solo los canales que se salen de lo normal

> **Es la segunda ronda sobre los mismos 30 raros y 53 averías: 64 configuraciones nuevas (128 en total) y 16 comparaciones sumando las dos rondas.** Todo es ENTRENAMIENTO, anterior a 2007-01-01. Se eligió y se midió en las mismas ventanas, así que las cifras son optimistas.

**Conclusión: la variante F no cumple y se abandona,** como decía el [protocolo](descriptor-v2-protocolo.md). Con SMED evita 11 de 25 repeticiones, cuando hacían falta 13, y pierde 4 averías de 48, cuando se admitía 1. Le gana al azar, pero no basta.

La memoria actual (A) compara todos los canales. F compara solo los que se salen de lo normal, en el aviso o en el caso pasado. Si en el aviso no se sale ninguno, avisa.

## Resultado principal
SMED, hueco 1 h y espera 6 h, con contraste, histórico y aprendizaje.

| | Repeticiones evitadas | Averías perdidas | Azar que lo iguala | ¿Cumple? |
|---|---:|---:|---:|---|
| Hacía falta | al menos 13/25 | como mucho 1/48 | menos del 5 % | |
| **F** | 11/25 | 4/48 (id_7, id_66, id_89, id_194) | 0/2.000 | **No** |
| A, primera ronda | 5/25 | 2/48 (id_89, id_92) | 25/2.000 | No |

Callando al azar los mismos 26 avisos se perderían de media 7,9 averías y se evitarían 3,6 repeticiones.

![F frente a silencio aleatorio, SMED, hueco 1 h y espera 6 h](descriptor-v2-smed.svg)

*El rombo es F. Los círculos son 2.000 silencios al azar, y el número dice cuántos cayeron en cada punto. El objetivo es la zona de arriba a la izquierda, por encima de la línea horizontal y a la izquierda de la vertical. F se queda fuera por los dos lados.*

**El umbral elegido es 1, el extremo de la rejilla, en las cuatro parejas.** Quizá uno mayor saldría elegido, pero el protocolo dice que no se amplía. Las cuatro usan 7 días de referencia.

## Qué predijimos y en qué fallamos
Lo escribimos antes de medir. En la comparación principal salió lo contrario en las dos:

| Esperábamos | Salió |
|---|---|
| Menos averías perdidas que con A | Más: 4/48 frente a 2/48 |
| Menos repeticiones evitadas que con A | Más: 11/25 frente a 5/25 |

Sí acertamos en que no llegaría a la mitad. Las dos memorias no usan el mismo umbral: A usa 0,5 y F usa 1. Con el mismo 0,5, F pierde 0/48 y evita 7/25: menos averías perdidas que A, como esperábamos, pero también más repeticiones evitadas.

## Las ocho comparaciones
«25 → 14» significa que el detector avisaba de 25 raros conocidos y con F quedan 14. Entre paréntesis, lo que hacía A.

| Hueco / espera | Detector | Averías avisadas sin memoria | Averías perdidas | Raros conocidos avisados | Azar que lo iguala |
|---|---|---:|---:|---:|---:|
| 1 h / 1 h | SMED | 48/53 | 5/48 (0) | 25 → 15 (24) | 0/2.000 |
| 1 h / 1 h | GlobalSTD | 32/53 | 3/32 (0) | 14 → 11 (14) | 0/2.000 |
| **1 h / 6 h** | **SMED** | 48/53 | **4/48** (2) | **25 → 14** (20) | 0/2.000 |
| 1 h / 6 h | GlobalSTD | 35/53 | 1/35 (3) | 17 → 10 (16) | 0/2.000 |
| 6 h / 1 h | SMED | 47/53 | 4/47 (4) | 19 → 10 (13) | 1/2.000 |
| 6 h / 1 h | GlobalSTD | 21/53 | 0/21 (2) | 13 → 6 (13) | 0/2.000 |
| 6 h / 6 h | SMED | 48/53 | 3/48 (2) | 23 → 12 (18) | 0/2.000 |
| 6 h / 6 h | GlobalSTD | 28/53 | 0/28 (2) | 15 → 7 (14) | 0/2.000 |

**GlobalSTD con hueco 6 h cumple los tres criterios en dos parejas:** evita 7/13 y 8/15 sin perder ninguna avería. No cambia la conclusión:
- Son comparaciones secundarias, y el protocolo decía de antemano que no sustituyen a la principal.
- Con ese hueco, GlobalSTD solo avisa de 21/53 y 28/53 averías. No perder ninguna de las que avisa no arregla las que no ve.
- Son dos aciertos entre 16 comparaciones sobre los mismos casos.

## Frente a los controles
SMED, hueco 1 h y espera 6 h. El resto está en [descriptor-v2-resumen.csv](descriptor-v2-resumen.csv).

| Política | Averías perdidas | Repeticiones evitadas |
|---|---:|---:|
| **F con contraste** | 4/48 | 11/25 |
| F sin contraste | 10/48 | 14/25 |
| F con contraste, sin aprender | 2/48 | 12/25 |
| F con contraste, empezando vacía | 2/48 | 7/25 |
| Enfriamiento de 1 día | 0/48 | 2/25 |
| Enfriamiento de 3 días | 5/48 | 6/25 |
| Memoria perfecta por clase | 12/48 | 25/25 |

Dejando una ventana fuera al elegir, sale lo mismo: 11/25 y 4/48.

### Si el operador se equivoca, F empeora más
Averías perdidas de 48, mediana de 20 semillas y peor caso, con contraste:

| Respuestas equivocadas | F | A |
|---|---:|---:|
| 0 % | 4 | 2 |
| 5 % | 5 (peor: 11) | 2 (peor: 6) |
| 10 % | 6,5 (peor: 15) | 3 (peor: 6) |

## Qué se ha visto por dentro
Esto son recuentos, no causas. Los tres primeros se reproducen con [descriptor_v2.py](descriptor_v2.py).

- **Quién calló las cuatro averías.** A tres las calló un raro de su misma clase: id_194 e id_66 (clase 22) e id_89 (clase 2). A id_7 (clase 7) la calló un aviso sobre id_78 (clase 6). Las dos que perdía A las callaron raros de otra clase. Esas tres también las pierde la memoria perfecta por clase: en esas clases hay averías y raros.
- **De 44 averías que se siguen avisando, 8 salen solo porque no se sale ningún canal.** F no las reconoce, solo admite que no ve nada. A ningún raro le pasa (0 de 18).
- **En total, 27 de los 109 avisos emitidos salen por ese motivo.**
- **Canales que se salen en los avisos sin anotación:** de media 1,8 con SMED (16 avisos) y 0,5 con GlobalSTD (6.571). Por azar, en calma, serían 0,6.

## ¿Era dilución?
El [diagnóstico](descriptor-v2-dilucion.csv) repite A y cambia solo la distancia, en cuatro averías que A perdía:

| Avería | Con la distancia de F | Por qué |
|---|---|---|
| id_92 (caso principal, SMED) | Se avisa | No se sale ningún canal. F no la reconoce. |
| id_8 (GlobalSTD) | Se avisa | No se sale ningún canal. F no la reconoce. |
| id_2 (GlobalSTD) | Se avisa | Por la distancia: queda más cerca de una avería conocida (0,09) que del raro (0,15), y el contraste la deja pasar. |
| id_108 (GlobalSTD) | Se sigue callando | El raro (0,14) está más cerca que la avería (0,34). |

**No confirma la dilución como explicación general.** De las tres que se avisan, solo una se debe a la distancia. Además, esperábamos que F alejara los casos, y en id_2 e id_108 la distancia al raro baja: de 0,49 a 0,15 y de 0,31 a 0,14. Por qué se callan averías sigue siendo una hipótesis abierta.

## Una lección para el protocolo final
**Observación exploratoria, sin valor de prueba.** La regla que elige la configuración y el criterio de éxito no piden lo mismo:

- **La regla** admite perder hasta un 10 % de las averías sumando los dos detectores y, entre esas, elige la que más repeticiones evita.
- **El criterio** admite perder 1, y solo mira SMED.

| F, 1 h / 6 h, 7 días, contraste | SMED: perdidas | SMED: evitadas | Los dos: perdidas | Los dos: evitadas |
|---|---:|---:|---:|---:|
| Umbral 0,5 | 0/48 | 7/25 | 1/83 | 12/42 |
| Umbral 1 (elegida) | 4/48 | 11/25 | 5/83 | 18/42 |

La regla hizo lo que estaba escrito: 5/83 es un 6 %. **No es una excusa:** con umbral 0,5 F tampoco cumpliría, porque 7/25 no llega a la mitad. No se cambia nada en estas dos rondas ni en Mission2. Es algo que decidir antes de congelar el protocolo del test.

## Qué no demuestra
- **No predice el test.** Son 30 raros conocidos, ya vistos dos veces, y la idea salió de mirarlos.
- **El control aleatorio no corrige la búsqueda** entre 128 configuraciones.
- **No dice que una memoria no pueda funcionar.** Dice que estas dos, con este descriptor, no llegan.
- **El operador simulado es casi perfecto,** y F tolera peor sus errores.

## Cómo se repite
```
uv run python -m esa_audit.training --data data/mission1 --out data/entrenamiento-f2 --focus
uv run python -m esa_audit.dilution --data data/mission1 --run data/entrenamiento --focus-run data/entrenamiento-f2 --out data/entrenamiento-f2-dilucion.csv
uv run python docs/resultados/descriptor_v2.py --data data/mission1 --run data/entrenamiento-f2
```
Commit `87d1d5f`, semilla 0, 786 segundos y 2,2 GB de pico. Las 64 configuraciones están en [descriptor-v2-configuraciones.csv](descriptor-v2-configuraciones.csv). El director recalculó el resultado principal con código propio y le salieron los mismos recuentos y las mismas averías.

### La primera medición se anuló
Se hizo con el commit `905b65e`. Al repetirla, 27 de 2.535.056 decisiones habían callado con un empate por redondeo. La regla escrita antes de leer los resultados decía que entonces no valía, así que se corrigió el código y se midió otra vez. Se conservan las dos.

**El resultado no cambia.** Las decisiones, los recuentos por política, el resumen y las respuestas equivocadas salen idénticos, y se eligen las mismas configuraciones. Cambian dos tablas:
- **Configuraciones:** 74 de 512 filas, todas con 24 horas de referencia, que no se eligió en ninguna pareja. Con SMED, 14 filas pierden una avería más y 4 avisan de un raro menos. Con GlobalSTD solo cambia cuántos avisos se callan.
- **Dejar una ventana fuera:** 1 de 32 filas. Con SMED, hueco y espera de 1 h, en la primera ventana se pierde también id_199: 5/14 en vez de 4/14.

Entre las dos mediciones cambiaron dos cosas a la vez, los empates y el límite de canal, y no se ha separado cuál mueve cada fila.
