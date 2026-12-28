# ¿Cuánto más tarde ve el operador una avería?

**A veces la ve un día después.** En Mission1 con GlobalSTD, A calló el primer aviso de `id_56` y dejó pasar el siguiente 24 h después. Con SMED, A mantuvo la hora de las 46 averías que conservó, pero perdió otras dos. F retrasó `id_67` unas 5 h 32 min. En Mission2 ambas retrasaron la misma avería con GlobalSTD, `id_618`.

**Exploratorio, solo entrenamiento.** Comparamos la primera decisión visible con la primera del detector solo. Ambos esperan ya 6 h (hueco de 1 h). Cada avería cuenta en la ventana donde empieza y solo valen decisiones de esa ventana. Ninguna avería cruza un borde en estos datos. Los totales son las averías que avisó cada detector. Con solo 9 o 13 en Mission2, un cero dice poco.

## Averías que el operador sigue viendo a tiempo, ve tarde o deja de ver

A y F usan histórico, aprendizaje y contraste. En Mission2 son las transferidas. «1 día» es el enfriamiento tras emitir. Mediana y máximo solo entre las retrasadas, en horas y minutos redondeados. El guion indica que no hubo retrasos.

| Misión y detector | Política | Sin retraso | Tarde | Perdidas | Mediana / máximo |
|---|---|---:|---:|---:|---:|
| 1 · SMED | A | 46/48 | 0/48 | 2/48 | — |
| | F | 43/48 | 1/48 | 4/48 | 5:32 / 5:32 |
| | 1 día | 47/48 | 1/48 | 0/48 | 21:38 / 21:38 |
| 1 · GlobalSTD | A | 31/35 | 1/35 | 3/35 | 24:00 / 24:00 |
| | F | 34/35 | 0/35 | 1/35 | — |
| | 1 día | 20/35 | 6/35 | 9/35 | 24:51 / 28:25 |
| 2 · SMED | A | 13/13 | 0/13 | 0/13 | — |
| | F | 9/13 | 0/13 | 4/13 | — |
| | 1 día | 9/13 | 1/13 | 3/13 | 3:44 / 3:44 |
| 2 · GlobalSTD | A | 8/9 | 1/9 | 0/9 | 1:54 / 1:54 |
| | F | 7/9 | 1/9 | 1/9 | 1:54 / 1:54 |
| | 1 día | 5/9 | 0/9 | 4/9 | — |

**Frente al azar.** Callamos tantos avisos como cada memoria en cada ventana (semilla 0, 2.000 sorteos). En Mission1 con SMED, el azar retrasó 3.138/96.000 casos para A y 4.451/96.000 para F. Son las mismas 48 averías repetidas 2.000 veces. En Mission2 con GlobalSTD, A retrasó 1/9 y el azar 297/18.000. El [resumen](retraso-resumen.csv) da los tres recuentos y las duraciones de cada control. Un retraso bajo puede coexistir con muchas pérdidas.

## Repeticiones evitadas en Mission1 con SMED

| Clase | 4 | 6 | 14 | 16 | 22 | Total |
|---|---:|---:|---:|---:|---:|---:|
| A | 1/1 | 0/1 | 4/11 | 0/1 | 0/11 | 5/25 |
| F | 1/1 | 1/1 | 9/11 | 0/1 | 0/11 | 11/25 |
| 1 día | 0/1 | 0/1 | 0/11 | 0/1 | 2/11 | 2/25 |

La mayor parte de la mejora de A y F viene de la clase 14. Contamos eventos conocidos avisados que desaparecen por completo, excluidos los solapados con averías.

**Comprobación.** Coinciden los recuentos publicados disponibles. Para SMED en Mission1 usamos los [134 avisos corregidos](sensibilidad-corte.csv) por el [corte de septiembre de 2005](sensibilidad.md#c-una-alarma-de-smed-cortada-con-información-posterior). Esa tabla omite el enfriamiento y los silencios, que recontamos directamente (A 17/134, F 26/134, enfriamiento 35/134).

<details>
<summary>Cómo repetirlo con los Parquet corregidos (PowerShell)</summary>

Desde la raíz, con las dos carpetas de misión en `$data` y una carpeta de salida nueva fuera del repositorio en `$runs`. La opción `--configs` fija las memorias de Mission1 en ambas misiones. El programa las llama `transferred` incluso en Mission1.

```powershell
foreach ($m in 'mission1', 'mission2') {
    uv run python -m esa_audit.training --mission $m --data "$data/$m" --out "$runs/$m-A" --first-alerts --configs gap1h-wait6h-ref168h-t0.5-contrast
    uv run python -m esa_audit.training --mission $m --data "$data/$m" --out "$runs/$m-F" --first-alerts --configs gap1h-wait6h-ref168h-t1-contrast --focus
}
uv run python docs/resultados/first_alert.py --runs $runs --out docs/resultados
```

[Programa](first_alert.py) · [Resumen exacto](retraso-resumen.csv) · [Eventos](retraso-eventos.csv) · [Clases](retraso-clases.csv). En eventos, `baseline` y `visible` son horas UTC. Si se pierde la avería, `visible` y `delay` quedan vacíos. En el azar, `count` indica cuántas veces salió cada resultado para esa avería. Los sorteos individuales quedan junto a las decisiones fuera de Git.

</details>
