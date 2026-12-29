# Protocolo de la prueba final

> Se guarda en `main` **antes** de ejecutar SMED o cualquier memoria sobre el test. El usuario autorizó abrirlo el 29 de diciembre de 2026. Se mide **una sola vez** y se publica lo que salga.

## La pregunta

¿Cumple la memoria su objetivo con años de datos que no se han usado para diseñarla? En entrenamiento no lo cumplió: evitó 5/25 repeticiones y perdió 2/48 averías en Mission1, y evitó 2/183 y perdió 0/13 en Mission2. **Esperamos que vuelva a fallar.** La prueba sirve para comprobarlo con datos nuevos, no para rescatar la memoria.

## Qué se mide

[`final-test.json`](../protocol/final-test.json) fija los parámetros, el inicio del histórico, el final de cada periodo, los recuentos y la huella de cada archivo. El código del mismo commit fija los cortes, las rejillas y las reglas para contar. El [programa](../../src/esa_audit/final_test.py) no acepta otra cosa.

| | Mission1 full | Mission2 full |
|---|---|---|
| Papel | **Comparación principal, con veredicto** | Descriptiva, sin veredicto |
| Se puntúa | 2007-01-01 a 2014-01-01, sin incluir el final | 2001-10-01 a 2003-07-01, sin incluir el final |
| Averías | 55 | 6 |
| Raros | 36 | 356 |
| Raros que pueden ser repetición | 28 | 348 |

- **Memoria A con SMED**, igual que se transfirió a Mission2. Hueco 1 h, espera 6 h, máximo 24 h, ventana 9 h, referencia 7 días, umbral 0,5, con contraste. Empieza con todo lo anterior al corte y sigue aprendiendo de las respuestas del operador simulado.
- **Controles sobre los mismos avisos:** avisar siempre, enfriamientos de 1, 3 y 7 días, 2.000 sorteos con semilla 0 y una memoria que conoce la clase real de cada evento, algo que nadie tiene en la práctica.
- **Repetición posible:** un raro que empieza después de que haya terminado otro raro de su misma clase, y que no coincide en el tiempo con ninguna avería.
- **Se unen los tramos de aviso separados por 1 h o menos.** Con 1 h exacta también se unen, igual que en entrenamiento. El diseño decía «menos de».
- Solo cuentan las decisiones anteriores al final del periodo.
- **El operador simulado** acierta siempre que hay una avería o un raro. Si el aviso no coincide con nada anotado, no responde.

## Cuándo se cumple el objetivo

Es el criterio del [diseño, §6](../superpowers/specs/2026-12-26-esa-adb-audit-design.md), sin cambios. Solo se aplica a Mission1.

**Se puede juzgar** si SMED, sin memoria, avisa de al menos 10 averías y 10 repeticiones posibles. **Cumple** si pasan las tres cosas:

1. Evita al menos la mitad de las repeticiones avisadas.
2. Pierde como mucho 1 avería avisada.
3. Menos de 100 de los 2.000 sorteos la igualan, es decir, evitan tantas o más y pierden tantas o menos. Cada sorteo calla tantos avisos como la memoria.

## Qué diremos según salga

| Resultado en Mission1 | Lo que se escribirá |
|---|---|
| No cumple | La memoria tampoco cumple con datos nuevos. Se dice en qué criterio falla. |
| Cumple | Cumple en el test de una misión, después de fallar en entrenamiento. No basta para usarla: se explica por qué los dos periodos dan resultados distintos solo si se puede comprobar, y si no, se dice que no se sabe. |
| No se puede juzgar | SMED avisa de demasiado poco en este periodo. No es un éxito ni un fracaso de la memoria. |

Mission2 tiene 6 averías, y las pérdidas se dividen por las que SMED avise sin memoria. Ni avisando de las seis y perdiendo 0/6 se demostraría que la memoria es segura: el riesgo real aún podría llegar al 39,3 % (límite superior unilateral del 95 %, suponiendo averías independientes y con el mismo riesgo). Con menos averías avisadas, el límite es mayor. Se dan sus cifras y no se dice que cumpla ni que falle.

Pase lo que pase, **no se cambia nada para volver a medir**: ni umbral, ni hueco, ni otra memoria. Un control que gane a la memoria se cuenta, pero no pasa a ser nuestra propuesta.

## Qué se sabía ya del test

- Cuántos eventos hay, de qué clase, cuánto duran y cuántos se solapan.
- Fechas e identificadores de algunos eventos de Mission2, y resultados publicados por evento, al [investigar por qué los recuentos no cuadraban](../investigacion/mission2-recuentos.md) con la tabla 22 del artículo.
- El total de la réplica oficial de GlobalSTD en Mission1 light, que es parte de este test: 7 de 29 averías.
- Los autores del benchmark publican resultados de sus detectores en este periodo. No se han usado para elegir nada.
- Para escribir el JSON se han leído la última fecha de cada canal, las etiquetas y las huellas. Ningún evento cruza el corte.

Aparte de esa réplica, no hemos pasado ningún detector ni memoria por este periodo. Este registro es nuestro: no es un prerregistro público con fecha certificada.

## Diferencias con lo que se hizo o se planeó

- **Una sola ventana por misión.** En entrenamiento hubo cuatro en Mission1 y tres en Mission2, y SMED volvía a aprender en cada una. Aquí aprende una vez, con todo lo anterior al corte.
- **SMED no puede avisar al principio.** Cada canal necesita 850 medidas antes de su primer aviso, y no espera a los demás. En los de Mission1 con una medida cada 15 minutos son unos 9 días. También pasaba al empezar cada ventana de entrenamiento.
- **Lo que pedía el diseño y no se hace:** GlobalSTD, Telemanom y TSPulse en el test, la memoria vacía y la congelada, repetir el análisis con clase y subclase, contar por el solape del episodio completo, separar las repeticiones según si la memoria ya tenía una respuesta de esa clase y tratar como normales los avisos sin anotar. GlobalSTD daba en entrenamiento más de 7.000 avisos y se perdía muchas averías; TSPulse no cumplió sus reglas; y lo demás no cambia el veredicto y daría más ocasiones de quedarse con lo que salga bien.

## Cómo se ejecuta

1. Este documento y el JSON se fusionan en `main`. Se usa el commit resultante.
2. `final_test check` comprueba los requisitos previos. No reserva ni enseña ningún evento. Si algo falla aquí, no se ha gastado el intento: se corrige y se anota abajo.
3. `final_test measure --authorized` reserva el intento, mide y publica la carpeta completa.
4. Si se corta, se continúa con el mismo commit y las mismas entradas. Si aparece un error de programa, se corrige, se anota el motivo y **se conservan los dos resultados**.
5. Otro programa, escrito por otra IA, vuelve a contar las decisiones a partir de las alarmas de SMED.

Antes de congelar, el programa se pasó por dos ventanas de entrenamiento ya publicadas, con las alarmas de SMED corregidas. Salieron las mismas cifras: 0/11 averías perdidas y 2/5 repeticiones evitadas en Mission1 (2005 a 2006), y 1/53 repeticiones evitadas en Mission2 (abril a septiembre de 2001).

## Cambios después de congelar

Ninguno.
