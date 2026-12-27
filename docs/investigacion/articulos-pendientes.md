# Lectura de artículos: Heydari (2026) y Brancato (2027)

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
- **Acceso al texto completo:** **Sí** (22 páginas, versión publicada, licencia CC BY 4.0). Los servidores bloqueaban la descarga automática, así que el PDF lo bajó el usuario con el navegador.

### Respuesta a la pregunta
**No.** Propone y evalúa dos detectores. No hay memoria, ni respuestas del operador, ni medida de avisos repetidos evitados.

Además de leer las secciones de método, resultados y conclusiones, se buscaron en todo el texto las palabras *operator*, *feedback*, *dismiss*, *suppress*, *repeat* y *recurr*: ninguna aparición trata de aprender de las respuestas del operador.

### Citas literales que lo confirman
- **Sección 2.2 (p. 4):** *"We [...] include nominal rare events in our definition of non-nominal and treat them as detection targets throughout the paper"*. Avisar de un evento raro normal cuenta como acierto, justo lo contrario de lo que medimos nosotros.
- **Sección 5 (p. 21):** *"no telemetry-only method reliably separates faults from rare nominal events"* y *"in real operations distinguishing faults from planned rare behavior is important"*. Lo dejan como limitación.
- **Sección 4.3.2 (p. 15):** *"re-baselining after a detected shift is confirmed by an operator rather than applied automatically"*. Es la única intervención del operador que mencionan. No se evalúa.
- **Sección 5 (p. 21):** citan *"transfer or continual learning methods"* como trabajo futuro.

### Qué nos aporta
- **Justifica nuestra pregunta:** un artículo de 2027 sobre los mismos datos reconoce el problema de separar averías de raros normales y no lo resuelve.
- **Un aviso para nuestra memoria:** creen que separar averías de raros con solo la telemetría exigirá también los registros de telecomandos. Nuestra memoria no intenta separarlos por sí sola, porque parte de la respuesta del operador, pero dos eventos con la misma forma y distinta causa la pueden engañar. Por eso se mide cuántas averías se pierden.
- **Arquetipos sin forma visible (A3 a A7):** suman `1026 / 3586` ventanas (`28,6 %`) de Mission1. Ahí un descriptor basado en valores tiene poca información. Es una posible explicación de fallos, no una regla para excluir eventos.
- **SMED:** confirma los parámetros que usamos (`W_R = 750`, `W_Q = 100`, `L_W = 5`, `p = 0,001`), fijados por los autores antes de mirar el test.

### Límite de esta lectura
Los dos artículos de esta página no hacen lo que proponemos. Eso no demuestra que nadie lo haya hecho: el resto de la búsqueda está en [trabajos-previos.md](trabajos-previos.md).
