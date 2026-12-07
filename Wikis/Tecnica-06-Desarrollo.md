# Desarrollo y contribución

## Entorno

```
git clone https://github.com/juacar01/SecondBrain.git
cd SecondBrain
uv sync                 # añade --extra docker si vas a tocar el modo Docker
uv run pytest -q
uv run --python 3.12 secondbrain start
```

Python 3.12 (`requires-python = ">=3.12,<3.13"`). Dependencias fijadas en `pyproject.toml` y `uv.lock`. Si `uv` es un *shim* (p. ej. pyenv), no crees `.python-version`.

## Pruebas

- `uv run pytest -q` — suite completa (SQLite).
- Pruebas Docker: levanta un par Neo4j+Qdrant **desechable** y exporta `SECONDBRAIN_TEST_DOCKER` (ver `tests/test_docker_store.py`). Nunca contra tus contenedores reales.
- Algunas pruebas de red/MCP pueden fallar en equipos con antivirus que altere HTTP local (ver [Problemas](Manual-09-Problemas.md)); el CI Linux y Windows las ejecuta limpias.

## CI

`.github/workflows/pruebas.yml`: `pytest` en Ubuntu y Windows (`uv sync --locked`) y un trabajo `docker` con Neo4j y Qdrant como servicios.

## Ramas y pull requests

| Rama | Uso |
|---|---|
| `master` | Versiones estables |
| `develop` | Integración |
| `feature/*` | Cada cambio, con PR hacia `develop`; se borra al fusionar |

`develop → master` por PR cuando se ha probado.

## Empaquetado portable

```
uv run python scripts/build_portable.py [--zip] [--extra docker]
```

Genera `dist/SecondBrain` con el Python reubicable de uv, las dependencias de `uv.lock` y los lanzadores `SecondBrain.cmd` e `Iniciar.cmd` (fijan `SECONDBRAIN_HOME`). ~600 MB; sin datos, modelos ni credenciales. No viajan las carpetas de los proyectos ni Docker.

## Diagnóstico de red

`scripts/diagnostico_red.py` comprueba si algo altera las respuestas HTTP locales del protocolo MCP.

## Convenciones

- Código y textos de usuario en español; commits descriptivos (`feat:`, `fix:`, `docs:`, `test:`).
- No incluir rutas personales ni nombres de proyectos privados en el repositorio (es público).
- Todo cambio de almacén debe pasar la batería de contrato en SQLite y Docker.
