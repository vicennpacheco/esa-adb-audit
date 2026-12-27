# Reglas para agentes

ESA-ADB Audit es una herramienta que aprende qué avisos de un detector son normales para no repetirlos, y una evaluación que comprueba que no oculta averías. Usa la telemetría de satélites del ESA Anomaly Detection Benchmark.

Lee antes de trabajar el [diseño](docs/superpowers/specs/2026-12-26-esa-adb-audit-design.md) y el plan de tu tarea en `docs/superpowers/plans/`. Si algo los contradice, manda el diseño.

## Comprobar un cambio
```
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest
```
Para ejecutar también las pruebas con etiquetas reales, sigue «Los datos no viajan con Git» en [equipos.md](docs/equipos.md).

## No hacernos trampas
- El test empieza el 2007-01-01 en Mission1 y el 2001-10-01 en Mission2. **No se ejecuta ningún detector ni memoria sobre él** hasta que el protocolo esté congelado en un commit.
- Ningún umbral, hueco, espera ni descriptor se elige mirando el test.
- El código que evalúe el test debe negarse a hacerlo si la configuración no es la congelada.
- El test principal se ejecuta **una vez**. Si aparece un error, se corrige, se documenta y se conservan los dos resultados.
- Mission1 light forma parte de full: se desarrolla solo con su entrenamiento. La réplica oficial la lanza el director y muestra únicamente cifras agregadas hasta congelar el protocolo.
- Una decisión solo usa información disponible en ese momento.
- No se cambia una etiqueta ni una regla para que cuadre un número. Si no cuadra, se dice.
- Todo porcentaje va con su numerador y su denominador.
- Los resultados con datos sintéticos se presentan como sintéticos.

## No se cambia sin permiso del usuario
- El evaluador (`evaluation.py`), el operador simulado (`replay.py`) y la asociación de avisos con eventos (`episodes.py`).
- Las particiones y las definiciones de `manifest.py`.
- Las dependencias (`pyproject.toml` y `uv.lock`).

Si tu tarea lo necesita, para y explícalo.

## Datos
- Los datos van en `data/`, que Git ignora. Nunca se suben datos, modelos, claves ni correos personales.
- Los canales originales son pickles, que pueden ejecutar código al abrirse. Está prohibido abrirlos directamente. Solo puede hacerlo `convert_channels` (`archive.py`, PR 7), que antes comprueba el MD5 oficial del ZIP. Mientras no esté en tu rama, no se abren.
- Las horas son UTC sin zona y los intervalos incluyen ambos extremos.

## Forma de trabajar
- Una rama y un PR por tarea. Nadie hace `push` a `main`.
- El correo de los commits es siempre el `noreply` de GitHub, también al fusionar: `gh pr merge --squash --author-email 230588420+vicennpacheco@users.noreply.github.com`.
- Primero el test, después el código.
- Código y README en inglés. Documentos internos y descripciones de PR en español.
- Código sencillo: el usuario tiene que poder explicarlo línea a línea. Usa las funciones de pandas y NumPy antes que bucles propios, y valida solo errores que darían un resultado falso sin avisar.
- **Puerta de comprensión:** antes de fusionar un PR, Claude lo revisa y explica al usuario en pocas líneas qué hace y por qué, con un gráfico si ayuda. No hace falta que el usuario responda. El estudio a fondo, línea a línea, se hace con el proyecto terminado y antes de las entrevistas. Las respuestas que dé se guardan en `docs/entrevista/`.
- Claude dirige, integra y revisa. Lo demás se reparte según la dificultad:

| Dificultad | Modelo | Esfuerzo |
|---|---|---|
| Exigente | Astra u Opus | Astra, medio |
| Media | Gemini Neon | Medio |
| Básica | DeepSeek por OpenCode | Por defecto |
| Mínima, sin margen de error | GitHub Copilot | Automático |

- El evaluador, la memoria y el operador los revisa un modelo de otro proveedor.
