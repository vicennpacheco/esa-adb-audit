# Inventario de la muestra Kelmarsh 2020

Fecha: 2026-12-28 · Tipo de resultado: muestra real, una sola finca y un año

## Procedencia y método

Se descargó únicamente `Kelmarsh_SCADA_2020_3086.zip` del registro Zenodo de [Kelmarsh wind farm data](https://doi.org/10.5281/zenodo.16807551): 473.677.799 bytes; MD5 oficial y calculado `e189e02da98f32e74acc72e8559ef0db`. Se comprobó el hash antes de abrir el ZIP. No se descargaron otros años ni Penmanshiel; no se abrió ningún pickle ni se guardaron datos en Git. El programa de inventario verifica el mismo hash y solo lee miembros CSV.

Comando reproducible, con la ruta autorizada:

```powershell
uv run --no-sync python docs\investigacion\kelmarsh_2020_inventario.py C:\Users\vpach\Documents\ESA\data\kelmarsh\Kelmarsh_SCADA_2020_3086.zip
```

La salida JSON incluye los recuentos completos por categoría, código y turbina; así como las reglas, duraciones, huecos, solapes, centinelas y AUC descritos aquí. No depende de paquetes añadidos.

## Archivos y columnas

El ZIP contiene seis `Status_*.csv` y seis `Turbine_Data_*.csv`. Cada `Status_*.csv` declara UTC y cubre del 2020-01-01 al 2021-01-01. Sus nueve columnas son:

`Timestamp start`, `Timestamp end`, `Duration`, `Status`, `Code`, `Message`, `Comment`, `Service contract category`, `IEC category`.

`-` en `Timestamp end` marca una fila sin intervalo fechado. De 57.515 filas de estado, 8.094 tienen inicio y fin. Las duraciones de las 8.094 filas coinciden con `Timestamp end - Timestamp start` (0 discrepancias). Un valor vacío de `IEC category` se conserva como categoría vacía, no se completa por inferencia.

| Categoría IEC | Filas de estado | Intervalos fechados | T1 | T2 | T3 | T4 | T5 | T6 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| (vacía) | 326 | 324 | 63 | 52 | 61 | 60 | 42 | 46 |
| `Forced outage` | 167 | 167 | 30 | 34 | 16 | 31 | 19 | 37 |
| `Full Performance` | 34.746 | 478 | 75 | 141 | 66 | 73 | 68 | 55 |
| `Out of Electrical Specification` | 43 | 43 | 8 | 7 | 8 | 7 | 7 | 6 |
| `Out of Environmental Specification` | 12.906 | 6.458 | 941 | 805 | 1.253 | 923 | 1.046 | 1.490 |
| `Requested Shutdown` | 20 | 20 | 3 | 3 | 4 | 3 | 4 | 3 |
| `Scheduled Maintenance` | 70 | 70 | 18 | 8 | 15 | 10 | 7 | 12 |
| `Technical Standby` | 9.237 | 534 | 80 | 82 | 89 | 122 | 85 | 76 |
| **Total de intervalos fechados** | **57.515** | **8.094** | **1.218** | **1.132** | **1.512** | **1.229** | **1.278** | **1.725** |

Los tres códigos más frecuentes por categoría son `6052` (304), `6410` (82) y `6054` (31) en `Full Performance`; `10` (5.998), `65` (447) y `6540` (10) en `Out of Environmental Specification`; `710` (298), `6200` (89) y `1555` (84) en `Technical Standby`. La matriz íntegra por código y turbina la imprime el programa.

## Recuento de episodios y códigos

Regla fija para comprobar las dos cifras anotadas: tomar filas con inicio y fin; por turbina, reunir intervalos de la misma clase si el siguiente inicio está como máximo a una hora del fin acumulado; extender el fin al máximo. No se separa por código al reunirlos. Se usa la categoría IEC, no el campo `Status`:

- **Avería:** `Forced outage`, cualquier valor de `Status`.
- **Parada normal candidata:** `Scheduled Maintenance`, `Requested Shutdown` u `Out of Electrical Specification`.
- **No clasificado:** el resto, incluida `Technical Standby` y la categoría vacía.

Así salen **66 averías** (T1–T6: 11, 12, 10, 11, 9, 13) y **98 paradas normales candidatas** (19, 14, 19, 14, 15, 17). Se agrupan 167 filas de avería y 133 de las tres categorías normales. No se afirma que cualquier código de esas categorías sea normal en toda circunstancia.

El código de cada episodio es la unión de los códigos de sus filas fuente. Un episodio puede llevar más de un código, por eso las cuentas por código no se suman para obtener el total de episodios.

| Clase | Categoría IEC | Código | T1 | T2 | T3 | T4 | T5 | T6 | Episodios con el código |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Avería | Forced outage | 2550 | 2 | 1 | 1 | 1 | 0 | 3 | 8 |
| Avería | Forced outage | 2650 | 2 | 1 | 0 | 0 | 0 | 2 | 5 |
| Avería | Forced outage | 2655 | 2 | 1 | 0 | 0 | 0 | 2 | 5 |
| Avería | Forced outage | 3000 | 2 | 3 | 4 | 2 | 3 | 3 | 17 |
| Avería | Forced outage | 3110 | 0 | 0 | 1 | 1 | 0 | 0 | 2 |
| Avería | Forced outage | 3585 | 1 | 1 | 1 | 1 | 1 | 1 | 6 |
| Avería | Forced outage | 4500 | 0 | 1 | 0 | 0 | 0 | 0 | 1 |
| Avería | Forced outage | 4510 | 3 | 4 | 0 | 7 | 2 | 2 | 18 |
| Avería | Forced outage | 4520 | 0 | 2 | 2 | 3 | 0 | 3 | 10 |
| Avería | Forced outage | 4530 | 0 | 1 | 0 | 0 | 0 | 1 | 2 |
| Avería | Forced outage | 4540 | 4 | 3 | 2 | 6 | 4 | 2 | 21 |
| Avería | Forced outage | 5510 | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Avería | Forced outage | 6120 | 1 | 0 | 0 | 0 | 0 | 1 | 2 |
| Avería | Forced outage | 6300 | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Avería | Forced outage | 657 | 0 | 0 | 1 | 0 | 0 | 0 | 1 |
| Avería | Forced outage | 681 | 1 | 1 | 0 | 0 | 1 | 1 | 4 |
| Avería | Forced outage | 682 | 1 | 1 | 1 | 0 | 1 | 1 | 5 |
| Avería | Forced outage | 683 | 1 | 1 | 0 | 0 | 1 | 1 | 4 |
| Avería | Forced outage | 725 | 0 | 1 | 0 | 0 | 0 | 0 | 1 |
| Normal candidata | Out of Electrical Specification | 3500 | 6 | 5 | 6 | 5 | 5 | 5 | 32 |
| Normal candidata | Out of Electrical Specification | 3532 | 0 | 0 | 0 | 0 | 0 | 1 | 1 |
| Normal candidata | Requested Shutdown | 8000 | 3 | 3 | 4 | 3 | 4 | 3 | 20 |
| Normal candidata | Scheduled Maintenance | 20 | 7 | 5 | 8 | 5 | 5 | 8 | 38 |
| Normal candidata | Scheduled Maintenance | 210 | 1 | 1 | 2 | 0 | 0 | 0 | 4 |
| Normal candidata | Scheduled Maintenance | 25 | 3 | 1 | 1 | 1 | 1 | 2 | 9 |

Duración del episodio agrupado, en horas decimales (mínimo, mediana, máximo): averías **0,0025 / 1,5404 / 51,4858**; normales candidatas **0,0292 / 0,8669 / 46,65**. Cada episodio de avería reúne 1–9 filas (mediana 2); cada normal, 1–5 (mediana 1). Entre episodios distintos, el menor hueco es 1,0675 h en averías y 1,8428 h en normales: ninguno quedó sin agrupar por un hueco de una hora o menos.

Se cuentan **10 pares** de episodios de clases opuestas que se solapan en la misma turbina, considerando los extremos incluidos. Se informan ambos; en una futura evaluación una coincidencia con avería debe prevalecer y no se puede silenciar como normal. Los seis SCADA tienen 52.704 muestras cada uno, a intervalos exactos de 10 minutos: 0 saltos distintos de 10 minutos en 316.224 muestras.

En los campos SCADA hay 6.744.451 celdas literales `NaN`. El centinela `-15` aparece 7 veces: 2 en `Wind speed Sensor 2 (m/s)`, 2 en su máximo y 3 en su mínimo. No aparece `-273.2` ni `-273,2`. Son recuentos de valores exactos, no imputaciones.

## Comprobación del AUC de viento

**Definición reproducible:** una observación por episodio agrupado; etiqueta positiva `Forced outage`; puntuación = media de las seis muestras de `Wind speed Sensor 2 (m/s)` en `[inicio − 60 min, inicio)`. Se excluye un episodio si no tiene las seis muestras finitas. AUC estándar por rangos, con empates promediados. Se incluyen los pares de clases opuestas que se solapan; no se usa potencia, estado ni código como predictor.

Resultado: **AUC = 0,7368216300**; puntuable **53/66 averías** y **97/98 normales**. Faltan las ventanas de 13 averías y una normal. Se reproduce el orden de magnitud de la cifra anotada `0,735`, pero no exactamente: bajo esta regla el redondeo a tres decimales es `0,737`. La regla original no se conservó; otra señal de viento, ventana, agregación, tratamiento de ventanas incompletas o regla de agrupación puede explicar la diferencia. No se modifica ninguna regla para forzar `0,735`.

**Corrección (28-12-2026).** La hora de cada muestra SCADA marca el **inicio** de su tramo de 10 minutos. Se comprobó con 27 paradas de más de 30 minutos y más de 800 kW antes: la muestra que contiene la parada ya tiene menos potencia, y tanto menos cuanto antes empieza la parada dentro del tramo. Por eso la ventana de arriba puede incluir minutos posteriores al inicio. Con las seis muestras que **terminan** antes de la parada, el AUC es **0,7383777475**, también con 53/66 y 97/98. El programa imprime las dos (`wind_auc` y `wind_auc_only_before`).

Esta AUC es solo un control descriptivo de la muestra 2020, no demuestra que un detector o una memoria funcionen. No se ejecutó ninguno.
