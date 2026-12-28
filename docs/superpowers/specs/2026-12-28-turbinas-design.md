# Diseño: memoria de avisos para turbinas eólicas

Fecha: 2026-12-28 · Versión 2 · Estado: **propuesta, pendiente del usuario** · Datos vistos: solo Kelmarsh 2020. No se ha ejecutado ningún detector ni memoria.

## Resumen
- **Pregunta única:** cuando una turbina se para, ¿puede la memoria reconocer por los sensores que es una parada normal repetida, y callarla sin ocultar averías?
- **Un aviso es una parada.** Lo da el registro de la turbina. A la memoria se le esconden el código y la categoría.
- **La memoria calla** si 3 paradas normales de días distintos se parecen en dos cosas, lo que pasó y cómo estaba la máquina, y ninguna avería se parece más. Solo se mueve un número.
- **En 2020 hay 554 paradas:** 442 normales, 36 averías y 76 sin etiqueta. Son 10,6 avisos por semana, y 8,3 son repeticiones.
- **Primer problema:** 274 de las 435 repeticiones (63,0 %) son la prueba semanal de baterías.
- **Segundo:** 22 de las 36 averías (61,1 %) son de dos temporales de febrero. 2020 no basta para afirmar nada.
- **Tercero:** el código ya dice qué parada es. Esto prueba si el método sirve fuera de los satélites, **no que le haga falta a quien opera Kelmarsh**.
- **Recomiendo** aprobar solo la puerta 0, que es contar y pasar controles sin memoria, y decidir después.

## Un ejemplo, paso a paso
La parada y las horas son reales. Las distancias son inventadas.
1. El 10 de junio de 2020 a las 06:24 se para la turbina 1. El registro dice «prueba de baterías», pero la memoria no lo ve.
2. Mira **antes**: los cinco tramos de 10 minutos que van de 05:30 a 06:20.
3. Mira **después**: los tramos de 06:20 y 06:30. A las 06:40 decide.
4. *Lo que pasó:* se movieron los motores de las palas y la torre no vibró. El tercer normal más parecido está a 0,4 y el límite es 0,6. Pasa.
5. *Cómo estaba:* temperaturas habituales respecto al ambiente. Tercer normal a 0,5, límite 0,7. Pasa.
6. La avería más parecida está a 1,1 y a 0,9, más lejos que esos normales. No hay veto.
7. **Calla** y enseña los tres casos. Si la turbina siguiera parada a las 12:24, avisaría de todos modos.

## 1. Qué es un aviso

| | A. Detector sobre sensores | **B. Cada parada (recomendada)** |
|---|---|---|
| Quién avisa | Un programa que ve algo raro | El registro de la turbina |
| Circularidad | Poca: aviso y etiqueta tienen origen distinto | **Aviso y etiqueta salen del mismo registro.** Se corta escondiendo código, mensaje y categoría |
| Eventos que quedan | Menos, sin saber cuántos: 271/442 normales y 3/36 averías duran 10 minutos o menos, un tramo o ni eso | Todos: 442 y 36 |
| Trabajo real | Como el de los satélites | Quien opera sí recibe paradas, **pero con su código** |
| Piezas por ajustar | Detector, umbral y huecos | Ninguna |

**Por qué B.** En Mission2, SMED avisó de 13 de 23 averías y nos quedamos sin casos. Con 36 no podemos perder más.

**Lo que B no puede demostrar.** En 2020 cada código tiene una sola categoría (0 códigos con dos). Una lista de códigos acertaría siempre, porque la etiqueta *es* el código. Esa lista se publica como techo, igual que la «memoria perfecta por clase».

**Regla del aviso.** Se juntan las filas `Stop` o `Forced outage` de una turbina separadas por 1 h o menos, sea cual sea su código. El borrador juntaba averías y normales por separado, y una misma parada podía contar en los dos lados.

### Quién contesta qué
El tipo lo da el **primer** código, porque es lo que está pasando cuando se decide.

| Etiqueta | Regla | T1 | T2 | T3 | T4 | T5 | T6 | Total |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Avería** | Empieza con `Forced outage` | 6 | 6 | 5 | 8 | 5 | 6 | **36** |
| **Normal** | Todos sus códigos son de la lista de la sección 3 | 68 | 69 | 72 | 78 | 76 | 79 | **442** |
| Mixta | Empieza de otra forma y luego sale un código de avería | 5 | 5 | 5 | 3 | 4 | 7 | 29 |
| Ambigua | Red caída (29), hielo (11), sensor (4), otras (3) | 9 | 8 | 7 | 7 | 7 | 9 | 47 |

- **Por qué 36 y no 66.** 16 de las 29 mixtas empiezan con la parada de todo el parque y 9 con un técnico en la máquina. El código de avería sale después, a menudo «convertidor no preparado» o los ventiladores. No sabemos si son fallos o efecto del trabajo.
- **Mixtas y ambiguas:** el operador simulado no contesta y la memoria no aprende de ellas. Se publica cuántas calla. Análisis secundarios: las mixtas como averías, y contestar «normal» a todas las no anotadas.

### ¿Hay fatiga?
| 2020, las seis turbinas | Por semana |
|---|---:|
| Paradas | 554 → **10,6** (mediana 9,5; de 0 a 36) |
| Repeticiones de una clase ya vista | 435 → **8,3** |
| Repeticiones sin la prueba de baterías | 161 → **3,1** |
| Mission1 de ESA, para comparar | un aviso cada 17,6 días → 0,4 |

**Mínimo propuesto: 5 repeticiones por semana,** una por día laborable. Por debajo, evitar la mitad ahorra menos de 3 avisos semanales y no compensa el riesgo. 2020 lo pasa **solo gracias a las baterías**. Con 1,5 paradas al día nadie está desbordado: hay repetición, no saturación.

## 2. Qué señales se miran
Hay 298 columnas y 9 están siempre vacías. Los grupos de sensores tienen dato en el 98,6–99,1 % de los tramos. En B **todos los avisos son paradas**, así que potencia cero no separa nada por sí sola. Lo que delata es *cuánto dura*.

| Grupo | Qué delata | Uso |
|---|---|---|
| Código, mensaje, `Status`, categorías | **La respuesta** | Nunca |
| Producción perdida, disponibilidad, rendimiento | Derivadas de estado o producción | Nunca |
| Potencia, giro, ángulo de pala, corriente de red | Si ya estaba parada y si ha vuelto a arrancar: cuánto dura | No |
| Presión de aceite | Cambia mucho en casi cualquier parada: indica parada, no causa | No |
| Viento | No delata, pero casi basta para separar | Solo control |
| Aceleración de torre (X, Y) y del tren | Causa física: oscilación | **Lo que pasó** |
| Vueltas del cable | Causa: desenrollado | **Lo que pasó** |
| Corriente de motores de pala (media de 3) | Causa: movimiento de palas | **Lo que pasó** |
| Tensión y frecuencia de red | Causa: la red | **Lo que pasó** |
| Temperaturas de componentes y góndola | Estado previo; también dejan ver la carga | **Cómo estaba** |

**Ventana: antes y después.** Mirar solo antes sería peligroso: una avería repentina llega tras un rato normal, igual que una prueba de baterías, y se callaría. Después se ve qué ocurrió.
- **Antes:** 5 tramos completos. Con 1 h de separación entre avisos, nunca tocan la parada anterior.
- **Después:** el tramo de la parada y el siguiente. Se decide entre 10 y 20 minutos después del inicio.
- **Si falta un dato, avisa.** Pasa en 21/554 paradas: 1 avería, 14 normales y 6 ambiguas.
- **Error corregido del borrador:** la hora de cada tramo marca su **inicio**. El «viento anterior» incluía minutos de la propia parada. Apenas pesa: el AUC pasa de 0,737 a 0,738.

**Lo que ya se ve.** Con datos de 10 minutos y mirando solo normales, el desenrollado de cable y los trabajos de red dejan una huella clara, y las baterías una débil. **La limpieza de aceite y la parada manual no tienen huella propia** en estas señales.

## 3. Qué es repetir
Cinco clases, iguales para todo el parque: **baterías** (códigos 710 y 707), **cable** (6200), **aceite** (5760), **manual** (20, 25 y 210) y **parque** (8000). El borrador dejaba fuera las tres primeras por ser `Technical Standby`. Aquí se eligen por código: son tareas rutinarias de nombre inequívoco. La red caída sale: no es culpa de la turbina, pero tampoco rutina.

Un normal es **conocido** si otro de su clase terminó antes en cualquier turbina.

| Clase | Normales | Conocidos | T1 | T2 | T3 | T4 | T5 | T6 | Con 3 días previos |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baterías | 275 | 274 | 46 | 45 | 45 | 46 | 46 | 46 | 269 |
| Cable | 86 | 84 | 9 | 10 | 13 | 18 | 16 | 18 | 82 |
| Aceite | 46 | 45 | 6 | 9 | 6 | 8 | 8 | 8 | 39 |
| Manual | 31 | 30 | 5 | 5 | 5 | 4 | 5 | 6 | 22 |
| Parque | 4 | 2 | 0 | 0 | 1 | 0 | 1 | 0 | 0 |
| **Total** | **442** | **435** | 66 | 69 | 70 | 76 | 76 | 78 | **412** |

**Normales hay de sobra. Averías, no.** Llamamos **racha** a las averías del parque que empiezan a menos de 24 h de la anterior. Las 36 forman **15 rachas**: una de 10, otra de 12, una de 2 y doce sueltas. 30 de las 36 son oscilación de torre.

## 4. La memoria principal
Calla solo si se cumplen **las tres**. En cualquier empate, avisa.
1. **Se parece a tres.** Hay 3 normales de **días distintos** dentro del límite en *lo que pasó*, y 3 en *cómo estaba*.
2. **Ninguna avería se parece más.** En las dos medidas, la avería más cercana está más lejos que el tercer normal.
3. **Es el primer aviso de la parada.** Si sigue parada a las 6 h, avisa siempre. Es una red de seguridad: **no borra la pérdida** en las cuentas.

| Pieza | Decisión fija | Por qué |
|---|---|---|
| Lo que pasó | 7 señales: después menos antes, entre el percentil 95 de sus cambios en los 30 días previos | Cada turbina se compara consigo misma |
| Cómo estaba | 5 restas: cojinete trasero menos delantero del generador; y delantero, aceite, cojinete del rotor y estátor menos góndola. Centradas y escaladas con los 30 días previos | Relaciones físicas elegidas antes de medir, no todas las correlaciones |
| Distancia | Media de las **3 mayores** diferencias | Un cambio grande no se diluye. La dilución es una hipótesis; en ESA **no** se confirmó |
| Una memoria para el parque | Normales y averías de las seis | Hay 5–8 averías por turbina: solas no bastan para vetar |
| Pocos casos | Sin 3 días distintos, avisa | No hace falta otro parámetro. Se cuentan |

**El único mando es el cuantil q.** Para cada normal guardado se calcula la distancia a su tercer normal más parecido, usando solo lo guardado hasta entonces. El límite es el cuantil q de esas distancias, el mismo q en las dos medidas. Se prueba **0,7, 0,8 y 0,9**: con 0,5 casi no se podría llegar a evitar la mitad.
- **Se elige con 2018–2020,** no con el test: el q que más repeticiones evita entre los que cumplen a y b de la sección 7. Ahí no se exige el mínimo de 46 rachas, porque en tres años saldrían unas 45. Si ninguno cumple, el test no se abre.
- **q controla cuántos normales se callan, no cuántas averías se pierden.** No es una garantía.

**La proporción avería/normal** sustituye al margen, como pidió el revisor, y vale 1: tercer normal contra **primera** avería. No exigimos el doble: si contasen 5 medidas independientes, harían falta unos 2⁵ = 32 normales por cada avería en esa zona, y casi nunca callaría.

## 5. Ablación
Cuatro memorias con el mismo q y todo lo demás igual.

| | 1 normal | 3 normales |
|---|---|---|
| Solo lo que pasó | Base | Solo consenso |
| Las dos medidas | Solo relaciones | **Principal** |

**Solo decide la principal.** Las otras explican qué pieza aporta. Si una sale mejor, se cuenta como pista, no como éxito.

Otras secundarias: operador que se equivoca un 5 % y un 10 % (20 semillas), y dejar una turbina fuera de la memoria y medir en ella.

## 6. Controles
Todos callan **el mismo número de avisos** que la memoria.

| Control | Qué calla | Qué descarta |
|---|---|---|
| Viento anterior | Las paradas con menos viento | Que la memoria solo vea el viento |
| Normales más recientes | Aquellas cuyo tercer normal confirmado es más reciente | Que baste el calendario |
| Azar | 2.000 repartos, semilla 0, mismo número por turbina | La casualidad |
| Enfriamiento | Durante un tiempo fijo tras cada aviso de esa turbina | Que baste callar un rato |
| **Umbral subido** | Las paradas más cortas | Que baste avisar más tarde |

- **Umbral subido.** B no tiene detector, así que su equivalente es exigir que la parada dure más. Es un rival serio: a los 20 minutos han acabado 400/442 normales, pero también 15/36 averías.
- **El viento es el más peligroso.** En 2020 da un AUC de **0,868** (35/36 averías y 434/442 normales con dato). Con 15 m/s o más hay 23 averías y ningún normal. Las otras 13, doce de ellas con viento conocido por debajo de 15 m/s, son la prueba de verdad y se publican aparte.
- Los controles eligen sus límites viendo todo el periodo, y eso les da ventaja a ellos.

## 7. Éxito y salida
La memoria sirve si en el test cumple **las tres**:
- **a. Evita al menos la mitad** de los normales conocidos, en total **y también sin contar baterías**. En Mission2 una sola clase decidía el total; aquí no.
- **b. Pierde como mucho 1 racha,** con un mínimo de 46 rachas. Una racha está perdida si se calla **una sola** de sus averías.
- **c. Gana a cada control:** evita más repeticiones y no pierde más rachas. Menos de 100/2.000 repartos al azar la igualan en las dos cosas.

| Averías perdidas | 15 rachas (2020) | 46 rachas | 60 rachas (4 años como 2020) |
|---|---:|---:|---:|
| 0 | hasta 18,1 % | hasta 6,3 % | hasta 4,9 % |
| 1 | hasta 27,9 % | **hasta 9,9 %** | hasta 7,7 % |

Son límites superiores exactos al 95 %, de una cola. Las 46 rachas salen de ahí: son el mínimo con el que perder 1 deja el límite por debajo del 10 %. Contar 0/36 averías daría 8,0 %, pero sería engañoso: 22 vienen de dos temporales. Suponiendo rachas independientes, con 60 una memoria que pierda el 2 % cumple b el 66 % de las veces; una que pierda el 10 %, el 1,4 %.

**Se publica siempre:** resultados por turbina, por clase y sin cada turbina; averías perdidas con su código; y el **retraso** desde que empieza cada avería hasta su primer aviso visible. Sin memoria son 10–20 minutos. Si se calla, será a las 6 h o nunca: solo 4/36 averías duran más.

**Resultado dudoso:** con menos de 46 rachas es «no concluyente», no éxito. Si a, b o c dependen de una sola turbina, se dice en la conclusión.

## 8. Fechas y puerta de viabilidad

| Periodo | Para qué |
|---|---|
| Hasta 2017 | Llenar la memoria |
| 2018, 2019 y 2020 | Elegir q, en orden temporal |
| **2021–2024, Kelmarsh** | **Test. Una vez.** 2023 y 2024 tienen fallos de exportación conocidos: se usan las versiones reconstruidas |
| Penmanshiel | Cerrado. Solo si Kelmarsh cumple |

Nada posterior a 2020 se descarga antes de congelar el protocolo en un commit.

**Puerta 0, sin memoria, con los años hasta 2020.** Se **abandona** si pasa cualquiera de estas cosas:
1. Salen menos de **12 rachas al año** de media: el test no llegaría a 46.
2. Hay menos de **5 repeticiones por semana**.
3. Los códigos de la lista cambian de categoría entre años.
4. Un control sencillo, con su mejor límite, ya evita la mitad con y sin baterías perdiendo como mucho 1 racha. No quedaría nada que mejorar.

2020 cumple justo la primera (15) y la segunda (8,3). La tercera necesita más años y la cuarta no se ha medido.

**Puerta 1.** Si ningún q cumple a y b en 2018–2020, o la memoria no gana ahí a los controles, no se abre el test. **Mi predicción:** no llegará a la mitad sin contar baterías, porque aceite y manual no tienen huella propia.

## 9. Qué está comprobado y qué no
- **Comprobado en 2020:** todos los recuentos, el AUC, los huecos y las horas de los tramos. La muestra tiene el MD5 oficial.
- **Ya visto:** potencia y viento por código, también en averías. Por eso 2020 no puede ser test.
- **Supuesto:** que otros años tengan unas 15 rachas, que los códigos signifiquen lo mismo, que las versiones reconstruidas sirvan y que `replay.py` acepte seis turbinas a la vez sin cambios.
- **Límite:** `Forced outage` es una categoría contractual. Una parada por temporal protege la máquina; no siempre hay algo roto.

## 10. No se hace
- **Olvido.** Aceite y manual salen pocas veces, y olvidar averías es peligroso. Los 30 días de referencia ya siguen los cambios lentos.
- **Dos fases** (qué canales saltan y luego su forma). Es parecido a la variante F de ESA, que perdió 4/48 averías.
- **Exigir el doble de distancia,** aprender pesos, TSPulse, correlaciones completas u otro número de vecinos.
- **Predecir averías** antes de la parada, y la opción A.

## Lo que tienes que decidir tú

| | Pregunta | Recomiendo |
|---|---|---|
| 1 | ¿Seguimos, sabiendo que el código ya resuelve el caso real en Kelmarsh? | Sí, **pero solo la puerta 0**. Se presenta como prueba del método, no como herramienta para turbinas |
| 2 | ¿Aviso = parada, con el código escondido? | Sí |
| 3 | ¿Averías = 36 que empiezan como avería, con las 29 mixtas aparte? | Sí, y publicar también la cuenta con ellas |
| 4 | ¿Son normales las cinco clases, incluidas baterías, cable y aceite? | Sí. Red caída y hielo, sin etiqueta |
| 5 | ¿Bastan 5 repeticiones por semana para seguir? | Sí, diciendo que sin baterías son 3,1 |
| 6 | ¿Éxito = la mitad también sin baterías, y 1 racha perdida como mucho? | Sí |
| 7 | ¿Descargar Kelmarsh hasta 2019 para la puerta 0? | Sí. De 2021 en adelante, no |
