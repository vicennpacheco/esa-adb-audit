# Trabajar en el portátil y en el PC

## Preparar un equipo
1. Instalar [Git](https://git-scm.com/downloads/win), [uv](https://docs.astral.sh/uv/getting-started/installation/) y [GitHub CLI](https://cli.github.com/).
2. Entrar en GitHub y descargar el proyecto:
   ```
   gh auth login
   gh repo clone vicennpacheco/esa-adb-audit
   cd esa-adb-audit
   ```
3. Usar el correo `noreply` de GitHub, para que el personal no quede en el historial:
   ```
   git config user.name "vicennpacheco"
   git config user.email "230588420+vicennpacheco@users.noreply.github.com"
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

Sin esos ficheros es normal que salgan 4 pruebas omitidas (`skipped`).

| Equipo | RAM | Para qué |
|---|---|---|
| Portátil | 14 GB | Código, tests y pruebas pequeñas |
| PC | 32 GB | Ejecuciones completas |
