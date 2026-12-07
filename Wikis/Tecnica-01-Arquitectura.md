# Arquitectura

```
 IAs (Claude Code, Cursor...)      Navegador          CLI / hooks git
          │ MCP /mcp                  │ web + API          │ API
          └──────────────┬────────────┴────────────────────┘
                         ▼
              Servicio SecondBrain (127.0.0.1, único que escribe)
              │            │              │               │
        Almacén activo   Notas .md     Extractores     Cola de trabajos
      SQLite + sqlite-vec y originales   (graphify,          │
      o Neo4j + Qdrant                    Markdown)          ▼
                                                    Conversor (proceso aparte)
                                                    MarkItDown · OCR CPU
```

## Reglas de diseño

- **Un solo escritor.** CLI, hooks y vigilante llaman a la API del servicio; nunca abren la base de datos. SQLite en modo WAL.
- **Una sola interfaz de almacén** (`Store`, `src/secondbrain/store/base.py`) con dos implementaciones. La misma batería de pruebas corre contra ambas.
- **Todo pertenece a un proyecto:** nodos, relaciones, fragmentos, notas, documentos y trabajos.
- **Procedencia en cada relación:** `EXTRACTED`, `INFERRED` o `AMBIGUOUS`, y quién la creó (extractor o IA).
- **Reindexar no borra lo aportado por las IA.** Cada extractor solo sustituye lo que él creó (campo `origin`).
- **Rutas relativas** a la carpeta de datos o a la raíz del proyecto, para poder moverlo.
- **Modelo de embeddings registrado** (nombre y dimensión). Si cambia, se reindexa; no se mezclan vectores.
- **Fuente de verdad = archivos del proyecto** (código, vault y `aportes.jsonl`). La base es un índice que se reconstruye sincronizando.

## Mapa del código (`src/secondbrain/`)

| Módulo | Responsabilidad |
|---|---|
| `cli.py` | Parser y subcomandos |
| `app.py`, `mcp_server.py`, `api.py`, `web.py` | Aplicación ASGI (FastMCP), herramientas MCP, rutas `/api`, archivos estáticos |
| `client.py` | Cliente HTTP de la CLI hacia el servicio (`http.client`, keep-alive) |
| `config.py` | Lectura/escritura de `secondbrain.local.json` |
| `store/` | `base.py` (interfaz), `sqlite.py`, `docker_store.py`, `docker_env.py`, `factory.py` |
| `extractors/` | `code.py` (graphify), `data.py` (JSON de datos), `notes.py` (Markdown) |
| `sync.py` | Orquesta la extracción y el reemplazo por `origin` |
| `contributions.py` | Aportes de las IA y `aportes.jsonl` |
| `vault/` | Notas, backlog, escritura segura, localización del vault |
| `semantic.py` | Fragmentos, embeddings (fastembed) y búsqueda híbrida |
| `converter.py`, `documents.py`, `ocr.py`, `jobs.py` | Ingesta de documentos, OCR y cola en segundo plano |
| `backup.py`, `scheduler.py` | Copias y copias programadas |
| `hooks.py`, `watcher.py`, `background.py` | Hooks de git, vigilante, tareas en segundo plano |
| `autostart.py`, `skill/` | Arranque con Windows, skill de Claude Code |
| `static/` | Web (HTML/CSS/JS propios, sin CDN) |

## Flujo de una sincronización

1. `sync` (CLI, web, MCP o hook) llama a `/api/sync`.
2. El servicio ejecuta los extractores sobre la raíz del proyecto respetando `.gitignore`, `.graphifyignore` y los filtros de nombres sensibles.
3. `Store.replace_extraction` sustituye los nodos y relaciones de ese `origin` y conserva los de otros orígenes (aportes).
4. Se reaplican los aportes pendientes de `aportes.jsonl`.
5. Se programa el cálculo de fragmentos y vectores en segundo plano.

## Búsqueda

Híbrida: índice de texto (FTS5 en SQLite; índice de texto de Neo4j en Docker) + vectores (`sqlite-vec` o Qdrant), con modelo `intfloat/multilingual-e5-small` vía fastembed. Los resultados son fragmentos y referencias, no documentos enteros, para gastar pocos tokens.

## Conversor

La ingesta corre en un **proceso aparte, sin red**, con contrato `archivo → Markdown + informe`. MarkItDown para Office/HTML/CSV; pdfminer para PDF página a página; RapidOCR (CPU) como respaldo opcional.
