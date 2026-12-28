# Protocolo: avisar siempre y enseñar casos parecidos

Escrito el 28 de diciembre de 2026, antes del código y antes de medir. Concreta el [plan B](../investigacion/recomendar.md), que se activa porque ninguna memoria calla avisos con seguridad ([TSPulse](tspulse.md), [tres pesos](pesos.md), [segunda ronda](descriptor-v2.md)).

**La idea.** La herramienta avisa siempre. Al lado del aviso enseña hasta 3 casos pasados parecidos, cada uno con lo que respondió el operador, «normal» o «avería». Si los 3 son normales y hay una avería parecida, la añade como contraste. Si nada se parece bastante, no enseña nada.

**Será una medición exploratoria de ENTRENAMIENTO, solo en Mission1 y con SMED.** El test no se toca. Se mide una vez, después de que un modelo de otro proveedor revise este documento y el código. Después no se prueban otros umbrales ni otro número de casos.

## Qué se compara

| Variante | Papel |
|---|---|
| **A**, la memoria sencilla | **Decide si el plan B cumple.** |
| 3b, solo TSPulse | Exploratoria. No puede sustituir a A. |

### Lo que ya sabíamos al escribir esto
- El plan B y sus límites son anteriores a la medición de TSPulse. **La idea de incluir 3b es posterior:** sale de ver que confunde 6/48 averías, frente a 13/48 de A.
- **3b no puede cumplir, y lo sabemos antes de medir.** La [cota](cota3b.py) ya publicada dice que, con este mismo límite de distancia, como mucho 9 de los 134 avisos tienen algún caso parecido. Hacen falta 12 raros. Se publica para describir, sobre todo sin límite de distancia.
- De A conocemos el vecino más cercano de cada evento con el archivo inicial: 7/24 y 13/48. No hemos calculado ninguna cifra con 3 casos, con contraste ni con las respuestas que llegan durante la ventana. Parte se podría deducir de las tablas publicadas. No se ha hecho.

## Los datos
Los mismos de la medición de TSPulse: cuatro ventanas de Mission1, SMED corregido, hueco 1 h, espera 6 h, y los descriptores ya guardados de 134 avisos y sus ejemplos. Se comprueba su procedencia antes de medir. No se extrae nada nuevo.

## Qué casos puede enseñar
1. El **archivo inicial**: los eventos confirmados antes de la ventana. Cada evento ocupa un puesto, con la distancia de su recorte más cercano.
2. Los **avisos ya respondidos** durante la ventana. Los responde el operador simulado de siempre, con todos los avisos emitidos. Una respuesta cuenta solo si llegó estrictamente antes de la decisión.

Los avisos de un mismo episodio del detector ocupan un puesto, con la distancia del más cercano. Si alguno se respondió «avería», el puesto es de avería. Dos episodios del mismo evento ocupan dos puestos, porque la herramienta no sabe que son el mismo.

La clase no la ve nadie: solo sirve para corregir. Un aviso respondido «normal» tiene clase si todos sus raros son de una sola clase. Si no, cuenta como normal pero nunca como acierto.

## El panel
- **Límite τ:** la mitad de la mediana histórica de las distancias, calculada en cada ventana solo con su archivo inicial. Es la misma mediana y la misma fracción de los protocolos anteriores.
- Se ordenan los casos a distancia τ o menor. Si una avería y un normal empatan (1e-9), va antes la avería.
- Se enseñan los 3 primeros. **Si los 3 son normales y queda alguna avería dentro de τ, se añade la más cercana.**
- Sin casos dentro de τ, sin descriptor o sin mediana, el panel queda vacío: es una abstención.

**El veredicto usa el panel con contraste,** que es el que vería el operador. El documento del plan B no lo dejaba claro; se fija aquí, antes de medir. El contraste baja por construcción los paneles con solo normales. Por eso se publica también sin contraste, y el azar se calcula con la misma regla.

## Qué se cuenta
Cada evento cuenta una vez, con su primer aviso.

| Medida | Qué es | De cuántos |
|---|---|---|
| **Acierto** | Raros conocidos con al menos un caso normal de su clase entre los enseñados | 24 raros |
| **Solo normales** | Averías con panel no vacío donde todos los casos son normales. Es el fallo peligroso. | 48 averías |
| Cobertura | Panel no vacío | 24 raros, 48 averías y los avisos sin anotación |

Los 24 y los 48 son los de siempre. Quedan fuera los raros de clase nueva, los que coinciden con una avería y los que comparten primer aviso con raros de otra clase.

## Con qué se compara
1. **Azar exacto.** Se mantienen las distancias y se reparten al azar las etiquetas entre los casos disponibles en ese momento. Con M casos, M_c normales de la clase y m enseñados, el acierto esperado es 1 − C(M − M_c, m)/C(M, m). Los solo normales esperados son C(M_n, n)/C(M, n), con M_n normales y n los casos que deben ser normales a la vez: los enseñados si no hay contraste, y todos los que están dentro de τ si lo hay.
2. **2.000 repartos por ventana, semilla 0.** Las distancias y los paneles vacíos no cambian. Para el acierto se barajan las clases entre los normales. Para los solo normales se barajan «normal» y «avería» entre todos los casos de la ventana. Un mismo reparto vale para todos los avisos de la ventana, porque comparten casos.
3. **Los 3 normales más recientes,** sin mirar la señal. Es descriptivo.
4. **Sin límite de distancia** (τ infinito). También es descriptivo, salvo en el criterio d.

## Cuándo cumple
Solo se juzga con al menos 10 averías y 10 raros. Con A tienen que cumplirse **las cuatro**:

| | Condición |
|---|---|
| **a. Útil** | Acierto en al menos la mitad de los raros (**12/24**), al menos 15 puntos por encima del azar, y mejor que el azar al quitar la clase con más raros preguntados. Si empatan clases, se quita la de más aciertos. |
| **b. Seguro** | Solo normales en como mucho el 15 % de las averías (**7/48**) y menos que el azar. |
| **c. No es casualidad** | Menos de 100/2.000 repartos iguales o mejores en acierto, y lo mismo en solo normales. |
| **d. Sabe callarse** | Enseña algo en al menos la mitad de los raros. No enseña más, en proporción, en los avisos sin anotación que en los raros. Y si sin límite de distancia hay solo normales, poner el límite los baja al menos tantos puntos como baja el acierto. |

La última parte de d se mide sin contraste, porque con contraste y sin límite siempre saldría una avería.

## Qué pasa después

| Resultado | Qué se hace |
|---|---|
| A cumple las cuatro | Es candidata. Se comprueba una vez, sin cambiar nada, en el entrenamiento de Mission2: 80/160 raros y como mucho 1/13 averías. Será otro paso. |
| A falla alguna | **El plan B no cumple.** No se prueba otro τ, otro k ni otra variante. La herramienta queda como visor de avisos y registro de respuestas, sin recomendar casos. |
| 3b sale mejor que A en algo | Se publica como exploratorio. No cambia el veredicto. |

## Qué se publica
Pase lo que pase, para A y 3b, con y sin límite, con y sin contraste: las medidas con numerador y denominador, los dos azares, el límite superior exacto al 95 % de los solo normales, resultados por ventana y por clase con la 22 aparte, los eventos con sus ID y los casos enseñados. También las averías que en alguno de sus avisos, no solo en el primero, reciben solo normales, y las decisiones a menos de 1e-12 de τ.

El director hará un recuento con código propio. Tolerancia, fijada ahora: 1e-7 en distancias y escalas. Los recuentos y los ID tienen que ser idénticos.

## Qué predecimos
- **A no cumplirá las cuatro.** El acierto subirá de 7/24, pero esperamos que se quede corto o que dependa casi solo de la clase 14.
- La clase 22 seguirá siendo la difícil: sus 10 raros están rodeados de averías.
- 3b enseñará algo en 9 de los 134 avisos como mucho.

## Qué no demostraría
Aunque cumpla, no prueba que ayude a una persona a decidir mejor. Tampoco reduce el número de avisos, ni cumple el requisito R7, que pide no repetirlos.
