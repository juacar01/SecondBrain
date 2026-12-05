# SecondBrain

Segundo cerebro local para las IA: grafo, documentación y backlog de varios proyectos, accesible por MCP y por web.

En desarrollo. Disponible: núcleo y servidor MCP (fase 1) y extracción de código (parte de la fase 2). El diseño y las fases están en [`docs/PLAN.md`](docs/PLAN.md).

## Arrancar

En Windows, doble clic en `start.bat`. La primera vez abre el configurador (carpeta de datos y puerto).
En otros sistemas: `uv run --python 3.12 secondbrain`.

El servicio solo escucha en `127.0.0.1`.

## Conectar una IA

```
claude mcp add --scope user --transport http secondbrain http://127.0.0.1:8765/mcp
```

Con `--scope user` queda disponible en todos tus proyectos. El servicio tiene que estar arrancado.

Otros clientes con MCP por HTTP:

```json
{ "mcpServers": { "secondbrain": { "url": "http://127.0.0.1:8765/mcp" } } }
```

Probado con Claude Code. Cursor sin probar.

## Indexar el código de un proyecto

Pide a tu IA que cree el proyecto indicando la carpeta (`root_path`) y que lo sincronice (`sync_project`).
La extracción usa [graphify](https://pypi.org/project/graphifyy/), no gasta tokens y no escribe nada en la carpeta analizada.

- Respeta `.gitignore` y `.graphifyignore`.
- No indexa ni lee carpetas o archivos que parezcan sensibles (claves, licencias, certificados, `.env`).
  Es un filtro por nombre: no detecta secretos escritos dentro del código.
- Los `.json` de datos (presets, manifiestos...) dan un nodo por archivo, con sus valores, y se relacionan
  entre sí cuando uno cita la ruta de otro. No se guardan los valores de claves como `token` o `password`.
- No indexa archivos de más de 2 MB.
- Al volver a sincronizar se conserva lo aportado por las IA.

## Problema conocido: `peer unexpectedly closed connection`

En el equipo de desarrollo, un programa altera las respuestas HTTP locales del protocolo MCP: las de
rutas con `/mcp` y las de peticiones con cabeceras `mcp-protocol-version` o `mcp-session-id`, así que
cambiar la ruta no basta (se sospecha de la protección web del antivirus, sin confirmar). Para comprobarlo:

```
uv run --python 3.12 --no-project python scripts/diagnostico_red.py
```

Si indica `ALTERADA`, no siempre afecta: en el equipo de desarrollo Claude Code funciona y el cliente de
FastMCP (usado por las pruebas) falla. Si tu cliente falla, revisa las exclusiones del antivirus o proxy
para `127.0.0.1`.

## Desarrollo

Requiere [uv](https://docs.astral.sh/uv/). Usa Python 3.12.

```
uv sync
uv run pytest
```

## Ramas

| Rama | Uso |
|---|---|
| `master` | Versiones estables |
| `develop` | Integración |
| `feature/*` | Cada cambio, con pull request hacia `develop` |

## Licencia

[Apache 2.0](LICENSE).
