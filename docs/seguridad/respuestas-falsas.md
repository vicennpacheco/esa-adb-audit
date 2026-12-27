# ¿Cuántas averías cuesta una respuesta falsa?

En este **ejemplo sintético**, mentir sobre A cuesta dos averías adicionales
con la memoria simple y una con contraste. Se reproduce con
`uv run python tests/test_robustness.py`.

| Respuestas | Memoria | Averías perdidas / avisadas sin memoria | Repeticiones / raros conocidos |
|---|---|---|---|
| Cualquiera | Avisar siempre | 0/3 | 1/1 |
| Correctas o p = 0 | Ambas | 0/3 | 0/1 |
| Azar, p = 0,5 | Simple | 1/3 · 3/3 · 3/3 | 0/1 |
| Azar, p = 0,5 | Con contraste | 0/3 · 3/3 · 3/3 | 0/1 |
| Azar, p = 1 | Ambas | 3/3 | 1/1 |
| Mentir sobre A | Simple | 2/3 | 0/1 |
| Mentir sobre A | Con contraste | 1/3 | 0/1 |

Cada terna indica mínimo, mediana y máximo por métrica para las semillas
0 a 6. Una cifra única indica que coinciden. El detector nunca avisó de U,
así que ninguna memoria puede perderla. S repite la clase del raro R.

La avería histórica H tiene descriptor 0. Llegan A, B y C con valores 1, 0
y 1, separados por una hora y con respuesta inmediata. Con umbral 1, marcar A
como normal silencia B y C. El contraste salva B porque coincide con H.
Para C, el ejemplo más cercano sigue siendo la falsa normalidad de A.

## Cómo se mide

`run_robustness` recibe avisos, asociaciones, eventos y descriptores ya
calculados para una ventana anterior al test. Solo el simulador ve categorías
alteradas. Se conservan los tiempos y la prioridad de avería al combinar
respuestas. El evaluador usa las etiquetas originales y excluye de la
repetición los raros solapados con averías. `lost_ids` identifica las pérdidas.
`summarize` resume las ejecuciones de una ventana.

- **Azar.** Un sorteo por ID invierte avería y normal si cae por debajo de p.
  El sorteo sale de SHA-256 sobre la semilla y el ID, así que un evento futuro
  no cambia los errores pasados. La misma semilla conserva los errores al subir p. Se incluyen todos los
  ejemplos históricos de cada ID y todos sus avisos. Los huecos y las
  anotaciones inválidas quedan intactos.
- **Ataque dirigido.** Se prueba cada avería avisada sin memoria en la
  ventana, una por vez, con histórico intacto. Solo hay respuesta si se emite
  el aviso. El atacante conoce la secuencia completa y la política. Se elige
  el máximo de pérdidas por memoria y, en empate, el primer ID en orden
  alfabético. Es un peor caso retrospectivo para un evento.

Esto no estima el riesgo en telemetría real ni cubre ataques coordinados.
Dos defensas por estudiar son exigir una segunda confirmación antes de
aprender un normal (más trabajo y avisos repetidos) y revisar una muestra de
silencios (tiempo de revisión y detección tardía de errores).
