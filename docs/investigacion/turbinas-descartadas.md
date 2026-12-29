# Por qué no hacemos las turbinas eólicas

29 de diciembre de 2026 · Decisión del usuario · No se programó ninguna memoria ni se midió ningún resultado.

**La idea era buena:** probar la memoria fuera de los satélites, con datos reales y abiertos. Antes de programar contamos qué había en los datos, y esas cuentas la descartaron.

## Qué miramos

Las paradas de 2020 de las seis turbinas de [Kelmarsh](https://doi.org/10.5281/zenodo.16807551), un parque eólico del Reino Unido. Cada parada sería un aviso: «la turbina se ha parado, ¿es normal o es una avería?».

| 2020 | Cantidad |
|---|---:|
| Paradas | 554 |
| Normales | 442/554 |
| Averías | 36/554 |
| Sin una etiqueta clara | 76/554 |
| Repeticiones de un tipo de parada normal ya visto | 435/442 |

Otra IA repitió el recuento desde los datos y le salieron las mismas cifras.

## Por qué lo descartamos

1. **La respuesta ya viene en los datos.** Cada parada trae un código que dice qué ha pasado. En 2020 ningún código aparece a la vez en paradas normales y en averías. Para probar la memoria habría que esconderle al programa algo que el operador ya sabe.
2. **Hay poco trabajo que ahorrar.** 274 de las 435 repeticiones son la prueba semanal de las baterías. Sin ella quedan unas 3 por semana en todo el parque.
3. **Hay pocas averías, y muchas llegan juntas.** 22 de las 36 son de dos temporales de febrero. No equivalen a 36 casos independientes.
4. **Algunas etiquetas dependen del futuro.** En 20 de las 29 paradas con códigos mezclados, el de avería aparece después del momento en que la memoria tendría que decidir.

Además, el viento anterior a la parada ya separa bastante bien las averías por sí solo (AUC 0,868, donde 0,5 es azar y 1 es perfecto). La memoria tendría que mejorar eso con muy pocos casos.

## Qué aprendemos

Un segundo conjunto de datos solo sirve si plantea **la misma pregunta**. Hacen falta avisos que se repitan de verdad, un operador que no sepa de antemano qué son y bastantes averías independientes. También buscamos en [otros datos públicos](otros-datos.md) y no encontramos ninguno que lo cumpla todo.

**Límite:** solo miramos un año y un parque. Otros años podrían tener más averías, pero el primer motivo seguiría ahí mientras cada parada traiga su código.

El diseño completo y el programa del recuento están en el [PR 93](https://github.com/vicennpacheco/esa-adb-audit/pull/93), cerrado sin fusionar.

**Datos:** *Kelmarsh wind farm data*, de Charlie Plumley y Roberta Takeuchi ([doi:10.5281/zenodo.16807551](https://doi.org/10.5281/zenodo.16807551)), con licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Los recuentos de esta nota son nuestros. No hay datos originales en el repositorio.
