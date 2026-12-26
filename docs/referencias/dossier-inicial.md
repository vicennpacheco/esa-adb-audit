**Dossier de arranque · 26 de diciembre de 2026 · Vicente Pacheco (2.º Ingeniería del Software, UMA)**

**Proyecto propuesto:** ESA-ADB Audit — auditoría independiente y reproducible de algoritmos de detección de anomalías en telemetría real de satélites.

La pregunta no es «¿qué red neuronal obtiene más accuracy?», sino: **¿qué métodos distinguen mejor una anomalía real de un evento raro pero esperado, sin saturar a los operadores con falsas alarmas?**

El objetivo en 4–5 semanas es conseguir un banco de pruebas reproducible, ejecutar de 4 a 6 métodos procedentes de distintos trabajos publicados, medir tres dimensiones separadas y publicar un informe honesto que otras personas puedan reproducir. Empieza por Mission1 light y un método sencillo. No necesitas entrenar una red neuronal grande, hacer una web ni pagar servicios cloud. No es un proyecto oficial de ESA: usa datos y código públicos de la agencia y sus colaboradores.

**Importante:** este documento recoge investigación de escritorio, no resultados de experimentos ejecutados en tu ordenador. Las cifras de referencia son de autores publicados; los objetivos y diseño propios son propuestas, no resultados logrados.

# 1. El problema y por qué importa

Los equipos de operaciones de satélites vigilan cientos de señales que se registran continuamente. Las mediciones pueden cambiar por un fallo inesperado, pero también por operaciones conocidas, transiciones de modo, eclipses o calibraciones. Distinguir esas causas es difícil incluso para personas expertas.

Una alarma que detecta todas las averías pero señala también miles de comportamientos normales no es necesariamente útil. La alternativa de no dar ninguna alarma es igual de mala. El trabajo busca medir y visualizar ese compromiso.

Los autores de ESA-ADB (Kotowski et al., DMLR 2026) indican que los métodos ampliamente utilizados todavía no son adecuados para despliegue efectivo en toda la complejidad de estos datos. En el apéndice A.6 señalan que una alarma ante un evento nominal que aparece por primera vez puede ser aceptable; debería evitarse en apariciones repetidas. Eso es una razón concreta para separar clases. [Paper oficial, pp. 1–3 y 26–28](https://data.mlr.press/assets/pdf/v03-23.pdf).

El consorcio de creación del conjunto de datos fue Airbus Defence and Space, KP Labs y ESOC/ESA. [Resumen ejecutivo del proyecto ESA](https://nebula.esa.int/sites/default/files/neb_tec_studies/3296/public/ESA-AI-ADSB-RP-000008%20ESR_ExecutiveSummaryReport.pdf) y [anuncio ESA](https://esoc.int/esa-releases-building-block-open-database-satellite-anomalies). En el trabajo anterior de NASA/JPL, Hundman et al. (2018), los investigadores explican por qué incluso pocas falsas detecciones pueden deteriorar la confianza de los ingenieros: [Detecting Spacecraft Anomalies Using LSTMs and Nonparametric Dynamic Thresholding](https://arxiv.org/abs/1802.04431). No hay un límite oficial, verificable y universal de alarmas por mes que hayamos identificado.

**Quién se beneficiaría:** investigadores de detección de anomalías, responsables de benchmarks y equipos de operaciones que evalúen modelos antes de desplegarlos. Tus resultados serían evidencia retrospectiva para comparar métodos, no certificación, diagnósticos de fallos concretos ni garantía para satélites operativos.

# 2. Dataset: qué descargar y qué contiene

## Enlaces imprescindibles

- [ESA Anomaly Dataset — repositorio oficial](https://github.com/esa/anomaly-dataset): referencia y enlaces.

- [Zenodo versión 2, 17/04/2025](https://zenodo.org/records/15237121): datos. DOI 10.5281/zenodo.15237121. Se debe fijar la versión exacta y las sumas de comprobación.

- [Zenodo versión original](https://zenodo.org/records/12528696): citada en el repo de código. DOI general que agrupa versiones: [10.5281/zenodo.12528695](https://doi.org/10.5281/zenodo.12528695).

- [Paper DMLR 2026, PDF](https://data.mlr.press/assets/pdf/v03-23.pdf) y [preprint de 2024](https://arxiv.org/abs/2406.17826). Usa DMLR como referencia principal, no mezcles tablas de distintas ediciones.

- [Web del benchmark ESA-ADB](https://ai4gs.space-codev.org/esa-adb/).

- [Repositorio de código ESA-ADB de KP Labs](https://github.com/kplabs-pl/ESA-ADB).

- [Kaggle ESA-ADB challenge](https://www.kaggle.com/competitions/esa-adb-challenge), solo como antecedente. No necesitas competir ni registrar cuenta.

## Archivos descargables

| Archivo v2 | Tamaño ZIP | MD5 publicado |
| - | -: | - |
| ESA-Mission1.zip | 3,8 GB | 9770ad12ed730238f37c42d5c27ab436 |
| ESA-Mission2.zip | 4,1 GB | bfc72012691427d9327eb41f726ce45e |
| ESA-Mission3.zip | 3,7 GB | d63943f09c81378acd9fc5e565ecc66e |

**Descarga primero ESA-Mission1.zip.** Más adelante necesitarás Mission2. No descargues Mission3 para el MVP: se incluyó en ESA-AD pero los autores la excluyeron del benchmark por problemas de comunicaciones, datos inválidos y escasez de eventos informativos. El conjunto total comprimido es de 11,6 GB. El almacenamiento descomprimido y temporal será mayor.

En todo el dataset: 3 misiones, 224 canales de telemetría, 821 tipos de señales de control y 1.430 eventos anotados. Los canales, unidades, identidad de satélites y tiempo están anonimizados. No deduzcas que una señal determinada es un voltaje, una temperatura o una pieza concreta si la documentación no lo identifica.

**Licencia:** datos CC BY 3.0 IGO según la documentación del dataset y de los trabajos de reproducción; verifica el aviso del ZIP y registro concreto antes de redistribuir. [Texto de la licencia](https://creativecommons.org/licenses/by/3.0/igo/). Código del benchmark [MIT](https://github.com/kplabs-pl/ESA-ADB/blob/main/LICENSE). Son licencias distintas. No subas los ZIP ni datos procesados gigantes a GitHub; publica scripts de descarga/preparación, versión, atribución y hashes.

## Estructura que debes entender

Los archivos de cada misión incluyen telemetría por canal, comandos y metadatos/etiquetas. Revisa los nombres y columnas de la versión elegida, sin asumir el esquema de otro repo. Los archivos que utiliza el código oficial incluyen `channels.csv`, `labels.csv`, `anomaly_types.csv` y la carpeta de canales. Los datos se guardan por canal y sus fechas de muestreo no coinciden necesariamente. Algunos canales son contextuales: pueden alimentar el modelo pero no deben contabilizarse como canales objetivo si carecen de etiquetas. Las anotaciones pueden cubrir varios canales o varios fragmentos; una avería se identifica por su ID, no por el número de filas.

Las cuatro categorías del benchmark:

- **Anomaly**: alteración inesperada que interesa señalar.

- **Rare nominal event**: patrón infrecuente que corresponde a un comportamiento nominal.

- **Communication gap**: periodos sin telemetría utilizable.

- **Invalid segment**: datos inválidos o corrompidos.

No entrenes un clasificador binario convirtiendo indiscriminadamente todas las etiquetas en «avería». Guarda todas las categorías y usa sus IDs. El modelo puede producir un score de anomalía independiente; es el evaluador el que distingue las categorías. [Paper, apéndices A.5–A.7 y B.3](https://data.mlr.press/assets/pdf/v03-23.pdf#page=26).

# 3. Tamaño de los experimentos y limitación estadística

Los autores dividen cronológicamente las misiones 1 y 2 por la mitad. Dentro de la primera mitad reservan una ventana final de validación. En el protocolo principal hay 84 meses anonimizados de entrenamiento+validación para Mission1 y 21 para Mission2; los últimos tres meses de esa primera mitad son validación.

Las tablas 21 y 22 del paper DMLR dan estos recuentos en test, antes de tus eventuales exclusiones por protocolo:

| Conjunto | Canales | Anomalías | Eventos raros nominales | Total de eventos |
| - | - | -: | -: | -: |
| Mission1 light | 41–46 | 29 | 36 | 65 |
| Mission1 full | Todos los pertinentes | 55 | 36 | 91 |
| Mission2 light | 18–28 | 4 | 345 | 349 |
| Mission2 full | Todos los pertinentes | 9 | 352 | 361 |

[Tablas 21–22, pp. 71–72](https://data.mlr.press/assets/pdf/v03-23.pdf#page=71). Los subconjuntos light están contenidos en full: no sumes sus eventos ni los trates como independientes.

**Decisión:** Mission1 light es el primer experimento completo razonable. Mission1 full sería la evaluación primaria ambiciosa para métodos baratos si el consumo de RAM lo permite; Mission1 light es el objetivo mínimo defendible. Mission2 aporta un caso complementario con gran cantidad de eventos normales raros, pero demasiado pocas anomalías para asegurar cuál generaliza mejor.

Con solo 4 anomalías, cada fallo cambia el recall 25 puntos porcentuales. Detectar las cuatro no prueba que el detector sea fiable en general. Incluso con 4/4, un intervalo exacto binomial de 95% es aproximadamente 40–100%, suponiendo independencia; en series temporales esa hipótesis puede no cumplirse. Reporta siempre numerador/denominador, no solo el porcentaje.

**Problema clave que detectamos durante la investigación:** el artículo de Li, Yang y Zhang (10/11/2026) informa de seis anomalías y 356 eventos raros nominales en el test de Mission2 full, frente a nueve y 352 del apéndice DMLR. No sabemos si proviene de diferentes versiones, filtros, intervalos o denominadores; no acuses de error. Hay que comprobarlo con datos, código y manifiesto. Su cifra de 98,5% de recall de eventos combinados no se puede presentar como 98,5% de recall de averías. [Artículo DP-MSFF-Net, tabla 1 y §§4.4.2–4.4.3](https://www.mdpi.com/2226-4310/13/11/1051). Además, algunos recalls en tabla 19 full del paper oficial parecen estar expresados en múltiplos de 1/6; otra razón para imprimir IDs elegibles y exclusiones antes de comparar.

Los meses y horas son del tiempo anonimizado. No traduzcas sus tasas a meses o días operativos reales. Expresa unidades como «alarmas por 1.000 horas del eje temporal del dataset» o totales por intervalo fijo. [Paper §B.4](https://data.mlr.press/assets/pdf/v03-23.pdf).

# 4. Qué existe ya y cuál sería tu aportación

## Precedentes que debes citar

1. **Paper y código ESA-ADB (2024 preprint, DMLR 2026)**: comparan ocho familias de algoritmos y publican métricas de todos los eventos, así como un análisis de anomalías reales (D.4). Este último deja fuera las detecciones relacionadas con otros tipos de eventos. En el README del código indican además que las implementaciones tratan los rare nominal events como anomalías. Por tanto, ni comparar métodos ni calcular recall solo de averías es nuevo. [Paper, D.4, tablas 18–19](https://data.mlr.press/assets/pdf/v03-23.pdf#page=65) · [Código](https://github.com/kplabs-pl/ESA-ADB).

2. **Brancato, Lucchetti et al., Aerospace Science and Technology 180 (número de enero 2027, disponible en 2026)**: reproducen varios métodos en Mission1 light/full, analizan clases y arquetipos de eventos, presentan SMED y Q-GPR. Su repo ofrece código y métricas y controles de reproducibilidad con hashes. Q-GPR tiene predicciones publicadas, pero no la implementación de entrenamiento completa. [DOI](https://doi.org/10.1016/j.ast.2026.113957) · [Repositorio MIT](https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking).

3. **JSempereH / ESA-ADB anomaly detection**: repo independiente con análisis walk-forward por intervalos sucesivos, presupuestos de alarmas, comparación de métodos y métricas del benchmark. Resultados y protocolo no siempre equivalentes al split fijo de ESA. Su README incluso documenta sensibilidad de resultados al paralelismo de PyTorch. Código EUPL 1.2; revisa sus obligaciones si reutilizas archivos. [Repo](https://github.com/JSempereH/ESA-ADB-anomaly-detection).

4. **ESA-ADB Trustworthy Agent**: Isolation Forest por subsecuencias, conformal prediction, explicaciones de señales y monitorización temporal. Los resultados favorables que afirma el repo (incluidas cero alarmas en ventanas normales seleccionadas) no son garantía de datos futuros ni han sido replicados por nosotros. [Repo MIT](https://github.com/adoviguerav/esa-adb-trustworthy-agent).

5. **DP-MSFF-Net** (Li et al., 10/11/2026): detector multiescala con fusión espacial/temporal; resultados combinados y problema de denominador descrito arriba. No localizamos implementación pública ejecutable al auditarlo. [Paper](https://www.mdpi.com/2226-4310/13/11/1051).

## Enfoques descartados y por qué

- **Garantizar menos de N falsas alarmas reales al mes**: el tiempo está anonimizado y no hay un presupuesto operacional universal documentado. Además, funcionan técnicas de calibración retrospectiva; confundirlas con garantías fuera de muestra sería incorrecto.

- **Conformal prediction como novedad por sí sola**: existen los precedentes anteriores y trabajos como [Adaptive conformal calibration, ICLR 2026](https://proceedings.iclr.cc/paper_files/paper/2026/hash/f54c9fc57aa6e1c72400cc127917fcf8-Abstract-Conference.html). No reconstruyas esa vía salvo como ampliación futura justificada.

- **Transferir sin más un modelo de una misión a otra**: canales anonimizados, diferentes roles y distribuciones. Heydari et al. estudiaron transferencia de políticas/umbrales entre misiones: en un resultado M1→M2, los avisos falsos bajaban de 1,416 a 0,0168 por hora del dataset al adaptar temporalmente, pero el recall bajaba de 99,6% a 7,9%. En sentido inverso, de 1,352 a 0,109 y de 66,7% a 16,2%. Son cifras del estudio, no nuestras; no equivalen a transferir toda una red. [IEEE Access 2026, DOI](https://doi.org/10.1109/ACCESS.2026.3714708) · [Tabla publicada en copia de autores](https://www.researchgate.net/publication/410488270_Workload-Constrained_Cross-Mission_Deployment_of_Spacecraft_Telemetry_Anomaly_Alerting_Policy-Layer_Feasibility_Diagnostics_and_Limits).

**Diferencial defendible:** una comparación independiente de implementaciones de varios autores con las mismas reglas de elegibilidad, etiquetas, ventanas y cómputo; reproducir la métrica oficial y añadir un desglose explícito de recall de anomalías, avisos sobre eventos raros nominales y falsos avisos fuera de eventos. Documentar las diferencias, incluso si un método no reproduce su cifra, sin alterar las reglas para lograr resultados bonitos.

No prometer que nadie ha hecho nada parecido. La contribución es una comparación rigurosa, transparentar un problema de reproducibilidad y dejar un artefacto útil y reutilizable.

# 5. Qué métodos ejecutar (prioridad y licencia)

| Método | Explicación | Prioridad |
| - | - | - |
| GlobalSTD 3σ/5σ | Límites simples alrededor del comportamiento histórico por canal. | MVP |
| Robust OOL | Límites robustos de señal basados en historia; baseline sencillo de operaciones. | MVP |
| Isolation Forest | Aísla observaciones poco comunes; captura relaciones multivariantes básicas. | MVP |
| PCC | Detecta puntos apartados de las componentes principales. | Alta |
| HBOS | Estima rareza con histogramas por característica. | Alta |
| Windowed Isolation Forest | Añade contexto mediante ventanas temporales. | Media |
| SMED | Busca similitudes euclídeas en ventanas históricas por canal. | Alta: autor independiente |
| Telemanom-ESA-Pruned | Predicción de secuencia con red recurrente y detección sobre errores. | Opcional |

**No son ocho entregas obligatorias**. Para empezar: GlobalSTD, Isolation Forest, Robust OOL y SMED. Si la integración va bien, añade PCC y HBOS. Si tienes capacidad, haz una corrida temporal adicional; no sacrifiques reproducibilidad por tener más modelos. La versión full debe tener los métodos que realmente puedas ejecutar; documenta el resto como no disponible/limitado, nunca como puntuación cero.

Fuentes de implementación/licencia:

- [ESA-ADB MIT](https://github.com/kplabs-pl/ESA-ADB) para GlobalSTD, Windowed iForest y Telemanom-ESA. Analiza la licencia de cada subcomponente de TimeEval y [Telemanom original](https://github.com/khundman/telemanom), no des por supuesto que todo el código heredado es MIT. Mantén copyright/NOTICE; si no está claro, invoca el programa externo en su propio entorno, no copies su código en tu paquete.

- [PyOD](https://github.com/yzhao062/pyod) BSD-2-Clause para PCC/HBOS/iForest según versiones. Una implementación de scikit-learn/PyOD puede servir como baseline nuevo, pero no es idéntica automáticamente a la configuración exacta de ESA.

- [SMED, robust OOL y harness de Brancato/Lucchetti](https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking), MIT. Incluye scripts de conversión a Parquet y archivos de configuración. También incluye DAMP para una ablación; no necesitas todo.

- [TimeEval](https://github.com/TimeEval/TimeEval) y [paper del toolkit (2022)](https://doi.org/10.14778/3554821.3554873). Para reproducir las cifras ESA utiliza el fork incluido en el repositorio oficial.

Dificultad estimada: GlobalSTD y OOL bajos, iForest/PCC/HBOS bajos a medios, SMED medio, Windowed IF medio a alto por memoria, Telemanom alto por GPU y dependencias. Evitaría KNN en full: memoria/tiempo excesivos. DC-VAE es una extensión opcional, no requisito.

# 6. Baselines publicados y recursos de tu PC

## Referencias cuantitativas

En Mission1 light (tabla 18, anomalías reales únicamente, métricas ESA): GlobalSTD5 recall 24,1% y F0.5 0,211; Isolation Forest recall 41,4% pero precision corregida <0,001; Telemanom-ESA-Pruned recall 86,2% y F0.5 0,968. Es importante que este último valor es para el conjunto light y la métrica de anomalías solamente, no prueba de detección operativa universal. En Mission1 full, los resultados y el coste son sustancialmente distintos. [Tabla 18](https://data.mlr.press/assets/pdf/v03-23.pdf#page=66).

En Mission2 light: algunos métodos obtienen recall 100% de sus cuatro anomalías, pero con precisión corregida muy reducida; Windowed iForest y Telemanom-ESA-Pruned obtienen recall de anomalías 0, aunque logran resultados altos cuando se incluyen los eventos raros nominales. [Tablas 19 y 23](https://data.mlr.press/assets/pdf/v03-23.pdf#page=67). Este contraste es exactamente el motivo de separar los tipos de evento. No compares estas cifras con las de otras publicaciones sin verificar protocolo.

**Métrica de éxito del proyecto:** no es una mejora predeterminada de F0.5. Es reproducir al menos un punto de referencia oficial dentro de una tolerancia previamente declarada (o explicar con evidencia el motivo de la discrepancia), supervisar que el evaluador es correcto con pruebas y publicar resultados de cuatro o más métodos — con al menos dos procedencias de implementación — bajo el protocolo común. Una hipótesis opcional es hallar un método/configuración con menor carga de avisos a recall de averías similar; no anunciar porcentaje antes de medir.

## Hardware y tiempos

Tienes 32 GB RAM y RTX 3060 Ti. El README recomienda Linux/WSL2, disco NTFS, 512 GB libres para todos los artefactos, 64 GB RAM recomendado (32 GB mínimo) y GPU NVIDIA con compute capability ≥ 7.1. Los autores usaron varios equipos, entre ellos RTX 3060 de 6 GB y 32 GB RAM, T4 con 64 GB y RTX 3090 con 32 GB. No son pruebas cronometradas en tu PC.

| Algoritmo | M1 light (entrenamiento + inferencia) | M2 light |
| - | -: | -: |
| GlobalSTD | 4 min 39 s | 2 min 35 s |
| PCC | 3 min 34 s | 2 min 16 s |
| HBOS | 4 min 5 s | 2 min 20 s |
| iForest | 17 min 28 s | 9 min 4 s |
| Windowed iForest | 56 min 59 s | 39 min 39 s |
| Telemanom-ESA | 5 h 34 min aprox. | 6 h 47 min aprox. |

Fuente: sumas de las tablas 24–25 del paper, pp. 74–75, una ejecución, máquinas heterogéneas; excluye procesamiento inicial, que en test tomó 1,5 horas para M1 y 1 hora para M2. [Apéndices D.7–D.8](https://data.mlr.press/assets/pdf/v03-23.pdf#page=74). Windowed IF y KNN quedaron fuera por memoria en M1 full.

No cargues todas las misiones en un solo DataFrame en memoria. Usa columnas y particiones por tiempo, Parquet, dtypes adecuados, lectura selectiva y procesa métodos secuencialmente. Mantén límites de RAM y de tiempo por corrida (por ejemplo, 20 GB RSS disponibles para el proceso y 2 horas para un baseline ligero; ajusta tras el piloto). Haz un smoke test pequeño antes de ejecutar el test completo. La GPU no es imprescindible para empezar: clásicos y SMED pueden ejecutarse en CPU.

Si el disco no tiene 512 GB libres, reduce el alcance a light y elimina cachés regenerables únicamente cuando lo decidas; no bajes de entrada las tres misiones ni construyas todas las imágenes de Docker.

# 7. Protocolo experimental propuesto

La clave es congelar el protocolo ANTES de entrenar y medir. Te propongo dos carriles, no mezclar sus resultados.

## Carril A — réplica de referencia

- Fija versión del dataset, commit del repositorio ESA y configuración. Usa la preparación y evaluación oficiales. Reproduce GlobalSTD o iForest para Mission1 light.

- Si el código oficial necesita información de etiquetas para un paso, documenta exactamente qué uso de etiquetas hace (entrenamiento permitido, validación, evaluación) y reproduce ese protocolo sin presentarlo como evaluación a ciegas si no lo es.

- Guarda métricas de tabla 4 (todos los eventos) y tabla 18 (anomalías solamente) de referencia, logs y diferencias respecto al paper. No modifiques umbrales mirando los resultados del test.

## Carril B — auditoría independiente común

1. Define intervalos temporales con precisión; primera mitad train/val y segunda test, respetando la partición de ESA. No random split. Opcionalmente reserva una validación adicional dentro de train.

2. Lee el archivo de etiquetas para construir un manifiesto de elegibilidad independiente del detector: ID del evento, categoría, clase, intervalos, canales objetivo afectados, versión, split, motivo de exclusión. Compara los recuentos con tablas 21–22 y registra si difieren.

3. Congela preprocesado y política de falta de datos. Para preservar señales a diferentes frecuencias, usa la semántica temporal original. Si debes remuestrear, hazlo causalmente, nunca interpolando desde un dato futuro ni cruzando un corte train/test. No uses las etiquetas del test para retocar valores o elegir modelos; las etiquetas se reservan al evaluador.

4. Cada detector genera una tabla de scores o etiquetas con timestamps, canales cuando los ofrezca, score/label, estado (válido/no válido), configuración y versión. No impongas falsos canales afectados a un detector que solo da un score global.

5. Congela la forma de umbralizar, agrupar alarmas contiguas y unir alarmas por canal; usa el mismo protocolo de evaluación en todas las salidas. Separa métodos que usan etiquetas de validación de los que no usan ninguna. Para comparación de umbrales, usa candidatos elegidos en validación, no el mejor punto del test.

6. Ejecuta cada método con recursos acotados, mismo subconjunto, mismo intervalo y reglas. Si un método usa preparación nativa distinta, documenta diferencias: no lo llames idéntico preprocesado si no lo es.

7. Evalúa sin ajustar sobre test. Guarda tablas de eventos, curvas y mediciones de tiempo/RAM por corrida; publica discrepancias y casos negativos.

Un protocolo fijo no implica que todos deban usar los mismos features. Si un método se beneficia de telecommands o de un grupo de sensores, etiqueta sus entradas y compara solo de manera compatible. Puedes hacer una pequeña ablación de señales de contexto después de tener la réplica, nunca a costa del núcleo.

## Tres métricas propias principales (por misión/subconjunto)

| Métrica | Cálculo |
| - | - |
| Recall de anomalías | IDs distintos de anomalías reales detectadas / IDs elegibles de anomalías reales. |
| Tasa de avisos en eventos raros nominales | IDs elegibles de eventos raros que se solapan con algún aviso / total de IDs elegibles raros. Reporta también primera aparición y repetición/ya conocida cuando puedas definirlo con información del pasado. |
| Carga de falsas alarmas en fondos nominales | Número de episodios de alarma que ocurren fuera de las anotaciones, en intervalos válidos y observados, dividido por duración nominal evaluable. Además, total de episodios y duración alarmada. |

Usa «alarmas por 1.000 horas del dataset», no meses reales. La ausencia de anotación no garantiza la ausencia de eventos desconocidos: este indicador significa «alarma sin anotación coincidente en el benchmark», no certeza clínica/operacional de falso positivo. Declara cómo tratas una alarma que empieza en fondo nominal y cruza a un evento, y eventos simultáneos de categorías distintas. Por ejemplo, etiqueta solapamientos por separado (un aviso puede tener más de una relación), reporta el número de avisos exclusivamente nominales y no los cuentes dos veces al medir la carga. Si se permite tolerancia temporal, fija la tolerancia antes del test y muestra sensibilidad; la versión sin tolerancia debe estar disponible.

**Métricas oficiales de referencia:** corrected event-wise precision/recall/F0.5, precisión de alarmas repetidas (alarming precision), channel-aware/subsystem-aware si hay scores por canal, ADTQC (timing) y affiliation-based métricas. No intentes reimplementar todas. Usa el código oficial; explica que F0.5 da más peso a precision que a recall y que una métrica por muestra puede ocultar eventos cortos. [Paper §3.3 y apéndice C.2](https://data.mlr.press/assets/pdf/v03-23.pdf#page=43).

Pruebas obligatorias con datos sintéticos simples antes de puntuación real: una alarma por anomalía, múltiples filas/canales con mismo ID, repetición de evento raro, fondo nominal, hueco, anotación solapada, evento de un instante, ventanas cruzando split, detector que alarma siempre y detector que no alarma nunca.

## Estadística y análisis

Calcula recuentos y, cuando tenga sentido, incertidumbre por evento. En M2 no proclames significancia por un puñado de averías. Para comparar dos métodos sobre M1, usa los mismos eventos y muestra tabla pareada (ambos detectan, solo A, solo B, ninguno), más análisis descriptivo de duración y avisos. Un bootstrap de bloques temporales o por grupos/clases podría ser útil si justificas independencia, tamaños, autocorrelación y sensibilidad. No uses un test t sobre millones de muestras correlacionadas como si fueran independientes.

# 8. Arquitectura de software recomendada

Python para los datos y experimentos. NumPy, pandas/Polars (elige uno primero), PyArrow/Parquet, scikit-learn, PyOD, matplotlib/seaborn o Plotly; pytest; CLI sencilla con argparse o Typer; YAML/TOML para configuraciones. Usa un entorno separado con conda/miniforge para el fork oficial (no actualices sus dependencias a ciegas) y otro para tu framework si hace falta. Un frontend TypeScript o Streamlit es opcional, solo si queda tiempo y aporta al análisis; un informe interactivo estático es suficiente.

Estructura propuesta de TU repo (no confundir con el de ESA):

```text
esa-adb-audit/
  README.md
  LICENSE
  CITATION.cff
  AGENTS.md
  protocol.md
  pyproject.toml
  configs/
    mission1_light.yaml
    mission1_full.yaml
    mission2_light.yaml
  manifests/
    datasets.json
    event_manifest.parquet
  src/esa_audit/
    data.py
    protocol.py
    detectors/
      globalstd.py
      isolation_forest.py
      external_smed.py
      robust_ool.py
    alarms.py
    evaluation.py
    report.py
    cli.py
  tests/
    fixtures/
    test_event_evaluation.py
    test_temporal_split.py
    test_alarm_merging.py
    test_no_leakage.py
  scripts/
  reports/
  results/    # resultados pequeños, no matrices enormes
  data/       # gitignored; gestionar localmente
```

Entregables esperados por corrida: `run.json` (dataset/version/hash, commit propio y de tercero, parámetros, seed, versión Python/deps, máquina, timestamps, entrada y split, exclusiones, tiempo y RAM), predicciones Parquet (locales), `event_results.csv`, `summary.json` con numeradores/denominadores, figuras, y un log. El reporte debe generarse de los archivos de salida, no escribirse a mano. La estructura y nombres son propuesta; no existen aún esos scripts ni esos comandos.

Objetivo de CLI para más adelante:

```bash
esa-audit manifest --config configs/mission1_light.yaml
esa-audit run --config configs/mission1_light.yaml --detector globalstd
esa-audit evaluate --run-id ID_DEL_RUN
esa-audit report --mission mission1 --subset light
```

**Página de resultados:**

- tabla clara por método, recursos y 3 métricas centrales;

- gráfico de recall de anomalías frente a carga nominal (Pareto);

- tabla de los eventos reales que falla cada método;

- tabla separada de avisos en raros, nuevos vs repetidos;

- visualización de 3–5 ejemplos temporales difíciles, como un reset planificado y uno inesperado;

- comparativa de cifras oficiales contra reproducidas y limitaciones;

- lista de ejecuciones fallidas por memoria, incompatibilidad, falta de código, etc.

No necesitas hacer un dashboard espectacular antes de saber si los números son correctos.

# 9. Arranca hoy: instrucciones prácticas

## Primeros 60–90 minutos

1. Abre y guarda los recursos principales y lee el resumen, introducción, §2–3, A.6 y D.4 del [paper oficial](https://data.mlr.press/assets/pdf/v03-23.pdf). No hace falta leer sus 76 páginas completas antes de empezar.

2. Descarga solo `ESA-Mission1.zip` desde [Zenodo v2](https://zenodo.org/records/15237121), comprueba el checksum anterior y descomprímelo en una carpeta con suficiente espacio.

3. En WSL2/Ubuntu, clona el benchmark oficial en una carpeta separada y fija el commit. Usa Miniforge/Conda y Docker si tienes ambos instalados. [Instrucciones WSL](https://learn.microsoft.com/windows/wsl/install) · [Docker Engine en Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Miniforge](https://github.com/conda-forge/miniforge).

4. Crea tu repo local vacío y redacta `protocol.md` antes de correr experimentos. No hay necesidad de hacer público nada todavía.

Comandos de referencia del README oficial (no los he ejecutado en tu PC):

```bash
git clone https://github.com/kplabs-pl/ESA-ADB.git
cd ESA-ADB
git rev-parse HEAD
conda env create --file environment.yml
conda activate timeeval
```

La instalación del entorno puede requerir resolver incompatibilidades; registra cualquier cambio. El fork local de TimeEval se importa desde la raíz del repo. No instalar TimeEval de PyPI para la réplica.

Desde la raíz, pon la carpeta `ESA-Mission1` dentro de `data/`. Según el README, la preparación oficial es:

```bash
cd notebooks/data-prep
python Mission1_semisupervised_prep_from_raw.py ../../data/ESA-Mission1
```

**Cuidado:** esta preparación completa puede tardar horas y ocupar mucho disco; inspecciona el script y la configuración antes. Si necesitas empezar con light exclusivamente, prepara solo ese subconjunto de forma trazable en una rama o script separado, anotando toda diferencia. Para Mission2 más tarde:

```bash
python Mission2_semiunsupervised_prep_from_raw.py ../../data/ESA-Mission2
```

Enlaces directos al código:

- [environment.yml](https://github.com/kplabs-pl/ESA-ADB/blob/main/environment.yml)

- [Mission1 prep](https://github.com/kplabs-pl/ESA-ADB/blob/main/notebooks/data-prep/Mission1_semisupervised_prep_from_raw.py)

- [Mission2 prep](https://github.com/kplabs-pl/ESA-ADB/blob/main/notebooks/data-prep/Mission2_semiunsupervised_prep_from_raw.py)

- [easy-example-experiment.py](https://github.com/kplabs-pl/ESA-ADB/blob/main/easy-example-experiment.py), ejemplo con datos de test para aprender la interfaz; puede requerir imagen Docker según configuración. No es aún benchmark ESA.

- [mission1_experiments.py](https://github.com/kplabs-pl/ESA-ADB/blob/main/mission1_experiments.py)

- [mission2_experiments.py](https://github.com/kplabs-pl/ESA-ADB/blob/main/mission2_experiments.py)

- [data/preprocessed/datasets.csv](https://github.com/kplabs-pl/ESA-ADB/blob/main/data/preprocessed/datasets.csv)

- [infer_anomaly_types.py](https://github.com/kplabs-pl/ESA-ADB/blob/main/scripts/infer_anomaly_types.py)

- [TimeEval-algorithms](https://github.com/kplabs-pl/ESA-ADB/tree/main/TimeEval-algorithms)

- [Resultados publicados](https://github.com/kplabs-pl/ESA-ADB/tree/main/results)

El README oficial explica cómo construir las imágenes de los métodos elegidos y advierte que en un PC normal puede ser necesario ejecutar uno por uno. No ejecutes las dos rejillas completas.

## Primer código propio

- Script de exploración: detecta columnas reales, tipos de datos, timestamps mínimo/máximo, frecuencia, canales objetivos y tamaños. Exporta una tabla de esquema.

- Script de manifiesto: agrupa anotaciones por ID y categoría, aplica split y canales de forma explícita, imprime contadores por clase. Compara con paper antes de evaluar modelos.

- Evaluador de tres métricas con fixtures pequeños. Probar antes de procesar 40 millones de valores.

- Un baseline con GlobalSTD o Robust OOL. Ejecuta un fragmento, después el conjunto completo light con configuración congelada.

**Primer hito:** al terminar el primer día de trabajo, al menos poder explicar las columnas y visualizar unas señales de M1 con anotaciones; no es necesario tener el entrenamiento completo terminado el primer día.

# 10. Plan de 4–5 semanas

| Semana | Resultado |
| - | - |
| 1 — 5 mañanas | Entorno operativo; M1 light descargada, versión y hash fijos; manifiesto de IDs con recuentos; GlobalSTD desde datos reales; evaluador con pruebas y primera tabla. |
| 2 | iForest/PCC/HBOS (según recursos) y OOL; réplica oficial y diferencias comprobadas; probar M1 full solo con algoritmos baratos. |
| 3 | Integrar SMED independiente (su adaptador, entorno, versiones, outputs); ejecutar métodos compatibles sobre M1 y luego M2 light. Guardar logs y consumo. |
| 4 | Congelar runs, tabla pareada de anomalías, desglose de raros/repetidos, auditoría de falsas alarmas y casos interesantes. Informe reproducible con figuras. |
| 5 (si disponible) | Verificación desde un entorno limpio, scripts de reproducción, CI con fixtures, README inglés, limitaciones, demo breve y presentación. Telemanom o análisis de full solamente si las tareas anteriores ya están cerradas. |

Tu objetivo mínimo es un estudio compacto que funcione, no intentar reproducir decenas de experimentos. Si el primer modelo no corre antes del final de semana 1, baja el volumen de datos y reduce número de métodos conservando el protocolo principal. Si solo tienes cuatro semanas, prioriza 4 métodos y no añadas frontend. Si tienes exámenes alrededor del 23–29 de enero y clases desde febrero, reserva las primeras mañanas para descargar y preparar; no dependas de tener días completos.

# 11. Cómo dar trabajo a varios agentes de código

Usa un único protocolo y un responsable de integración. A cada agente dale los mismos contratos de entrada/salida; no dejes que cada uno invente su propia semántica del test. Revisa personalmente todo resultado.

- Agente 1: datos y manifiesto. Descarga manual autorizada, checksum, schema, split, exclusiones y test de recuentos.

- Agente 2: evaluador, intervalos y pruebas unitarias. Datos sintéticos únicamente hasta que el contrato esté aprobado.

- Agente 3: baseline GlobalSTD/iForest, adaptador y registro de recursos. No cambia métricas ni splits.

- Agente 4: integración SMED/OOL y verificación de licencias. No modifica código externo sin documentar.

- Tú: decidir protocolo, revisar PRs/diffs, ejecutar corridas reales, interpretar todas las cifras, resolver discrepancias y escribir informe.

Al principio solo agentes 1 y 2; iniciar agentes de métodos sin manifiesto y contrato común puede crear trabajo duplicado. Usa Git branches o worktrees y merges pequeños, cada uno con tests reproducibles. Que los agentes no actualicen dependencias o scripts de evaluación de manera silenciosa.

**Texto inicial para pegar en AGENTS.md o mandar al agente principal:**

```text
Proyecto: ESA-ADB Audit, auditoría independiente y reproducible de
detección de anomalías en telemetría real de satélites.

Objetivo MVP: Mission1 light (canales 41–46), un baseline GlobalSTD,
manifiesto de eventos por ID/categoría, y evaluador con tres métricas:
recall de anomalías reales, proporción de eventos raros nominales que
provocan alarma y carga de alarmas fuera de anotaciones en periodos válidos.
El split temporal debe ser el del paper DMLR 2026. Validación solo antes
del test. No usar etiquetas del test para entrenamiento, preprocesamiento
ni ajustar el modelo. Si el algoritmo oficial usa una política distinta,
documentarla como carril de réplica, no mezclar con evaluación a ciegas.

Antes de implementar: leer el paper oficial, los scripts del benchmark
y el esquema real de datos, fijar commits y versión de Zenodo.
No inventar nombres de columnas, tamaños, cifras o resultados.
No descargar todas las misiones. No ejecutar el grid completo.
Disco y RAM limitados (32 GB RAM, RTX 3060 Ti).
No publicar datasets, archivos grandes ni credenciales.

Cada cambio debe incluir pruebas; cada ejecución debe guardar configuración,
seed, versiones, IDs elegibles, exclusiones, tiempo y métricas.
Un evento puede abarcar varios canales, fragmentos o solapamientos:
contar por ID, no por fila. Nunca elegir umbrales mirando test.
Las faltas de datos y eventos inválidos se tratan explícitamente.
Usar el tiempo del dataset; no convertir a meses operativos de satélite.

Entrega incremental: primer manifiesto, fixtures, baseline, luego métodos
de distintos autores. Respeta las licencias y conserva atribuciones.
No presentar métricas estimadas como medidas. Mantener el README y protocol.md.
```

**Primer encargo concreto para el agente de datos:** «Explora la estructura de ESA-Mission1 de Zenodo v2 y el código oficial. Crea un script de inspección y un manifiesto de eventos elegibles para Mission1 light. No descargues Mission2 ni entrenes. Valida 29 anomalías y 36 raros del paper; si no coinciden, imprime eventos, motivos y diferencia, sin manipular las etiquetas para forzar el número. Añade pruebas con fixtures mínimos y documenta comandos reproducibles».

# 12. Criterios de calidad y defensa en entrevista

Mi nota provisional original era 11/14: aporta problema real (2), datos disponibles (2), evaluación cuantitativa (2), alcance con riesgo de hardware (1), defensa técnica que exige aprender estadística e interpretación (1), hueco útil pero precedentes cercanos (1), ejecución asistida por agentes viable (2). Es una valoración, no una calificación de ESA.

**El mejor argumento para NO hacerlo:** los autores oficiales ya separan anomalías reales en D.4, y Brancato et al. ya reproducen y comparan métodos. Si acabas simplemente ejecutando los scripts disponibles y copiando sus gráficos, no tendrás suficiente aportación. La novedad defendible está en la auditoría cruzada, el control de denominadores/versión y el coste desglosado de raros y alarmas nominales; no en usar la palabra ESA.

En una entrevista deberías poder responder sin los agentes:

1. ¿Por qué una alta accuracy puede resultar inútil cuando las anomalías son raras?

2. ¿Qué diferencia hay entre un evento raro nominal y una avería real?

3. ¿Por qué un split aleatorio o un umbral elegido con test arruinan la validez?

4. ¿Cómo haces comparables predicciones de frecuencias distintas y evitas contar un mismo fallo varias veces?

5. ¿Por qué 4/4 anomalías detectadas no demuestra fiabilidad?

6. ¿Qué resultados oficiales pudiste reproducir y qué difirió? ¿Cómo comprobaste que el evaluador era correcto?

7. ¿Qué elegirías para un operador si un método detecta más averías a costa de una gran cantidad de avisos?

El README final debe decir exactamente qué se ejecutó y qué no, qué hipótesis se comprobaron, qué resultados son valores medidos y cómo reproducir cada tabla. Si tus resultados muestran que un baseline sencillo es más útil que una red sofisticada en algunas condiciones, eso es un hallazgo. Si no gana ningún método, también puedes aportar un resultado negativo útil.

**Título en inglés para GitHub/portfolio:** ESA-ADB Audit: Reproducible Evaluation of Real Faults, Rare Nominal Events and Alarm Burden in Spacecraft Telemetry.

**Pitch veraz antes de medir:** I'm building an independent, reproducible evaluation of published spacecraft anomaly detection methods using ESA-ADB. Instead of combining all unusual events in one score, I measure how accurately detectors find real faults, how often they alarm on rare but nominal operations, and how much alarm burden they create in unannotated periods. The work focuses on comparable protocols and reproducibility on consumer hardware.

# 13. Orden recomendado de lectura

1. [Paper DMLR 2026](https://data.mlr.press/assets/pdf/v03-23.pdf): resumen, §2, §3, A.6, C.2, D.4 y D.7–D.8; tablas 18–19, 21–25.

2. [Repositorio ESA](https://github.com/esa/anomaly-dataset) y [Zenodo v2](https://zenodo.org/records/15237121): archivos y licencia.

3. [KP Labs ESA-ADB](https://github.com/kplabs-pl/ESA-ADB): instalación, datasets y scripts de ejecución. [OpenReview](https://openreview.net/forum?id=bbpRMoatVO) contiene revisión del artículo DMLR.

4. [Brancato et al. DOI](https://doi.org/10.1016/j.ast.2026.113957) y [código SMED/OOL](https://github.com/Alessandro-Lucchetti/esa-adb-benchmarking): más reproducibilidad de otros autores.

5. [JSempereH](https://github.com/JSempereH/ESA-ADB-anomaly-detection): por qué hay que diferenciar protocolos.

6. [Li et al.](https://www.mdpi.com/2226-4310/13/11/1051): denominadores y comparación de análisis.

7. [Telemanom original](https://arxiv.org/abs/1802.04431), [TimeEval](https://github.com/TimeEval/TimeEval), [PyOD](https://github.com/yzhao062/pyod): aprendizaje de los baselines.

Todas las fuentes citadas se localizaron durante la investigación del 21–26 de diciembre de 2026; las fuentes oficiales principales se contrastaron el 26 de diciembre. Las demás cifras de trabajos previos corresponden a sus autores y no se han replicado por cuenta propia. Si hay una discrepancia o una versión nueva, la fuente y el protocolo concretos deben fijarse antes de emitir conclusiones.
