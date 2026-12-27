# Protocolo de sensibilidad: margen de un paso y máscara ampliada

> **Es un protocolo de ENTRENAMIENTO, no de test.** Escrito antes de ejecutar los análisis sobre telemetría real y sin cifras medidas. Ninguno de estos dos análisis sustituye a las cifras principales.

La telemetría se remuestrea a una rejilla regular repitiendo la última medida (`ffill`). Como consecuencia, una muestra anotada que cae entre dos instantes de la rejilla aparece en el punto siguiente, cuando su anotación ya ha terminado ([recuperación](recuperacion.md); [límites de Mission2](mission2-protocolo.md#límites)). Se decidió dejar las reglas principales intactas y medir aparte la sensibilidad a dos efectos concretos, cada uno por separado.

## Análisis A: margen de un paso al asociar avisos

### Definición
- **Regla principal (`exact`):** `episodes.match_notifications` asocia una notificación con un evento solo si la actividad del detector dentro de `[window_start, decision_time]` coincide exactamente con algún intervalo original `[start, end]`.
- **Sensibilidad (`one_step`):** se repite la asociación pasando a `episodes.match_notifications` los intervalos ampliados al final en exactamente un paso de rejilla: `[start, end + paso]` (`30 s` en Mission1, `18 s` en Mission2), igual para todos los detectores y todas las anotaciones. No se modifica `episodes.py`.
- **Qué permanece igual:** las alarmas de los detectores, las notificaciones, las escalas, los descriptores, los ejemplos históricos, `valid_hours`, `alarm_hours`, los parámetros de la memoria y la semilla del control aleatorio.

### Decisiones en dos casos límite

1. **Solape creado por el margen entre un raro y una avería.**
   - *Denominadores e histórico:* `overlapping_rare`, `known_rare` y los ejemplos históricos siguen calculándose con los intervalos originales sin ampliar. El margen compensa el retraso de un paso al remuestrear, no significa que dos eventos físicos se solaparan; reclasificar raros como solapados reduciría el denominador de la tasa de repetición e impediría comparar las dos variantes con el mismo denominador.
   - *Notificación con ambos eventos:* no se recorta el margen contra eventos vecinos, porque cada intervalo corresponde a un canal y una alarma combinada puede originarse en una muestra retenida de cualquiera de ellos. Si el margen hace que una notificación coincida con un raro y con una avería a la vez, ambos constan como avisados y `replay.py` aplica su regla conservadora habitual: el operador responde «avería», nunca «normal», para no guardar en memoria un aviso potencialmente contaminado por una avería. El CSV registra cuántas notificaciones adquieren un solape raro-avería nuevo (`new_rare_anomaly_overlaps`).

2. **Espera de la respuesta del operador.**
   - *Sin retraso artificial:* la tabla de eventos (`events["end"]`) conserva el final real de cada evento, sin sumar el paso. Así el margen nunca retrasa en un paso la respuesta del operador para eventos abiertos en `decision_time`. Además, cualquier evento de un único intervalo que solo coincide gracias al margen terminó antes de `decision_time`, por lo que su respuesta llega en el mismo `decision_time`.
   - *Eventos con varios intervalos:* si el margen asocia una notificación con un evento que tiene otro intervalo posterior abierto tras `decision_time`, `replay.py` espera hasta el final real de ese evento antes de entregar la respuesta. Se mantiene esta regla por causalidad estricta: el operador no puede confirmar un evento antes de que termine. El CSV registra cuántas notificaciones ven alargada la llegada de su respuesta (`delayed_feedback_notifications`), cuántas pasan de no tener respuesta a recibirla (`gained_feedback_notifications`) y cuántas decisiones de la memoria cambian (`changed_decisions`).

### Qué se comparará
En las ventanas de entrenamiento de Mission1 (antes de `2007-01-01`) y Mission2 (antes de `2001-10-01`), se compara `exact` frente a `one_step` para GlobalSTD y SMED con las configuraciones elegidas de la memoria A (y de forma secundaria con F mediante `--focus`), por ventana y en el total acumulado con su veredicto. La variante `exact` debe coincidir con la medición principal ya publicada.

### Qué se concluirá en cada caso

| Resultado en `margin.csv` | Conclusión |
|---|---|
| Ningún veredicto cambia y los recuentos de averías avisadas, perdidas y repeticiones evitadas apenas varían | Las conclusiones principales son robustas al borde de un paso; se mantiene la regla exacta sin cambios. |
| Mejora el recall de base (por ejemplo, se recuperan averías puntuales) pero el veredicto de la memoria no cambia | La asociación exacta infraestima la detección de base de eventos muy cortos, sin alterar la conclusión sobre la utilidad de la memoria. Se documenta como matiz junto a la cifra principal. |
| Cambia el veredicto (`useful`, `not_useful` o `not_evaluable`) o cambian de forma sustancial las averías perdidas o las repeticiones evitadas | La conclusión es sensible al margen de un paso. No se sustituye la cifra principal tras mirar el resultado: se publican ambas, se inspeccionan los casos con `new_rare_anomaly_overlaps`, `delayed_feedback_notifications` o `changed_decisions` distintos de cero, y se decide antes de congelar el protocolo del test si este análisis se añade como comprobación secundaria pre-registrada. |

## Análisis B: máscara ampliada al calcular la escala

### Definición
- **Máscara principal (`annotated_mask`):** tapa solo los puntos de la rejilla contenidos en `[start, end]`. Una muestra anotada entre dos puntos de rejilla pasa al punto siguiente por `ffill` y cuenta como normal al estimar la media y la desviación (`scale`) de ese canal.
- **Máscara ampliada (`extended_mask`):** tapa todo instante de la rejilla dentro del intervalo semiabierto `[start, end + paso)`. De este modo cubre todos los puntos interiores y también el punto siguiente cuando `end` cae estrictamente entre dos puntos de la rejilla, sin tapar un punto adicional cuando `end` ya coincide con la rejilla.
- **Causalidad:** en cada ventana de validación se usan únicamente los eventos ya terminados antes del inicio de la ventana (`confirmed_before`), igual que en `training.py`.

### Qué se comparará
Para cada ventana de entrenamiento y cada canal objetivo de Mission1 y Mission2, `mask.csv` compara `scale_exact` frente a `scale_extended` (diferencia absoluta, cambio relativo con signo y en valor absoluto), junto con el desplazamiento de la media en unidades de `scale_exact`, los intervalos confirmados y cuántos no tenían ningún punto de rejilla (`zero_cell_intervals` sobre `confirmed_intervals`), y las celdas válidas no anotadas antes y después (`unannotated_exact`, `unannotated_extended`, `extra_masked_cells`).

### Qué se concluirá en cada caso

| Resultado en `mask.csv` | Conclusión |
|---|---|
| Cambio relativo despreciable tanto en mediana como en el peor canal de todas las ventanas | Las muestras entre puntos de rejilla no afectan de forma apreciable a las escalas; se conserva `annotated_mask` para mantener la comparabilidad con las rondas ya medidas. |
| Mediana despreciable, con cambios apreciables solo en canales y ventanas concretos | El efecto está localizado. No se modifican ni sustituyen las mediciones ya cerradas; se documentan esos canales y ventanas como límite cuantificado antes de congelar el protocolo del test. |
| Cambios apreciables en una parte amplia de los canales o ventanas | La estimación de escala es sensible a las muestras entre puntos de rejilla. No se sobrescriben los resultados previos, pero antes de congelar el protocolo del test se documenta el hallazgo y se valora aparte su efecto sobre GlobalSTD y sobre el descriptor. |

## Números fijados antes de medir

Se escribieron el 2026-12-27, antes de ejecutar nada sobre telemetría real. Deciden qué fila de cada tabla se aplica.

- **Análisis A.** «Apenas varían» significa que, en el total de cada misión, detector y configuración, las averías avisadas, las averías perdidas y las repeticiones evitadas cambian como mucho en 1 cada una. Un cambio mayor, en cualquier sentido, es «sustancial».
- **Análisis B.** Un canal y ventana tiene un cambio «apreciable» si `abs_relative_change` supera 0,05. «Despreciable» exige que ninguno lo supere y que la mediana no pase de 0,01. «Parte amplia» es más del 10 % de los pares canal-ventana.

## Cómo se ejecuta
Un solo comando ejecuta ambos análisis sobre entrenamiento, se niega a leer cualquier periodo que toque el test y escribe únicamente `margin.csv` y `mask.csv` en la carpeta de salida:

```text
uv run python -m esa_audit.sensitivity --mission mission1 --out data/sensibilidad-m1
uv run python -m esa_audit.sensitivity --mission mission2 --out data/sensibilidad-m2
```

Con `--focus` repite el análisis A con las configuraciones elegidas de la memoria F; con `--configs` se puede limitar o indicar una lista explícita de configuraciones con contraste.

## Límites
- Solo usa datos de entrenamiento; no predice lo que ocurrirá en el test.
- Mide el margen (A) y la máscara (B) por separado, sin estudiar su combinación simultánea ni volver a ajustar la rejilla completa de configuraciones.
- Ninguno de los dos análisis sustituye a las cifras principales.
