# SecondBrain — Wiki

SecondBrain es un servicio local que funciona como **segundo cerebro para las IA**: guarda el grafo de código, los documentos, las notas y el backlog de **varios proyectos**, y las IA lo consultan por MCP. También se maneja desde una web y desde la terminal. Solo escucha en `127.0.0.1` y no gasta tokens de pago por sí mismo.

## Manual de usuario

| Página | Contenido |
|---|---|
| [Instalación y primer arranque](Manual-01-Instalacion.md) | Requisitos, arrancar, configurador, versión portable |
| [Conectar una IA](Manual-02-Conectar-una-IA.md) | Claude Code, otros clientes MCP, la skill `/secondbrain` |
| [Trabajar con un proyecto](Manual-03-Proyectos.md) | Registrar, sincronizar, buscar, excluir, mantener al día |
| [Notas y backlog](Manual-04-Notas-y-backlog.md) | El vault de Obsidian y el tablero Kanban |
| [Documentos y OCR](Manual-05-Documentos.md) | Word, Excel, PDF, imágenes |
| [La web](Manual-06-Web.md) | Qué se puede hacer desde el navegador |
| [Copias de seguridad y cambio de PC](Manual-07-Copias.md) | Backup, restauración, copias automáticas |
| [Modo Docker](Manual-08-Docker.md) | Neo4j + Qdrant en lugar de SQLite |
| [Solución de problemas](Manual-09-Problemas.md) | Errores habituales |

## Documentación técnica

| Página | Contenido |
|---|---|
| [Arquitectura](Tecnica-01-Arquitectura.md) | Piezas, reglas de diseño, flujo de datos |
| [Referencia de comandos](Tecnica-02-Comandos.md) | Todos los subcomandos de `secondbrain` |
| [Referencia MCP y API](Tecnica-03-MCP-y-API.md) | Herramientas MCP y rutas `/api` |
| [Configuración](Tecnica-04-Configuracion.md) | `secondbrain.local.json`, variables de entorno, carpetas |
| [Almacenes](Tecnica-05-Almacenes.md) | Interfaz `Store`, SQLite, Docker |
| [Desarrollo y contribución](Tecnica-06-Desarrollo.md) | Entorno, pruebas, CI, ramas, empaquetado |
| [Seguridad](Tecnica-07-Seguridad.md) | Qué protege y qué no |

El plan por fases con todas las decisiones de diseño está en [`../docs/PLAN.md`](../docs/PLAN.md).
