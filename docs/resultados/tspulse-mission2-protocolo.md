# Protocolo: ¿TSPulse reconoce mejor que el calendario?

Escrito el 28 de diciembre de 2026, antes del código y antes de medir. Corregido el mismo día tras la revisión de Astra; los cambios están [al final](#cambios-antes-de-medir). Es la última prueba de TSPulse. El usuario autorizó hacerla en el **entrenamiento de Mission2**. El test no se toca.

## La pregunta
En Mission1, enseñar los 3 casos más parecidos según TSPulse, sin límite de distancia, dio un caso útil en 16/24 raros ([informe](precedentes.md)). Parecía una pista. Pero enseñar los 3 normales más recientes, sin mirar la señal, también dio 16/24.

> **¿Encuentra más casos útiles enseñar los 3 más parecidos según TSPulse que enseñar los 3 normales más recientes?**

Se comparan dos formas de elegir casos. No es exactamente medir «cuánto aporta la señal»: el calendario elige solo normales y TSPulse también puede elegir averías, así que en aciertos **el calendario juega con ventaja**. Por eso se publica al lado un segundo control, los 3 casos más recientes de cualquier tipo.

Aquella pista salió de mirar los datos de Mission1. Por eso se comprueba en otros datos, con las reglas escritas antes y una sola vez.

## Qué sabemos ya de Mission2
TSPulse nunca se ha ejecutado sobre Mission2. Sí se conocen sus etiquetas, sus alarmas de SMED y los resultados de [otras memorias](mission2.md). Allí se escribió que no se probarían más ventanas, umbrales ni detectores **para mejorar aquel resultado**. Aquí no cambia ninguno de los tres, y aquel resultado se queda como está. Aun así, Mission2 ya está vista: esto es una medición exploratoria, no una prueba limpia.

**Hemos ensayado con vectores inventados** ([programa](ensayo_tspulse_mission2.py)). Sin límite de distancia, y si todos los avisos y casos tienen descriptor, ni el azar ni el calendario dependen de la señal. Sus cifras se saben antes de medir:

| Raros que se pueden puntuar | 3 normales más recientes | 3 más recientes de cualquier tipo | Azar esperado |
|---|---:|---:|---:|
| **Todos** | **117/160** | 114/160 | 79,75/160 |
| Todos menos la clase 19 | 32/66 | 30/66 | 25,54/66 |
| Clase 19 | 85/94 | 84/94 | 54,21/94 |
| Clase 30 | 8/27 | 6/27 | 6,20/27 |
| Clase 20 | 18/22 | 18/22 | 13,05/22 |
| Clase 18 | 4/9 | 4/9 | 6,05/9 |
| Otras 7 clases | 2/8 | 2/8 | 0,24/8 |
| **Averías con solo casos normales** | 13/13 | 6/13 | 10,22/13 |

SMED avisa de 183 raros conocidos. Se puntúan 160, en 157 avisos: los otros 23 comparten su primer aviso con raros de otra clase. Los 160 tienen algún caso previo de su clase, así que el máximo es 160. También avisa de 13 averías, 12 de ellas en la primera ventana.

**Esto cambia el listón.** El plan B pedía acertar en la mitad de los raros. Aquí casi la mitad se alcanza al azar. Superar al azar tampoco basta: hay que superar al calendario.

## Qué se mide
Todo lo que no se dice aquí es igual que en el [protocolo del plan B](precedentes-protocolo.md): qué casos se pueden enseñar, un puesto por episodio, empates, operador simulado y cuentas con el primer aviso de cada evento.

- **Datos:** las tres ventanas de Mission2 (2000-04-01, 2000-10-01, 2001-04-01 y 2001-10-01), las alarmas de SMED ya guardadas, hueco 1 h y espera 6 h.
- **Descriptor:** solo TSPulse, con el modelo, la revisión y la salida de [su protocolo](tspulse-protocolo.md). Son 240 valores por canal, 11.280 con los 47 canales.
- **Entrada:** el mismo recorte de 9 h en 512 celdas. La rejilla es la de Mission2, de 18 s, así que cada celda promedia 3 o 4 muestras en lugar de 2 o 3.
- **Panel:** los 3 casos más cercanos, **sin límite de distancia**.
- **Control principal, «el calendario»:** los 3 normales más recientes.
- **Segundo control, solo descriptivo:** los 3 casos más recientes, normales o averías.

### Detalles que hay que fijar
- **Los dos controles se calculan aparte, con todos los casos conocidos,** tengan descriptor o no. La fecha de un caso es la de su última respuesta; la de un evento del archivo, su final. Si dos empatan, se considera más reciente el de identificador mayor, en orden alfabético.
- **Un aviso sin descriptor** no enseña nada: cuenta como raro no acertado y también como fallo en la condición b. No se suma a las averías con «solo normales»: se publica aparte cuántas hay de cada tipo.
- **Azar.** El de la tabla usa todos los casos. Si a alguno le falta el descriptor, se publica también el azar con los casos que TSPulse sí podía enseñar.
- **Raros y averías en el mismo aviso.** Seis raros puntuables comparten su primer aviso con averías: son 5 avisos de la primera ventana. El raro cuenta en los aciertos y la avería, en las averías. El operador responde «avería».
- **Distancias iguales** (1e-9): va antes la avería. Esta tolerancia solo sirve para eso: entre dos casos del mismo tipo va antes el más cercano y, si la distancia es idéntica, el que entró antes en la memoria.

## Cuándo cumple
Tienen que cumplirse **las dos**. Los números son estos, y no hay redondeos que decidir después.

| | Condición | Listón |
|---|---|---|
| **a. Gana al calendario** | Al menos 10 puntos porcentuales más de aciertos, es decir, 16 raros más: 117 + 16 | **133/160** o más |
| **b. No engaña en las averías** | Averías donde no se enseña ninguna avería conocida: o todos los casos son normales, sean 1, 2 o 3, o no se enseña nada. Es el mismo 15 % del plan B | Como mucho **1/13** |

**Lo que a ya incluye.** La clase 19 solo puede dar 94 aciertos, así que con 133 hay al menos 39/66 en las demás, 7 más que el calendario. Y en la prueba exacta de signos, por avisos y de una cola, el peor caso es 42 ganados y 27 perdidos: p = 0,046. Se publican los dos datos, pero **no son comprobaciones aparte**. Además, esa prueba trata los avisos como independientes y no lo son del todo.

Si al medir cambia algún denominador o la cifra del control, hay un error: se para antes de leer los aciertos de TSPulse.

**La condición b es muy difícil, y lo sabemos.** Al azar se esperan 10,22/13, porque cuando llegan las averías de la primera ventana casi todos los casos guardados son normales. Es posible, porque en las 13 ya se conoce alguna avería anterior. En Mission1, TSPulse sin límite sacó 3/48 y al azar se esperaban 3,19/48: no vimos una mejora. No se rebaja, porque enseñar solo casos normales junto a una avería es justo el fallo peligroso. Tampoco vale decir que añadir la avería más cercana lo arregla: sin límite siempre se puede añadir una, se parezca o no.

## Qué diremos después

Reconocer y no engañar se cuentan por separado:

| | Se dice |
|---|---|
| **a se cumple** | Eligiendo con TSPulse salen más casos útiles que con el calendario en Mission2. En Mission1 empataron. |
| **a falla, pero TSPulse acierta más de 117** | Mejora al calendario menos de lo que pedíamos. No basta. |
| **a falla y TSPulse acierta 117 o menos** | La pista de Mission1 no se confirma. |
| **b se cumple** | En al menos 12 de las 13 averías salió alguna avería conocida entre los 3 casos. Con 13 no demuestra que sea seguro. |
| **b falla** | No sirve como consejo: junto a una avería enseñaría a menudo solo casos normales, o nada. |

**Solo si se cumplen las dos es candidato,** y entonces se propone al usuario qué hacer. Si no, la herramienta sigue igual.

**Pase lo que pase, se cierra la búsqueda de memorias con los datos de entrenamiento de ESA.** No se prueban otro número de casos, otro límite, otro modelo ni una mezcla con el calendario. Un buen resultado del calendario tampoco lo convierte en candidato: enseña siempre normales, también en las averías.

## Qué se publica
Pase lo que pase:

- Las dos condiciones, con numerador y denominador.
- Aciertos de TSPulse, de los dos controles y del azar, por ventana y por clase.
- La prueba de signos y el resultado sin la clase 19.
- Los avisos que acierta solo TSPulse o solo el calendario, con sus ID.
- Las averías con solo casos normales, con sus ID, su cifra al azar y el límite superior exacto al 95 %.
- 2.000 repartos al azar por ventana, semilla 0, como en el plan B.
- Cuántos de los casos que enseña TSPulse son también de los más recientes. Mide cuánto coinciden, no por qué.
- **Como descripción, sin poder cambiar la conclusión:**
  - La memoria sencilla A con el mismo panel sin límite.
  - **Los 3 normales más parecidos según TSPulse.** Elige solo normales, como el calendario. Si ningún aviso ni caso se queda sin descriptor, entre los dos solo cambia el criterio: parecido o fecha. Si falta alguno, se dice cuántos, y la diferencia ya no se puede atribuir solo al parecido. Nunca enseña averías, por construcción, y por eso no puede ser candidato.
  - De dónde salen los casos que enseña TSPulse: del archivo o de avisos ya contestados. Al lado, cuántos saldrían de cada sitio al azar.
  - Cuántas averías se conocían al llegar cada una de las 13, y en cuántos avisos decidió el identificador el tercer puesto del calendario.

## Cómo se ejecuta
1. Un modelo de otro proveedor revisa este documento. Después se explica al usuario.
2. Se adapta el código a Mission2, con pruebas, y se ensaya con vectores inventados. El director escribe aparte un recuento propio. El otro proveedor revisa los dos.
3. Se comprueba la procedencia de telemetría, alarmas y etiquetas. Se extraen los vectores dos veces, en dos procesos. Si difiere un solo número, no se mide.
4. **Se mide una vez,** desde un commit sin cambios pendientes. El recuento propio tiene que dar los mismos aciertos y los mismos ID.

Si aparece un error después de medir, se corrige, se explica y se conservan los dos resultados.

## Qué predecimos
- **No cumplirá las dos.** Fallará **b**.
- TSPulse superará al azar, 79,75/160, pero no llegará a 133/160.
- Donde más ganará al calendario será en la clase 30, donde el calendario solo acierta 8/27.

## Qué no demostraría
- Aunque cumpla, no prueba que ayude a una persona a decidir mejor, ni reduce el número de avisos.
- **13 averías son pocas** y 12 están en la misma ventana. Incluso 0/13 sería compatible con un fallo real del 24,7 %, con el intervalo bilateral del 95 %.
- No dice nada del test.

## Cambios antes de medir
El texto original está en el commit `15a7ad4`. Después lo revisó Astra. Seguimos sin haber medido nada, y **los listones 133/160 y 1/13 no han cambiado**.

| Cambio | Por qué | ¿Hace más fácil cumplir? |
|---|---|---|
| De cuatro condiciones quedan dos | La prueba de signos y el listón sin la clase 19 se cumplían solos al llegar a 133/160 | No |
| Segundo control con cualquier tipo de caso | El calendario elige solo normales y eso le da ventaja en aciertos | No, es descriptivo |
| Reconocer y no engañar se concluyen por separado | Fallar «a» puede ser una mejora pequeña, no ausencia de mejora | No |
| Los controles, aparte de los descriptores | Si faltara un descriptor, el control habría cambiado | No |
| Empates, fechas y avisos compartidos, por escrito | Se podían leer de dos maneras | No |

### Aclaraciones al escribir el código
Escritas después de programar y antes de medir. Tampoco cambian ningún listón.

- **«También de los más recientes»** se cuenta con los dos controles: cuántos de los casos que enseña TSPulse están entre los 3 normales más recientes y cuántos entre los 3 más recientes de cualquier tipo.
- **La tolerancia de 1e-9 solo sirve para poner antes la avería.** Entre dos casos del mismo tipo va antes el más cercano, aunque sea por menos de 1e-9; si la distancia es idéntica, el que entró antes en la memoria. Se publica en cuántos avisos el tercer caso y el cuarto quedan a 1e-9 o menos, porque ahí el empate decide.
- **La rejilla empieza el 2000-01-01,** el día en que empieza la telemetría de Mission2, así que no deja nada fuera. Como en Mission1, si falta una muestra se mantiene el último valor conocido del canal.
- **El [recuento del director](recuento-tspulse-mission2.py)** no usa el código del proyecto. Con señales inventadas da los mismos casos, en el mismo orden, que el [programa principal](tspulse_mission2.py) en los 173 eventos (160 raros y 13 averías). Se comprobó con todos los descriptores, quitando 5 avisos y 5 casos por ventana, y con señales de solo cuatro valores para provocar empates.

### Protecciones añadidas tras la revisión del código
Astra revisó los dos programas y calculó el resultado por su cuenta con señales inventadas: coincidieron los tres. Pidió proteger mejor la medición única:

- **Se comprueba la tabla entera** de «Qué sabemos ya», también por clase, con el azar y las averías. Si cambia una sola cifra, los dos programas se paran antes de contar TSPulse.
- **Solo se mide una vez por carpeta de vectores.** El programa deja una marca, `medida.json`, después de comprobar los controles y antes de contar. Cambiar el nombre del resultado no permite repetir. Solo si se corta a mitad, por ejemplo por un apagón, se puede volver a lanzar, y con el mismo commit y los mismos vectores: el resultado sale idéntico. El recuento independiente tampoco cuenta sin esa marca terminada, y comprueba que sus huellas son las de los vectores que va a contar.
- **Lo inventado se dice siempre:** en pantalla, en `run.json` y en cada tabla. Si una carpeta no dice si es real, no se mide.
- **El recuento del director vuelve a deducir los avisos y los casos pasados** a partir de las alarmas y las etiquetas, y se para si los vectores describen otros. Con señales reales no calcula ninguna distancia hasta que la medición esté terminada.

### Arreglo del recuento propio, antes de medir
Astra metió 25 errores a propósito en los programas, con datos inventados, y encontró un fallo de verdad en el recuento del director. **No cambia ningún listón ni el programa principal.**

- **El fallo.** Entre dos casos del mismo tipo a distancia idéntica va antes el que entró antes en la memoria. El recuento los ordenaba por la hora del aviso, y no por la de la respuesta. También colocaba mal un episodio cuyo primer aviso no tiene descriptor. El programa principal lo hacía bien.
- **Aquí no podía cambiar nada.** Con las alarmas y etiquetas de Mission2, los dos órdenes coinciden en las 296 decisiones de las tres ventanas (167, 71 y 58), y ninguna respuesta de un episodio llega después de las del siguiente. Se comprobó sin mirar ningún descriptor. Se corrige igual, porque el recuento tiene que cumplir la regla escrita.
- **Pruebas nuevas:** ese orden, que el veredicto sale de la fila de TSPulse y no de la de A, y que los dos programas aplican los mismos listones.
- **No se cambia** que dos mediciones puedan estar en marcha a la vez. Solo se admite con el mismo commit y los mismos vectores, así que darían el mismo resultado: no es una segunda oportunidad.

### Cambios tras la revisión externa, antes de medir
El 29 de diciembre lo revisó una persona de fuera del proyecto. Seguimos sin haber medido nada, y **los números 133/160 y 1/13 son los mismos**. No encontró información del futuro.

| Cambio | Por qué | ¿Hace más fácil cumplir? |
|---|---|---|
| **En b, una avería sin casos cuenta como fallo** | Antes no contaba, así que perder un descriptor ayudaba a cumplir. En a ya contaba como fallo | **No, lo hace más difícil** |
| Los 3 normales más parecidos según TSPulse | Los dos controles eligen por fecha. Faltaba comparar parecido y fecha entre los mismos casos | No, es descriptivo |
| «10 puntos» pasa a «10 puntos porcentuales, 16 raros más» | Se podía leer como 10 aciertos más. El listón ya era 133 | No |
| Tres datos más: origen de los casos, averías conocidas y empates del calendario | Ayudan a entender el resultado | No, son descriptivos |

**Cómo se leerá la fila nueva.** Vale si no falta ningún descriptor; si falta alguno, se avisa al lado. Si acierta más de 117/160, elegir por parecido da más casos útiles que elegir por fecha, entre los mismos casos. Si acierta 117 o menos, no se ha visto que el parecido aporte más que la fecha. La prueba de signos se publica al lado, porque una diferencia de pocos aciertos puede ser suerte. En ningún caso cambia lo que se dice de a y de b.

Tres cosas se saben ya con las etiquetas y las alarmas de entrenamiento, sin mirar ninguna señal:

- **Averías conocidas al llegar cada una de las 13.** En la primera ventana: 2, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15 y 16, entre 75 y 154 casos. En la segunda, 19 entre 196. Por eso b es tan difícil, sobre todo al principio.
- **Empates del calendario.** El identificador decide el tercer puesto en 9 de los 296 avisos. Solo 4 tienen raros que se puntúan, y en ninguno cambiaría el acierto con otro orden: el 117/160 no depende del desempate.
- **Intentos por caso.** Un caso del archivo puede tener varios vectores, y cuenta el más cercano. Eso le da más ocasiones de salir. Aquí, si no falta ningún descriptor, casi todos tienen 2 (435 de los 443 que suman las tres ventanas; 7 tienen 3 y uno, 5), y los avisos contestados tienen 1, salvo un episodio con 2. Importa: en dos ensayos con señales inventadas, que no se parecen a nada (`ensayo_descriptores_mission2.py` con semillas 0 y 1), solo 65 y 77 de los 495 casos enseñados eran avisos contestados, y al azar serían 125. Con señales reales puede pesar menos, porque los dos vectores de un evento se parecen entre sí. No se corrige, porque es la regla del plan B, pero se publica el origen de los casos.

**Astra revisó estos cambios** con señales inventadas. El programa y el recuento coincidieron en los 173 eventos y las pruebas notaron sus 10 errores a propósito. Pidió aclarar tres frases de este documento y corregir el recuento, que fallaba al calcular el azar si se conocían menos de 3 casos. Aquí se conocen al menos 59 al llegar cualquier evento, y los controles salen iguales.
