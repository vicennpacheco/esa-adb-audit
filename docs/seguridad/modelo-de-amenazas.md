# Modelo de amenazas de ESA-ADB Audit

Fecha: 2026-12-27 · Rama base: `fase4/integracion` · Referencia: [#35](https://github.com/vicennpacheco/esa-adb-audit/issues/35)

## 1. Qué protegemos

1. **Equipo local y corredores de CI:** evitar ejecución de código arbitrario, escritura fuera de la carpeta destino y agotamiento de memoria al procesar archivos o dependencias.
2. **Integridad de la memoria del operador:** evitar que una respuesta falsa o errónea haga que la memoria silencie averías reales.
3. **Validez científica del experimento:** evitar fugas de datos del periodo de test, alteraciones silenciosas de etiquetas o manipulación de métricas y resultados.
4. **Higiene y privacidad del repositorio:** evitar que entren en Git secretos, correos personales o archivos del dataset.

## 2. De quién nos protegemos y qué queda fuera

**Orígenes de amenaza:** archivos descargados modificados o maliciosos (ZIP, pickles, pesos de modelos), paquetes de terceros o acciones de CI comprometidas, páginas externas abiertas en el mismo navegador que la futura herramienta web local, operadores equivocados o maliciosos que marcan averías como normales, y manipulación accidental o deliberada de etiquetas o informes.

**Fuera de alcance:** uso en satélites operativos reales, despliegue en la nube multiusuario, gestión de cuentas y permisos, y ataques con acceso local ya comprometido en el equipo del usuario (ver [diseño](../superpowers/specs/2026-12-26-esa-adb-audit-design.md)).

## 3. Riesgos, defensas actuales y qué falta

### 3.1 Datos descargados (ZIP hostiles e integridad)

- **Qué puede pasar:** un ZIP manipulado puede escribir fuera de la carpeta de salida (*Zip Slip* con `../`, rutas absolutas o unidades de Windows `C:`), sobrescribir etiquetas con miembros duplicados o colisiones de mayúsculas/minúsculas, agotar la RAM con una bomba de descompresión (Deflate o Deflate64), o acabar por error en Git.
- **Qué lo impide hoy:**
  - Comprobación del MD5 oficial de Zenodo v2 antes de preparar o convertir (`src/esa_audit/archive.py:18-21,59-72,318`; `src/esa_audit/cli.py:35`).
  - Rechazo de rutas con `..`, absolutas, `\` o `:` y comprobación `is_relative_to` antes de escribir (`src/esa_audit/archive.py:38-56,82,249,275,330,358`).
  - Rechazo de nombres duplicados exactos y por colisión de mayúsculas/minúsculas (`src/esa_audit/archive.py:84-88,250-266,331-345`).
  - Límite de tamaño por miembro `MAX_MEMBER_SIZE = 512 MiB` (~5× el mayor miembro de `ESA-Mission1.zip`, `channel_74.zip` con 106,5 MB; con margen para `ESA-Mission2.zip` de 4,1 GB) y corte temprano durante la descompresión en `zlib` (`max_length`) e `inflate64` (bloques de 32 B), además de comprobación de tamaño y CRC-32 (`src/esa_audit/archive.py:27-31,93-96,154-201`).
  - Escritura atómica en archivo temporal y `os.replace` (`src/esa_audit/archive.py:204-235`).
  - Exclusión de `data/`, `*.zip`, `*.parquet`, `*.pkl` y límite de 1 MB por archivo en Git (`.gitignore:1-12`; `tests/repo_hygiene.py:4-18`).
- **Qué falta:** migrar a SHA-256 si Zenodo lo publica (MD5 no resiste colisiones elegidas), comprobar hash al ingerir predicciones de Telemanom (`src/esa_audit/telemanom.py`), acotar también el ZIP interno antes de `pd.read_pickle`, y repasar el historial de Git en busca de correos o datos personales (#28).

### 3.2 Pickles y modelos preentrenados

- **Qué puede pasar:** deserializar un `.pkl` no verificado o un modelo PyTorch en formato pickle permite ejecución remota de código (RCE); cargar un modelo con código remoto habilitado ejecuta scripts de terceros.
- **Qué lo impide hoy:**
  - `convert_channels` verifica el MD5 del ZIP antes de abrir ningún archivo o invocar `pd.read_pickle`, y convierte los canales a Parquet (`src/esa_audit/archive.py:284,318,364`). Una prueba verifica con una carga simulada que un MD5 erróneo nunca ejecuta `pd.read_pickle` (`tests/test_archive.py:113-119,227-253`).
  - TSPulse se descarga con revisión fija por commit, `use_safetensors=True` y `trust_remote_code=False` (`tools/tspulse/embed.py:11-13,25-32`).
- **Qué falta:** si el propio archivo oficial de Zenodo estuviese comprometido antes de publicar su MD5, la suma no protegería; para datasets de terceros habría que ejecutar la conversión inicial en un contenedor aislado sin red.

### 3.3 Dependencias (cadena de suministro)

- **Qué puede pasar:** vulnerabilidades conocidas en paquetes transitivos o código malicioso introducido en una actualización automática no revisada.
- **Qué lo impide hoy:**
  - Tres entornos separados con lockfiles (`uv.lock`, `tools/smed/uv.lock`, `tools/tspulse/uv.lock`) instalados con `uv sync --locked` (`.github/workflows/ci.yml:24,37`).
  - Dependencia Git de `tsadbench` fijada al commit completo (`tools/smed/pyproject.toml:7`).
  - Escaneo automático de los tres `uv.lock` en CI con `osv-scanner` v2.8.1 verificado por SHA-256 (`.github/workflows/ci.yml:40-63`) y avisos semanales agrupados mediante `.github/dependabot.yml:1-38`.
- **Qué falta:** el paquete principal (`uv.lock`) tiene 0 vulnerabilidades conocidas, pero los entornos aislados arrastran avisos previos de terceros (`tools/smed/uv.lock`: `pillow 12.3.0/13.0.0`, `pyarrow 23.0.0`; `tools/tspulse/uv.lock`: `setuptools 81.0.0`, `torch 2.11.0+cpu`). Ninguno es explotable en nuestro código actual, pero deben resolverse en un PR dedicado para retirar `continue-on-error: true` de `.github/workflows/ci.yml:60` y bloquear también esos entornos.

### 3.4 CI y funciones dependientes de visibilidad pública

- **Qué puede pasar:** robo de `GITHUB_TOKEN`, sustitución maliciosa de una etiqueta mutable de una Action, trabajos colgados o filtración de secretos en commits.
- **Qué lo impide hoy:**
  - Permiso mínimo `permissions: contents: read` (`.github/workflows/ci.yml:8-9`), `persist-credentials: false` en todos los `checkout` y `timeout-minutes` en todos los trabajos (`.github/workflows/ci.yml:14,20-23,31-36,42,47-49,67,72-75`).
  - Todas las Actions fijadas por SHA completo de 40 caracteres con la versión en comentario.
  - Búsqueda de secretos en todo el historial con `gitleaks` v8.30.1 verificado por SHA-256 (`fetch-depth: 0`, `--redact`) sin cuentas ni tokens (`.github/workflows/ci.yml:65-83`).
- **Qué falta (solo gratis cuando el repositorio sea público):** en un repositorio privado gratuito de GitHub **no funcionan gratis** ni **CodeQL (Code Scanning)** ni **GitHub Secret Scanning / Push Protection** (requieren planes de pago). Al hacer público el repositorio conviene: (1) activar un flujo de CodeQL para Python, (2) activar Secret Scanning y Push Protection en GitHub, (3) activar Dependabot security updates y Private Vulnerability Reporting, y (4) proteger `main` exigiendo checks en verde.

### 3.5 Herramienta web local

- **Qué puede pasar:** exposición a la red local (`0.0.0.0`), peticiones CSRF desde otra pestaña del navegador para marcar averías como normales, ataques de *DNS rebinding* con cabecera `Host` falsa, inyección SQL en SQLite, XSS al mostrar textos o borrado sin rastro de decisiones pasadas.
- **Qué lo impide hoy:**
  - Escucha únicamente en `127.0.0.1` (`src/esa_audit/tool/__main__.py:16,47`).
  - Rechaza otros nombres de dominio con `TrustedHostMiddleware` (`127.0.0.1`, `localhost`), exige `Content-Type: application/json` en todo `POST` para bloquear formularios CSRF, añade `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'`, `X-Content-Type-Options: nosniff` y `Cache-Control: no-store`, y desactiva `/docs` y `/redoc` para no cargar scripts externos (`src/esa_audit/tool/app.py:14-18,24,29-38`).
  - Valida las respuestas con `Literal["normal", "anomaly", "withdrawn"]` y `CHECK` en SQLite, usa consultas SQL parametrizadas (`?`), solo inserta filas nuevas en `answers` (sin `UPDATE` ni `DELETE`), vincula cada sesión a la huella SHA-256 de la fuente (`fingerprint`) y escapa toda la interfaz mediante `textContent` sin `innerHTML` (`src/esa_audit/tool/app.py:57`; `src/esa_audit/tool/session.py:16,29-33,45-51,72-109`; `src/esa_audit/tool/static/app.js:1`).
  - La carga de datos reales rechaza el periodo de test (`src/esa_audit/tool/sources.py:194-200`).
  - Cada POST exige el `Origin` exacto de la página (esquema, nombre y puerto). Si aparece `Sec-Fetch-Site`, debe indicar `same-origin`. Un programa local puede enviar ambas cabeceras a voluntad.
  - Cada ejecución encadena decisiones y respuestas con SHA-256. Se comprueban todas al abrir y la activa antes de añadir filas. Una base antigua sin huellas se conserva y se pide otra ruta.
- **Límites:** se detectan ediciones accidentales, borrados intermedios y cambios de orden. Quien pueda reescribir SQLite puede recalcular la cadena o borrar el final. Para detectar esos cambios, guarda fuera la salida de `--verify` al cerrar y compárala antes de continuar.

### 3.6 Respuestas falsas del operador que envenenan la memoria

- **Qué puede pasar:** marcar por error o mala fe una avería como «normal» introduce ese descriptor en `NearestMemory` y puede silenciar averías futuras similares.
- **Qué lo impide hoy:**
  - Cada silencio devuelve la clave (`reason`) del ejemplo que lo causó para poder auditarlo (`src/esa_audit/memory.py:72-87`), el modo contraste exige estar más cerca de un normal que de cualquier avería confirmada (`src/esa_audit/memory.py:85-86`) y `learning=False` congela la memoria (`src/esa_audit/memory.py:89-91`).
  - En la herramienta, las respuestas se pueden corregir o retirar (`withdrawn`) conservando el historial, y cualquier silencio previo contradicho por una respuesta posterior se marca para revisión (`review`, `src/esa_audit/tool/session.py:16,104-109,189`).
  - Los raros solapados con averías nunca entran como «normales» en el histórico ni en el operador simulado (`src/esa_audit/experiment.py:64-71`; `src/esa_audit/replay.py:113-116`).
- **Qué falta:** `NearestMemory.learn` acepta cualquier etiqueta sin límite ni confirmación (`src/esa_audit/memory.py:89-95`), y falta medir experimentalmente cuántas averías se pierden al inyectar respuestas erróneas del operador (#35).

### 3.7 Etiquetas o resultados manipulados

- **Qué puede pasar:** fuga del periodo de test al elegir parámetros, edición manual de etiquetas para mejorar métricas o presentación de un resultado generado con parámetros distintos a los congelados.
- **Qué lo impide hoy:**
  - Cortes de test fijos en código (`src/esa_audit/manifest.py:10-13,150`) y guardas contra el periodo de test en experimentos, selección, herramienta, SMED y TSPulse (`src/esa_audit/experiment.py:113-114`; `src/esa_audit/selection.py:25-26`; `src/esa_audit/tool/sources.py:194-200`; `tools/smed/run_smed.py:170-173,283`; `tools/tspulse/embed.py:14,77-78`).
  - Candado de protocolo congelado: exige el archivo confirmado en `HEAD` sin cambios locales en `src`, `tools`, `pyproject.toml` ni `uv.lock`, verifica la corrida planeada y registra de forma atómica (`open("x")`) la ejecución única con `commit` y `protocol_hash` (`src/esa_audit/protocol.py:16,62-199`).
  - Validación de categorías, duplicados, IDs y orden estrictamente causal en `manifest.py:98-120`, `replay.py:69-83,173-199` y `evaluation.py:54-95`, con tasas expresadas siempre como numerador/denominador (`src/esa_audit/evaluation.py:14-24`).
  - Procedencia con SHA-256 en SMED (`tools/smed/run_smed.py:81-167,266-344`): junto a cada Parquet de alarmas escribe de forma atómica un JSON con misión, fechas, canales, parámetros, versiones, `commit`, `uncommitted_changes` y el SHA-256 de las etiquetas, de cada canal leído y del Parquet de salida.
  - Procedencia en `run.json` (`src/esa_audit/training.py:157-250,783-828`): guarda de forma atómica el SHA-256 de `labels.csv`, `anomaly_types.csv`, `channels.csv`, cada canal leído, los Parquet de SMED, sus JSON de procedencia (o «origen no registrado» con alarmas anteriores) y los archivos de salida. Las huellas se calculan por bloques sobre los mismos bytes usados (lectura en flujo para los CSV y doble comprobación sobre el mismo descriptor abierto para los Parquet).
  - Verificación con `python -m esa_audit.provenance --run CARPETA` (`src/esa_audit/provenance.py:84-142,243-420`), que recalcula las huellas por bloques, señala qué coincide, qué cambió y qué falta, y termina con código de salida distinto de 0 si algo cambió (o si falta un archivo registrado).
- **Límites:** una huella SHA-256 detecta cambios accidentales, ediciones parciales y mezclas entre corridas, pero no impide que quien puede reescribir tanto los archivos como `run.json` (y los JSON de SMED) recalcule las huellas para que vuelvan a coincidir. Para detectar esa reescritura completa hace falta conservar fuera la huella de `run.json` o del informe. Además, las mediciones anteriores a este cambio siguen siendo válidas pero no tienen registradas las huellas de etiquetas, canales ni origen de SMED.
- **Qué falta:** extender el mismo registro de huellas de entrada y salida al futuro corredor del periodo de test cuando se implemente, y completar la revisión final por un modelo de otro proveedor antes de publicar (#35).
