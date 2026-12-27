# Primera medición de la memoria

> **Son resultados de ENTRENAMIENTO, no del test.** Todo es anterior a 2007-01-01. Los parámetros se eligieron y se midieron en las mismas ventanas, así que las cifras son optimistas.

**Conclusión: la memoria, tal como está, no cumple el objetivo.** Pedíamos reducir las repeticiones a la mitad perdiendo como mucho una avería. Con SMED evita unas 5 de cada 25 y pierde 2 averías de 48. Es mejor que callar al azar, pero no basta.

## Qué se midió
Un detector avisa. La memoria decide si callar el aviso porque se parece a algo que ya se confirmó como normal. Se cuentan dos cosas:

- **Raros conocidos avisados** (repeticiones): cuantos menos, mejor.
- **Averías perdidas**: el detector las avisaba y la memoria las calló. Cuantas menos, mejor.

Son cuatro ventanas de validación entre 2000-07 y 2007, con 53 averías y 30 raros conocidos en total. Se probaron 64 configuraciones, [justificadas por escrito antes](entrenamiento-protocolo.md). La memoria se elige por separado para cada pareja de *hueco* (cuánto silencio separa dos avisos) y *espera* (cuánto se tarda en decidir).

## Resultado principal
Memoria con contraste, histórico y aprendizaje. «25 → 20» significa que el detector avisaba de 25 raros conocidos y con la memoria quedan 20.

| Hueco / espera | Detector | Averías avisadas sin memoria | Averías perdidas | Raros conocidos avisados | Azar que lo iguala |
|---|---|---:|---:|---:|---:|
| 1 h / 1 h | SMED | 48/53 | 0/48 | 25 → 24 de 30 | 313/2.000 |
| 1 h / 1 h | GlobalSTD | 32/53 | 0/32 | 14 → 14 de 30 | 1.523/2.000 |
| 1 h / 6 h | SMED | 48/53 | 2/48 | 25 → 20 de 30 | 25/2.000 |
| 1 h / 6 h | GlobalSTD | 35/53 | 3/35 | 17 → 16 de 30 | 18/2.000 |
| 6 h / 1 h | SMED | 47/53 | 4/47 | 19 → 13 de 30 | 14/2.000 |
| 6 h / 1 h | GlobalSTD | 21/53 | 2/21 | 13 → 13 de 30 | 248/2.000 |
| 6 h / 6 h | SMED | 48/53 | 2/48 | 23 → 18 de 30 | 12/2.000 |
| 6 h / 6 h | GlobalSTD | 28/53 | 2/28 | 15 → 14 de 30 | 6/2.000 |

La última columna cuenta cuántas veces, callando al azar el mismo número de avisos, sale un resultado igual o mejor. Las cuatro elegidas usan 7 días de referencia y contraste. El umbral es 0,5, salvo en 1 h / 1 h, que usa 0,25 y casi no calla.

![Memoria frente a silencio aleatorio, SMED, hueco 1 h y espera 6 h](entrenamiento-smed.svg)

*El rombo es la memoria: pierde 2 averías y evita 5 repeticiones. Los círculos son 2.000 silencios al azar, y el número dice cuántos cayeron en cada punto. Arriba y a la izquierda es mejor. La línea horizontal es el objetivo (evitar la mitad), y la memoria queda por debajo.*

### Averías perdidas
| Hueco / espera | SMED | GlobalSTD |
|---|---|---|
| 1 h / 1 h | ninguna | ninguna |
| 1 h / 6 h | id_89 (clase 2), id_92 (clase 7) | id_2, id_8, id_108 (clase 7) |
| 6 h / 1 h | id_89 (clase 2), id_6, id_92, id_97 (clase 7) | id_8, id_56 (clase 7) |
| 6 h / 6 h | id_89 (clase 2), id_92 (clase 7) | id_8, id_56 (clase 7) |

Ninguna avería cruza el borde entre dos ventanas, así que la limitación conocida del borde afecta a 0 casos en estos datos.

## Comparación con los controles
SMED, hueco 1 h. El resto está en [entrenamiento-resumen.csv](entrenamiento-resumen.csv).

| Política | Espera 6 h: perdidas | Espera 6 h: raros avisados, de 30 | Espera 1 h: perdidas | Espera 1 h: raros avisados, de 30 |
|---|---:|---:|---:|---:|
| Sin memoria | 0/48 | 25 | 0/48 | 25 |
| **Memoria con contraste** | 2/48 | 20 | 0/48 | 24 |
| Memoria sin contraste | 8/48 | 20 | 0/48 | 24 |
| Con contraste, sin aprender | 2/48 | 20 | 0/48 | 24 |
| Con contraste, empezando vacía | 0/48 | 24 | 0/48 | 25 |
| Enfriamiento de 1 día | 0/48 | 23 | 1/48 | **19** |
| Enfriamiento de 3 días | 5/48 | 19 | 6/48 | 16 |
| Enfriamiento de 7 días | 10/48 | 17 | 10/48 | 14 |
| Memoria perfecta por clase | 12/48 | 0 | 12/48 | 0 |

## Qué sale bien
- **El contraste funciona.** Con espera de 6 h y SMED, evita las mismas repeticiones que la memoria simple y baja las averías perdidas de 8/48 a 2/48.
- **Cuando reconoce la clase, acierta.** Con SMED y espera de 6 h, 4 de los 4 avisos callados por parecerse a un caso de su misma clase eran raros. Son pocos y todos de la clase 14, que en entrenamiento nunca es avería.
- **Con SMED y espera de 6 h, le gana al azar.** Callando el mismo número de avisos al azar se perderían de media 4,6 averías y se evitarían 2,1 repeticiones; la memoria pierde 2 y evita 5.

## Qué sale mal
- **No llega a la mitad.** La pareja que más evita con SMED llega a 6/19 (6 h / 1 h), y pierde 4/47 averías.
- **Con GlobalSTD apenas sirve.** Evita como mucho 1/15 o 1/17.
- **Una regla sin memoria compite con ella.** Con hueco y espera de 1 h, callar un día tras cada aviso evita 6/25 y pierde 1/48. Toda esa mejora sale de la primera ventana, donde los raros de la clase 22 llegan muy seguidos.
- **Es frágil al elegir.** Dejando una ventana fuera, con SMED y espera de 6 h las repeticiones evitadas bajan de 5/25 a 2/25 y se pierde 1/48. Con hueco y espera de 1 h se evitan 4/25, pero se pierden 6/48.
- **Aprender durante la ventana no aporta con SMED.** Los recuentos con y sin aprendizaje son iguales. Los eventos se repiten poco y la respuesta llega cuando ya han terminado.

### Si el operador se equivoca
Se cambia al azar la respuesta de algunos eventos, con 20 semillas. SMED, hueco 1 h y espera 6 h; averías perdidas de 48, mediana y peor caso:

| Respuestas equivocadas | Con contraste | Sin contraste |
|---|---:|---:|
| 0 % | 2 | 8 |
| 5 % | 2 (peor: 6) | 8 (peor: 11) |
| 10 % | 3 (peor: 6) | 8 (peor: 11) |

## Por qué falla
Los números de esta sección se reproducen con [diagnostico.py](diagnostico.py).

1. **Dos canales tapan al resto.** Los canales 64 y 65 están casi siempre quietos, así que su desviación es minúscula. En marzo de 2004 solo toman tres valores, y un escalón mínimo del sensor equivale a 17 y 11 desviaciones. El descriptor lo ve como algo enorme: cuando no pasa nada, esos dos canales de 58 suponen el 41 % de su tamaño.
2. **Un evento se distingue poco de la calma.** El tamaño típico del descriptor es 0,75 en un evento y 0,57 en un momento tranquilo. Un evento que afecta a pocos canales se pierde entre los 174 números.
3. **Por eso calla averías.** Todas las averías perdidas se callaron por parecerse a un raro de **otra** clase. Con hueco 1 h y espera 6 h, las cuatro de clase 7 mueven los canales 14, 21 y 29 alrededor de una desviación o menos. id_92 se calló por id_37, un raro que afecta a *otros* canales, del 41 al 46. En lo que sí coincidían era en el parpadeo de los canales 64 y 65: pasa en las cinco averías perdidas de esa pareja.
4. **GlobalSTD avisa por ese mismo escalón.** Entre 2003 y 2005, 3.969 de 3.982 alarmas fuera de anotaciones vienen de esos dos canales. Entre 2005 y 2007, 5.776 de 5.840. Con hueco 1 h y espera 6 h, 6.571 de sus 7.244 avisos no corresponden a ningún evento.
5. **Callar por clase sería peor.** La memoria perfecta por clase pierde 12/48 averías, 11 de ellas de la clase 22, que mezcla averías y raros.

## Qué no demuestra
- **No predice el test.** Hay 30 raros conocidos, y 14 están en la primera ventana, de medio año. Un par de eventos cambia las conclusiones.
- **Son ocho comparaciones** (cuatro parejas y dos detectores) tras probar 64 configuraciones. El control aleatorio no corrige esa búsqueda.
- **El operador simulado es casi perfecto** y nunca contesta a los avisos sin anotación.
- **En los cortes de telemetría se repite la última medida sin límite.** Son pocos ([estudio de cortes](../investigacion/cortes.md)), y la decisión sigue abierta.
- **No dice que una memoria no pueda funcionar.** Dice que esta, con este descriptor, no llega.

## Decisiones para el usuario

| Decisión | Opciones medidas | Propuesta | Motivo |
|---|---|---|---|
| Ventanas | Las cuatro provisionales | Mantenerlas | Cambiarlas ahora sería elegir después de ver el resultado. |
| Espera | 1 h o 6 h | 6 h | Con 1 h la memoria no calla casi nada o pierde más averías. A cambio, cada aviso llega 6 h después. |
| Hueco | 1 h o 6 h | 1 h | Con espera de 6 h la memoria rinde igual, y GlobalSTD detecta más averías sin ella: 35/53 frente a 28/53. A cambio, da más avisos: 7.244 frente a 2.987. |
| Máximo de averías perdidas | 5 %, 10 % o 20 % | 10 % | Con 5 % la memoria casi no calla. Con 20 %, hueco 1 h y espera 6 h, SMED evita 10/25 pero pierde 7/48. |

**Propuesta aparte, sin probar:** arreglar la escala del descriptor antes de tocar la memoria, por ejemplo con un mínimo por canal ligado al escalón del sensor. Habría que escribir la regla antes de medirla, y volver a medir todo. También falta comparar con TSPulse.

## Cómo se repite
```
uv run python -m esa_audit.training --data data/mission1 --out data/entrenamiento
```
Commit `6025c62`, semilla 0, 16 minutos y 2,2 GB de pico, contando las páginas en uso del fichero de telemetría. Se ejecutó dos veces y los seis CSV salieron idénticos. Las 64 configuraciones están en [entrenamiento-configuraciones.csv](entrenamiento-configuraciones.csv).
