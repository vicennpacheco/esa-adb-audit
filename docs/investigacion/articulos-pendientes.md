# Lectura de artículos pendientes: Heydari (2026) y Brancato (2027)

Tarea #25. Fecha de revisión: 2026-12-27.

**Pregunta única para ambos artículos:** *¿mide cuántos avisos repetidos se evitan y cuántas averías se pierden cuando un sistema aprende de las respuestas del operador?*

---

## 1. Heydari, Mostafavi & Nyarko (2026)

- **Referencia:** V. Heydari, P. Mostafavi y K. Nyarko, *Workload-Constrained Cross-Mission Deployment of Spacecraft Telemetry Anomaly Alerting: Policy-Layer Feasibility Diagnostics and Limits*, *IEEE Access*, vol. 14, pp. 113378–113402, 2026 ([DOI](https://doi.org/10.1109/ACCESS.2026.3714708)).
- **Acceso al texto completo:** **Sí, leído completo** (25 páginas, versión oficial publicada de acceso abierto dorado bajo licencia CC BY 4.0, descarga legal directa desde IEEE Xplore, `arnumber=11613949`).

### Respuesta a la pregunta
**No.** El artículo no evalúa ningún sistema que aprenda de las respuestas del operador («esto es normal»), ni mide avisos repetidos evitados sobre eventos raros nominales ni averías perdidas por un filtro con retroalimentación humana.

### Citas literales que lo confirman
- **Resumen (p. 113378):** *"Direct source-threshold transfer, fixed early-window target commissioning, and a lightweight rolling label-free target-side adaptation procedure that updates robust normalization using only past target data are compared."*
- **Sección IV-D-1 (*R3 rolling*, p. 113384):** *"R3 rolling is included as a lightweight deployable mitigation procedure within the broader transfer study. It updates target-side robust normalization over time using only past target data. [...] No target labels, future target information, or detector retraining are used."*
- **Sección III-F (p. 113382) y Sección V-A/B (pp. 113384–113385):** *"An anomaly event is defined as a maximal contiguous interval of anomaly-labeled target time"* y *"Labels are resampled on the final grid using a logical OR (max) over each bin"*, trabajando sobre *"the anomaly/rare-event mix used in the main M1/M2 study"*. Es decir, **mezcla averías y eventos raros nominales en una sola etiqueta binaria**.
- **Sección VIII (*Limitations*, p. 113395):** deja explícitamente el uso de etiquetas en línea para trabajo futuro: *"Richer online calibration methods could also be studied under realistic commissioning constraints, including limited labels, delayed labels, and changing mission phases."*

### Datos usados
- **ESA-ADB Mission 1** (`84` meses, `7.364.161` muestras a `30 s`, `105` eventos contiguos) y **Mission 2** (`21` meses, `3.067.201` muestras a `18 s`, `280` eventos contiguos), restringidos a sus **`77` canales compartidos** (Sección V-A y Tabla 2, pp. 113384–113386).
- **ESA-ADB Mission 3** solo como diagnóstico auxiliar de desajuste de política sobre `48` canales compartidos (Apéndice D, pp. 113398–113399).

### ¿Se parece a lo nuestro?
- **Coincidencia parcial (solo en la capa de alertas):** agrupa excesos de umbral cercanos mediante un enfriamiento (`cooldown C = 10 min`), parte rachas largas con una duración máxima (`max-on M = 30 min`), impone un tope de ocupación (`Dmax = 0,05`, es decir, como mucho `5/100` de las muestras en alerta) y mide carga en avisos/hora junto a recall por evento (Sección III-C–F y Apéndice A, pp. 113381–113382 y 113395–113396). Eso recuerda a nuestros episodios con hueco y duración máxima.
- **Diferencia de fondo:** su objetivo es transferir umbrales entre misiones con un único detector fijo (*top-3 robust z-score*) sin etiquetas; no hay memoria por similitud, no hay operador simulado ni separación entre averías reales y raros conocidos.

### Leído vs. deducido
- **Leído directamente:** citas, definición de métodos (`R1 RAW`, `R2lf`, `R3 rolling` y oráculos `R1 MAPPED`, `R2 single`, `R2b`, `R2c` en Tabla 1, p. 113383), tabla de datos (Tabla 2, p. 113386) y resultados (Tabla 5, p. 113392).
- **Deducido:** que su capa de *eventization* (`C`, `M`) es análoga a nuestra agrupación de episodios, pero su experimento no evalúa el requisito R7 de ESA ni compite con nuestra pregunta principal.

---

## 2. Brancato, Lucchetti, Kimura, Omata, Giglio, Tsutsumi & Cadini (2027)

- **Referencia:** L. Brancato, A. Lucchetti, Y. Kimura, N. Omata, M. Giglio, S. Tsutsumi y F. Cadini, *Evaluating scalable similarity search and gaussian process regression for satellite telemetry anomaly detection on the ESA-ADB benchmark*, *Aerospace Science and Technology*, vol. 180, 113957, 22 págs., 2027 (disponible en línea desde oct 2026) ([DOI](https://doi.org/10.1016/j.ast.2026.113957)).
- **Acceso al texto completo:** **No se pudo descargar ni leer el PDF completo.**

### Qué fuentes legales comprobamos y por qué se bloqueó el acceso
Comprobamos en [OpenAlex](https://api.openalex.org/works/https://doi.org/10.1016/j.ast.2026.113957), [Crossref](https://api.crossref.org/works/10.1016/j.ast.2026.113957), [Unpaywall](https://unpaywall.org/), [OpenAIRE](https://api.openaire.eu/search/publications?doi=10.1016/j.ast.2026.113957&format=json), [Semantic Scholar](https://www.semanticscholar.org/paper/429eae56e66768b6aa42d305a9aea810634cabe5) y el endpoint OAI-PMH de [Re.Public@Polimi](https://re.public.polimi.it/oai/request?verb=GetRecord&identifier=oai:re.public.polimi.it:11311/1329914&metadataPrefix=oai_dc) que el artículo **es legalmente de acceso abierto híbrido (licencia CC BY 4.0)** y tiene dos ubicaciones legales con PDF:
1. **Editor (ScienceDirect):** `https://www.sciencedirect.com/science/article/pii/S1270963826023333/pdf` → devolvió `HTTP 403 Forbidden` detrás de Cloudflare.
2. **Repositorio institucional del Politecnico di Milano ([Re.Public@Polimi](https://hdl.handle.net/11311/1329914)):** `https://re.public.polimi.it/bitstream/11311/1329914/1/1-s2.0-S1270963826023333-main%20%281%29.pdf` → devolvió `HTTP 403 Forbidden` con reto antibot de Cloudflare (`cf-mitigated: challenge`).

Tampoco aparece ningún preprint en [arXiv](https://arxiv.org/) (`0` resultados por título/autores). Siguiendo las reglas (sin sitios piratas y sin sortear retos antibot), nos detuvimos aquí.

### Respuesta a la pregunta
**Pendiente (no confirmable sin texto completo).** No deducimos la respuesta a partir del resumen.

### Qué sí se pudo leer en fuentes abiertas complementarias (no sustituye al PDF)
- **Metadatos OAI-PMH de Re.Public@Polimi:** confirman título, autores, 22 páginas, licencia abierta y resumen (que habla de ESA-ADB Mission 1, SMED y Q-GPR).
- **Repositorio oficial de código ([`Alessandro-Lucchetti/esa-adb-benchmarking`](https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking)):** su `README.md` y [`reproduce/paper_values.csv`](https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking/blob/main/reproduce/paper_values.csv) listan `434` valores reproducidos (Tablas 2, 5–8, 10–14 y secciones 2.2.2 y 4.3.1), todos sobre **ESA-ADB Mission 1** (*light* y *full*), con las métricas estándar de ESA-ADB sobre todos los eventos (`all_events`) y recall por arquetipo morfológico (`A1–A8`). Ninguna fila de `paper_values.csv` corresponde a feedback del operador ni a supresión de raros repetidos. Sin embargo, el código de Q-GPR no está en el repositorio (por política de seguridad de JAXA) y el repositorio no sustituye a leer las `22` páginas del artículo.

### Leído vs. deducido y cómo cerrar la tarea #25
- **Leído directamente:** solo metadatos/resumen (OAI-PMH de Polimi) y el código/tablas de reproducción del repositorio de GitHub. **No** el artículo completo.
- **Deducido:** nada respecto a la pregunta principal del encargo.
- **Siguiente paso para el usuario:** dado que el PDF de Brancato (2027) es legalmente abierto (CC BY 4.0), basta abrir [ScienceDirect](https://doi.org/10.1016/j.ast.2026.113957) o [Re.Public@Polimi](https://hdl.handle.net/11311/1329914) en un navegador normal, completar el reto de Cloudflare y comprobar si el texto contiene alguna sección sobre aprendizaje con respuestas del operador. Con Heydari (2026) ya descartado a texto completo, **solo queda leer Brancato (2027)** para cerrar la issue #25.
