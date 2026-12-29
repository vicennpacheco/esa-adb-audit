# Prueba final: no cumple, por una avería

**La memoria evitó 13/17 repeticiones y perdió 2/36 averías en Mission1. El límite era 1, así que no cumple.** Las reglas estaban en el [protocolo](prueba-final-protocolo.md) antes de medir. Se ejecutó una sola vez, el 29 de diciembre de 2026, sobre siete años que no se habían usado para diseñarla.

## Mission1, la que decide

Del 1 de enero de 2007 al 31 de diciembre de 2013. SMED da 111 avisos, uno cada 23 días.

| Criterio | Hacía falta | Resultado | |
|---|---|---|---|
| Se puede juzgar | 10 averías y 10 repeticiones avisadas | 36/55 y 17/28 | Sí |
| Repeticiones evitadas | Al menos la mitad | **13/17** | Cumple |
| Averías perdidas | 1 como mucho | **2/36** | **No cumple** |
| Sorteos que la igualan | Menos de 100/2.000 | **0/2.000** | Cumple |

![Repeticiones evitadas y averías perdidas por la memoria y por 2.000 sorteos](prueba-final/verdict.svg)

*Cada círculo cuenta sorteos con ese resultado. La memoria es el rombo. Para cumplir tenía que quedar sobre la línea vertical o a su izquierda, y sobre la horizontal o por encima.*

Los controles, sobre los mismos avisos:

| | Repeticiones evitadas | Averías perdidas | Avisos callados |
|---|---:|---:|---:|
| **Memoria** | **13/17** | **2/36** | 19/111 |
| Enfriamiento de 1 día | 0/17 | 0/36 | 16/111 |
| Enfriamiento de 3 días | 1/17 | 1/36 | 40/111 |
| Enfriamiento de 7 días | 4/17 | 3/36 | 54/111 |
| Media de los sorteos | 2,4/17 | 5,4/36 | 19/111 |
| Conocer la clase real | 17/17 | 3/36 | 70/111 |

Ningún control cumple los tres criterios. Ni siquiera conocer la clase real de cada evento: hay clases con averías y raros a la vez.

### Las dos averías perdidas
- **`id_126`** (clase 7). Dura casi 6 h. Su único aviso se parecía más a `id_22`, un raro de otra clase, que a cualquier avería conocida.
- **`id_42`** (clase 1). Es un instante en un solo canal, dentro de `id_175`, un raro de la clase 14. Un mismo aviso cubría los dos. Parecía el raro, y la memoria lo calló.

La segunda enseña un límite del método: **una avería breve puede quedar tapada por algo normal que ocurre a la vez**. Las dos cuentan como perdidas.

### Por qué no hay que sacar demasiado de ese 13/17
**11 de las 13 repeticiones evitadas son de una sola clase**, la 14, que también es la de 13 de las 17 avisadas. De las otras cuatro clases evita 2/4. El resultado dice que reconoce bien *ese* tipo de evento, no que reconozca cualquiera.

### El mérito es del archivo, no de aprender durante la prueba
Cada aviso callado dice qué caso pasado lo justificó. En Mission1, **19/19 citan un caso anterior al test**. En Mission2, 17/21 citan un aviso respondido durante la prueba.

Así que Mission1 enseña que un archivo de casos antiguos sirve para reconocer algunas rutinas. **No enseña que aprender de las respuestas nuevas ayude.** Esas respuestas también pudieron influir, porque una avería nueva puede impedir un silencio. Para saberlo haría falta repetir la prueba sin aprendizaje, y no estaba en el protocolo.

## Por qué sale mejor que en entrenamiento

En entrenamiento la misma memoria evitó 5/25 y perdió 2/48. Lo que se puede comprobar con las [tablas por clase](retraso-clases.csv):

| Repeticiones evitadas | Entrenamiento | Test |
|---|---:|---:|
| Clase 14 | 4/11 | 11/13 |
| Clase 22 | 0/11 | no hay |
| Las demás | 1/3 | 2/4 |

- **Una parte es la mezcla de eventos.** En entrenamiento, 11 de las 25 repeticiones eran de la clase 22, donde nunca acierta. En el test no hay ninguna.
- **Otra parte no la sabemos.** También mejora en la clase 14. Puede ser porque empieza con más casos guardados, pero es una hipótesis y no se ha comprobado.

Las averías perdidas son parecidas: 2/48 y 2/36. Con 2/36, el riesgo real de perder una avería avisada podría llegar al 16,5 % (límite superior unilateral del 95 %, suponiendo averías independientes y con el mismo riesgo).

## Mission2, solo descriptiva

Del 1 de octubre de 2001 al 30 de junio de 2003. SMED da 404 avisos, uno cada 1,6 días, y avisa de 3/6 averías.

| | Repeticiones evitadas | Averías perdidas | Avisos callados |
|---|---:|---:|---:|
| **Memoria** | **8/343** | **0/3** | 21/404 |
| Enfriamiento de 1 día | 72/343 | 2/3 | 130/404 |
| Enfriamiento de 3 días | 199/343 | 3/3 | 257/404 |
| Enfriamiento de 7 días | 268/343 | 3/3 | 327/404 |
| Media de los sorteos | 16,2/343 | 0,2/3 | 21/404 |
| Conocer la clase real | 340/343 | 0/3 | 366/404 |

**Aquí la memoria casi no ahorra trabajo**, igual que en entrenamiento (2/183). 1.706 de los 2.000 sorteos la igualan. Con tres averías avisadas no se puede decir nada sobre la seguridad: perder 0/3 es compatible con un riesgo de hasta el 63,2 %.

## Qué se concluye

1. **La memoria no cumple en el test.** Tampoco cumplió en entrenamiento.
2. **En Mission1 hace algo real:** ninguno de los 2.000 sorteos la iguala, y evita más repeticiones que los tres enfriamientos. Falla por la seguridad. Cuánto trabajo ahorraría a un operador real no se ha medido.
3. **No se generaliza.** Funciona con una clase de una misión, y en la otra apenas calla nada.

No se cambia nada para volver a medir. Bajar el umbral habría sido fácil después de ver esto, y por eso mismo no valdría.

## Cómo se comprobó

- **Ejecución:** commit [`0a39d8f`](https://github.com/vicennpacheco/esa-adb-audit/commit/0a39d8f), un solo intento, sin cortes ni errores. 59 minutos y 3,0 GB de memoria.
- **Recuento independiente:** [otro programa](recuento-prueba-final.py), escrito por otra IA y terminado antes de que existiera el resultado. No importa código del proyecto, aunque su autor sí lo leyó para aclarar detalles que las reglas no decían. Parte de las alarmas de SMED. **Coincide en todo:** 14 filas del resumen, 3.090 decisiones, 399 eventos y las 563 filas de emparejamientos (523 parejas de aviso y evento, y 40 eventos sin aviso). No repite SMED.
- **Tablas:** [resumen](prueba-final/summary.csv), [decisiones](prueba-final/decisions.csv), [eventos](prueba-final/events.csv), [emparejamientos](prueba-final/matches.csv) y [huellas](prueba-final/run.json). Las alarmas de SMED no se publican, porque el repo no admite Parquet; su huella está en `run.json`.

Las huellas de `run.json` son de los archivos originales, escritos en Windows con finales de línea CRLF. Git los guarda con LF, así que hay que deshacer ese cambio para que coincidan:

```
uv run python -c "import hashlib, json, pathlib; d = pathlib.Path('docs/resultados/prueba-final'); r = json.loads((d / 'run.json').read_text())['outputs_sha256']; print({f.name: hashlib.sha256(f.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')).hexdigest() == r[f.name] for f in d.iterdir() if f.name in r})"
```

Al comparar las reglas escritas con el código, ese segundo autor anotó detalles que solo estaban en el código. Ninguno cambia el veredicto:

- SMED necesita 851 medidas para su primer aviso; el protocolo decía 850.
- El tercer criterio se calcula como (k + 1)/(n + 1) < 5 %. Con 2.000 sorteos equivale a «menos de 100».
- Si un aviso coincide a la vez con un hueco de datos y con una avería o un raro, la respuesta del operador espera a que acaben todos.
- En `matches.csv`, `known_rare` no descuenta los raros que coinciden con una avería. El resumen sí lo hace.
