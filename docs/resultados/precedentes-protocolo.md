# Protocolo: avisar siempre y enseñar casos parecidos

[Resultado de la medición](precedentes.md) · El texto que sigue se escribió antes de medir.

Escrito el 28 de diciembre de 2026, antes del código y antes de medir. Corregido el mismo día, también antes de medir, tras la revisión de Astra y un ensayo con vectores inventados. Los cambios están [al final](#cambios-antes-de-medir). Concreta el [plan B](../investigacion/recomendar.md), que se activa porque ninguna memoria calla avisos con seguridad ([TSPulse](tspulse.md), [tres pesos](pesos.md), [segunda ronda](descriptor-v2.md)).

**La idea.** La herramienta avisa siempre. Al lado del aviso enseña hasta 3 casos pasados parecidos, cada uno con lo que respondió el operador, «normal» o «avería». Si los 3 son normales y hay una avería parecida, la añade como contraste. Si nada se parece bastante, no enseña nada.

**Será una medición exploratoria de ENTRENAMIENTO, solo en Mission1 y con SMED.** El test no se toca. Se mide una vez, después de que un modelo de otro proveedor revise este documento y el código. Después no se prueban otros umbrales ni otro número de casos.

## Qué se compara

| Variante | Papel |
|---|---|
| **A**, la memoria sencilla | **Decide si el plan B cumple.** |
| 3b, solo TSPulse | Exploratoria. No puede sustituir a A. |

### Lo que ya sabíamos al escribir esto
- El plan B y sus límites son anteriores a la medición de TSPulse. **La idea de incluir 3b es posterior:** sale de ver que confunde 6/48 averías, frente a 13/48 de A.
- **3b tiene muy difícil cumplir, y lo sabemos antes de medir.** La [cota](cota3b.py) ya publicada dice que, con este mismo límite de distancia, como mucho 9 de los 134 avisos tienen algún caso parecido. Se publica para describir, sobre todo sin límite de distancia.
- De A conocemos el vecino más cercano de cada evento con el archivo inicial: 7/24 y 13/48. No hemos calculado ninguna cifra con 3 casos, con contraste ni con las respuestas que llegan durante la ventana. Parte se podría deducir de las tablas publicadas. No se ha hecho.
- **Los 3 normales más recientes aciertan 16/24.** Lo vimos en el ensayo, porque ese control no mira la señal y no depende de los vectores. Enseña siempre normales, así que en las averías fallaría siempre que haya 3. El ensayo también mostró que hay 16 avisos sin anotación.

## Los datos
Los mismos de la medición de TSPulse: cuatro ventanas de Mission1, SMED corregido, hueco 1 h, espera 6 h, y los descriptores ya guardados de 134 avisos y sus ejemplos. Se comprueba su procedencia antes de medir. No se extrae nada nuevo.

## Qué casos puede enseñar
1. El **archivo inicial**: los eventos confirmados antes de la ventana. Cada evento ocupa un puesto, con la distancia de su recorte más cercano.
2. Los **avisos ya respondidos** durante la ventana. Los responde el operador simulado de siempre, con todos los avisos emitidos. Una respuesta cuenta solo si llegó estrictamente antes de la decisión.

Los avisos de un mismo episodio del detector ocupan un puesto, con la distancia del más cercano. Si alguno se respondió «avería», el puesto es de avería, aunque ese aviso no tenga descriptor. Dos episodios del mismo evento ocupan dos puestos, porque la herramienta no sabe que son el mismo.

La clase no la ve nadie: solo sirve para corregir. Un aviso respondido «normal» tiene clase si todos sus raros son de una sola clase. Si no, cuenta como normal pero nunca como acierto.

## El panel
- **Límite τ:** la mitad de la mediana histórica de las distancias, calculada en cada ventana solo con su archivo inicial. Es la misma mediana y la misma fracción de los protocolos anteriores.
- Se ordenan los casos a distancia τ o menor. Si una avería y un normal empatan (1e-9), va antes la avería.
- Se enseñan los 3 primeros. **Si los 3 son normales y queda alguna avería dentro de τ, se añade la más cercana.**
- Sin casos dentro de τ, sin descriptor o sin mediana, el panel queda vacío: es una abstención.

**El veredicto se calcula sin el contraste,** mirando solo los 3 casos ordinarios. Es más exigente: el contraste únicamente puede quitar fallos. El operador vería además el contraste, y ese recuento se publica al lado.

## Qué se cuenta
Cada evento cuenta una vez, con su primer aviso.

| Medida | Qué es | De cuántos |
|---|---|---|
| **Acierto** | Raros conocidos con al menos un caso normal de su clase entre los 3 ordinarios | 24 raros |
| **Solo normales** | Averías con panel no vacío donde los casos ordinarios, 3 como mucho, son todos normales. Es el fallo peligroso. | 48 averías |
| Cobertura | Panel no vacío | 24 raros, 48 averías y los avisos sin anotación |

Los 24 y los 48 son los de siempre. Quedan fuera los raros de clase nueva, los que coinciden con una avería y los que comparten primer aviso con raros de otra clase.

## Con qué se compara
1. **Azar exacto.** Se mantienen las distancias y se reparten al azar las respuestas entre los casos que existían en ese momento. Con M casos, M_c normales de la clase, M_n normales y m puestos ordinarios ocupados, el acierto esperado es 1 − C(M − M_c, m)/C(M, m) y los solo normales esperados, C(M_n, m)/C(M, m). Con contraste, en lugar de m se usan todos los casos dentro de τ, porque todos tienen que ser normales.
2. **2.000 repartos por ventana, semilla 0.** Las distancias y los paneles vacíos no cambian. Hay dos sorteos separados: las clases se barajan entre los casos que alguna vez fueron normales, y «normal» o «avería», entre todos. En el segundo la clase no interviene. Cada caso entra una vez, con lo que se sabía de él en el último aviso en que se pudo comparar. Una respuesta posterior no cuenta, porque ningún panel la tuvo. Un mismo reparto vale para todos los avisos. Por eso puede haber casos que aún no existían en algún aviso, y la media de los repartos no tiene por qué coincidir con el azar exacto.
3. **Los 3 normales más recientes,** sin mirar la señal. Si dos llegaron a la vez, decide su identificador. Solo se calcula en los avisos con descriptor, que aquí son los 134. Es descriptivo.
4. **Sin límite de distancia** (τ infinito). También es descriptivo, salvo en el criterio d.

## Cuándo cumple
Solo se juzga con al menos 10 averías y 10 raros. Con A tienen que cumplirse **las cuatro**:

| | Condición |
|---|---|
| **a. Útil** | Acierto en al menos la mitad de los raros (**12/24**), al menos 15 puntos por encima del azar, y mejor que el azar al quitar los raros de la clase con más raros preguntados. Sus casos siguen en el archivo. Si empatan clases, se quita la de más aciertos y, si siguen empatadas, la última por nombre. |
| **b. Seguro** | Solo normales en como mucho el 15 % de las averías (**7/48**) y menos que el azar. |
| **c. No es casualidad** | Menos de 100/2.000 repartos iguales o mejores en acierto, y lo mismo en solo normales. |
| **d. Sabe callarse** | Enseña algo en al menos la mitad de los raros. No enseña más, en proporción, en los avisos sin anotación que en los raros. Y si sin límite de distancia hay solo normales, poner el límite los baja al menos tantos puntos como baja el acierto. |

**Un límite de c que conocemos de antemano.** Si por azar ya se esperan pocos paneles con solo normales, unos 3 o menos, es posible que ni siquiera cero fallos baste para pasar esa parte. Si ocurre se dirá, pero el plan B seguirá sin cumplir.

## Qué pasa después

| Resultado | Qué se hace |
|---|---|
| A cumple las cuatro | Es candidata. Se comprueba una vez, sin cambiar nada, en el entrenamiento de Mission2: 80/160 raros y como mucho 1/13 averías. Será otro paso. |
| A falla alguna | **El plan B no cumple.** No se prueba otro τ, otro k ni otra variante. La herramienta queda como visor de avisos y registro de respuestas, sin recomendar casos. |
| 3b sale mejor que A en algo | Se publica como exploratorio. No cambia el veredicto. |

## Qué se publica
Pase lo que pase, para A y 3b, con y sin límite, con y sin contraste: las medidas con numerador y denominador, los dos azares, el límite superior de los solo normales (intervalo exacto bilateral del 95 %), resultados por ventana y por clase con la 22 aparte, los eventos con sus ID y los casos enseñados. También las averías que en alguno de sus avisos, no solo en el primero, reciben solo normales, y las decisiones a menos de 1e-12 de τ.

El director hará un recuento con código propio. Tolerancia, fijada ahora: 1e-7 en distancias y escalas. Los recuentos y los ID tienen que ser idénticos.

## Qué predecimos
- **A no cumplirá las cuatro.** El acierto subirá de 7/24, pero esperamos que se quede corto o que dependa casi solo de la clase 14.
- La clase 22 seguirá siendo la difícil: sus 10 raros están rodeados de averías.
- 3b enseñará algo en 9 de los 134 avisos como mucho.

## Qué no demostraría
Aunque cumpla, no prueba que ayude a una persona a decidir mejor. Tampoco reduce el número de avisos, ni cumple el requisito R7, que pide no repetirlos.

## Cambios antes de medir
El texto original está en el commit `8a17a07`. Después se cambió esto, sin haber medido nada:

| Cambio | Por qué | ¿Hace más fácil cumplir? |
|---|---|---|
| El veredicto mira los 3 casos sin contraste | Es lo que la propuesta llama panel principal. Con contraste se esperan tan pocos fallos por azar que c apenas podía cumplirse. | b es más exigente. c deja de ser casi imposible. |
| Los dos sorteos van separados | Un cambio de clase alteraba el control de averías | No depende de la señal |
| Se retira que 3b no puede cumplir | La cota cuenta avisos y el criterio cuenta raros: los 24 raros están en 20 avisos | 3b sigue sin poder sustituir a A |
| Empates, clase retirada y tipo de intervalo, por escrito | Se podían leer de dos maneras | No |

Una segunda revisión pidió aclarar con qué respuesta entra cada caso en los sorteos. Se deja la que ya usaba el código.

Las revisiones también encontraron tres errores en el programa y uno en el recuento, ya corregidos. **El ensayo** usó las cuatro ventanas y las respuestas reales con vectores inventados al azar. Sirvió para comprobar que el programa termina y que coincide con el recuento independiente. No usó ningún descriptor real.
