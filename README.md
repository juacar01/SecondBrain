# SecondBrain

Segundo cerebro **local** para las IA: guarda el grafo de código, los documentos, las notas y el backlog de varios proyectos, y las IA lo consultan por **MCP**. También se maneja desde una **web** y desde la **terminal**. Solo escucha en `127.0.0.1`; no gasta tokens de pago por sí mismo.

**Estado:** `0.1.0`, en desarrollo. Probado con Claude Code en Windows 11; CI en Linux y Windows.

📚 **Documentación completa y manual de usuario: [`Wikis/`](Wikis/Home.md)** · Plan y decisiones de diseño: [`docs/PLAN.md`](docs/PLAN.md)

## Qué hace

- **Grafo de código** de muchos lenguajes (con [graphify](https://pypi.org/project/graphifyy/)), sin gastar tokens y sin escribir en tu proyecto.
- **Búsqueda** por palabras y por significado (modelo local multilingüe).
- **Notas y backlog Kanban** en un vault de Obsidian dentro de cada proyecto.
- **Documentos** (docx, xlsx, pptx, epub, pdf, html, csv, txt, md) y OCR en CPU como respaldo.
- **Aportes de las IA** al grafo, que sobreviven a cada sincronización.
- **Copias de seguridad** y cambio de PC; versión **portable** para Windows; **modo Docker** opcional (Neo4j + Qdrant).

## Requisitos

| Requisito | Detalle |
|---|---|
| Python | 3.12 exacto (`>=3.12,<3.13`); lo gestiona `uv` |
| [uv](https://docs.astral.sh/uv/) | Instalación de dependencias y ejecución |
| Disco | ~1,5 GB (dependencias + modelo de búsqueda de ~490 MB, que se descarga la primera vez) |
| Red | Solo para instalar y descargar el modelo; después funciona sin red |
| Docker | Opcional, solo para el almacén Neo4j + Qdrant |

## Instalación

```bash
git clone https://github.com/juacar01/SecondBrain.git
cd SecondBrain
uv sync                      # dependencias fijadas en uv.lock
uv run pytest -q             # opcional: comprobar el entorno
```

## Arrancar

| Sistema | Comando |
|---|---|
| Windows | Doble clic en `start.bat` (ofrece instalar `uv` con `winget` si falta) |
| Otros | `uv run --python 3.12 secondbrain start` |

La primera vez abre el configurador (carpeta de datos, puerto, búsqueda por significado, copias automáticas, almacén) y guarda `secondbrain.local.json`. Reconfigurar: `start.bat setup` / `secondbrain setup`.

Deja el servicio abierto: los comandos, la web y las IA hablan con él. Puerto por defecto **8765**; web en `http://127.0.0.1:<puerto>/`.

Para usar `secondbrain` desde cualquier carpeta en Windows, añade `bin\` del repositorio al `PATH`; en otros sistemas, `uv run secondbrain ...` desde el repositorio.

## Conectar una IA

```bash
claude mcp add --scope user --transport http secondbrain http://127.0.0.1:8765/mcp
```

Otros clientes MCP por HTTP:

```json
{ "mcpServers": { "secondbrain": { "url": "http://127.0.0.1:8765/mcp" } } }
```

`secondbrain skill` instala `/secondbrain` en Claude Code. Cambia `8765` por tu puerto.

## Uso básico

```bash
cd mi-proyecto
secondbrain init --vault          # registra la carpeta y crea el vault de notas
secondbrain sync                  # extrae e indexa el código
secondbrain query "dónde se valida el token"
secondbrain explain MiClase
secondbrain path A B
secondbrain ingest informe.pdf    # --ocr para páginas escaneadas
secondbrain backup                # zip en data/backups
```

Todos admiten `--project nombre` y `--json`. Referencia completa: [`Wikis/Tecnica-02-Comandos.md`](Wikis/Tecnica-02-Comandos.md). Herramientas MCP: [`Wikis/Tecnica-03-MCP-y-API.md`](Wikis/Tecnica-03-MCP-y-API.md).

## Configuración

`secondbrain.local.json` (ignorado por git):

```json
{ "data_dir": "data", "port": 8765, "semantic_search": true,
  "backup_hours": 0, "backup_keep": 7, "store": "sqlite" }
```

Variable `SECONDBRAIN_HOME`: carpeta donde buscar esa configuración (la usa la versión portable). Detalle en [`Wikis/Tecnica-04-Configuracion.md`](Wikis/Tecnica-04-Configuracion.md).

## Arquitectura en breve

Un servicio único (FastMCP + ASGI) es el **único escritor**; CLI, hooks, vigilante y web llaman a su API. Los datos pasan por la interfaz `Store`, con dos implementaciones: **SQLite** (FTS5 + `sqlite-vec`, por defecto) y **Neo4j + Qdrant** en Docker (opcional, `uv sync --extra docker`). La conversión de documentos corre en un proceso aparte y sin red. Más en [`Wikis/Tecnica-01-Arquitectura.md`](Wikis/Tecnica-01-Arquitectura.md).

```
src/secondbrain/   servicio, CLI, MCP, API, web (static/), store/, extractors/, vault/
tests/             pruebas (el contrato Store corre contra SQLite y Docker)
scripts/           build_portable.py, diagnostico_red.py
docs/PLAN.md       plan por fases y decisiones
Wikis/             manual de usuario y documentación técnica
```

## Versión portable (Windows)

```bash
uv run python scripts/build_portable.py --zip     # [--extra docker]
```

Genera `dist/SecondBrain` (y un zip, ~600 MB): Python propio, dependencias y lanzadores. Se copia a cualquier ruta o PC y se abre con `Iniciar.cmd`; los datos viven en su subcarpeta `data`.

## Desarrollo

```bash
uv sync                       # --extra docker para el almacén Docker
uv run pytest -q
```

CI (`.github/workflows/pruebas.yml`): pytest en Ubuntu y Windows, y un trabajo con Neo4j y Qdrant. Ramas: `master` (estable), `develop` (integración), `feature/*` (cada cambio, con PR a `develop`). Guía completa: [`Wikis/Tecnica-06-Desarrollo.md`](Wikis/Tecnica-06-Desarrollo.md).

## Problemas conocidos

- `peer unexpectedly closed connection`: algunos antivirus o proxies alteran las respuestas HTTP locales del protocolo MCP. Diagnóstico: `uv run --python 3.12 --no-project python scripts/diagnostico_red.py`; si indica `ALTERADA`, excluye `127.0.0.1`.
- Más casos en [`Wikis/Manual-09-Problemas.md`](Wikis/Manual-09-Problemas.md).

## Seguridad

Solo `127.0.0.1`, sin autenticación: no lo expongas a la red. Los filtros de archivos sensibles son por nombre y patrón, no detectan secretos dentro del código. `.SecondBrain/` se versiona con tu proyecto. Ver [`Wikis/Tecnica-07-Seguridad.md`](Wikis/Tecnica-07-Seguridad.md).

## Licencia

[Apache 2.0](LICENSE).
