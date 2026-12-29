# Modelo de amenazas de ESA-ADB Audit

Fecha: 2026-12-27 · Rama base: `main` · Referencia: [#35](https://github.com/vicennpacheco/esa-adb-audit/issues/35)

Revisión del 2026-12-29 por un modelo de otro proveedor (Gemini Neon): cuatro fallos de gravedad baja en la sesión y el arranque de la herramienta (`src/esa_audit/tool/session.py`, `src/esa_audit/tool/__main__.py`) y en la lectura de los ZIP (`src/esa_audit/archive.py`). Los cuatro se reprodujeron con datos inventados. El de los ZIP está corregido. Los otros tres son límites que se explican en el apartado 3.5.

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
  - Comprobación del MD5 oficial de Zenodo v2 antes de preparar o convertir (`src/esa_audit/archive.py:19-22,63-84,344`; `src/esa_audit/cli.py:35`).
  - Rechazo de rutas con `..`, absolutas, `\` o `:` y comprobación `is_relative_to` antes de escribir (`src/esa_audit/archive.py:42-60,94,261,287,356,384`).
  - Rechazo de nombres duplicados exactos y por colisión de mayúsculas/minúsculas (`src/esa_audit/archive.py:96-100,262-278,357-371`).
  - Límite de tamaño por miembro `MAX_MEMBER_SIZE = 512 MiB` (~5× el mayor miembro de `ESA-Mission1.zip`, `channel_74.zip` con 106,5 MB; con margen para `ESA-Mission2.zip` de 4,1 GB) y corte temprano durante la descompresión en `zlib` (`max_length`) e `inflate64` (bloques de 32 B), además de comprobación de tamaño y CRC-32 (`src/esa_audit/archive.py:28-32,106-109,153-207`).
  - Límite propio para el ZIP interior de cada canal: un solo miembro, sin comprimir o con Deflate, de `MAX_PICKLE_SIZE = 2 GiB` como máximo, y descompresión cortada en el tamaño declarado. Si está cifrado, se rechaza con el mismo tipo de error que los demás fallos (`src/esa_audit/archive.py:33-35,294-317`). No se ha comprobado con los canales reales: si alguno lo supera, la conversión se para con un mensaje y no escribe ese canal. Solo acota la memoria. Un pickle puede ejecutar código, y contra eso la defensa es el MD5.
  - Escritura atómica en archivo temporal y `os.replace` (`src/esa_audit/archive.py:212-247`).
  - Exclusión de `data/`, `*.zip`, `*.parquet`, `*.pkl` y límite de 1 MB por archivo en Git (`.gitignore:1-12`; `tests/repo_hygiene.py:4-18`).
  - `read_scores` (`src/esa_audit/telemanom.py`) exige el SHA-256 esperado del CSV de Telemanom y lo comprueba antes de pasar el mismo archivo a pandas. Los [enlaces de los autores](https://github.com/kplabs-pl/ESA-ADB/blob/main/results/README.md) no indican huellas. Al obtener cada CSV por primera vez, hay que guardar su huella por separado. Solo detecta cambios posteriores y no acredita el origen de la primera copia.
- **Qué falta:** migrar a SHA-256 si Zenodo lo publica (MD5 no resiste colisiones elegidas) y repasar el historial de Git en busca de correos o datos personales (#28).

### 3.2 Pickles y modelos preentrenados

- **Qué puede pasar:** deserializar un `.pkl` no verificado o un modelo PyTorch en formato pickle permite ejecución remota de código (RCE); cargar un modelo con código remoto habilitado ejecuta scripts de terceros.
- **Qué lo impide hoy:**
  - `convert_channels` verifica el MD5 del ZIP antes de abrir ningún archivo o invocar `pd.read_pickle`, y convierte los canales a Parquet (`src/esa_audit/archive.py:308,344,390`). Una prueba verifica con una carga simulada que un MD5 erróneo nunca ejecuta `pd.read_pickle` (`tests/test_archive.py:126-133,249-276`).
  - El ZIP se abre una sola vez: se calcula el MD5, se vuelve al principio y se lee ese mismo archivo abierto (`src/esa_audit/archive.py:63-79,343-351`). Así, poner otro archivo en la misma ruta después de la comprobación no cambia lo que se convierte. No protege de un programa local que reescriba el contenido del mismo archivo mientras se convierte.
  - TSPulse se descarga con revisión fija por commit, `use_safetensors=True` y `trust_remote_code=False` (`tools/tspulse/embed.py:11-13,25-32`).
- **Qué falta:** si el propio archivo oficial de Zenodo estuviese comprometido antes de publicar su MD5, la suma no protegería; para datasets de terceros habría que ejecutar la conversión inicial en un contenedor aislado sin red.

### 3.3 Dependencias (cadena de suministro)

- **Qué puede pasar:** vulnerabilidades conocidas en paquetes transitivos o código malicioso introducido en una actualización automática no revisada.
- **Qué lo impide hoy:**
  - Tres entornos separados con lockfiles (`uv.lock`, `tools/smed/uv.lock`, `tools/tspulse/uv.lock`) instalados con `uv sync --locked` (`.github/workflows/ci.yml:24,37`).
  - Dependencia Git de `tsadbench` fijada al commit completo (`tools/smed/pyproject.toml:7`).
  - Escaneo automático de los tres `uv.lock` en CI con `osv-scanner` v2.8.1 verificado por SHA-256 (`.github/workflows/ci.yml:40-63`) y avisos semanales agrupados mediante `.github/dependabot.yml:1-38`.
- **Qué falta:** el paquete principal (`uv.lock`) tiene 0 vulnerabilidades conocidas, pero los entornos aislados conservan 5 avisos de terceros que hoy no se pueden quitar: en `tools/smed/uv.lock`, `pillow 13.0.0` (sin versión arreglada) y `pyarrow 23.0.0` (versión exacta exigida por `tsadbench`); en `tools/tspulse/uv.lock`, `torch 2.11.0+cpu` (tope exigido por `granite-tsfm`) y `setuptools 81.0.0` con 2 avisos (tope exigido por `torch`). Nuestro código no llama a las funciones afectadas, según la revisión del PR 79. Mientras sigan abiertos, el escaneo de esos dos entornos informa pero no bloquea (`continue-on-error: true` en `.github/workflows/ci.yml:61`).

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
  - Escucha únicamente en `127.0.0.1` (`src/esa_audit/tool/__main__.py:18,81`).
  - Rechaza otros nombres de dominio con `TrustedHostMiddleware` (`127.0.0.1`, `localhost`), exige `Content-Type: application/json` en todo `POST` para bloquear formularios CSRF, añade `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'`, `X-Content-Type-Options: nosniff` y `Cache-Control: no-store`, y desactiva `/docs` y `/redoc` para no cargar scripts externos (`src/esa_audit/tool/app.py:15-19,39-40,44-60,63`).
  - Valida las respuestas con `Literal["normal", "anomaly", "withdrawn"]` y `CHECK` en SQLite, usa consultas SQL parametrizadas (`?`), solo inserta filas nuevas en `answers` (sin `UPDATE` ni `DELETE`), vincula cada sesión a la huella SHA-256 de la fuente (`fingerprint`) y escapa toda la interfaz mediante `textContent` sin `innerHTML` (`src/esa_audit/tool/app.py:29-30`; `src/esa_audit/tool/session.py:19,24-40,135-143,251-264`; `src/esa_audit/tool/static/app.js:1`).
  - La carga de datos reales rechaza el periodo de test (`src/esa_audit/tool/sources.py:199-205`).
  - Cada POST exige el `Origin` exacto de la página (esquema, nombre y puerto). Si aparece `Sec-Fetch-Site`, debe indicar `same-origin`. Un programa local puede enviar ambas cabeceras a voluntad.
  - Cada POST admite como mucho 1.024 bytes, contados según llegan: el límite vale igual sin `Content-Length` o por trozos. Los campos desconocidos se rechazan con un 422 (`src/esa_audit/tool/app.py:20-30,41`). El límite lo aplica FastAPI con `max_body_size`. Existe en la versión fijada en `uv.lock`, pero una antigua lo ignoraría sin avisar, así que la herramienta se instala con `uv sync --locked`.
  - Cada ejecución encadena decisiones y respuestas con SHA-256. Se comprueban todas al abrir y al empezar una ejecución nueva, y la activa antes de añadir filas y antes de enseñar el estado o un aviso (`src/esa_audit/tool/session.py:81-123,226-234,389,414`). Con 500 decisiones y 500 respuestas sintéticas, la comprobación tarda unos 8 ms y el estado completo 49 ms (mediana de 20). Una base antigua sin huellas se conserva y se pide otra ruta.
  - Un archivo junto a la base, `<base>.tips.json`, recuerda cuántas entradas tiene cada ejecución y la huella de la última (`src/esa_audit/tool/session.py:53-78,216-249`). La cadena tiene que contener esa entrada, así que borrar o cambiar el final para la herramienta y `--verify`. Se escribe después de guardar en SQLite, de una sola vez y por turnos, para que dos sesiones abiertas no lo hagan retroceder. Si desaparece con la herramienta abierta, se para. La base puede ir por delante del archivo: una entrada tras un corte de luz, o varias si el archivo no se pudo escribir varias veces seguidas (por ejemplo, con el disco lleno). La herramienta avisa de cada escritura fallida, y el archivo se pone al día en la siguiente que funcione o al abrir. No se exige un máximo porque rechazaría bases buenas.
  - El reloj se reconstruye con la hora de la última decisión encadenada (`src/esa_audit/tool/session.py:266-276`). Mientras quede algún aviso por decidir, cambiar el reloj guardado en `runs` no enseña señal posterior. Se eligió esto y no meterlo en la cadena porque no cambia el formato de las bases existentes. Hay una excepción: con todos los avisos decididos, el reloj guardado dice si el operador llegó al final de la grabación. Si alguien lo pone a mano en el final, la herramienta da la ejecución por terminada y enseña la señal posterior al último aviso. `--verify` no lo nota. No altera ninguna decisión, porque no queda ninguna, y el operador ve lo mismo al avanzar una vez más.
- **Si falta el archivo:** una base anterior a este cambio se abre, pero la herramienta y `--verify` avisan de que no pueden saber si se perdieron sus últimas entradas. Al abrirla se crea el archivo y queda vigilada desde ese momento. Por eso, borrar a la vez el archivo y el final de la base solo produce ese aviso. Un archivo ilegible no se ignora: la herramienta se para.
- **Si el archivo existe pero le falta una ejecución:** `--verify` avisa y devuelve 0, no 1. Un corte de luz justo al empezar una ejecución nueva deja la base igual que si alguien añade a mano una ejecución vacía en `runs`: rechazar una obligaría a rechazar la otra. Al abrir, la herramienta sigue con la ejecución más reciente, que está vacía, y añade su final al archivo, así que el aviso no se repite. La anterior no se borra y sigue saliendo en `--verify`, pero la herramienta no permite volver a ella. Si `--verify` enseña una ejecución con 0 entradas que nadie empezó, hay que sospechar.
- **Límites:** esto detecta pérdidas y ediciones accidentales, no protege frente a alguien con control del equipo, que puede reescribir la base y el archivo juntos y recalcular las huellas. Para detectar eso, guarda fuera del equipo la salida de `--verify` al cerrar y compárala antes de continuar.

### 3.6 Respuestas falsas del operador que envenenan la memoria

- **Qué puede pasar:** marcar por error o mala fe una avería como «normal» introduce ese descriptor en `NearestMemory` y puede silenciar averías futuras similares.
- **Qué lo impide hoy:**
  - Cada silencio devuelve la clave (`reason`) del ejemplo que lo causó para poder auditarlo (`src/esa_audit/memory.py:102-121`), el modo contraste exige estar más cerca de un normal que de cualquier avería confirmada (`src/esa_audit/memory.py:118-120`) y `learning=False` congela la memoria (`src/esa_audit/memory.py:125-126`).
  - En la herramienta, las respuestas se pueden corregir o retirar (`withdrawn`) conservando el historial, y cualquier silencio previo contradicho por una respuesta posterior se marca para revisión (`review`, `src/esa_audit/tool/session.py:19,285-292,362-384`).
  - Un raro que se solapa con una avería nunca entra como «normal» en el histórico (`event_examples` en `src/esa_audit/experiment.py`). El operador simulado responde por aviso: si en la ventana del aviso hay una avería, contesta «avería» (`_resolve_feedback` en `src/esa_audit/replay.py`). Si el raro dura más que la avería, otro aviso suyo que no la toque sí puede aprenderse como normal.
- **Qué falta:** `NearestMemory.learn` acepta cualquier etiqueta sin límite ni confirmación (`src/esa_audit/memory.py:123-129`). La medición ya está hecha, con un **ejemplo sintético** ([respuestas-falsas.md](respuestas-falsas.md)): mentir sobre una avería cuesta en total 2 de 3 averías avisadas con la memoria simple y 1 de 3 con contraste, frente a 0 de 3 con respuestas correctas. Eso no estima el riesgo en telemetría real. Quedan por estudiar las dos defensas que propone: pedir una segunda confirmación antes de aprender un normal y revisar una muestra de los silencios.

### 3.7 Etiquetas o resultados manipulados

- **Qué puede pasar:** fuga del periodo de test al elegir parámetros, edición manual de etiquetas para mejorar métricas o presentación de un resultado generado con parámetros distintos a los congelados.
- **Qué lo impide hoy:**
  - Cortes de test fijos en código (`src/esa_audit/manifest.py:10-13,150`) y guardas contra el periodo de test en experimentos, selección, herramienta, SMED y TSPulse (`src/esa_audit/experiment.py:147-148`; `src/esa_audit/selection.py:29-30`; `src/esa_audit/tool/sources.py:199-205`; `tools/smed/run_smed.py:53-60,192`; `tools/tspulse/embed.py:14,77-78`).
  - Candado de protocolo congelado (`src/esa_audit/protocol.py`, `src/esa_audit/final_test.py`): exige el commit aprobado, ya en `origin/main` y sin cambios ni archivos sueltos. Todos los parámetros salen del JSON de ese commit, que también lleva el SHA-256 de cada archivo de entrada. El protocolo real solo admite los valores elegidos en entrenamiento.
  - Una sola reserva para todo el estudio, `test-runs/final.json`, en el directorio de `git rev-parse --git-common-dir` que comparten los worktrees. La misma ejecución puede continuar tras un corte. Otra distinta exige commit nuevo, salida nueva y motivo escrito, y conserva una copia de la anterior. SMED solo acepta el periodo de test con esa reserva abierta y las mismas fechas, canales y hueco (`validate_claim` en `tools/smed/run_smed.py`).
  - Validación de categorías, duplicados, IDs y orden estrictamente causal en `src/esa_audit/manifest.py:100-123`, `src/esa_audit/replay.py:70-86,175-200` y `src/esa_audit/evaluation.py:54-95`, con tasas expresadas siempre como numerador/denominador (`src/esa_audit/evaluation.py:14-24`).
  - Procedencia con SHA-256 en SMED (`tools/smed/run_smed.py:38-43,199-262`): escribe primero el Parquet de alarmas y luego un JSON con misión, fechas, canales, parámetros, versiones, `commit`, `uncommitted_changes` y el SHA-256 de las etiquetas, de cada canal leído (por bloques sobre el mismo archivo abierto) y del Parquet de salida.
  - Procedencia en `run.json` (`src/esa_audit/training.py:223-232,263-267,735-768,852-897`): guarda sin rutas absolutas el SHA-256 de `labels.csv`, `anomaly_types.csv`, `channels.csv` (leídos una sola vez), de cada canal leído (por bloques sobre el mismo archivo abierto), de los Parquet de SMED, de sus JSON si existen (o «origin not recorded» con alarmas anteriores) y de los archivos de salida.
  - Verificación con `python -m esa_audit.provenance --run CARPETA --data DATOS` (`src/esa_audit/provenance.py:25-108`), que recalcula las huellas por bloques, señala qué coincide, qué cambió, qué falta y qué no estaba registrado, y devuelve código de salida `1` si algo cambió o falta.
- **Límites del candado:** está pensado para evitar errores, no para frenar a quien quiera saltárselo. Otro clon tiene su propio registro. Borrar a mano el registro del primer intento permite repetirlo. En un clon sin remotos, un protocolo que diga `invented` por error con datos reales no se detecta. Además, `git update-index --assume-unchanged` puede ocultar cambios locales en archivos versionados a la comprobación con `git status`.
- **Límites:** una huella SHA-256 detecta cambios accidentales, ediciones parciales y mezclas entre corridas, pero no impide que quien puede reescribir tanto los archivos como `run.json` (y los JSON de SMED) recalcule las huellas para que vuelvan a coincidir. Para detectar esa reescritura completa hace falta conservar fuera la huella de `run.json` o del informe. Además, las mediciones anteriores a este cambio siguen siendo válidas pero no tienen registradas las huellas de etiquetas, canales ni origen de SMED.
- **Prueba final:** el programa registró las huellas de entrada y salida en su [`run.json`](../resultados/prueba-final/run.json), y un modelo de otro proveedor revisó el proyecto antes de publicarlo.
