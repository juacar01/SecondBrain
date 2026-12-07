# Trabajar con un proyecto

Un **proyecto** es una carpeta de código registrada en SecondBrain. Todo (nodos, relaciones, notas, documentos) pertenece a un proyecto.

## Registrar y sincronizar

Desde la carpeta del proyecto, con el servicio arrancado:

```
secondbrain init --vault     # registra la carpeta (y crea el vault de notas)
secondbrain sync             # extrae e indexa el código
```

O pide a tu IA que use `create_project` (indicando `root_path`) y `sync_project`. O hazlo desde la [web](Manual-06-Web.md).

La extracción usa [graphify](https://pypi.org/project/graphifyy/): no gasta tokens y **no escribe nada** en la carpeta analizada (salvo `.SecondBrain/`).

## Qué se indexa

- Código en muchos lenguajes: funciones, clases, llamadas, importaciones.
- Archivos `.json` de datos (presets, manifiestos…): un nodo por archivo con sus valores; se relacionan entre sí si uno cita la ruta de otro. No se guardan valores de claves como `token` o `password`.
- Las notas del vault.
- **No** se indexan archivos de más de 2 MB ni carpetas o archivos de nombre sensible (claves, certificados, `.env`, licencias). Es un filtro por nombre: no detecta secretos escritos dentro del código.

## Buscar y explorar

```
secondbrain query "dónde se valida el token"     # --all busca en todos los proyectos
secondbrain explain NombreDeClase                # qué es y con qué se relaciona
secondbrain path A B                             # camino más corto entre dos elementos
secondbrain projects                             # lista de proyectos
```

Todos admiten `--project nombre` (por defecto, el de la carpeta actual) y `--json`. No gastan tokens.

La búsqueda combina **palabras y significado**, por lo que admite preguntas en español. Usa el modelo local `intfloat/multilingual-e5-small` (MIT), que se descarga la primera vez (~490 MB). Los vectores se calculan en segundo plano; mientras tanto se busca por palabras. Se desactiva con `"semantic_search": false`. En inglés sobre textos en español acierta bastante peor.

## Excluir carpetas

Se respeta `.gitignore`. Para excluir solo del grafo, crea `.graphifyignore` en la raíz con la misma sintaxis (por ejemplo `terceros/`). Ya se omiten dependencias, compilados y worktrees. El vault se indexa siempre.

## Mantenerlo al día

Nada es automático hasta que lo activas:

| Opción | Efecto |
|---|---|
| `secondbrain hook install` | Hooks de git: tras cada commit, cambio de rama, merge o rebase se sincroniza en segundo plano. Se añade a tus hooks y nunca hace fallar a git. `status` / `uninstall` también. `SECONDBRAIN_SKIP_HOOK=1` lo salta una vez. |
| `secondbrain watch` | Vigila la carpeta mientras la terminal siga abierta y sincroniza tras 3 s sin cambios. |
| `secondbrain sync --background` | Lo encarga y no espera. |

`secondbrain projects` muestra la última sincronización automática y su error, si lo hubo.

## Lo que aportan las IA

Los nodos y relaciones que añaden las IA (`upsert_nodes`, `upsert_edges`) sobreviven a cada sincronización y se guardan además en `.SecondBrain/aportes.jsonl`. Al clonar el proyecto en otro equipo se recuperan de ahí. Si el archivo tiene líneas ilegibles (por ejemplo, un conflicto de Git) no se toca nada hasta corregirlo.

## Relacionar proyectos

Puedes decir que un proyecto depende de otro, comparte datos con él, etc.:

```
secondbrain link web api -r depende_de --note "usa su API REST"
secondbrain links                    # todas (con --project web, las de ese proyecto)
secondbrain unlink web api           # quita la relación (-r para una concreta)
```

En la web, la pestaña **Relaciones** las muestra. Las IA lo hacen con `link_projects`, `unlink_projects` y `list_project_links`. Son relaciones **de proyecto a proyecto** (no de un nodo a otro) y se guardan en el almacén, no en `aportes.jsonl`. Entran en la copia de seguridad cuando los dos proyectos van en ella; al borrar un proyecto desaparecen sus relaciones.

## Borrar un proyecto

Con la herramienta MCP `delete_project`: la IA debe pedirte confirmación antes. Quita el proyecto de SecondBrain y **no toca tus archivos**. Si el proyecto tiene aportes de IA que no están guardados en `aportes.jsonl`, hace falta `force`.
