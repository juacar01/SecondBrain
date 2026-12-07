# SecondBrain

Segundo cerebro local para las IA: grafo, documentación y backlog de varios proyectos, accesible por MCP y por web.

En desarrollo. Disponible: núcleo y servidor MCP (fase 1) extracción de código, notas y backlog (parte de la fase 2). El diseño y las fases están en [`docs/PLAN.md`](docs/PLAN.md).

## Arrancar

En Windows, doble clic en `start.bat`. La primera vez abre el configurador (carpeta de datos y puerto).
En otros sistemas: `uv run --python 3.12 secondbrain start`.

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

## Comandos

Con el servicio arrancado, desde la carpeta de un proyecto:

| Comando | Qué hace |
|---|---|
| `secondbrain init` | Registra la carpeta (`--vault` crea además el vault) |
| `secondbrain sync` | Extrae e indexa |
| `secondbrain query "..."` | Busca (`--all` en todos los proyectos) |
| `secondbrain path A B` | Camino entre dos elementos |
| `secondbrain explain X` | Qué es y con qué se relaciona |
| `secondbrain projects` | Lista los proyectos |
| `secondbrain backup [archivo]` | Guarda todo el cerebro en un zip |
| `secondbrain backup --proyecto X` | Guarda solo un proyecto (para llevarlo a otro PC) |
| `secondbrain restore copia.zip` | Restaura una copia en un cerebro vacío, o la de un proyecto en uno que tenga otros distintos |
| `secondbrain skill` | Instala `/secondbrain` en Claude Code |
| `secondbrain hook install` | Hooks de git que sincronizan solos (`status`, `uninstall`) |
| `secondbrain watch` | Vigila la carpeta y sincroniza al cambiar |

Admiten `--project nombre` y `--json`. No gastan tokens.

## Documentos (Word, Excel, PDF...)

`secondbrain ingest ruta/al/archivo.docx` convierte el documento a texto y lo hace buscable
(`docx`, `xlsx`, `pdf`, `html`, `csv`, `txt` y `md`; hasta 50 MB). Sin archivo, ingiere lo que haya en el inbox del
proyecto (`<datos>/inbox/<proyecto>/`). `secondbrain documents` los lista; las IA usan `ingest_file` y `list_documents`.

- Solo se admiten archivos de la carpeta del proyecto o de su inbox, y nunca los que parezcan claves.
- El original y el Markdown convertido se guardan en `<datos>/documents/`, no en tu proyecto. Cada sección o página
  es un nodo que enlaza con el documento. Ingerir el mismo archivo otra vez no duplica nada.
- Los PDF se leen página a página. Si una página no tiene texto (una imagen escaneada) se avisa.
- Con `--ocr` (`secondbrain ingest --ocr archivo.pdf`, o `ocr=True` en `ingest_file`) esas páginas, y las imágenes
  (`png`, `jpg`, `tif`, `bmp`, `webp`), se leen con OCR en CPU (RapidOCR): unos 3 s por página, sin GPU y sin
  descargar nada. Es un respaldo: **no reconoce tildes ni la eñe** y las cifras pueden fallar. El texto queda marcado
  como OCR y el original se conserva. Si ya habías ingerido el archivo sin `--ocr`, se vuelve a convertir.
- La conversión corre en un proceso aparte y sin red.
- Desde la web (pestaña Documentos) puedes subir un archivo (hasta 50 MB) y marcar «Leer con OCR». Se guarda en el inbox del proyecto y se ingiere en segundo plano, de uno en uno; la pestaña muestra el estado de cada trabajo. La lista de trabajos solo vive en memoria: si reinicias el servicio, lo subido sigue en el inbox y `secondbrain ingest` (sin archivo) lo ingiere.
- La copia de seguridad incluye los originales y el texto convertido (hasta 100 MB en total; si no caben, lo avisa) y los restaura en la carpeta de datos sin repetir la conversión.
- `secondbrain documents --borrar doc:...` quita un documento (sus nodos, su original guardado y su texto) sin tocar tu archivo. La pestaña Documentos de la web los lista.

## Copias automáticas (opcional)

Desde el configurador (`start.bat setup`) puedes activar una copia de seguridad cada N horas (0 = desactivadas, el
valor por defecto). Se guardan como `secondbrain-auto-<fecha>.zip` en `data/backups`, se conservan las 7 más recientes
(`backup_keep` en `secondbrain.local.json`) y solo se borran las que llevan ese nombre: las manuales no se tocan nunca.
Recuerda que una copia contiene tus notas y aportes.

## Web

Con el servicio arrancado, abre `http://127.0.0.1:<puerto>/` (el puerto que elegiste; `localhost` también vale).
Sin terminal puedes registrar la carpeta de un proyecto, sincronizarlo y ver el estado del trabajo, buscar,
explorar el grafo por vecindad (nunca se carga entero: como mucho unos 120 elementos alrededor del elegido),
leer las notas y ver el backlog. Notas y backlog son de solo lectura en la web.

- No usa CDN ni descarga nada: los archivos van dentro del paquete.
- Todo el texto de proyectos y notas se pinta como texto, y la política de seguridad de la página solo permite
  cargar recursos del propio servicio.

Para que arranque con tu sesión de Windows (opcional, no se hace solo): `secondbrain autostart install`
(`status` y `uninstall` también). Crea `SecondBrain.vbs` en la carpeta Inicio y lo lanza sin ventana.

Si otro programa usa el puerto 8765, SecondBrain lo avisa: cámbialo con `start.bat setup`.

En Windows, para usarlos desde cualquier carpeta añade al `PATH` la carpeta `bin` del repositorio
(después de haber arrancado una vez con `start.bat`). En otros sistemas, `uv run secondbrain ...` desde el repositorio.

En Claude Code, `/secondbrain query ...` (y `sync`, `path`, `explain`) hace que la IA redacte la
respuesta; eso sí gasta tokens.

## Mantenerlo al día

Como en graphify, nada se sincroniza solo hasta que lo activas. `secondbrain hook install`, dentro de un repositorio,
hace que tras cada commit, cambio de rama, merge o rebase se actualice el grafo en segundo plano. Se añade a los hooks
que ya tengas y nunca hace fallar a git; si el servicio está parado, no hace nada. `secondbrain projects` muestra la
última sincronización automática y su error si lo hubo. `SECONDBRAIN_SKIP_HOOK=1` lo salta una vez.

Para ver los cambios sin esperar a un commit, `secondbrain watch` vigila la carpeta mientras la terminal siga
abierta y sincroniza tras 3 segundos sin cambios (ignora lo que git ignora, salvo las notas).

## Excluir carpetas

Como en graphify, se respeta `.gitignore` y, para excluir solo del grafo, un archivo `.graphifyignore` en la raíz del
proyecto con la misma sintaxis (por ejemplo `terceros/`). Ya se omiten dependencias, compilados, worktrees y archivos
con nombre sensible. El vault se indexa siempre.

## Cambiar de PC

1. En el PC viejo: `secondbrain backup` (se guarda en `data/backups`).
2. En el nuevo: clona tus proyectos, arranca SecondBrain y ejecuta `secondbrain restore copia.zip --base D:\proyectos`
   (o `--ruta nombre=carpeta` para cada uno).

La copia lleva grafo, aportes y notas. No lleva código, modelos, vectores ni la configuración, y deja fuera los
archivos con nombre sensible (no revisa el contenido). Trátala como privada. Restaurar nunca sobrescribe archivos
ni añade notas a un vault que ya exista, y solo funciona sobre un cerebro vacío.

## Búsqueda

`search` combina palabras y significado, así que admite preguntas en español. Usa un modelo local
(`intfloat/multilingual-e5-small`, MIT) que se descarga la primera vez (unos 490 MB) y después
funciona sin red. Los vectores se calculan en segundo plano; mientras tanto se busca por palabras.
En inglés sobre textos en español acierta bastante peor. Se desactiva con `"semantic_search": false`
en `secondbrain.local.json`.

## Notas y backlog

Cada proyecto tiene un vault de Obsidian, que escriben las IA y puedes leer cuando quieras.

- `init_vault` crea `.SecondBrain/<carpeta>-vault` dentro del proyecto. Si ya existe un `vault/` de Obsidian, se usa ese.
- `create_note`, `append_to_note` y `read_note` para las notas; `add_backlog_task`, `update_task` y `list_backlog` para el backlog Kanban.
- El backlog solo se genera en vaults creados por SecondBrain; en uno que ya existía no se toca.
- SecondBrain no borra ni renombra notas, no toca `.obsidian/` y rechaza textos que parezcan claves o tokens
  (es un filtro por patrones, no una garantía).
- `.SecondBrain/` se versiona con el proyecto: si el repositorio es público, las notas también.
- Lo que las IA añaden al grafo se guarda además en `.SecondBrain/aportes.jsonl`. Al sincronizar en otro equipo
  (o con una base nueva) se recupera de ahí. Si el archivo tiene líneas ilegibles, por ejemplo un conflicto
  de Git, no se toca nada hasta corregirlo.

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

## Versión portable (Windows)

`uv run python scripts/build_portable.py --zip` genera `dist/SecondBrain` (y un zip): Python propio, dependencias y lanzadores. Se copia a cualquier ruta o PC y se abre con `Iniciar.cmd`; los datos viven en su subcarpeta `data`. Las carpetas de tus proyectos no viajan: se registran de nuevo o se restaura una copia (`SecondBrain.cmd restore copia.zip --base <carpeta>`). Ver `LEEME.txt` dentro del paquete.
