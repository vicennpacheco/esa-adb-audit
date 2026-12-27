# Protocolo: ¿reconoce la memoria lo que ya ha visto?

Escrito antes del código y antes de calcular nada con telemetría para esta tarea. Desarrolla dos secciones del diseño de la fase 6 (PR 59): el banco fijo de recuperación y las cinco hipótesis baratas.

**Es un diagnóstico exploratorio de ENTRENAMIENTO.** No aprende nada, no elige ningún candidato y no estima el resultado del test. Mission1 ya se ha mirado tres veces. Son cinco comparaciones sobre 25 raros y 48 averías, sin corregir por haber hecho cinco.

## Alcance
- **Mission1:** ventanas con cortes en 2000-07-01, 2001-01-01, 2003-01-01, 2005-01-01 y 2007-01-01. Banco, cinco comparaciones y viabilidad.
- **Mission2:** cortes en 2000-04-01, 2000-10-01, 2001-04-01 y 2001-10-01. Solo la viabilidad y el banco con A tal como está, para no gastarla en diseñar.
- En las dos: avisos de SMED ya guardados, hueco de 1 h y espera de 6 h. No se lee nada del test.

## El banco
Cada ventana tiene un archivo congelado en su inicio: los eventos que acabaron antes, descritos como hasta ahora (aperturas simuladas a 0 h, 2 h, 1, 3 y 7 días). No aprende durante la ventana. Los raros solapados con averías no entran.

- **Consulta.** Cada raro conocido y cada avería que SMED avisó cuenta una vez, con su primer aviso (por hora de decisión y, si empatan, por número).
- **Puestos.** Cada evento del archivo ocupa un puesto, con la distancia de su recorte más cercano. No hay umbral.
- **Vecino ganador.** El primer puesto. Un normal solo gana si está más cerca que toda avería por más de 1e-9, como en la memoria. Entre normales empatados gana el que entró antes.
- **Abstención.** Sin descriptor válido no hay vecino. Cuenta como fallo en R, como no confundida en C, y se da aparte.

| Medida | Entre | Acierta o cuenta si |
|---|---|---|
| **R**, recuperación (más es mejor) | Raros conocidos avisados, de clase inequívoca | El ganador es un raro de su misma clase |
| **C**, confusión (menos es mejor) | Todas las averías avisadas | El ganador es un raro, aunque comparta clase |

- «Inequívoca» quiere decir que la clase está anotada y que el primer aviso no cubre raros de varias clases. Los excluidos van en una tabla de cobertura. Ninguna avería se excluye.
- R se da también sobre los que tienen un precedente de su clase en el archivo. Además: por ventana, por clase, media de las clases con igual peso y media del inverso del puesto del primer raro correcto (0 si no hay).
- **C no son averías perdidas.** Mide exposición sin umbral. Para perder una avería hay que callar todos sus avisos.

**Azar.** Para cada consulta con descriptor se elige un evento del archivo al azar. Acierta R con probabilidad (raros de su clase)/(eventos del archivo) y confunde C con (normales)/(eventos del archivo). La suma es lo esperado. Además, 1.000 permutaciones (semilla 0) de las clases entre los raros del archivo de cada ventana, y se cuenta en cuántas R sale igual o mayor. Las permutaciones no cambian C.

## Las cinco comparaciones
s es la apertura del aviso y t = s + 6 h la decisión. Cambia una sola cosa cada vez, también en los ejemplos del archivo, y siempre con las escalas de la ventana.

| | De → a | Recorte | Referencia |
|---|---|---|---|
| | **A**, la actual | (s − 3 h, t], 9 h | 7 días hasta s − 3 h |
| 1 | A → **H** | (s, s + 1 h] | La de A |
| 2 | H → **U** | La hora que acaba en la última muestra activa del detector hasta t. El archivo no tiene detector y se queda con H. | La de A |
| 3 | A → **A24** | El de A | 24 h hasta s − 3 h |
| 4 | **S** → **O** | Las dos medias horas de H. O usa sus dos medias en orden. S, las mismas dos ordenadas de menor a mayor en cada canal. | La de A |
| 5 | A → **M** | El de A, comparando solo los canales que sobresalen (la máscara de la segunda ronda) | La de A |

En H, U, O y S un recorte del archivo solo vale si ve alguna muestra anotada del evento.

Para cada comparación: R y C, los ID que entran y salen en las dos, y si la dirección se mantiene al quitar cada ventana y la clase más frecuente (la de los raros en R y la de las averías en C).

| | Comprobación propia | Qué la debilitaría |
|---|---|---|
| 1. Una hora se diluye en nueve | R y C con H según la fracción anotada del recorte de A: menos de 1/9, de 1/9 a la mitad, más de la mitad. Y A y H usando solo el cambio de media, solo el pico o solo la dispersión. | Los eventos cortos no ganan aciertos. |
| 2. El aviso llega desplazado | Desfase entre s y el inicio anotado del evento, actividad hasta t. «Desplazado» es que la primera hora no ve ninguna muestra anotada del evento. | Los fallos de H no se concentran en los desplazados, o U no ayuda. |
| 3. Otros eventos alteran la referencia | Fracción de los 7 días ocupada por raros o averías ya confirmados al abrir el aviso. Se separan referencias ocupadas y libres. | El cambio no se concentra en las ocupadas. Acortar cambia también el ruido. |
| 4. Se pierde el orden | Ejemplo sintético de subida y bajada. | O no mejora R ni reduce C frente a S. |
| 5. Los canales útiles pesan poco | Con A, qué parte de la distancia al cuadrado ponen los canales que sobresalen, en la pareja con el raro correcto más cercano y en la pareja con el ganador equivocado. Con M, separar cambios de vecino y abstenciones. | La mejora viene solo de abstenerse, o se acercan también las averías. |

«Ya confirmados al abrir la ventana» se puede leer también como la ventana de validación. Con esa lectura la referencia de casi todos los avisos quedaría fuera, porque es posterior. Se contará cuántos tendrían algo ocupado así.

**Lectura fijada.** Una hipótesis queda *apoyada* si sube R sin subir C, la dirección aguanta al quitar cualquier ventana y la clase más frecuente, y se cumple su comprobación propia. Queda *debilitada* si ni sube R ni baja C, o si falla su comprobación propia. En otro caso, *sin conclusión*. «Aguanta» quiere decir que R no baja y C no sube. Una hipótesis apoyada no es una configuración elegida.

## Viabilidad
Para cada raro conocido avisado se miran **todos** sus avisos, suponiendo que siempre se emite y que el operador responde como en la simulación.

1. Cuántos tienen en todos sus avisos algún precedente normal utilizable: del archivo o de una respuesta llegada antes de la decisión. Se da también exigiendo un precedente de su clase.
2. Cuántos comparten algún aviso con una avería, y en cuántos callar todos sus avisos dejaría sin ninguno a una avería.

Si la cuenta 1 no llega a la mitad, ninguna distancia basta con ese archivo. Que llegue no demuestra que alguna baste.

## Qué sabemos ya y qué predecimos
Ya sabemos, con umbral y aprendizaje: en Mission1, A evita 5/25 repeticiones y pierde 2/48 averías, y M 11/25 y 4/48. En Mission2, A 2/183 y 0/13. La clase verdadera evita 25/25 y 173/183, así que casi todos tienen precedente de su clase en algún momento. También se midió en Mission2 que el vecino más cercano de A es de la misma clase en 54/179 avisos. Las predicciones de 5 y de la viabilidad no son a ciegas.

| | Predicción |
|---|---|
| Banco, Mission1 | R entre 8 y 13 de 25, por encima del azar. C entre 12 y 24 de 48. |
| Banco, Mission2 | R por debajo de la mitad. C de 3 a 8 de 13. |
| 1. Diluida | R sube al menos 2. C no baja. |
| 2. Desplazado | Cambia como mucho 2 en R. |
| 3. Referencia | Cambia como mucho 2 en R. |
| 4. Orden | Cambia como mucho 2 en R. |
| 5. Canales | R sube y C también. |
| Viabilidad | Con cualquier normal, casi todos en las dos misiones. Con su clase, más de la mitad. |
