# Protocolo de la primera medición con entrenamiento

Escrito y guardado en un commit **antes** de ejecutar ningún detector ni memoria sobre telemetría real. Lo único que se había mirado son las etiquetas anteriores a 2007-01-01: duración, clase y fecha de los eventos. La rejilla no se amplía después de ver el resultado. Si algo no funciona, el cambio irá como propuesta aparte.

## Datos y ventanas
- Mission1 full, 58 canales objetivo, **solo antes de 2007-01-01**. La lectura descarta lo posterior.
- Cuatro ventanas de validación. Son provisionales, porque las decide el usuario. Todo lo que usan el detector y la memoria es anterior al inicio de cada una.

| Ventana | Averías | Raros | Raros conocidos sin solape con averías |
|---|---:|---:|---:|
| 2000-07-01 a 2001-01-01 | 14 | 15 | 14 |
| 2001-01-01 a 2003-01-01 | 14 | 8 | 3 |
| 2003-01-01 a 2005-01-01 | 12 | 7 | 7 |
| 2005-01-01 a 2007-01-01 | 13 | 7 | 6 |
| **Total** | **53** | **37** | **30** |

## Rejilla: 64 configuraciones

| Parámetro | Valores | Por qué |
|---|---|---|
| Hueco | 1 h, 6 h | SMED mira 100 muestras, unos 50 minutos a 30 s: dos alarmas separadas por menos de 1 h comparten señal. 6 h prueba a unir más los avisos intermitentes. |
| Espera | 1 h, 6 h | 1 h es un retraso corto. 6 h da más señal para decidir; la mitad de los raros dura más de 4,5 h. |
| Duración máxima | 24 h | Una decisión nueva por cada día que siga la alarma. Fijo: alargarlo reduce los avisos sin que la memoria aprenda nada. |
| Ventana del descriptor | espera + 3 h | Tiene que llegar antes del inicio del aviso. Hay averías de segundos: con ventana igual a la espera, el instante que disparó la alarma quedaría fuera. Además, SMED fecha la alarma al completar 100 muestras: 2,5 h en los canales de 90 s. |
| Referencia | 24 h, 7 días | 24 h es lo normal de ayer. Con 7 días, un evento que ya dura un día no se convierte tan pronto en su propia referencia. |
| Umbral | 0,125 · 0,25 · 0,5 · 1 | La distancia es una diferencia media en escala logarítmica. 1 equivale a un factor de unas 2,7 veces (muy permisivo) y 0,125 a un 13 % (casi idéntico). Cada paso duplica. |
| Contraste | sí, no | Las dos memorias del diseño. |

Fijos y sin ajustar:
- GlobalSTD a 5 sigmas, el valor de la réplica. SMED con sus parámetros publicados y `--max-gap 1h`.
- De cada evento pasado se guardan hasta cinco ejemplos: los que vería un aviso abierto 0 h, 2 h, 1 día, 3 días y 7 días después de empezar el evento. El de 2 h imita el retraso de SMED; los demás, las decisiones diarias.
- Enfriamientos de 1, 3 y 7 días. Se informan los tres.
- Silencio aleatorio: 2.000 repeticiones con semilla 0. En cada ventana calla tantos avisos como la memoria.

## Cómo se elige
Con `choose`, **por separado en cada una de las cuatro parejas de hueco y espera** (16 configuraciones cada una). Entre las que pierden como mucho el 10 % de las averías avisadas, sumando ventanas y detectores, gana la que avisa de menos raros conocidos. En empate, la que menos calla.

No se elige automáticamente entre parejas. Se enseñan las cuatro con sus recuentos sin memoria, y decide el usuario. Al dejar una ventana fuera se hace igual, dentro de cada pareja.

## Avisos escritos de antemano
1. **La regla puede premiar a un detector peor.** Hueco y espera cambian también lo que se avisa *sin* memoria. Una configuración puede repetir menos solo porque avisa menos. Por eso la tabla incluye los recuentos sin memoria de cada configuración.
2. **Elegir y medir en las mismas ventanas es optimista.** Se da también el resultado dejando una ventana fuera: se elige con tres y se mide en la cuarta. El control aleatorio no corrige este optimismo.
3. **Riesgo esperado:** en entrenamiento, la clase 22 tiene 17 averías y 15 raros. Es donde se espera que la memoria calle averías.
4. **Los canales 61 a 63** tienen una muestra cada 15 minutos. SMED tarda allí 25 h en avisar, y el descriptor no llega tan atrás.

## Cambios del protocolo
**2026-12-27, elección por parejas. Decidido por el director.** La primera versión elegía una sola configuración entre las 64. El hueco y la espera cambian lo que avisa el detector sin memoria, así que podía ganar una configuración solo porque el detector avisara menos (el aviso 1). La rejilla es la misma.

**Qué se había visto ya.** El director lo decidió sin haber visto la tabla de resultados, aunque los mensajes de avance ya adelantaban parte del ensayo. Quien ejecuta la medición sí había visto un ensayo de la rejilla solo con GlobalSTD, hecho después del commit `557cbe4`. En ese ensayo la memoria no reducía repeticiones sin perder averías, y la regla antigua favorecía la pareja que menos avisaba. SMED no se había medido. Por eso este cambio no es del todo ciego.

**Otros cambios incorporados antes de la medición definitiva:**
- Arreglos de otros agentes: `episodes.py` ya no crea avisos fantasma en el corte de 24 h y `event_examples` ya no usa la categoría de eventos sin terminar.
- El criterio (c) se calcula con `verdict.py`: (k + 1) / (n + 1), con n = 2.000.
- Se cuentan las averías que se callan en el borde entre dos ventanas sin figurar como perdidas en ninguna.
- Respuestas equivocadas del operador (`run_robustness`), con p = 0,05 y 0,1 y 20 semillas, en las configuraciones elegidas.
