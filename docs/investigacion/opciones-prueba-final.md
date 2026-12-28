# ¿Qué merece la única ejecución del test?

Ninguna memoria cumplió en entrenamiento. Con SMED, A evitó 5/25 repeticiones y perdió 2/48 averías en [Mission1](../resultados/entrenamiento.md). En [Mission2](../resultados/mission2.md) evitó 2/183 y perdió 0/13. Queda [TSPulse en entrenamiento de Mission2](../resultados/tspulse-mission2-protocolo.md), que evalúa qué casos enseñar, sin silenciar avisos.

## Cuánto se podría aprender

El [inventario del diseño, §3](../superpowers/specs/2026-12-26-esa-adb-audit-design.md) da **55 averías en Mission1 full y 6 en Mission2 full**. Para medir pérdidas solo cuentan las que SMED avise sin memoria. Si avisa de todas y A conserva todas, los intervalos exactos unilaterales de Clopper–Pearson para el riesgo de pérdida serían **[0, 0,0530] con 0/55** y **[0, 0,3930] con 0/6**. Con cero pérdidas en n avisadas, el límite superior es `1 − 0,05^(1/n)` (confianza 0,95). Menos avisadas amplían el margen. El cálculo supone eventos independientes con igual riesgo, algo dudoso ante rachas de una clase.

**¿Sigue cerrado?** Una revisión externa podría aceptar que la memoria sigue sin evaluar, pero cuestionar un test «intacto». Ya se vieron recuentos, clases, duraciones y solapes, y [agregados de la réplica oficial de GlobalSTD](../reproduce.md) en Mission1 light, parte de full. Conviene publicar esas consultas y el historial de decisiones.

## Cuatro opciones

- **A · Publicar ahora.** ¿Cumplió algún método en las ventanas estudiadas? Ninguno. Cerrar el informe con todos los intentos y la selección sobre esas mismas ventanas. Queda sin comprobar si el fallo se repite en otro periodo. No hay intervalo de test.
- **B · Comprobar solo A frente a SMED sin memoria.** ¿Vuelve a fallar la regla original? Fijar la configuración transferida y preparar la ejecución. Permite confirmar un incumplimiento en Mission1. Si supera ambos límites, se habrá agotado la prueba sin saber si A gana al azar.
- **C · Comparar A y controles en una pasada.** ¿Qué averías pierde o retrasa en Mission1 y cuántas repeticiones evita en Mission2? Añadir enfriamiento, azar y clase perfecta a la misma base. Así se comprueba si basta una espera fija o callar al azar. La clase real es información privilegiada. Hay riesgo de elegir a posteriori la comparación más favorable. Mission2 solo describe utilidad y pérdidas, incluso con 0/6.
- **D · Reservar la prueba.** ¿Qué idea nueva justificaría abrirla? Exigir una hipótesis distinta y que supere el criterio en entrenamiento antes de reconsiderarlo. Se conserva la oportunidad, sin evidencia nueva ni intervalos de test. Seguir buscando sobre las mismas ventanas aumenta el riesgo de sobreajuste.

**Criterio previo para B y C.** Mission1 full es la prueba principal. Sin memoria, SMED debe avisar de al menos 10 averías y 10 raros conocidos o queda «no evaluable». Exigir evitar al menos la mitad de esas repeticiones y perder como máximo una avería. Para declarar éxito (solo C), menos de 100/2.000 sorteos con igual número de silencios deben evitar tantas o más repeticiones y perder tantas o menos averías. Publicar cualquier desenlace. Ante un error, conservar la salida, documentar la causa, corregir en otro commit y registrar la repetición motivada junto al original.

## Recomendación

Recomiendo A. Ya hay un resultado negativo útil y la [enmienda](../superpowers/specs/2026-12-27-parecido-aprendido.md) prevé cerrar sin candidato. Si se busca medir cuánto cuesta silenciar fuera del entrenamiento, elegiría C por lo que explican sus controles.

## Antes de ejecutar, si se autoriza

- Fusionar primero un PR de protocolo. Ejecutar desde el commit resultante del *squash* en `main` y citar su SHA en otro PR posterior de resultados.
- Acordar qué comparaciones del diseño se omiten. Fijar cortes, canales, versiones de datos, código y dependencias. Ajustar con cada entrenamiento completo, sin adaptar la segunda misión a la primera.
- Fijar SMED y A con histórico, aprendizaje, contraste, hueco de 1 h, espera de 6 h, referencia de 7 días y umbral 0,5. Incluir ventanas, duración máxima, operador, controles y semillas.
- Fijar criterio, denominadores por ID, solapes, bordes, retrasos, intervalos y salidas secundarias.
- Conectar [`authorize_run`](../../src/esa_audit/protocol.py) antes de leer el test. Ya comprueba periodo, ejecución prevista y limpieza en Git, y registra intento, SHA y huella del JSON por directorio. Falta exigir el commit aprobado, usar solo los parámetros congelados y fijar un registro único de intentos entre equipos. Probar rechazos con datos sintéticos.
