# Trabajar con varios equipos

## Preparar un equipo
1. Instalar [Git](https://git-scm.com/downloads/win), [uv](https://docs.astral.sh/uv/getting-started/installation/) y [GitHub CLI](https://cli.github.com/).
2. Entrar en GitHub y descargar el proyecto:
   ```
   gh auth login
   gh repo clone vicennpacheco/esa-adb-audit
   cd esa-adb-audit
   ```
3. Usar el correo `noreply` de GitHub, para que el personal no quede en el historial. Sale en [Settings → Emails](https://github.com/settings/emails):
   ```
   git config user.name "TU-USUARIO"
   git config user.email "TU-CORREO-NOREPLY"
   ```
4. Comprobar:
   ```
   uv sync --locked
   uv run esa-audit --version
   uv run pytest
   ```
   Debe salir `esa-audit 0.1.0` y pasar todos los tests.

## Cambiar de equipo
**Antes de irte:** `git status`. Si hay cambios, haz commit en tu rama. La primera vez que subas una rama usa `git push -u origin HEAD`; después basta `git push`.

**Al llegar:** `git fetch origin`, `git switch <rama>` y `git pull`. Después, `uv sync --locked`.

Lo que no se ha subido con `push` no existe en el otro equipo.

## Los datos no viajan con Git
La carpeta `data/` hay que descargarla en cada equipo o copiarla con un disco. Son [4 GB para Mission1](https://zenodo.org/records/15237121).

Para las pruebas con etiquetas reales hacen falta seis ficheros en `data/labels/`: `M1_labels.csv`, `M1_anomaly_types.csv`, `M1_channels.csv` y los mismos con `M2_`. En PowerShell:

```
$env:ESA_LABELS_DIR = "data/labels"
uv run pytest -rs
```

Es normal que salgan pruebas omitidas (`skipped`). `-rs` dice el motivo de cada una:
- **4** si faltan esos ficheros.
- **1** si no se ha instalado la herramienta web (`uv sync --locked --extra tool`).
- **6** de TSPulse, que solo se ejecutan en [su propio entorno](../tools/tspulse).

## Antes de medir
Las mediciones se lanzan desde un commit y sin cambios pendientes. El commit queda anotado junto al resultado.
