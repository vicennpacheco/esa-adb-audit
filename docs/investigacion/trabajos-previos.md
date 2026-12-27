# Revisión de trabajos previos: supresión de avisos repetidos con feedback del operador

**Pregunta:** ¿ha publicado alguien una evaluación **cuantitativa** de un detector o filtro de alarmas que aprenda del feedback del operador («esto es normal») y deje de repetir avisos para eventos raros nominales similares, en el ESA Anomaly Dataset (ESA-ADB) o en otra telemetría espacial?

**Metodología:** Revisamos publicaciones hasta diciembre de 2026 (incluidas 77 citas indexadas en OpenAlex a ESA-ADB). Solo citamos fuentes abiertas directamente; separamos lo leído en la fuente de lo que inferimos, e indicamos cuándo solo pudimos leer el resumen.

---

## 1. ESA-ADB, sus citas (2025–2026) y el reto de Kaggle

- **Kotowski et al. (2026)**, *European Space Agency Dataset and Benchmark for Real-World Anomaly Detection in Spacecraft Time Series*, DMLR 2026 ([PDF](https://data.mlr.press/assets/pdf/v03-23.pdf); [arXiv:2406.17826](https://arxiv.org/abs/2406.17826); [GitHub](https://github.com/kplabs-pl/ESA-ADB)). *Texto completo leído.*
  - **Fuente:** Presenta ESA-AD (Missions 1–3; 1.430 eventos, 716 raros nominales) y 8 detectores base. La tabla 2 define el requisito **R7** (aprender en test del feedback humano para dejar de avisar sobre raros nominales conocidos) y el apéndice **C.2.5** propone no penalizar la primera detección de un raro nuevo y minimizar `FP/(FP+TN)` en repeticiones. Declara (p. 53 y README) que ningún algoritmo evaluado implementa R7 y que el benchmark trata los raros nominales como anomalías.
  - **Datos / Métricas / Cercanía:** ESA-ADB Missions 1–2. Sin métricas de repetición ni averías perdidas por filtro. **Parcial** (formula el problema, pero no lo evalúa).

- **Citas a ESA-ADB (2025–2026):** Ninguna de las 77 citas consultadas implementa R7/C.2.5. Dos ejemplos leídos completos:
  - **Langer et al. (DLR, SPAICE 2026)**, *Incremental Online Learning on the ESA-ADB* ([PDF](https://elib.dlr.de/230649/)). Evalúa aprendizaje online *no supervisado* (Mondrian Forest, EILOF) en Missions 1–2 con métricas estándar; sin feedback humano ni raros nominales. **Distinto.**
  - **Nguyen et al. (2026)**, *Toward Deployable Satellite Anomaly Detection on ESA-ADB* ([arXiv:2607.07335](https://arxiv.org/abs/2607.07335)). Compara CNN multiescala, GCN, GAT, Elliptic Envelope y ECOD en Missions 1–2 (precisión y coste); sin feedback ni supresión. **Distinto.**

- **Reto Kaggle ESA-ADB (2025) y Allegrini & Pompei (2026)**, *A Hierarchical Ensemble Pipeline for Anomaly Detection in ESA Satellite Telemetry* ([Kaggle](https://www.kaggle.com/competitions/esa-adb-challenge); [arXiv:2605.06681](https://arxiv.org/abs/2605.06681)). *PDF completo leído.*
  - **Fuente:** Competición sobre ESA-ADB Mission 1 evaluada con F0.5 por evento. Allegrini & Pompei (p. 2) confirman explícitamente que el reto *"does not differentiate between true anomalies and nominal rare events"*.
  - **Datos / Métricas / Cercanía:** ESA-ADB Mission 1. Sin repeticiones ni pérdidas por supresión. **Distinto.**

---

## 2. Trabajos clave en telemetría espacial

- **Brancato et al. (2027)**, *Evaluating scalable similarity search and gaussian process regression for satellite telemetry anomaly detection on the ESA-ADB benchmark*, Aerospace Science and Technology 180, 113957 ([DOI](https://doi.org/10.1016/j.ast.2026.113957); [GitHub](https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking)). *Solo resumen (vía OpenAlex) y README completo del repositorio.* Leído completo: [articulos-pendientes.md](articulos-pendientes.md).
  - **Fuente:** Introduce una taxonomía de 8 arquetipos y evalúa dos detectores *sin etiquetas* en ESA-ADB Mission 1: SMED (distancia euclídea mínima deslizante sin z-normalizar, F0.5 = 0,902 en 58 canales) y Q-GPR (F0.5 = 0,888 en subconjunto ligero).
  - **Inferencia:** Su búsqueda por similitud sin z-normalizar muestra por qué la magnitud es informativa, pero es un detector puro, no un filtro con feedback.
  - **Datos / Métricas / Cercanía:** ESA-ADB Mission 1. Sin repeticiones ni averías perdidas por supresión. **Distinto.**

- **Estudio ESA de few-shot (contrato C4000141301) y Ruszczak et al. (2025)**, *The OPS-SAT benchmark for detecting anomalies in satellite telemetry*, Scientific Data 12:710 ([PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC12041257/)). *Texto completo XML en Europe PMC.*
  - **Fuente:** Financiado por el contrato ESA `4000141301` (*"Few-shot anomaly detection in satellite telemetry"*). Publica OPSSAT-AD y evalúa 30 algoritmos clásicos y profundos en detección estándar.
  - **Inferencia:** OPSSAT-AD no evalúa la supresión de raros nominales con feedback. El informe del estudio sí la trata (punto siguiente).
  - **Datos / Métricas / Cercanía:** OPS-SAT (OPSSAT-AD). Sin repeticiones ni pérdidas por filtro. **Distinto.**

  - **Informe ejecutivo del estudio (KP Labs, 24-06-2024)** ([copia en el Archivo de Internet](https://web.archive.org/web/20250427030442/https://nebula.esa.int/sites/default/files/2024-10/C4000141301ESR.pdf); el dominio original ya no existe). *Texto completo leído el 2026-12-27.*
    - **Fuente:** Define el mismo requisito **R7**: aprender de muestras nominales raras, como maniobras o eclipses, para no volver a detectarlas. DeepSAD, DevNet y DC-VAE-FPS no lo cumplen (0). Los módulos de memoria reciben 0,5, como prueba de concepto. Dice literalmente: *"Learning from rare nominal events is potentially possible using memory modules and it was proved experimentally, but we did not assess it quantitatively in this study."*
    - **Datos / Métricas / Cercanía:** OPS-SAT y CATS (simulado), no ESA-ADB. Sin cifras de repeticiones ni de averías perdidas. **Parcial**, y uno de los antecedentes más cercanos: misma idea, declarada sin medir.
  - **BOLERO, su continuación** (KP Labs, OHB Hellas y Eutelsat OneWeb) ([página de ESA](https://connectivity.esa.int/projects/bolero)). *Solo página del proyecto.* Aprendizaje continuo a bordo, validado con **datos sintéticos**. La página no da cifras ni menciona el feedback del operador. El informe final solo se entrega por solicitud, así que no podemos descartar que lo trate. **Parcial.**

- **Helmsauer et al. (DLR, SpaceOps 2025, ID #217)**, *AI-based Novelty Detection in Space Operations: Three Years of Operational Experience and Progression at GSOC* ([PDF](https://elib.dlr.de/218257/)). *Texto completo leído (14 págs.).*
  - **Fuente:** Resume tres años de operación real de ATHMoS en GSOC. En la sección 4.3 señalan que los ingenieros reetiquetan falsos positivos como «nominales» para reentrenar, pero **cuando un evento raro aparece muy pocas veces, reentrenar no basta**. Añaden literalmente: *"we are currently developing an automatic classification algorithm to compare new detections against previously relabelled cases. If the system determines a strong similarity, it will suppress the detection accordingly."*
  - **Datos / Métricas:** Telemetría operativa interna del DLR. **Ninguna evaluación cuantitativa** de repeticiones suprimidas ni de averías perdidas.
  - **Inferencia:** Demuestra que el mecanismo de memoria por similitud ya existe como idea en operaciones espaciales, pero carece de evaluación cuantitativa publicada.
  - **Cercanía: parcial** (mismo mecanismo; sin evaluación cuantitativa ni benchmark abierto).

- **Heydari, Mostafavi & Nyarko (2026)**, *Workload-Constrained Cross-Mission Deployment of Spacecraft Telemetry Anomaly Alerting: Policy-Layer Feasibility Diagnostics and Limits*, IEEE Access 14, pp. 113378–113402 ([DOI](https://doi.org/10.1109/ACCESS.2026.3714708)). *Solo resumen leído (vía OpenAlex; IEEE Xplore devolvió HTTP 202).*
  - **Fuente:** Analiza la calibración de alertas entre ESA-ADB Mission 1 y Mission 2 (77 canales comunes) bajo presupuestos de carga de trabajo, comparando transferencia estática y normalización rodante *sin etiquetas* (*label-free*).
  - **Datos / Métricas / Cercanía:** ESA-ADB Missions 1–2. Mide factibilidad de carga, pero sin feedback del operador ni supresión de raros nominales. **Parcial.**

- **Hundman et al. (NASA JPL, KDD 2018)**, *Detecting Spacecraft Anomalies Using LSTMs and Nonparametric Dynamic Thresholding* ([arXiv:1802.04431](https://arxiv.org/abs/1802.04431); [GitHub](https://github.com/khundman/telemanom)). *Texto completo y README leídos.*
  - **Fuente:** Además del detector LSTM y la poda, la sección 3.3 (*Learning from History*) fija un umbral mínimo por canal `s_min` con falsos positivos etiquetados por operadores para suprimir patrones nominales recurrentes, y la sección 4.3 menciona su uso piloto. Sin embargo, los experimentos (sección 4, SMAP y MSL) **no evalúan cuantitativamente** `s_min` con feedback.
  - **Datos / Métricas / Cercanía:** NASA SMAP y MSL. Sin medición de repeticiones suprimidas ni averías perdidas por feedback. **Parcial.**

---

## 3. Aprendizaje activo en series temporales, control de procesos y SOC

- **Aprendizaje activo en series temporales:**
  - **Bodor, Hoang & Zhang (2022)** ([arXiv:2201.10323](https://arxiv.org/abs/2201.10323), *texto completo*) usan feedback del operador en KPIs de telecomunicaciones (AIOps2018 y Huawei) para reponderar árboles y ajustar el umbral de Isolation Forest (+56 % F1 con 1 % de consultas). **Wu & Ortiz (2021)**, *RLAD* ([arXiv:2104.00543](https://arxiv.org/abs/2104.00543), *PDF leído*), combinan RL y aprendizaje activo (miden F1). **Han et al. (2026)** ([arXiv:2607.00720](https://arxiv.org/abs/2607.00720), *PDF leído*) aplican reconstrucción enmascarada y pérdida minimax en 4 datasets multivariantes (miden AUC).
  - **Inferencia:** Todos modifican o reentrenan el detector y reportan F1/AUC globales; ninguno es un filtro post-detector agnóstico que mida repetición de raros nominales frente a averías perdidas. **Parcial.**

- **Control de procesos industriales (aluviones de alarmas):**
  - **Wang, Yang, Chen & Shah (2016)**, *An Overview of Industrial Alarm Systems: Main Causes for Alarm Overloading, Research Status, and Open Problems*, IEEE TASE ([DOI](https://doi.org/10.1109/TASE.2015.2464234)). *Solo resumen leído (vía OpenAlex).*
  - **Fuente:** Identifica cuatro causas de sobrecarga (*chattering*, límites mal ajustados, diseño aislado y propagación) y el ciclo de configuración, diseño y retirada.
  - **Inferencia:** La supresión industrial clásica (temporizadores, bandas muertas, supresión por estado o *shelving* manual temporal) no aprende por similitud a partir de «esto es normal» sobre eventos raros no modelados. **Distinto.**

- **Centros de operaciones de seguridad (SOC, campo análogo):**
  - **Turcotte, Labrèche & Paquette (2026)**, *Automated Alert Classification and Triage (AACT)*, PMLR 123 ([arXiv:2505.09843](https://arxiv.org/abs/2505.09843), *texto completo*). Aprende dinámicamente de decisiones pasadas de analistas sobre clases de alertas similares, modela retraso de etiquetado (1–16 min) y **excluye alertas autocerradas del entrenamiento** para evitar bucles de retroalimentación. En 6 meses de SOC real (3,1 M alertas) y en el dataset abierto AIT mide **reducción de alertas frente a falsos negativos**: cierra el 61 % con 1,36 % de FNR. **Parcial** (misma evaluación cuantitativa de compromiso, pero en alertas discretas de SOC, no telemetría continua).
  - **Jalalvand et al. (2025)**, *L2DHF* ([arXiv:2506.18462](https://arxiv.org/abs/2506.18462), *PDF leído*). Combina RL con feedback humano y un repositorio de alertas validadas (**AVAR**) para filtrar alertas ya vistas en UNSW-NB15 y CICIDS2017 (reduce derivaciones un 37 % y errores críticos hasta un 100 %). **Parcial.**
  - **Alahmadi et al. (2022)**, *99% False Positives*, USENIX Security ([URL](https://www.usenix.org/conference/usenixsecurity22/presentation/alahmadi), *solo resumen leído*). Distingue errores de herramienta de *benign triggers* (análogo exacto de los raros nominales) y señala la explicabilidad y el contexto como requisitos clave para validar rápido. **Distinto** (estudio cualitativo).

---

## 4. Conclusiones

### Respuesta directa
**No la hemos encontrado.** En las fuentes revisadas hasta diciembre de 2026 **no aparece ninguna evaluación cuantitativa publicada** en ESA-ADB ni en otra telemetría espacial que mida cuánto reduce las alarmas repetidas sobre eventos raros nominales un filtro con feedback («esto es normal») y cuántas averías cuesta. El mecanismo *no es nuevo* (DLR ATHMoS lo desarrolla, KP Labs lo probó para ESA sin medirlo y NASA Telemanom propuso un umbral histórico), y en SOC (AACT, L2DHF) hay evaluaciones análogas; lo que falta es **evaluarlo en telemetría espacial continua bajo ESA-ADB**.

### Los cuatro trabajos más cercanos
1. **Helmsauer et al. (DLR ATHMoS, SpaceOps 2025):** mismo problema y supresión por similitud sobre casos reetiquetados, pero en desarrollo y sin cifras cuantitativas.
2. **Turcotte et al. (AACT, CAMLIS 2026):** evaluación cuantitativa rigurosa (reducción de alertas vs. FNR, división temporal causal, retraso de etiquetas), pero en alertas discretas de SOC.
3. **Hundman et al. (NASA Telemanom, KDD 2018):** propone suprimir patrones nominales recurrentes con feedback (`s_min`) en telemetría espacial, pero sin evaluación cuantitativa.
4. **KP Labs para ESA (contrato C4000141301, 2024):** prueba módulos de memoria para no repetir raros nominales y declara que no lo midió.

### Qué puede afirmar honestamente nuestra contribución
- Ser, **hasta donde sabemos**, la primera evaluación cuantitativa causal y reproducible del requisito R7 / apéndice C.2.5 en ESA-ADB (Missions 1 y 2), midiendo a la vez tasa de repetición de raros nominales y averías perdidas.
- Probar un **filtro post-detector agnóstico** (GlobalSTD, SMED, Telemanom) y explicable (muestra el caso previo que justifica cada silencio), con controles justos (silencio aleatorio, enfriamiento y oráculo por clase).

### Qué NO puede afirmar
- Haber inventado la supresión por similitud con feedback del operador (ya descrita en DLR ATHMoS y, como repositorio validado AVAR, en SOC).
- Que el filtro esté listo para satélites en operación ni que descarte resultados internos no públicos de ESA (el informe final de BOLERO solo se entrega por solicitud).

### Ideas de la literatura que debemos adoptar
1. **No entrenar con salidas propias (AACT):** no añadir episodios silenciados automáticamente a la memoria (nuestro diseño ya solo aprende de avisos emitidos).
2. **Curva reducción vs. averías perdidas (AACT):** reportar el barrido de umbrales en validación temporal como curva de compromiso, no solo un punto.
3. **Sensibilidad al retraso de etiquetas (AACT):** declarar el retraso causal hasta el fin del evento y probar retrasos mayores.
4. **Conservar magnitud (Brancato/SMED):** respalda comparar un descriptor con escala frente a embeddings normalizados (TSPulse) y su combinación.
5. **Explicabilidad y deshacer auditable (Alahmadi et al. y control industrial):** mostrar siempre el caso justificativo y permitir recuperar cualquier aviso silenciado.
