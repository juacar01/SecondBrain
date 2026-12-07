# Notas y backlog

Cada proyecto tiene un **vault de Obsidian** donde las IA escriben notas y el backlog, y tú lo lees cuando quieras.

## Crear el vault

`secondbrain init --vault`, o la herramienta MCP `init_vault`. Se crea `.SecondBrain/<carpeta>-vault` dentro del proyecto. Si ya existe un `vault/` de Obsidian, se usa ese. Ábrelo con Obsidian como cualquier carpeta.

## Estructura

| Carpeta | Contenido |
|---|---|
| `00-Dashboard/` | Portada, backlog (tabla, tablero Kanban y una nota `BL-XXX` por tarea) y plan |
| `01-Requerimientos (ISO-29148)/` | Requisitos |
| `02-Arquitectura (arc42-C4)/` | Arquitectura y diagramas |
| `03-Decisiones (ADRs)/` | Una nota por decisión |
| `04-Bitacoras-y-Changelog/` | Bitácoras y `CHANGELOG.md` |
| `05-Guias-y-Manuales (Diataxis)/` | Tutoriales, guías, referencia |
| `06-Testing-y-QA/` | Planes de prueba y errores |
| `07-Resources-y-Base-Conocimiento/` | Material de apoyo |
| `99-Templates/` | Plantillas |

## Herramientas para las IA

`create_note`, `append_to_note`, `read_note`, `add_backlog_task`, `update_task`, `list_backlog`.

## Backlog (Kanban)

Columnas: `Backlog`, `Ready` (máx. 7), `In Progress` (máx. 2), `In Review / QA` (máx. 3), `Blocked`, `Done`. Cada tarea es una nota `BL-XXX`; la tabla y el tablero se regeneran a la vez. `update_task` permite cambiar estado, marcar criterios cumplidos y registrar qué se hizo, qué se encontró y qué sigue.

El backlog **solo se genera en vaults creados por SecondBrain**; en un vault que ya existía no se toca.

## Reglas de escritura

- Solo escribe dentro de `.SecondBrain/` (o del vault existente).
- No borra ni renombra notas, no toca `.obsidian/`, relee cada archivo antes de cambiarlo.
- Rechaza textos que parezcan claves o tokens (filtro por patrones, no una garantía).
- **`.SecondBrain/` se versiona con el proyecto**: si el repositorio es público, las notas también.
