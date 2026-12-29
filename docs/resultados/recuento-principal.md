# Segundo recuento de SMED en entrenamiento

**Se repite el resultado negativo.** Con hueco de 1 h y espera de 6 h, A pierde `id_89` e `id_92` en Mission1. F pierde `id_7`, `id_66`, `id_89` e `id_194`. En Mission2, A solo evita `id_115` e `id_168`.

Sin memoria se avisan **48/53 averías y 25/30 repeticiones** en Mission1 y **13/23 y 183/185** en Mission2. Cada celda muestra **repeticiones evitadas y averías perdidas**. Coinciden con los [CSV de A](entrenamiento-resumen.csv), [F](descriptor-v2-resumen.csv) y [Mission2](mission2-resumen.csv), incluidos los ID de averías perdidas.

| Regla | Mission1 | Mission2 |
|---|---:|---:|
| A, transferida en Mission2 | 5/25 y 2/48 | 2/183 y 0/13 |
| F, elegida en cada misión | 11/25 y 4/48 | 54/183 y 0/13 |
| Enfriamiento de 1 día | 2/25 y 0/48 | 36/183 y 3/13 |
| 3 días | 6/25 y 5/48 | 85/183 y 9/13 |
| 7 días | 8/25 y 10/48 | 128/183 y 9/13 |
| Clase perfecta | 25/25 y 12/48 | 173/183 y 0/13 |

El [programa](recuento-principal.py) parte de etiquetas, canales y alarmas **corregidas**. No importa el paquete del proyecto. La [corrección de septiembre de 2005](sensibilidad.md) deja 134 avisos frente a los 135 publicados. Cada enfriamiento calla uno menos (35/134, 55/134 y 68/134 frente a 36/135, 56/135 y 69/135). Ambas carpetas locales contienen ya la corrección. No reconstruí la versión antigua, el detector, la elección de parámetros ni los sorteos.

**Hasta dónde llega la comprobación.** En las decisiones guardadas coinciden hora, emisión y conjunto de ID puntuables en 134/134 avisos de Mission1 para A, F y enfriamiento de un día, y 296/296 de Mission2 para A y un día. Son 103/103 y 234/234 parejas aviso–evento. Los controles restantes se contrastaron con los resúmenes. El archivo individual de F en Mission2 es de la transferida (umbral 1). Para la elegida (0,5) comprobé las [tres ventanas](mission2-configuraciones.csv) y las [clases](mission2-clases.csv). Evita 2/77, 23/53 y 29/53 repeticiones, 45/102 de la clase 19 en total.

## Qué cambió al aclarar el archivo

Mi primera lectura del punto 3 daba en Mission1 **7/25 y 1/48 con A**, y **11/25 y 5/48 con F**. A dejaba pasar `id_92` y callaba además `id_80` e `id_100`. F perdía también `id_113`. Consulté el código para localizar la diferencia. La [especificación posterior](../superpowers/specs/2026-12-27-parecido-aprendido.md#qué-información-existe-al-decidir) aclara que basta con que las 9 h vean el evento y que se excluyen raros solapados con averías ya conocidas. Por ejemplo, `id_37` duró 38 minutos. Su apertura a las 2 h cae fuera, pero su recorte a las 8 h lo incluye. Ese es el ejemplo que calla `id_92`.

En Mission2 mi primer cálculo dio 0/183 y 0/13 con ambas memorias por un error mío. Guardé ejemplos sin referencia, como el de `id_34` al inicio de la serie. Una distancia indefinida invalidaba el mínimo. Ahora se descartan los ejemplos no finitos, como indica el plan de fase 4a. No cambié umbrales ni etiquetas.

Para repetirlo con los dos directorios locales basta ejecutar `uv run python docs/resultados/recuento-principal.py --data DATOS --decisions DECISIONES`.

## Reglas anotadas antes de consultar código

Sigo el [diseño](../superpowers/specs/2026-12-26-esa-adb-audit-design.md), los planes de fases 1–4a y los protocolos de [A](entrenamiento-protocolo.md), [F](descriptor-v2-protocolo.md) y [Mission2](mission2-protocolo.md). Reinicio todo en cada ventana publicada.

1. Unir las alarmas de todos los canales. El diseño dice «menos de» 1 h y el plan incluye la igualdad. Tomo el diseño. No hay huecos de 1 h exacta. Abrir al inicio y cada 24 h mientras siga activo, saltando al próximo tramo si toca un hueco. Decidir 6 h después. Excluir decisiones que ya caen fuera de la ventana.
2. Asociar por ID si coinciden actividad original, intervalo anotado de cualquier canal objetivo y las 6 h del aviso, extremos incluidos. Solo hay respuesta si se emite y toca avería o raro. Gana avería. Aprender después del último fin asociado o de la decisión, lo último que ocurra, sin usar empates de hora.
3. Partir de averías y raros terminados. Interpreté «hasta cinco» como aperturas a 0, 2, 24, 72 y 168 h del inicio que aún caen en el evento, más 6 h para decidir antes del corte. El protocolo no detalla los descartes. Arriba explico por qué esta lectura era incompleta.
4. En la rejilla de 30 o 18 s, repetir el último valor. Escala por canal con la desviación poblacional anterior sin anotaciones terminadas. Comparar las 9 h hasta decidir con los 7 días precedentes, excluyendo los extremos izquierdos. Cambio de media y pico con signo frente a la media previa, divididos por la escala, con logaritmo de uno más el módulo y conservando el signo. Añadir el logaritmo del cociente de desviaciones, sumando a ambas 0,01 veces la escala.
5. A usa todos los canales. F usa la unión de los que superan en más de 10⁻⁹ el cuantil 0,99 de su tamaño cuadrático medio en el aviso o el ejemplo. Si en el aviso no hay ninguno, emitir. El protocolo no precisa los extremos de los 300 momentos de calibración. Tomo desde la primera referencia completa hasta antes del corte, sin anotaciones en las 9 h.
6. Callar si la raíz de la media de diferencias al cuadrado al normal más próximo no excede el umbral y gana a la avería más cercana. Empate a 10⁻⁹ o datos incompletos implican emitir. Umbral 0,5 salvo F de Mission1, que usa 1.
7. Controles sin señal. Emitir siempre, esperar 1, 3 o 7 días desde la última emisión, o callar si todas las clases tocadas tienen un raro anterior terminado. El diseño no precisa el instante de consulta de clase ni qué hacer con varias clases. Tomo el inicio de cada evento para evitar que se reconozca a sí mismo.
8. Contar una vez cada ID con alguna emisión. Excluir de las repeticiones los raros sin otro raro de la clase terminado antes de empezar o con algún intervalo solapado con una avería. Restar los ID con emisión de los avisados sin memoria para obtener pérdidas y repeticiones evitadas.
