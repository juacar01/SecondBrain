# SecondBrain

Segundo cerebro local para las IA: grafo, documentación y backlog de varios proyectos, accesible por MCP y por web.

En desarrollo. El diseño y las fases están en [`docs/PLAN.md`](docs/PLAN.md).

## Ramas

| Rama | Uso |
|---|---|
| `master` | Versiones estables |
| `develop` | Integración |
| `feature/*` | Cada cambio, con pull request hacia `develop` |

## Desarrollo

Requiere [uv](https://docs.astral.sh/uv/). Usa Python 3.12.

```
uv sync
uv run pytest
```
