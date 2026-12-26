# 0002. Usar TSPulse, un modelo ya entrenado

Fecha: 2026-12-26 · Propuesto por el usuario; modelo elegido por Claude

## Contexto
La memoria necesita medir cuánto se parecen dos tramos de telemetría. Hay pocas averías etiquetadas para entrenar un modelo propio.

## Opciones
- **Solo estadísticas sencillas.** Fáciles de explicar, pero quizá no distingan formas.
- **Entrenar una red propia.** Pocos ejemplos y difícil de defender.
- **Un modelo ya entrenado de Hugging Face.** TSPulse, de IBM, tiene alrededor de un millón de parámetros, licencia Apache-2.0 y una variante para buscar por similitud. Funciona sin GPU.

## Decisión
Comparar tres versiones: estadísticas sencillas, TSPulse y las dos juntas. TSPulse se usa sin reentrenar y con una revisión fija. La versión principal se elige solo con entrenamiento.

## Consecuencias
- TSPulse casi no distingue la misma forma con distinta magnitud, y en un satélite eso puede separar una rutina de una avería. Por eso también se evalúa junto con estadísticas que sí miden la magnitud. Se comprobó con señales sintéticas, no con telemetría real.
- Hay que cargarlo con `mask_type="user"`; si no, el resultado cambia en cada ejecución.
- Si las estadísticas sencillas funcionan igual de bien, ganan ellas.
