# Protocolo: ¿TSPulse reconoce mejor que el calendario?

Escrito el 28 de diciembre de 2026, antes del código y antes de medir. Es la última prueba de TSPulse. El usuario autorizó hacerla en el **entrenamiento de Mission2**. El test no se toca.

## La pregunta
En Mission1, enseñar los 3 casos más parecidos según TSPulse, sin límite de distancia, dio un caso útil en 16/24 raros ([informe](precedentes.md)). Parecía una pista. Pero enseñar los 3 normales más recientes, sin mirar la señal, también dio 16/24.

> **Mirar la forma de la señal con TSPulse, ¿ayuda más que mirar solo el calendario?**

Aquella pista salió de mirar los datos de Mission1. Por eso se comprueba en otros datos, con las reglas escritas antes y una sola vez.

## Qué sabemos ya de Mission2
TSPulse nunca se ha ejecutado sobre Mission2. Sí se conocen sus etiquetas, sus alarmas de SMED y los resultados de [otras memorias](mission2.md). Allí se escribió que no se probarían más ventanas, umbrales ni detectores **para mejorar aquel resultado**. Aquí no cambia ninguno de los tres, y aquel resultado se queda como está. Aun así, Mission2 ya está vista: esto es una medición exploratoria, no una prueba limpia.

**Hemos ensayado con vectores inventados** ([programa](ensayo_tspulse_mission2.py)). Sin límite de distancia, ni el azar ni el control de los más recientes dependen de la señal, así que sus cifras se saben antes de medir:

| Raros que se pueden puntuar | Más recientes | Azar esperado |
|---|---:|---:|
| **Todos** | **117/160** | 79,75/160 |
| **Todos menos la clase 19** | **32/66** | 25,54/66 |
| Clase 19 | 85/94 | 54,21/94 |
| Clase 30 | 8/27 | 6,20/27 |
| Clase 20 | 18/22 | 13,05/22 |
| Clase 18 | 4/9 | 6,05/9 |
| Otras 7 clases | 2/8 | 0,24/8 |

SMED avisa de 183 raros conocidos. Se puntúan 160: los otros 23 comparten su primer aviso con raros de otra clase. También avisa de 13 averías, 12 de ellas en la primera ventana.

**Esto cambia el listón.** El plan B pedía acertar en la mitad de los raros. Aquí la mitad se alcanza al azar. Superar al azar tampoco basta: hay que superar al calendario.

## Qué se mide
Todo lo que no se dice aquí es igual que en el [protocolo del plan B](precedentes-protocolo.md): qué casos se pueden enseñar, un puesto por episodio, empates, operador simulado y cuentas con el primer aviso de cada evento.

- **Datos:** las tres ventanas de Mission2 (2000-04-01, 2000-10-01, 2001-04-01 y 2001-10-01), las alarmas de SMED ya guardadas, hueco 1 h y espera 6 h.
- **Descriptor:** solo TSPulse, con el modelo, la revisión y la salida de [su protocolo](tspulse-protocolo.md). Son 240 valores por canal, 11.280 con los 47 canales.
- **Entrada:** el mismo recorte de 9 h en 512 celdas. La rejilla es la de Mission2, de 18 s, así que cada celda promedia 3 o 4 muestras en lugar de 2 o 3.
- **Panel:** los 3 casos más cercanos, **sin límite de distancia**.
- **Control principal:** los 3 normales más recientes. Si dos llegaron a la vez, decide su identificador.

**Un aviso sin descriptor** no enseña nada: cuenta como raro no acertado, y en las averías no cuenta como «solo normales». Se publicará cuántos hay. El control se calcula en todos los avisos.

## Cuándo cumple
Tienen que cumplirse **las cuatro**. No hay redondeos que decidir después: los números son estos.

| | Condición | Listón |
|---|---|---|
| **a. Gana al calendario** | Al menos 10 puntos más de aciertos que los más recientes | **133/160** o más |
| **b. No es suerte** | Entre los avisos donde uno acierta y el otro no, TSPulse gana lo bastante. Prueba exacta de signos, de una cola | Menos del 5 % |
| **c. No depende de un solo tipo** | Los mismos 10 puntos sin la clase 19, la más repetida | **39/66** o más |
| **d. Seguro** | Averías donde los 3 casos enseñados son todos normales. Es el mismo 15 % del plan B | Como mucho **1/13** |

La prueba **b** cuenta avisos y no eventos, porque los raros que comparten aviso aciertan o fallan juntos. Trata los avisos como independientes. No lo son del todo, porque los eventos de un tipo llegan en rachas. Por eso no basta sola.

Si al medir cambia algún denominador o la cifra del control, hay un error: se para antes de leer los aciertos de TSPulse.

**La condición d es muy difícil, y lo sabemos.** Al azar se esperan 10,22/13, porque cuando llegan las averías de la primera ventana casi todos los casos guardados son normales. En Mission1, TSPulse sin límite tampoco mejoró al azar en esto: 3/48 frente a 3,19/48. No se rebaja, porque enseñar solo casos normales junto a una avería es justo el fallo peligroso. Tampoco vale decir que añadir la avería más cercana lo arregla: sin límite siempre se puede añadir una, se parezca o no.

## Qué diremos después

| a, b y c | d | Conclusión |
|---|---|---|
| Se cumplen | Se cumple | TSPulse aporta en otro satélite. Es candidato, y se propone al usuario qué hacer con él. |
| Se cumplen | Falla | TSPulse reconoce tipos de evento mejor que el calendario, **pero no es seguro como consejo**. La herramienta sigue igual. |
| Falla alguna | Da igual | **La pista de Mission1 no se confirma.** Mirar la señal con TSPulse no ayuda lo suficiente más que mirar el calendario. |

**En los tres casos se cierra la búsqueda de memorias con los datos de entrenamiento de ESA.** No se prueban otro número de casos, otro límite, otro modelo ni una mezcla con el calendario. Un buen resultado del calendario tampoco lo convierte en candidato: enseña siempre normales, también en las averías.

## Qué se publica
Pase lo que pase:

- Las cuatro condiciones, con numerador y denominador.
- Aciertos de TSPulse, de los más recientes y del azar, por ventana y por clase.
- Los avisos que acierta solo uno de los dos, con sus ID.
- Las averías con solo casos normales, con sus ID, su cifra al azar y el límite superior exacto al 95 %.
- 2.000 repartos al azar por ventana, semilla 0, como en el plan B.
- Cuántos de los casos que enseña TSPulse son también de los más recientes. Así se ve si está copiando el calendario.
- **Como descripción, sin poder cambiar la conclusión:** la memoria sencilla A con el mismo panel sin límite.

## Cómo se ejecuta
1. Un modelo de otro proveedor revisa este documento. Después se explica al usuario.
2. Se adapta el código a Mission2, con pruebas, y se ensaya con vectores inventados. El director escribe aparte un recuento propio. El otro proveedor revisa los dos.
3. Se comprueba la procedencia de telemetría, alarmas y etiquetas. Se extraen los vectores dos veces, en dos procesos. Si difiere un solo número, no se mide.
4. **Se mide una vez,** desde un commit sin cambios pendientes. El recuento propio tiene que dar los mismos aciertos y los mismos ID.

Si aparece un error después de medir, se corrige, se explica y se conservan los dos resultados.

## Qué predecimos
- **No cumplirá las cuatro.** Fallará **d**.
- TSPulse superará al azar, 79,75/160, pero no llegará a 133/160.
- Donde más ganará al calendario será en la clase 30, que no llega en rachas tan claras: el calendario solo acierta 8/27.

## Qué no demostraría
- Aunque cumpla, no prueba que ayude a una persona a decidir mejor, ni reduce el número de avisos.
- **13 averías son pocas** y 12 están en la misma ventana. Incluso 0/13 sería compatible con un fallo real del 24,7 %, con el intervalo bilateral del 95 %.
- No dice nada del test.
