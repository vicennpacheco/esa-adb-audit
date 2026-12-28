# Trabajar con varios equipos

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

Es normal que salgan pruebas omitidas (`skipped`). `-rs` dice el motivo de cada una:
- **4** si faltan esos ficheros.
- **1** si no se ha instalado la herramienta web (`uv sync --locked --extra tool`).
- **6** de TSPulse, que solo se ejecutan en [su propio entorno](../tools/tspulse).

## Quién hace qué

| Equipo | RAM | Para qué | Estado el 28 de diciembre de 2026 |
|---|---|---|---|
| ESA-BASE (HP Victus 16) | 16 GB | Base siempre encendida, desde la que trabajan los agentes | Montado, con los datos oficiales |
| PC | 32 GB | Mediciones completas y modelos | Montado, con los datos oficiales |
| Portátil y móvil | 14 GB el portátil | Dirigir con T3 Code, código y pruebas pequeñas | En uso |

- **La base y el PC se dejan enchufados, con la sesión iniciada y bloqueados con Win + L.** Si se cierra la sesión, T3 Code se para. ESA-BASE no se suspende mientras tenga corriente; con batería sí.
- **Los equipos se ven entre sí con Tailscale,** una red privada. La base se llama `esa-base`; el PC, `pc`, y el portátil, `portatil`. `tailscale status` dice cuáles están conectados.
- **Para enviar un archivo a otro equipo:** `tailscale file cp archivo pc:`. En Windows llega a Descargas. Comprueba su huella en los dos equipos con `Get-FileHash archivo` antes de usarlo.
- **En ESA-BASE no se pueden crear carpetas en `C:\`.** El entorno de TSPulse está en la carpeta `entornos/tspulse` del usuario, y se indica con `UV_PROJECT_ENVIRONMENT`.
- **Las mediciones se lanzan desde un commit y sin cambios pendientes.** El commit queda anotado junto al resultado.
