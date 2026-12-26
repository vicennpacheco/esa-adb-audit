# Fase 0: repo y agentes. Plan de implementación

> **Para agentes:** SUB-SKILL OBLIGATORIA: superpowers:subagent-driven-development, tarea a tarea. Los pasos usan casillas (`- [ ]`).

**Objetivo:** un repo privado que funcione igual en el portátil y en el PC, con reglas claras para los agentes y comprobaciones automáticas.

**Arquitectura:** paquete Python en `src/esa_audit`, con un comando mínimo que demuestra que la instalación funciona. Las reglas viven en `AGENTS.md`. GitHub Actions ejecuta formato y tests en Linux y Windows.

**Herramientas:** uv, Python 3.12, pytest, ruff, GitHub Actions.

**Diseño:** `docs/superpowers/specs/2026-12-26-esa-adb-audit-design.md`

## Restricciones globales
- Una rama y un PR por tarea. Nadie hace `push` directo a `main` después del commit inicial.
- **Puerta de comprensión:** antes de fusionar, el usuario explica qué hace el cambio y por qué.
- Datos fuera de Git. Sin claves ni correos personales en el repo.
- Documentos internos en español; código, nombres y README en inglés.
- Solo se añaden dependencias cuando una tarea las usa. En esta fase: ninguna de ejecución; `pytest` y `ruff` de desarrollo.
- Esfuerzo de los agentes: Astra y Neon en medio.

## Puntos de atención
1. Alguien añade un ZIP, Parquet o pickle por error → los tests fallan (tarea 2).
2. Se añade un fichero de más de 1 MB → los tests fallan (tarea 2).
3. Windows guarda finales de línea CRLF y ensucia los cambios → `.gitattributes` lo evita y un test lo comprueba (tarea 2).
4. El PC tiene otra versión de Python → `.python-version` la fija y uv la instala (tarea 1).
5. `esa-audit` sin argumentos → muestra la ayuda y termina con código 0, sin error de Python (tarea 1).

---

### Tarea 0: repo privado
**Quién:** Claude. **Ficheros:** `.gitignore`, `.gitattributes`, diseño y este plan.

- [ ] `.gitignore`: `data/`, `mlruns/`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `*.zip`, `*.parquet`, `*.pkl`, `*.htm`, `.env*`.
- [ ] `.gitattributes`: `* text=auto eol=lf`.
- [ ] Configurar en este repo el correo `noreply` de GitHub, para que el personal no quede en el historial cuando sea público.
- [ ] Commit inicial en `main` y `gh repo create esa-adb-audit --private --source . --push`.
- [ ] Comprobar: `gh repo view --json visibility` devuelve `PRIVATE`.

### Tarea 1: paquete, comando y CI
**Quién:** Gemini Neon. **Revisa:** Claude. **Rama:** `fase0/paquete`

**Ficheros:** crear `pyproject.toml`, `.python-version` (`3.12`), `uv.lock`, `src/esa_audit/__init__.py`, `src/esa_audit/cli.py`, `tests/test_cli.py`, `.github/workflows/ci.yml`.

**Interfaces:** produce `esa_audit.__version__: str = "0.1.0"`, `esa_audit.cli.main(argv: list[str] | None = None) -> int` y el comando `esa-audit`.

- [ ] Escribir los tests y ver que fallan (`uv run pytest tests/test_cli.py`):

```python
def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == "esa-audit 0.1.0"

def test_no_arguments_prints_help(capsys):
    assert main([]) == 0
    assert "usage: esa-audit" in capsys.readouterr().out
```

- [ ] Implementar `main` con `argparse` (`prog="esa-audit"`). `pyproject.toml`: `requires-python = ">=3.12,<3.13"`, grupo `dev` con pytest y ruff, ruff con línea de 100.
- [ ] `ci.yml`: en cada PR y en `main`, sobre `ubuntu-latest` y `windows-latest`: `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. Permisos `contents: read`.
- [ ] Comprobar: los cuatro comandos pasan en local y el CI sale en verde en los dos sistemas.
- [ ] Commit `feat: add package skeleton and CI` y PR.

### Tarea 2: protección contra datos y ficheros grandes
**Quién:** DeepSeek (OpenCode). **Revisa:** Claude. **Rama:** `fase0/higiene` · Depende de la tarea 1.

**Ficheros:** crear `tests/repo_hygiene.py`, `tests/test_repo_hygiene.py`.

**Interfaces:** produce `find_problems(files: list[tuple[str, int]]) -> list[str]`, que recibe rutas y tamaños en bytes. Prohíbe las extensiones `.zip`, `.parquet`, `.pkl`, `.pickle`, `.htm` y los tamaños mayores de 1.000.000 bytes.

- [ ] Escribir los tests y ver que fallan:

```python
def test_flags_data_files_case_insensitive():
    assert len(find_problems([("data/ESA-Mission1.ZIP", 10), ("a/b.parquet", 10)])) == 2

def test_size_limit_boundary():
    assert find_problems([("docs/a.md", 1_000_000)]) == []
    assert len(find_problems([("docs/a.md", 1_000_001)])) == 1

def test_repository_is_clean():
    assert find_problems(tracked_files()) == []

def test_tracked_text_files_use_lf():
    out = subprocess.run(["git", "ls-files", "--eol"], capture_output=True, text=True, check=True).stdout
    assert [line for line in out.splitlines() if line.startswith(("i/crlf", "i/mixed"))] == []
```

- [ ] Implementar `find_problems` y `tracked_files() -> list[tuple[str, int]]`, que usa `git ls-files -z` para admitir espacios y tildes.
- [ ] Comprobar: `uv run pytest` pasa y el CI sale en verde.
- [ ] Commit `test: block data and oversized files` y PR.

### Tarea 3: reglas, README y decisiones
**Quién:** Claude escribe las reglas. **Revisa:** Astra. **Rama:** `fase0/reglas`

**Ficheros:** crear `AGENTS.md`, `CLAUDE.md`, `README.md`, `docs/decisiones/0001-memoria-del-operador.md`, `docs/decisiones/0002-tspulse.md`, `docs/entrevista/fase-0.md`, `docs/equipos.md`, `.github/pull_request_template.md`. Mover el dossier a `docs/referencias/dossier-inicial.md`.

- [ ] `AGENTS.md`: objetivo en dos frases, comandos de comprobación, reglas de la sección 7 del diseño (nada se decide mirando el test), datos y pickles, reparto de agentes con sus niveles de esfuerzo, y qué no puede cambiar un agente sin permiso: evaluador, particiones y dependencias.
- [ ] `CLAUDE.md`: una línea, `@AGENTS.md`.
- [ ] `README.md` en inglés: problema, estado actual («sin resultados todavía»), instalación, atribución de los datos (CC BY 3.0 IGO). Sin cifras propias ni promesas.
- [ ] Decisiones: contexto, opciones, elección, consecuencias. Media página cada una.
- [ ] `docs/equipos.md`: pasos para preparar el PC y rutina para cambiar de equipo (`git status`, `push`, y `pull` al llegar).
- [ ] Plantilla de PR: qué cambia, cómo se ha probado, qué agente lo hizo, quién lo revisó y la explicación del usuario.
- [ ] `docs/entrevista/fase-0.md`: tres preguntas con espacio para las respuestas del usuario: ¿qué es un PR y para qué sirve si trabajas solo?, ¿qué comprueba el CI?, ¿por qué los datos no van a Git?
- [ ] Comprobar: `uv run pytest` pasa y todos los enlaces relativos existen.
- [ ] Commit `docs: add agent rules and project docs` y PR.

### Tarea 4: comprobar el PC
**Quién:** el usuario, con ayuda de Claude.

- [ ] En el PC, seguir `docs/equipos.md` desde cero.
- [ ] Comprobar: `uv run esa-audit --version` muestra `esa-audit 0.1.0` y `uv run pytest` pasa.
- [ ] Anotar en `docs/equipos.md` cualquier paso que faltara, mediante un PR.

## La fase termina cuando
- `main` está en verde en Linux y Windows.
- El proyecto funciona en los dos equipos.
- El usuario ha respondido con sus palabras a las tres preguntas de `docs/entrevista/fase-0.md`.
