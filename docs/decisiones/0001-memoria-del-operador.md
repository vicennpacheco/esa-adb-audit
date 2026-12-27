# 0001. Construir una memoria del operador

Fecha: 2026-12-26 · Decidido por el usuario

## Contexto
El plan inicial era auditar detectores sobre ESA-ADB. Otros autores ya han reproducido y comparado varios métodos. En cambio, ESA pide en su benchmark que un evento raro avise solo la primera vez, y el benchmark no lo mide.

## Opciones
- **A. Solo auditoría.** Menos riesgo, pero aporta poco sobre lo ya publicado.
- **B. Auditoría corta y memoria del operador.** Responde a una petición de los operadores y acaba en una herramienta. Hay pocos eventos y puede salir mal.
- **C. Entrenar un modelo que separe raros de averías.** Vistoso, pero con tan pocos ejemplos es probable que solo los memorice.

## Decisión
B, con una herramienta que se pueda usar y una evaluación que pruebe si oculta averías.

## Consecuencias
- Medimos siempre dos cosas a la vez: repeticiones evitadas y averías perdidas.
- El criterio de éxito se fija antes del test, y el resultado se publica aunque sea malo.
- La misma clase de evento puede ser avería o rutina, así que callar por tipo no es seguro. Es el riesgo principal.
