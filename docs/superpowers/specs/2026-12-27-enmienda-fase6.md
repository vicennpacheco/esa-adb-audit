# Fase 6 · Qué hacer después de la primera hora

27 de diciembre de 2026 · Propuesta pendiente de aprobación. Se conserva el
[diseño de fase 6](2026-12-27-parecido-aprendido.md) salvo los cambios siguientes.
Sin aprobación se cierra la búsqueda con H. El test sigue sin autorizarse.

## Conservar la ventana de A

H reconoce 4/24 raros frente a 7/24 con A y confunde las mismas 13/48 averías
en número, aunque cambian los ID. Queda descartada para silenciar. Parar aquí
evita otra elección tras mirar los datos, pero deja sin comprobar si aprender
pesos o conservar la forma mejora el descriptor original. Propongo contrastar
ambas ideas con **A sin cambios**. Así cada comparación cambia una sola cosa.
Se mantienen las 9 h (s − 3 h, s + 6 h], la referencia de 7 días hasta s − 3 h,
el hueco de 1 h y la decisión a las 6 h, también al simular el archivo.

La decisión de seguir y volver a A es **exploratoria y posterior** al
[diagnóstico del PR 62](https://github.com/vicennpacheco/esa-adb-audit/blob/f96c796/docs/resultados/diagnostico-parecido.md).
Ya vimos los componentes de A, la máscara, la referencia corta y la clase 22.
También vimos A, viabilidad y desgloses adicionales en Mission2. Declararlo en
el informe junto a todos los intentos. Ningún entrenamiento es validación
independiente. Congelar esta lista en un commit antes de medir sus filas nuevas.

## Orden cerrado y predicciones para Mission1

| Orden | Variante | Predicción previa a las nuevas mediciones |
|---|---|---|
| 1 | H, ya descartada | Resultado conocido. No se repite. |
| 2 | A con los tres pesos binarios del paso 2, con A de respaldo | C baja de 13/48 y R no supera 7/24. |
| 3a | A y TSPulse congelado, bloques normalizados con igual peso | R supera 7/24 y C no supera 13/48. |
| 3b | Solo TSPulse congelado | C supera la del combinado al perder información de amplitud. |

A es el control. La media y la dispersión por separado conservan 7/24 con
8/48 confusiones cada una, motivo para probar los pesos previstos. Se excluyen
A24, M, la cabeza opcional y cualquier sustitución. Solo al llegar al paso 3
se instalan las dependencias autorizadas.

**Entrada única al modelo.** Dividir las 9 h en 512 celdas iguales, abiertas a
la izquierda y cerradas a la derecha. Por canal tomar la media de las muestras
válidas de cada celda. Así se usan los 1.080 puntos a 30 s (1.800 a 18 s)
sin truncar el inicio ni el final. Puede atenuar picos, que A conserva en 3a.
Marcar celdas vacías con máscara `user`, sin interpolar. Si falta un canal
entero, emitir o descartar ese ejemplo histórico. Mantener la extracción y
escalas del diseño. Comprobar con pulsos sintéticos en ambos extremos, huecos,
cambios posteriores a la decisión y dos ejecuciones idénticas.

## Cuándo parar

1. Solo SMED, cuatro ventanas de entrenamiento de Mission1 juntas, ajuste en
   cada prefijo confirmado. Cada variante debe superar el azar uniforme en R
   y mejorar A en R sin subir C, o igualar R y bajar C por seguridad. Exigir
   que al quitar cada ventana siga mejorando al menos una medida sin empeorar
   la otra. Publicar también la sensibilidad a la clase dominante y los ID.
2. Solo si pasa, simular todos los avisos con histórico, aprendizaje y contraste.
   Probar 0,25 y 0,5 de la mediana positiva histórica de la distancia final.
   Emitir sin escala, sin evidencia o en empate. Exigir a la vez ≥13/25
   repeticiones evitadas, ≤1/48 averías perdidas y <100/2.000 sorteos iguales
   o mejores en ambas medidas (semilla 0, mismos silencios por ventana).
   Conservar el control de bordes y los mínimos de evaluabilidad del diseño.
3. Parar en la primera fila que cumpla. Desempatar por menos pérdidas, más
   repeticiones evitadas, menos silencios y menor umbral. Mantener aparte las
   comparaciones descriptivas comprometidas. Registrar la elección y transferir
   una vez al entrenamiento de Mission2 con prefijos locales, sin volver a elegir.

Los 25/25 con precedente y 0/25 con avisos compartidos con averías en Mission1
dejan abierta la posibilidad de éxito. R usa solo el primer aviso de 24 casos
y no limita cuántos de los 25 dejarían de repetirse. En la clase 22, los
10/10 raros tienen por vecino una avería con A. Conservarlos todos y publicar
por separado aciertos, confusiones y pérdidas. Nunca usar la clase para decidir.

**Predigo que ninguna variante cumplirá las tres condiciones.** Si se agota
la lista, publicar «sin candidato elegible», sin transferencia ni sustituto.
La herramienta emitirá siempre y mostrará el precedente para revisión humana.
Su utilidad para el operador queda por medir. Cualquier evaluación en test
requiere otra decisión del usuario y congelar antes el protocolo completo.
