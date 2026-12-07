# Referencia MCP y API

## Endpoint MCP

`http://127.0.0.1:<puerto>/mcp` (HTTP streamable, FastMCP 4.2.4). Solo `127.0.0.1`.

## Herramientas MCP

| Grupo | Herramienta | Parámetros principales |
|---|---|---|
| Proyectos | `list_projects` | — |
| | `create_project` | `name`, `description`, `root_path` |
| | `sync_project` | `name` |
| | `delete_project` | `name`, `force` |
| | `link_projects` | `source`, `target`, `relation=relacionado_con`, `note` |
| | `unlink_projects` | `source`, `target`, `relation` |
| | `list_project_links` | `project` |
| Consulta | `search` | `query`, `project?`, `limit=8` |
| | `find_symbols` | `query`, `project?`, `limit=15` |
| | `get_node` | `project`, `node_id` |
| | `get_node_content` | `project`, `node_id`, `context_lines=3` |
| | `get_neighbors` | `project`, `node_id`, `depth=1`, `limit=35` |
| | `shortest_path` | `project`, `source`, `target`, `max_hops=6` |
| | `god_nodes` | `project`, `limit=15` |
| Grafo | `upsert_nodes` | `project`, `nodes`, `author` |
| | `upsert_edges` | `project`, `edges`, `author` |
| | `delete_nodes` | `project`, `ids` |
| Notas | `init_vault` | `project` |
| | `create_note` | `project`, `content`, `title`, `kind`, `folder` |
| | `append_to_note` | `project`, `note`, `content`, `heading` |
| | `read_note` | `project`, `note`, `offset` |
| Backlog | `add_backlog_task` | `project`, `title`, `priority=P2`, `category=feature`, … |
| | `update_task` | `project`, `task_id`, `status`, `done`, `found`, `next_step`, `completed_criteria` |
| | `list_backlog` | `project`, `status` |
| Documentos | `ingest_file` | `project`, `path`, `ocr` |
| | `list_documents` | `project` |
| | `delete_document` | `project`, `document` |

Las respuestas devuelven fragmentos y referencias, no documentos enteros.

## API HTTP interna

La usan la CLI y la web: `POST /api/<nombre>` con cuerpo JSON, en el mismo puerto. Rutas: `projects`, `links`, `link`, `unlink`, `query`, `sync`, `resolve`, `init`, `backup`, `restore`, `graph`, `top`, `list_notes`, `read_note`, `list_backlog`, `ingest`, `upload` (y las de gestión de documentos). **No es una API pública estable**: puede cambiar entre versiones; para integraciones usa MCP.

## Procedencia de lo aportado

`upsert_nodes`/`upsert_edges` marcan lo creado con `origin` de IA (más `author`). Las relaciones llevan una confianza: `EXTRACTED`, `INFERRED` o `AMBIGUOUS`. Las aportaciones se duplican en `.SecondBrain/aportes.jsonl`.
