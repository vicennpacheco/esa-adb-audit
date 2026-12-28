# Qué nota el operador

> **Todo lo de este informe es exploratorio y de entrenamiento.** No se ha ejecutado ninguna memoria ni detector en el test. El techo por clase solo se calcula para Mission2; no se calcula para Mission1.

El informe cuenta avisos para las memorias A y F con la política `history+learning+contrast`, el hueco de 1 h y la espera de 6 h. Mission1 usa las mediciones publicadas en los resúmenes; Mission2 usa las filas transferidas, sin escoger parámetros allí. Los recuentos por rachas usan etiquetas y alarmas SMED guardadas. No se abre la telemetría de `channels/`.

## Avisos por semana

Una semana equivale a `valid_hours / 168`. «Antes» es el detector sin memoria; «después», los avisos que quedan tras la memoria. La última columna da los avisos sin anotación antes y después, como recuento, no como falsas alarmas seguras.

| Misión | Memoria | Detector | Avisos/semana antes → después | Sin anotación antes → después |
|---|---|---|---:|---:|
| Mission1 | A | GlobalSTD | 21,37 → 12,34 | 6.571 → 3.760 |
| Mission1 | A | SMED | 0,40 → 0,35 | 16 → 11 |
| Mission1 | F | GlobalSTD | 21,37 → 18,23 | 6.571 → 5.835 |
| Mission1 | F | SMED | 0,40 → 0,32 | 16 → 14 |
| Mission2 | A | GlobalSTD | 11,96 → 11,47 | 699 → 694 |
| Mission2 | A | SMED | 3,78 → 3,59 | 70 → 68 |
| Mission2 | F | GlobalSTD | 11,96 → 9,68 | 699 → 648 |
| Mission2 | F | SMED | 3,78 → 1,98 | 70 → 50 |

Los valores completos, incluidas las horas válidas y los recuentos de avisos, están en [operador-volumen.csv](operador-volumen.csv). En Mission1 SMED, los CSV publicados tienen 135 avisos y los Parquet guardados tienen 134. No es un error de este cálculo: una alarma se cortó una hora antes y ya se corrigió; los recuentos de averías y repeticiones no cambian. La explicación está en la [sección C de sensibilidad](sensibilidad.md#c-una-alarma-de-smed-cortada-con-información-posterior).

## Punto de equilibrio

El cociente es repeticiones evitadas / averías perdidas. El control aleatorio silencia el mismo número de notificaciones; su cociente usa las medias publicadas de repeticiones evitadas y averías perdidas.

| Misión | Memoria | Detector | Repeticiones evitadas (de avisadas) | Averías perdidas (de avisadas) | Repeticiones por avería perdida | Azar: evitadas / perdidas → cociente |
|---|---|---|---:|---:|---:|---:|
| Mission1 | A | GlobalSTD | 1/17 | 3/35 | 0,33 | 0,200 / 6,659 → 0,03 |
| Mission1 | A | SMED | 5/25 | 2/48 | 2,50 | 2,108 / 4,647 → 0,45 |
| Mission1 | F | GlobalSTD | 7/17 | 1/35 | 7,00 | 1,091 / 2,927 → 0,37 |
| Mission1 | F | SMED | 11/25 | 4/48 | 2,75 | 3,629 / 7,930 → 0,46 |
| Mission2 | A | GlobalSTD | 1/143 | 0/9 | — | 4,292 / 0,214 → 20,06 |
| Mission2 | A | SMED | 2/183 | 0/13 | — | 8,448 / 0,428 → 19,74 |
| Mission2 | F | GlobalSTD | 80/143 | 1/9 | 80,00 | 25,102 / 1,063 → 23,62 |
| Mission2 | F | SMED | 97/183 | 4/13 | 24,25 | 94,374 / 2,925 → 32,27 |

Si se pierden `k` averías y se evitan `r` repeticiones, el cociente `r/k` es el máximo precio tolerable: compensa solo si una avería vale menos de `r/k` repeticiones. Si `k = 0`, no se divide; se informa cuántas averías avisó el detector y el límite superior unilateral exacto al 95 % para la fracción de pérdidas.

Para A en Mission2, el límite es **28,3 % con GlobalSTD (0/9)** y **20,6 % con SMED (0/13)**. No significa que se haya perdido alguna; refleja lo que todavía permiten concluir esos pocos casos. El control aleatorio que calla lo mismo tiene medias, por ejemplo con SMED, de 8,448 repeticiones evitadas y 0,428 averías perdidas; su cociente de 19,74 es muy distinto del `0/13` observado por A, pero es una comparación descriptiva, no una garantía. No se propone un precio para una avería. La tabla con numeradores y medias está en [operador-punto-equilibrio.csv](operador-punto-equilibrio.csv).

## Techo por clase: solo Mission2

El control publicado `perfect_class` sabe una clase cuando termina su primer evento raro, aunque no haya recibido respuesta. El control estricto empieza con las clases del archivo previo y solo incorpora después las clases de raros ya terminados y las respuestas «normal» que llegaron a avisos emitidos. Si el aviso contiene clases no conocidas, o no hay anotación, se emite.

| Hueco / espera | Publicado: repeticiones evitadas | Estricto con archivo | Estricto sin archivo | Averías perdidas con archivo / sin archivo |
|---|---:|---:|---:|---:|
| 1 h / 1 h | 175/177 | 175/177 | 170/177 | 0/11 / 0/11 |
| 1 h / 6 h | 173/183 | 173/183 | 169/183 | 0/13 / 0/13 |
| 6 h / 1 h | 153/154 | 152/154 | 147/154 | 0/9 / 0/9 |
| 6 h / 6 h | 165/173 | 164/173 | 159/173 | 0/12 / 0/12 |

El código crea cada ventana con `prepare_window`, y evalúa con `Window.score` y `replay`; no modifica esas funciones. Mission2 tiene tres ventanas SMED de entrenamiento. En la pareja principal, coinciden las cifras estricta y publicada con archivo (173/183), y no se pierde ninguna de las 13 averías avisadas. Sin archivo obtuve **169/183**, no **155/183**; son 14 repeticiones evitadas más que la cifra indicada para comparar. No cambio la regla para forzar ese número: las decisiones y respuestas siguen el orden causal de `replay`. Los detalles de las cuatro parejas están en [operador-mission2-estricto.csv](operador-mission2-estricto.csv).

## Rachas de eventos

Los eventos raros se agrupan con otros raros de la misma clase; las averías, con otras averías de su clase. Una racha continúa si el inicio de un evento está a D días o menos del inicio anterior de esa clase. No se elige un D: se muestran 1, 3, 7 y 30 días.

| Misión | Días | Repeticiones avisadas: eventos → rachas | Averías avisadas: eventos → rachas |
|---|---:|---:|---:|
| Mission1 | 1 | 25 → 19 | 48 → 47 |
| Mission1 | 3 | 25 → 18 | 48 → 43 |
| Mission1 | 7 | 25 → 18 | 48 → 42 |
| Mission1 | 30 | 25 → 17 | 48 → 35 |
| Mission2 | 1 | 183 → 164 | 13 → 13 |
| Mission2 | 3 | 183 → 123 | 13 → 12 |
| Mission2 | 7 | 183 → 76 | 13 → 8 |
| Mission2 | 30 | 183 → 24 | 13 → 7 |

Los ocho recuentos coinciden con los indicados para comparar. La tabla reproducible está en [operador-rachas.csv](operador-rachas.csv).

No se calculan rachas evitadas por A o F, transferidas o elegidas: los resultados publicados no incluyen decisiones por evento, que hacen falta para exigir que se hayan callado todas las repeticiones de una racha. Un intervalo calculado tratando cada aviso de la misma racha como independiente cuenta varias veces un mismo episodio de comportamiento y queda artificialmente estrecho. Al contar rachas como unidades, el número efectivo de casos baja mucho —en Mission2, de 183 eventos a 76 rachas con D=7— y la incertidumbre real es mayor.

## Reproducción

Desde la raíz del repositorio, con los datos de entrenamiento disponibles localmente:

```powershell
uv run python docs/resultados/operador.py `
  --mission1-data C:\Users\vpach\Documents\ESA\data\mission1 `
  --mission2-data C:\Users\vpach\Documents\ESA\data\mission2 `
  --out-dir docs/resultados
```

El programa usa los CSV de resultados ya publicados y las etiquetas y alarmas SMED guardadas. No abre ningún fichero de `channels/`, no mide otra memoria y rechaza ventanas que sobrepasen el inicio del test.
