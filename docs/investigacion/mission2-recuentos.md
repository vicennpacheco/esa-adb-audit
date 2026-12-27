# Por qué nuestros recuentos de Mission2 no coinciden con la tabla 22

Tarea #29. Comprobado el 2026-12-27 solo con las etiquetas de Mission2 (`labels.csv`, `anomaly_types.csv`, `channels.csv`, sin telemetría ni detectores), el código oficial de ESA-ADB ([`kplabs-pl/ESA-ADB`](https://github.com/kplabs-pl/ESA-ADB/tree/c0b6b7273e3700c22a2fc02187bf2ae293e7027d), commit `c0b6b72`), los registros de Zenodo y las tres versiones del artículo.

## Respuesta corta

**Nuestros recuentos (`6` averías y `356` raros en *full*; `1` avería y `349` raros en *light*) son los correctos del test real (`> 2001-10-01`) y son los mismos que usó el benchmark oficial al evaluar los detectores.**

La discrepancia está solo en la columna **Test** de la tabla 22 del artículo (`9 / 352` en *full* y `4 / 345` en *light*). Una sola hipótesis reproduce **exactamente** los cuatro números y los **16 de 16** estadísticos de esa columna: contar el test con la ventana **`(2001-01-10, 2003-01-07]`** en lugar de `(2001-10-01, 2003-07-01]`, es decir, con **el día y el mes intercambiados** (`01-10-2001` → 10 de enero de 2001 y `01-07-2003` → 7 de enero de 2003).

---

## 1. Dónde está la tabla 22 y qué dicen el código y Zenodo

- **Versiones del artículo:**
  - En [**arXiv:2406.17826 v1**](https://arxiv.org/abs/2406.17826v1) (25 jun 2024) y [**v2**](https://arxiv.org/abs/2406.17826v2) (17 ago 2025), esta tabla es la **Supplementary Table 12** (p. 84).
  - En la versión publicada en **DMLR 2026** ([`v03-23.pdf`, p. 72](https://data.mlr.press/assets/pdf/v03-23.pdf#page=72)), pasa a llamarse **Table 22**.
  - Las tres versiones dan exactamente las mismas cifras en esa tabla (`9 / 352` en *full* y `4 / 345` en *light*).
- **Código oficial ([`kplabs-pl/ESA-ADB`](https://github.com/kplabs-pl/ESA-ADB/tree/c0b6b7273e3700c22a2fc02187bf2ae293e7027d)):**
  - [`Mission2_semiunsupervised_prep_from_raw.py#L29-L30`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission2_semiunsupervised_prep_from_raw.py#L29-L30) y [`L114-L119`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/notebooks/data-prep/Mission2_semiunsupervised_prep_from_raw.py#L114-L119) cortan el test con `"2001-10-01"` (formato ISO `AAAA-MM-DD`, sin ambigüedad) y `param_df.index > parse_date("2001-10-01")`.
  - [`mission2_experiments.py#L23-L24`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/mission2_experiments.py#L23-L24) usa exactamente los mismos `47` canales *target* y `11` canales *light* (`channel_18` a `channel_28`) que [`src/esa_audit/manifest.py`](../../src/esa_audit/manifest.py).
  - [`timeeval/core/experiments.py#L368-L369`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/core/experiments.py#L368-L369) y [`timeeval/metrics/ESA_ADB_metrics.py#L81`](https://github.com/kplabs-pl/ESA-ADB/blob/c0b6b7273e3700c22a2fc02187bf2ae293e7027d/timeeval/metrics/ESA_ADB_metrics.py#L81) filtran `labels.csv` al rango del test y cuentan por `ID` único. El script que generó las tablas 21 y 22 no está publicado en el repositorio.
- **Versiones en Zenodo** (consultadas por API, sin descargar ZIPs):
  - **v1** ([zenodo.12528696](https://zenodo.org/records/12528696), 25 jun 2024, `version: 1.0`): `ESA-Mission2.zip` pesa `4.098.539.912` bytes (`md5:0b7505b7f0731ca037ee889ca2a520ce`).
  - **v2** ([zenodo.15237121](https://zenodo.org/records/15237121), 17 abr 2025, campo `version` vacío): `ESA-Mission2.zip` pesa `4.098.539.932` bytes (+20 bytes, `md5:bfc72012691427d9327eb41f726ce45e`).
  - Ninguno de los dos registros incluye notas de cambios (`notes` está vacío en ambos).

---

## 2. Hipótesis probadas sobre las etiquetas de Mission2

Con las etiquetas locales de Zenodo v2 (`11.167` filas en `M2_labels.csv`, `644` eventos en `M2_anomaly_types.csv`: `31` `Anomaly` y `613` `Rare Event`), probamos siete hipótesis:

| Hipótesis | Resultado | Evidencia |
|---|---|---|
| 1. Cambio de etiquetas entre Zenodo v1 y v2 | **Descartada** | En arXiv v1 (anterior a Zenodo v2), la Tabla 1 ya declara `31` averías y `613` raros (`644` en total) y la Supp. Table 9 ya usa denominadores `6` y `1` en los recalls. Además, nuestras etiquetas v2 reproducen **128/128** celdas de Fases 1–4 de la tabla 22. |
| 2. Eventos que cruzan `2001-10-01` | **Descartada** | `0` eventos cruzan `2001-10-01` (el último antes acaba el `2001-09-29 04:21:06` y el primero después empieza el `2001-10-02 19:10:19`). En cambio, `id_154` sí cruza `2001-07-01` y aparece en Phase 4 Train y Phase 4 Val en la tabla 22, lo que prueba que la tabla usa regla de solape (`EndTime > inicio` y `StartTime <= fin`). |
| 3. Recorte o unión de eventos solapados | **Descartada** | En el test real hay `9` pares de eventos solapados en el tiempo global y solo `1` par (`id_312` y `id_313`, ambos raros de `class_4`) en los mismos canales. Unir eventos nunca aumenta las averías de `6` a `9` ni de `1` a `4`. |
| 4. Filtrado distinto de canales | **Descartada** | Las `11.167` filas de `M2_labels.csv` pertenecen todas a los `47` canales con `Target == YES` (`0` en `Target == NO`). Los canales *light* (`18–28`) y *full* (`47`) son idénticos a `mission2_experiments.py`. |
| 5. Reclasificación de categorías por clase | **Descartada** | En Mission2 hay `0` clases compartidas entre `Anomaly` y `Rare Event`. Reclasificar dentro del test real tampoco reduciría el total (`362 → 361`, `350 → 349`), ni crearía `1` evento univariante en *light*, ni añadiría `2` clases nuevas. |
| 6. Varios IDs en el mismo segmento (como la [issue #10](https://github.com/kplabs-pl/ESA-ADB/issues/10) en Mission1) | **Descartada** | En el test de Mission2 hay `0` segmentos `(Channel, StartTime, EndTime)` compartidos por más de un ID. |
| 7. **Ventana invertida `(2001-01-10, 2003-01-07]`** | **Reproduce 16/16** | Con la misma regla de solape de Fases 1–4, reproduce exactamente **`9` / `352`** (*full*), **`4` / `345`** (*light*) y todos los demás estadísticos de la tabla 22 (univariantes, globales, clases distintas). |

---

## 3. Comparación exacta con la tabla 22 y pruebas independientes

### A. Todos los estadísticos de la tabla 22 (144/144 celdas)

Con la regla de solape (`EndTime > inicio` y `StartTime <= fin`), las ocho columnas de entrenamiento y validación (Fases 1–4, *light* y *full*) coinciden en **128/128** enteros con la tabla 22. Para la columna **Test**, la ventana real (`> 2001-10-01`) difiere, mientras que `(2001-01-10, 2003-01-07]` coincide en **16/16** enteros:

| Estadístico (Test) | Nuestro test real (`> 2001-10-01`) | Tabla 22 (DMLR p. 72) | Ventana `(2001-01-10, 2003-01-07]` |
|---|---:|---:|---:|
| *Full* — Eventos totales | 362 | **361** | **361** |
| *Full* — Averías (`Anomaly`) | 6 | **9** | **9** |
| *Full* — Raros (`Rare Event`) | 356 | **352** | **352** |
| *Full* — Univ. / Multi. | 4 / 358 | **4 / 357** | **4 / 357** |
| *Full* — Global / Local | 343 / 19 | **340 / 21** | **340 / 21** |
| *Full* — Clases distintas | 24 | **26** | **26** |
| *Light* — Eventos totales | 350 | **349** | **349** |
| *Light* — Averías (`Anomaly`) | 1 | **4** | **4** |
| *Light* — Raros (`Rare Event`) | 349 | **345** | **345** |
| *Light* — Univ. / Multi. | 0 / 350 | **1 / 348** | **1 / 348** |
| *Light* — Global / Local | 338 / 12 | **333 / 16** | **333 / 16** |
| *Light* — Clases distintas | 20 | **22** | **22** |

Al desplazar la ventana de `(2001-10-01, 2003-07-01]` a `(2001-01-10, 2003-01-07]`:
- En *full* entran `4` averías del entrenamiento (`id_558`, `id_637`, `id_602`, `id_603`) y `79` raros, y salen `1` avería del test real (`id_622`) y `83` raros → `+3` averías (`6 → 9`) y `-4` raros (`356 → 352`).
- En *light* entran `3` averías (`id_558`, `id_602` y la única univariante de *light*, `id_603`) y `77` raros, y salen `0` averías y `81` raros → `+3` averías (`1 → 4`) y `-4` raros (`349 → 345`).

*(Nota: otras `10` ventanas vecinas entre `2001-01-11..20` y `2003-01-08..09` producen los mismos `16` enteros por huecos entre eventos, pero `(2001-01-10, 2003-01-07]` es la única pareja que corresponde a intercambiar día y mes en `01-10-2001` y `01-07-2003`.)*

### B. Contradicciones internas con la tabla 1 del propio artículo

La tabla 22 contradice a la [Tabla 1 (DMLR p. 6)](https://data.mlr.press/assets/pdf/v03-23.pdf#page=6) del mismo artículo en tres cifras independientes:
- **Averías:** Phase 4 Train + Val + Test suman `25 + 0 + 9 = 34`, pero Mission2 solo tiene **`31`** averías en total (`34 / 31 = 109,7 %`).
- **Puntos de datos (*full*):** `338.658.318 + 56.746.734 + 444.603.954 = 840.009.006`, frente a `776.734.364` en toda la misión (`840.009.006 / 776.734.364 = 108,1 %`). Solo la columna Test supone el `57,2 %` (`444.603.954 / 776.734.364`), no la mitad (`50,0 %`, `638 / 1.277` días).
- **Telecomandos:** `815.370 + 130.968 + 1.077.677 = 2.024.015`, frente a `1.918.002` en toda la misión (`2.024.015 / 1.918.002 = 105,5 %`). Solo Test supone el `56,2 %` (`1.077.677 / 1.918.002`).
- **Duración implícita:** `(2001-01-10, 2003-01-07]` dura `727 / 1.277` días (`56,9 %`, casi `24` meses), en línea con las dos proporciones anteriores de la columna Test (`444,6 M / 776,7 M` puntos y `1,078 M / 1,918 M` telecomandos).

### C. Los experimentos del artículo sí usaron `6 / 356` y `1 / 349`

Aunque el texto de DMLR (sección 3.5 p. 14 y apéndice D.4 p. 65) cita «9» y «4» anomalías copiándolos de la tabla 22, las métricas publicadas demuestran que el evaluador corrió sobre el test real (`> 2001-10-01`):
- [**Tabla 19 (DMLR p. 67)**](https://data.mlr.press/assets/pdf/v03-23.pdf#page=67) (*Mission2 full*, solo anomalías): los `10` algoritmos tienen recalls exactos con denominador `6` (`1/6 = 0,167` en Global STD5, `3/6 = 0,500` en Windowed iForest, `4/6 = 0,667` en cinco métodos, `5/6 = 0,833` en DC-VAE STD3, `6/6 = 1,000` en Telemanom). Los valores `0,167`, `0,500` y `0,833` son **matemáticamente imposibles con denominador `9`**. Además, `ADTQC After ratio` de DC-VAE STD3 es `0,600 = 3/5` (exacto para `5` detectadas) y `Subsystem-aware recall` toma valores `1/6`, `2/6`, `3/6`, `5/6`, `6/6`.
- [**Tabla 19 (DMLR p. 67)**](https://data.mlr.press/assets/pdf/v03-23.pdf#page=67) (*Mission2 light*, solo anomalías): los `11` algoritmos obtienen recall `0,000` (`0/1`) o `1,000` (`1/1`), nunca cuartos (`0,250`, `0,500`, `0,750`), y `Channel-aware recall` vale `0,667 = 2/3` o `1,000 = 3/3`, coincidiendo con los `3` canales *light* (`channel_18`, `channel_19`, `channel_20`) de la única avería del test real (`id_631`). La [Fig. 25 (p. 65)](https://data.mlr.press/assets/pdf/v03-23.pdf#page=65) confirma que `Telemanom-ESA-Pruned-Light` falló `id_631`, y su recall en la tabla 19 es `0,000`.
- [**Tabla 4 (DMLR p. 13)**](https://data.mlr.press/assets/pdf/v03-23.pdf#page=13) (todos los eventos): en *light*, `Telemanom-ESA-Pruned` logra recall `0,540 = 189/350` exacto (imposible con `349`: `188/349 = 0,539`, `189/349 = 0,542`); en *full*, `Windowed iForest` logra `0,746 = 270/362` (imposible con `361`: `269/361 = 0,745`, `270/361 = 0,748`).

---

## 4. Script corto para reproducir la comprobación

```python
import pandas as pd

base = "data/labels"  # ruta local a M2_labels.csv y M2_anomaly_types.csv
labels = pd.read_csv(f"{base}/M2_labels.csv")
types = pd.read_csv(f"{base}/M2_anomaly_types.csv")
labels["Start"] = pd.to_datetime(labels["StartTime"], format="mixed", utc=True).dt.tz_localize(None)
labels["End"] = pd.to_datetime(labels["EndTime"], format="mixed", utc=True).dt.tz_localize(None)
light_ch = {f"channel_{n}" for n in range(18, 29)}

for label, t0, t1 in [("Test real", "2001-10-01", "2003-07-01"), ("Invertido (Tabla 22)", "2001-01-10", "2003-01-07")]:
    m = (labels["End"] > pd.Timestamp(t0)) & (labels["Start"] <= pd.Timestamp(t1))
    for sub, df in [("full", labels[m]), ("light", labels[m & labels["Channel"].isin(light_ch)])]:
        t = types[types["ID"].isin(df["ID"].unique())]
        a, r = (t["Category"] == "Anomaly").sum(), (t["Category"] == "Rare Event").sum()
        u, g = (t["Dimensionality"] == "Univariate").sum(), (t["Locality"] == "Global").sum()
        print(f"{label:20s} {sub:5s}: tot={len(t)} anom={a} rare={r} U/M={u}/{len(t)-u} G/L={g}/{len(t)-g} cls={t['Class'].nunique()}")
```

---

## 5. Lo leído y comprobado frente a lo deducido

- **Leído y comprobado:** todas las cifras de DMLR 2026 (Tablas 1, 4, 19, 22 y Fig. 25), arXiv v1/v2 (Tablas 1–2 y Supp. Tables 9 y 12), metadatos de Zenodo v1/v2, código de `kplabs-pl/ESA-ADB`, descarte de las seis hipótesis alternativas y reproducción exacta de las `144/144` celdas de la tabla 22 usando `(2001-01-10, 2003-01-07]` para el test.
- **Deducido (no verificable sin el script privado que generó la tabla 22):** que la causa concreta en el código de los autores fue escribir las fechas del test en formato europeo `01-10-2001` y `01-07-2003` y pasarlas a `dateutil.parser.parse` o `pd.to_datetime` sin `dayfirst=True` (en Mission1, `01-01-2007` y `01-01-2014` son simétricas y ese fallo no se nota).

**Decisión para ESA-ADB Audit:** mantener nuestros recuentos (`6/356` en *full* y `1/349` en *light*) sin cambiar `src/esa_audit/manifest.py`.

### Pregunta a los autores

Enviada el 27-12-2026, con permiso del usuario: <https://github.com/kplabs-pl/ESA-ADB/issues/43>. Está pendiente de respuesta. Este fue el borrador:

> Subject: Possible date-format swap in Table 22 (Mission2 Test statistics) of ESA-ADB (DMLR 2026)
>
> Dear ESA-ADB authors, while auditing Mission2 event counts against Table 22 (Supplementary Table 12 on arXiv), we noticed that the real test split (`> 2001-10-01`) yields 6 anomalies / 356 rare events (full) and 1 / 349 (light), which also match the exact recall denominators in Table 19 (`1/6 = 0.167`, `5/6 = 0.833`; `0/1` and `1/1` in light) and Table 4 (`189/350 = 0.540`, `270/362 = 0.746`). In contrast, Table 22 reports 9 / 352 and 4 / 345, and sums to 34 anomalies (vs. 31 in Table 1) and 840M points (vs. 777M). Filtering `labels.csv` with swapped day/month dates `(2001-01-10, 2003-01-07]` instead of `(2001-10-01, 2003-07-01]` reproduces all 16/16 Test statistics in Table 22 exactly. Could you confirm whether Table 22 was affected by a `DD-MM-YYYY` / `MM-DD-YYYY` date swap while the benchmark runs used the intended `> 2001-10-01` split?
