# Referencia de comandos

`secondbrain <comando> [opciones]`. Salvo los de servicio, hablan con el servicio en marcha por `/api`.

## Servicio

| Comando | Qué hace |
|---|---|
| `start` | Configura la primera vez y arranca |
| `serve` | Arranca el servicio (falla si el puerto lo usa otro programa; si el almacén es Docker y no responde, se detiene) |
| `setup` | Reabre el configurador |
| `mcp-config` | Imprime cómo conectar una IA |
| `autostart install\|uninstall\|status [--carpeta]` | Arranque con la sesión de Windows |
| `skill [--dir]` | Instala la skill `/secondbrain` |
| `docker up\|down\|stop\|status [--borrar-datos]` | Contenedores del modo Docker |

## Por proyecto

Admiten `--project/-p nombre` (por defecto, el de la carpeta actual) y `--json`.

| Comando | Qué hace |
|---|---|
| `init [--name] [--vault]` | Registra la carpeta; `--vault` crea el vault |
| `sync [--background]` | Extrae e indexa |
| `query "texto" [--all] [--limit N]` | Busca (por defecto 8 resultados) |
| `path A B` | Camino más corto |
| `explain X` | Qué es y relaciones |
| `projects` | Lista proyectos y su última sincronización |
| `link A B [-r relación] [--note]` | Relaciona dos proyectos (`A -relación-> B`) |
| `unlink A B [-r relación]` | Quita la relación (todas las del par si no se indica) |
| `links [--project X]` | Lista las relaciones entre proyectos |
| `ingest [archivo] [--ocr]` | Ingiere un documento o el inbox |
| `documents [--borrar doc:...]` | Lista o quita documentos |
| `hook install\|uninstall\|status` | Hooks de git |
| `watch` | Vigila y sincroniza |

## Copias

| Comando | Qué hace |
|---|---|
| `backup [archivo] [--proyecto X] [--aqui]` | Crea un zip (por defecto en `data/backups`) |
| `restore copia.zip [--base D] [--ruta nombre=carpeta]... [--sin-carpeta]` | Restaura |

## Variables de entorno

| Variable | Efecto |
|---|---|
| `SECONDBRAIN_HOME` | Carpeta donde buscar `secondbrain.local.json` (la usa la versión portable) |
| `SECONDBRAIN_SKIP_HOOK=1` | Los hooks de git no sincronizan esa vez |
| `SECONDBRAIN_TEST_DOCKER` | Solo pruebas: par Neo4j+Qdrant desechable |
| `UV_SYSTEM_CERTS=1` | `uv` usa los certificados del sistema |
