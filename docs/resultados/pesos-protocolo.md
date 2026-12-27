# Protocolo: aprender tres pesos con respuestas de normal o avería

Escrito antes del código y antes de medir. Es la fila 2 de la [enmienda de la fase 6](../superpowers/specs/2026-12-27-enmienda-fase6.md), y usa la fórmula del paso 2 del [diseño](../superpowers/specs/2026-12-27-parecido-aprendido.md).

**Será una medición exploratoria de ENTRENAMIENTO.** La lista se decidió después de ver el [diagnóstico](diagnostico-parecido.md) de Mission1. No es una validación independiente. El usuario aprobó la enmienda y el director ordenó medir una sola vez, con los cambios de la última sección ya hechos.

## Lista cerrada

| Orden | Variante | Estado |
|---|---|---|
| 1 | H, la primera hora | Descartada. No se repite. |
| **2** | **A con tres pesos (P)** | **Este protocolo.** |
| 3a | A y TSPulse congelado, con igual peso | Solo si P no cumple. [Protocolo](tspulse-protocolo.md) y [resultado](tspulse.md). |
| 3b | Solo TSPulse congelado | Igual. |

A es el control. Fuera quedan A24, M, la cabeza opcional y cualquier sustituto.

## Qué se aprende
A describe cada canal con tres números: cambio de media, pico y dispersión. Hoy cuentan lo mismo. P aprende un peso para cada uno, igual en todos los canales. **Son tres pesos, no uno por sensor.** El recorte, la referencia y el archivo son los de A.

En cada ventana se ajusta una vez, solo con los eventos de su archivo:

1. De cada evento se usa su primer recorte válido.
2. Cada evento se compara con cada normal que ya estaba disponible cuando se abrió su recorte: el evento había terminado y su propia decisión había pasado, las dos cosas estrictamente antes.
3. Para cada componente se calcula la diferencia al cuadrado, media de los canales. Se promedia por evento, así que cada evento pesa lo mismo aunque tenga más parejas.
4. **D** es la media de los eventos que son averías y **N** la de los normales.
5. Peso = 1 + (D − N)/(D + N). Va de 0 a 2. Si D y N son cero, vale 1.

La idea: si una componente separa las averías de los normales más de lo que separa a los normales entre sí, cuenta más. La clase nunca interviene.

**Distancia:** raíz de la media ponderada de las tres diferencias. Con pesos 1 es exactamente la de A.

**Respaldo.** Si no hay ninguna avería o ningún normal con parejas, o los tres pesos salen cero, esa ventana usa A y se dice. Ya sabemos que pasará en la primera, porque su archivo tiene un solo normal. Allí A acierta 0/11, así que P podrá acertar como mucho 13/24.

## Filtro 1: recuperación
Con el mismo banco de A, en las cuatro ventanas de Mission1 y solo con SMED. P pasa si cumple todo:

- R supera lo esperado al azar. Un empate exacto no pasa.
- R sube sin que suba C, o R queda igual y C baja.
- Al quitar cada una de las cuatro ventanas, sigue mejorando al menos una de las dos sin empeorar la otra.

Se publican también los ID que cambian, la sensibilidad a la clase más frecuente y, aparte, la clase 22. **Si no pasa, no se simulan silencios.**

## Filtro 2: silencios
Todos los avisos de SMED, hueco 1 h y espera 6 h, con histórico, aprendizaje y contraste. Los pesos no cambian durante la ventana.

- **Escala:** la mediana de las distancias positivas entre todas las parejas de eventos del archivo, con un recorte por evento. Se calcula en cada ventana con sus pesos.
- **Umbrales:** 0,25 y 0,5 de esa escala. Ninguno más.
- Se avisa siempre si no hay escala, si no hay un normal dentro del umbral o si una avería está igual de cerca o más.

Un umbral cumple si a la vez:

| Condición | Límite |
|---|---|
| Averías y raros conocidos avisados sin memoria | al menos 10 de cada |
| Repeticiones evitadas | al menos 13/25 |
| Averías perdidas | como mucho 1/48 |
| Sorteos que evitan tantas o más y pierden tantas o menos | menos de 100/2.000 |

**Veto de los bordes, aparte.** Una avería puede empezar en una ventana y tener su aviso en la siguiente. Si se calla ese aviso, ninguna ventana la cuenta como perdida. Aunque el umbral cumpla la tabla, no se puede elegir si las pérdidas ordinarias y las de borde suman más de una. Se publican las ordinarias, las de borde y el total. Los sorteos no cambian.

Los sorteos callan el mismo número de avisos en cada ventana, con semilla 0. Si cumplen los dos umbrales, se elige por este orden: menos averías perdidas en total, más repeticiones evitadas, menos silencios y menor umbral.

## Cuándo parar
- **Si P cumple,** se para la búsqueda y se registra la elección. La transferencia al entrenamiento de Mission2 se hará una vez, con prefijos locales y sin volver a elegir.
- **Si no cumple,** se publica igual y se pasa a 3a. No se prueban más umbrales, ventanas ni fórmulas.
- El test sigue sin autorizarse.

## Qué predecimos
Son las predicciones de la enmienda:

- **C baja de 13/48 y R no supera 7/24.**
- **P no cumplirá las tres condiciones del filtro 2.**

No son a ciegas: ya se sabe que solo la media y solo la dispersión dan 7/24 y 8/48 cada una, y que solo el pico da 4/24 y 15/48.

## Cambios del 27 de diciembre de 2026, anteriores a medir
Salen de la revisión del director y de Astra. Entonces P solo se había ejecutado con datos inventados.

1. **Empate con el azar.** Se compara con fracciones exactas. En coma flotante, 8 aciertos frente a un azar de 8 pasaban el filtro por redondeo.
2. **Escala.** La calcula la propia memoria, para que redondee igual que las distancias de los avisos.
3. **Archivo sin ejemplos válidos.** Usa el respaldo y avisa siempre. Antes el programa se paraba.
4. **Averías ocultas por un borde.** Quedan como veto independiente, explicado arriba.
5. **Decisiones al límite.** Se cuentan las que quedan a menos de 1e-12 del umbral o del contraste, porque un redondeo podría cambiarlas. El límite del contraste está en 1e-9 por debajo del empate, como en la memoria.
6. **Salidas que faltaban:** cuánto ponen la media, el pico y la dispersión en cada vecino ganador y en cada silencio; las 1.000 permutaciones de R; y el desglose por clase, con la 22 aparte.

No cambian la fórmula, los umbrales, la parada ni las predicciones.
