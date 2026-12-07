# SecondBrain: plan por fases

Fecha: 2026-12-05. Estado: aprobado; en curso. Fases 0 y 1 terminadas (2026-12-05); la siguiente es la 2.

## 1. Qué es

Un servicio local que funciona como segundo cerebro para las IA: guarda el grafo, la documentación y el backlog de **varios proyectos**, y las IA lo usan por MCP. Se maneja además desde una web.

## 2. Decisiones

| Tema | Decisión | Estado |
|---|---|---|
| Grafo | Híbrido: extracción automática más aportes de las IA | Confirmado |
| Acceso | Solo este PC (`127.0.0.1`) | Confirmado |
| Docker | 100 % funcional sin él; si se activa, instala y configura contenedores, incluido el OCR | Confirmado |
| OCR | Caja negra reemplazable | Confirmado |
| Coste | 0 tokens de pago; el enriquecimiento con IA solo bajo petición | Confirmado |
| Datos | **Un solo almacén activo, elegido en el configurador**: SQLite, o Neo4j + Qdrant en Docker. Una copia de seguridad hecha en un modo se restaura en el otro | Confirmado |
| Primer arranque | Configurador que pregunta cómo funcionar y crea los contenedores si se elige Docker | Confirmado |
| Copia de seguridad | Exportar y restaurar el cerebro completo para cambiar de PC | Confirmado |
| Arranque | Por capas: `start.bat` (fase 1), inicio con la sesión de Windows (fase 3), icono en la bandeja en Rust/Tauri (fase 7) | Confirmado |
| Ramas | `master` (estable), `develop` (integración), `feature/*` | Confirmado |
| Lenguaje | Python 3.12, `uv` | Propuesto |
| Distribución | Núcleo descargable desde el repo; extras como plugins | Confirmado |
| Extracción de código | graphify como librería (versión fija), dentro del núcleo | Confirmado |
| Notas y backlog | Vault de Obsidian dentro de cada proyecto, en `.SecondBrain/`, con el estándar de gestión de proyectos | Confirmado |
| Base del grafo | Central, en la carpeta de datos de SecondBrain, no dentro de los proyectos | Confirmado |
| Fuente de verdad | Los archivos de cada proyecto (código, vault y `aportes.jsonl`); la base es un índice que se reconstruye sincronizando | Confirmado |
| Quién escribe el vault | Las IA a través de SecondBrain; la persona lo lee en Obsidian | Confirmado |

## 3. Arquitectura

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
                                                    MarkItDown · DeepSeek · OCR CPU
```

Reglas de diseño:

- **Un solo escritor.** CLI, hooks y vigilante llaman a la API; no abren la base de datos. SQLite en modo WAL.
- **Una sola interfaz de almacén** (`Store`) con dos implementaciones. La misma batería de pruebas se ejecuta contra ambas. En modo Docker, la configuración y la cola de trabajos siguen en un SQLite local.
- **Todo pertenece a un proyecto:** nodos, relaciones, fragmentos, notas, documentos y trabajos.
- **Procedencia en cada relación:** `EXTRACTED`, `INFERRED` o `AMBIGUOUS`, más quién la creó (extractor o IA) y de qué fuente.
- **Reindexar no borra lo aportado por las IA.** Cada extractor solo sustituye lo que él creó.
- **Rutas relativas** a la carpeta de datos o a la raíz del proyecto, para poder moverlo.
- **Modelo de embeddings registrado** (nombre y dimensión). Si cambia, hay que reindexar; el servicio no mezcla vectores.

### Núcleo y plugins

Quien descargue el repo obtiene un núcleo que funciona solo; lo demás se instala como plugins.

| Pieza | Contenido | Necesita Docker |
|---|---|---|
| **Núcleo** | Servicio, MCP, web, SQLite con FTS5 y `sqlite-vec`, embeddings en CPU, notas, backlog, extracción de código en muchos lenguajes (graphify) y de Markdown (de RagData) | No |
| Plugin `documents` | MarkItDown | No |
| Plugin `ocr` | DeepSeek-OCR-2 o respaldo en CPU | Opcional |
| Plugin `docker-store` | Neo4j (grafo) y Qdrant (vectores) como almacén en lugar de SQLite | Sí |

Cada plugin declara qué requiere (paquetes, GPU, contenedores, descargas) y se activa o desactiva sin tocar el núcleo. La interfaz de plugins se define en la fase 1. Los plugins `documents` y `ocr` llegan en las fases 4 y 5; `docker-store`, en la 6.

Estructura en disco:

```
SecondBrain/
  src/secondbrain/   core/ api/ mcp/ extractors/ web/ mirror/
  converter/         entorno propio del conversor
  data/              secondbrain.db, projects/<nombre>/{originals,inbox}, cache/, models/
```

### Carpeta `.SecondBrain` de cada proyecto

```
<proyecto>/
  .SecondBrain/
    proyecto.json          nombre del proyecto (sin rutas absolutas)
    <Proyecto>-vault/      notas .md, se abre con Obsidian
    aportes.jsonl          lo que las IA añadieron al grafo, en texto
```

- **Estos archivos son la fuente de verdad.** Si se pierde la base o se cambia de almacén, sincronizar la reconstruye.
- El backlog se genera (tabla y tablero) a partir de la nota de cada tarea, solo en vaults creados por SecondBrain. En un vault que ya existía no se regenera nada.
- **El grafo no va aquí.** La base es central para poder consultar todos los proyectos a la vez; además, un binario que cambia sin parar no se lleva bien con Git. El grafo del código se regenera al sincronizar.
- `aportes.jsonl` guarda lo que no se puede regenerar. Al clonar el proyecto en otro equipo se importa.
- `.SecondBrain/` se versiona con el proyecto: si el repositorio es público, las notas también.
- Si el proyecto ya tiene un vault (`vault/`), se usa ese y no se crea otro. No se mueve ni se renombra solo.

**Estándar del vault**

| Carpeta | Contenido |
|---|---|
| `00-Dashboard/` | Portada, backlog (tabla, tablero Kanban y una nota `BL-XXX` por tarea) y plan de trabajo |
| `01-Requerimientos (ISO-29148)/` | Requisitos |
| `02-Arquitectura (arc42-C4)/` | Arquitectura y diagramas |
| `03-Decisiones (ADRs)/` | Una nota por decisión |
| `04-Bitacoras-y-Changelog/` | Bitácoras diarias y `CHANGELOG.md` |
| `05-Guias-y-Manuales (Diataxis)/` | Tutoriales, guías, referencia y explicaciones |
| `06-Testing-y-QA/` | Planes de prueba y errores |
| `07-Resources-y-Base-Conocimiento/` | Material de apoyo |
| `99-Templates/` | Plantillas |

- Una sola herramienta actualiza a la vez la nota de la tarea, la tabla y el tablero.
- Columnas: `Backlog`, `Ready` (máximo 7), `In Progress` (máximo 2), `In Review / QA` (máximo 3), `Blocked` y `Done`.
- Las plantillas del repositorio son genéricas.

**Escritura en los proyectos.** SecondBrain solo escribe dentro de `.SecondBrain/` (o del vault existente). No borra ni renombra notas, no toca `.obsidian/`, relee cada archivo antes de cambiarlo y rechaza claves y tokens evidentes. El vault se indexa aunque `.graphifyignore` lo excluya.

### Almacén

SQLite es el almacén actual, no una atadura: todo pasa por la interfaz `Store`. Cambiar a otro (Neo4j y Qdrant en la fase 6, u otro que implemente la interfaz) se hace exportando y restaurando el cerebro.

## 4. Herramientas MCP (primera versión)

| Grupo | Herramientas |
|---|---|
| Proyectos | `list_projects`, `create_project`, `sync_project` |
| Consulta | `search`, `find_symbols`, `get_node`, `get_node_content`, `get_neighbors`, `shortest_path`, `god_nodes` |
| Grafo | `upsert_nodes`, `upsert_edges`, `delete_nodes` |
| Documentos | `create_note`, `append_to_note`, `read_note`, `ingest_file`, `ingest_text`, `job_status` |
| Backlog | `add_backlog_task`, `update_task_status`, `list_backlog` |

Las respuestas devuelven fragmentos y referencias, no documentos enteros, para gastar pocos tokens.

## Comandos

Además de MCP, SecondBrain se usa con comandos, como graphify. Llegan en la fase 2.

**Terminal.** Se instalan una vez y funcionan desde cualquier carpeta.

| Comando | Qué hace |
|---|---|
| `secondbrain init` | Registra el proyecto de la carpeta actual |
| `secondbrain sync` | Extrae e indexa lo que cambió |
| `secondbrain query "..."` | Busca |
| `secondbrain path A B` | Camino entre dos elementos |
| `secondbrain explain X` | Qué es y con qué se relaciona |
| `secondbrain backup` / `restore` | Lleva el cerebro a otro PC |

- Hablan con el servicio, que debe estar arrancado: solo él escribe en la base de datos.
- `query` y `explain` devuelven fragmentos y relaciones, sin redactar y sin gastar tokens.
- Por defecto usan el proyecto de la carpeta actual; admiten `--project nombre` o buscar en todos.
- Los comandos actuales (`start`, `setup`, `serve`, `mcp-config`) se mantienen.

**Claude Code.** Una *skill* incluida en el repo, que se instala con un comando, ofrece `/secondbrain sync`, `query`, `path` y `explain`. Aquí la IA redacta la respuesta y eso sí gasta tokens.

## 5. Fases

Cada fase termina cuando se cumple su criterio. No se empieza la siguiente sin él.

### Configurador y copias de seguridad

**Configurador** (primer arranque, en la web o la terminal; se puede volver a abrir):
1. Comprueba Docker, GPU y espacio en disco.
2. Pregunta el almacén (SQLite o Docker), el OCR (ninguno, CPU o DeepSeek) y la carpeta de datos.
3. Muestra qué va a descargar y crear, pide confirmación y lo instala.
4. Prueba la conexión y entrega la configuración MCP para cada cliente.

**Copia de seguridad:** un zip independiente del almacén, con proyectos, nodos, relaciones, notas y backlog (copiados de los vaults) y aportes. Los originales ingeridos se añadirán cuando exista la ingesta; la configuración no se copia (la pide el configurador).
- Restaurable en cualquiera de los dos modos; es también la forma de cambiar de uno a otro.
- Sirve para llevar todos los proyectos de una vez. Un solo proyecto se recupera además desde sus propios archivos.
- No incluye modelos ni contenedores (se vuelven a descargar) ni claves o contraseñas.
- Los vectores se regeneran al restaurar si cambia el modelo.
- Al restaurar en otro PC, pide las nuevas rutas de cada proyecto.
- El código fuente de los proyectos no se incluye.

### Fase 0. Base del proyecto
- `git init`, `.gitignore` (ya excluye `data/`), proyecto `uv` con Python 3.12 y pruebas.
- Versiones fijadas, incluida `sqlite-vec` (0.1.x).
- **Hecho cuando:** las pruebas corren en limpio.

### Fase 1. Núcleo y servicio MCP
- Esquema SQLite: proyectos, nodos, relaciones, fragmentos, FTS5, vectores, enlaces pendientes y metadatos.
- Estado: implementado. FastMCP valida `Host` y `Origin` (`host_origin_protection=True`). Las consultas de grafo recorren por niveles desde Python en lugar de CTE recursivas.
- Consultas del grafo (vecinos, camino más corto, nodos centrales).
- Servidor FastMCP por HTTP en `/mcp`. Herramientas de proyectos, consulta (texto) y grafo.
- Comprobar: ciclo de vida de FastMCP montado en la aplicación web, y si valida la cabecera `Origin` (protege contra páginas web que intenten llamar al servicio local). Si no, añadirlo.
- Guía de conexión para Claude Code y Cursor.
- Interfaz `Store` y formato de copia de seguridad, para no atarse a SQLite.
- Configurador básico en terminal (carpeta de datos y conexión MCP) y `start.bat`.
- **Hecho cuando:** dos clientes conectados a la vez crean un proyecto, añaden nodos y relaciones y los encuentran, sin errores de bloqueo, y los datos siguen ahí tras reiniciar.

### Fase 2. Extracción, notas y búsqueda
- Estado: hechos la extracción de código (`sync_project`), el indexado del vault, las notas, el backlog, `aportes.jsonl`, la búsqueda por significado, los comandos de terminal, la copia de seguridad, la skill `/secondbrain`, la sincronización opcional (`hook` y `watch`) y las exclusiones por proyecto. Pendiente: el criterio de búsqueda.
- Adaptador de graphify (`extract`) a nuestro esquema, conservando la confianza. Se fija la versión, porque su API interna puede cambiar.
- Primero verificar con un proyecto grande en C++ y TypeScript que la salida sirve.
- Exclusiones por proyecto: código de terceros, `node_modules`, compilados, worktrees.
- Carpeta `.SecondBrain`, vault con el estándar, notas, `[[wikilinks]]`, `code_refs` y backlog (se parte de RagData).
- Exportar e importar `aportes.jsonl`. Borrar proyectos.
- Embeddings con FastEmbed y búsqueda híbrida (FTS5 más vectores, unidos por posición). Los vectores se regeneran: no entran en copias ni en aportes.
- Medición (2026-12-05) sobre vaults reales, nota esperada entre los 5 primeros archivos. Buscador inicial (MiniLM, fragmentos de 400): 12/18 en las preguntas de ajuste y 9/24 en las reservadas. Actual (`multilingual-e5-small`, fragmentos de 1600, palabras sin vacías y recortadas, un resultado por archivo primero): 15/18 y 15/24 (62 %). El criterio (80 % en preguntas no usadas para ajustar) **no** está cumplido. Las reservadas ya se han usado una vez: para volver a medir sin sesgo hacen falta preguntas nuevas.
- Sincronización incremental por hash, hooks de git y vigilante.
- Exportar y restaurar el cerebro, con reasignación de rutas.
- Comandos de terminal y skill `/secondbrain` para Claude Code (ver «Comandos»).
- Carpetas de lectura limitadas a las raíces registradas de cada proyecto.
- Verificación con proyectos de código abierto (2026-12-06): zod (TypeScript, 626 archivos: 7516 nodos, 12346 relaciones, 7 s) y nlohmann/json (C++, 1151 archivos: 12050 nodos, 22916 relaciones, 9 s). Un cambio real en `core/util.ts` conservó las 21 relaciones entrantes de `clone` (13 desde otros archivos). Limitaciones: en nlohmann/json, 79 archivos C++ (macros) tienen errores de sintaxis y se extraen solo en parte; los archivos que no son código (`mkdocs.yml`) cuentan como fallidos.
- **Hecho cuando:** un proyecto Python y uno C++/TypeScript se indexan; cambiar un archivo actualiza solo ese archivo **sin perder las relaciones entrantes** ni lo aportado por las IA; una copia restaurada en otra carpeta contiene lo mismo; la búsqueda en español devuelve el fragmento esperado en un conjunto de preguntas de prueba; los comandos funcionan desde la carpeta de un proyecto y `/secondbrain query` responde en Claude Code; el vault creado se abre en Obsidian; añadir y mover una tarea deja de acuerdo nota, tabla y tablero.

### Fase 3. Web
- Estado (2026-12-06): hecha la primera versión, pendiente de que el usuario la pruebe: proyectos (registrar y sincronizar), buscador, visor del grafo por vecindad (máximo 120 nodos), notas y backlog de solo lectura, estado de la sincronización y `secondbrain autostart` (opcional). Sin CDN. Queda: vista por comunidades y edición desde la web (no se pidió).
- Proyectos, buscador, visor del grafo, notas, backlog y estado de trabajos.
- Librería del grafo incluida en el proyecto, sin CDN.
- Opción de arranque automático con la sesión de Windows.
- Con grafos grandes se muestra por comunidades o por vecindad, no todo a la vez.
- **Hecho cuando:** se puede registrar un proyecto, indexarlo y explorarlo sin usar la terminal.

### Fase 4. Conversor: archivos con texto
- Estado (2026-12-06): hecha la primera versión, pendiente de que el usuario la pruebe: `secondbrain ingest`, `documents`, herramientas MCP `ingest_file` y `list_documents`, inbox por proyecto. docx, xlsx, html, csv, txt y md con MarkItDown; PDF página a página con pdfminer (MarkItDown no separa páginas). Decisiones por defecto, revisables: originales y Markdown en `<datos>/documents/`, cada documento con su propio `origin` en el grafo. Hecho después: los originales entran en la copia de seguridad (tope de 100 MB), borrar documentos y pestaña Documentos en la web. Hecho después: subida desde la web y cola en segundo plano (un trabajo cada vez, estado en la pestaña Documentos). Hecho después: pptx y epub (MarkItDown, extra `pptx`) y cola persistente en `<datos>/jobs.json`.
- Caja negra con contrato `archivo → Markdown + informe` (motor por página, avisos, errores).
- MarkItDown para Office, HTML, EPUB y PDF con texto. Sin servicios en la nube.
- Cola en segundo plano, carpeta `inbox`, subida por web y `ingest_file`.
- Se conserva el original; cada fragmento enlaza con su página.
- **Hecho cuando:** un Word, un Excel y un PDF digital quedan buscables con enlace al original.

### Fase 5. Conversor: OCR
- Estado (2026-12-06): hecho **solo el respaldo en CPU** (RapidOCR, opcional con `--ocr`, páginas sin texto de PDF e imágenes, texto marcado como OCR; medición en `experiments/ocr/README.md`). Sin empezar: DeepSeek-OCR-2 en proceso aparte (descarga de ~12 GB y GPU; el PC se bloqueó una vez con modelos), detección automática con botón en la web, etiquetas de posición y tablas, modelo latino para tildes, comparación con Florence-2.
- Proceso aparte con DeepSeek-OCR-2 en 4 bits. Carga cuando hace falta y libera la tarjeta al quedar inactivo.
- PDF a imágenes por página (evaluar `pypdfium2`; revisar la licencia de PyMuPDF antes de usarlo, porque creo que es AGPL).
- Detección de páginas sin texto y botón "convertir con OCR".
- Limpiar etiquetas de posición (guardar las coordenadas) y adaptar las tablas.
- Marcar el texto como OCR y avisar de imágenes con poca resolución.
- **Seguridad:** siempre `eval_mode=True, save_results=False`; nunca evaluar la salida del modelo. Código del modelo fijado a la revisión revisada.
- Descarga opcional (unos 12 GB).
- Comparar RapidOCR y Florence-2 en CPU con las mismas páginas y elegir el respaldo.
- **Hecho cuando:** las páginas de `experiments/ocr` se procesan desde el servicio con resultados equivalentes, y sin tarjeta NVIDIA funciona el respaldo.

### Fase 6. Modo Docker
- **Primero una prueba:** acceso a la RTX 5060 desde un contenedor (Docker Desktop con WSL2). **Hecha (2026-12-06): funciona** (`docker run --gpus all` ve la RTX 5060, controlador 621.47). El OCR sigue en CPU y nativo; el conversor en contenedor queda fuera de alcance.
- Implementación de `Store` sobre Neo4j y Qdrant.
- Contenedores para Neo4j y Qdrant (`secondbrain-neo4j`, `secondbrain-qdrant`; volúmenes `secondbrain_neo4j` y `secondbrain_qdrant`; solo en 127.0.0.1: Neo4j bolt 17687 sin publicar su navegador, Qdrant 16333; límites de memoria 2 g y 1 g; imágenes de versión fija; contraseña y clave generadas en `data/docker.json`). Nada que ver con los contenedores de RagData ni de otros proyectos.
- **PR A (hecho):** `DockerStore` como extra opcional `docker` (`uv sync --extra docker`), las pruebas del contrato `Store` parametrizadas para correr contra SQLite y Docker (variable `SECONDBRAIN_TEST_DOCKER` con un par desechable, nunca el real; cada prueba usa su propio *namespace* y solo borra el suyo), trabajo `docker` en CI con Neo4j y Qdrant de servicio, y `secondbrain docker up|down|stop|status`.
- **PR B (hecho):** el configurador pregunta el almacén (`sqlite` o `docker`); elegir Docker comprueba el extra y Docker, y ofrece crear los contenedores. El almacén elegido manda: si Docker no responde, `serve` se detiene con un mensaje y **nunca** usa SQLite en su lugar. Cambiar de almacén no mueve los datos: `backup` antes y `restore` después (probado de extremo a extremo de Docker a SQLite y, en las pruebas, también al revés).
- **Diferencias conocidas con SQLite:** la búsqueda por palabras usa el índice de texto de Neo4j (mismas raíces y mismo peso del nombre, pero el orden exacto puede variar); la limpieza de fragmentos de nodos borrados es explícita (SQLite lo hace con un disparador); el estado local (`meta` y fragmentos) sigue en un SQLite. Neo4j Community no tiene claves compuestas: cada nodo lleva una clave única `namespace+proyecto+id`.
- **Rendimiento (zod, 7516 nodos y 12346 relaciones):** sincronización en Docker 11,4 s frente a 9,2 s en SQLite (misma máquina); segunda sincronización sin cambios 10,9 s frente a 8,3 s; búsqueda 36 ms frente a 2 ms.
- Configurador completo, con la opción Docker. Si Docker no responde en ese modo, el servicio lo avisa y no cambia de almacén por su cuenta.
- **Hecho cuando:** la batería de pruebas pasa en los dos almacenes y una copia hecha en un modo se restaura en el otro.

### Fase 7. Portable y extras
- Estado (2026-12-06): hechas las **copias programadas** (opcionales, cada N horas, con rotación) y **exportar un solo proyecto** (`backup --proyecto`, restaurable en un almacén que ya tiene otros proyectos; una copia nunca escribe en proyectos que no declara). Empaquetado portable hecho. Hechas las **relaciones entre proyectos** (también en la pestaña Relaciones de la web, de solo lectura; de proyecto a proyecto, en `meta`, sin cambiar `Store`; `link`/`unlink`/`links` y herramientas MCP; las de nodo a nodo quedan fuera). Pendiente: icono en la bandeja.
- **Empaquetado portable (hecho, 2026-12-06):** `uv run python scripts/build_portable.py [--zip] [--extra docker]` crea `dist/SecondBrain` con el Python reubicable de uv, las dependencias del `uv.lock` y los lanzadores `SecondBrain.cmd` e `Iniciar.cmd` (fijan `SECONDBRAIN_HOME` a su carpeta). Unos 600 MB; sin datos, modelos ni credenciales. Probado: copiada a otra ruta (y a una con espacios) arranca, sincroniza, sirve la web y conserva sus datos. Lo que no viaja: las carpetas de los proyectos (se vuelven a registrar o se restaura una copia con `--base`) y Docker.
- Empaquetado para Windows (el modelo de OCR queda aparte) e icono en la bandeja (Rust/Tauri) que arranca y vigila el servicio.
- Copias programadas, exportar un solo proyecto, relaciones entre proyectos.
- **Hecho cuando:** la carpeta se copia a otra ruta o PC y arranca con sus datos.

## 6. Qué se reutiliza de RagData

| Archivo | Uso |
|---|---|
| `models.py` | Base del esquema; añadir procedencia y confianza |
| `parsers/obsidian.py` | Se porta |
| `parsers/python_ast.py` | Se sustituye por graphify (queda como referencia) |
| `vault_ops.py` | Notas y backlog, casi tal cual |
| `indexer.py` | Sincronización y enlazado, corregidos |
| `store/neo4j_store.py` | Consultas reescritas en SQL; se reutiliza en el almacén Docker |
| `store/qdrant_store.py` | Se reutiliza en el almacén Docker |
| `tests/test_parsers.py`, `test_vault_ops.py` | Se portan |

Problemas vistos al leer RagData (no ejecutados) que no hay que heredar:

1. **Relaciones perdidas:** al cambiar un archivo se borran sus nodos con las relaciones entrantes, y solo se recalculan las de los archivos modificados. Solución: guardar los enlaces pendientes.
2. **Llamadas por nombre:** una llamada se enlaza con todos los símbolos que se llamen igual. Marcarlas `AMBIGUOUS`.
3. **Embeddings:** `intfloat/multilingual-e5-small` no aparece entre los modelos de FastEmbed 0.9.1 instalado en RagData, así que su configuración por defecto probablemente falle.

Embeddings de SecondBrain: `intfloat/multilingual-e5-small` (384 dimensiones, MIT, unos 490 MB).

### Dependencia de graphify

Es una dependencia (paquete `graphifyy`, Apache 2.0; probado instalado: 0.9.108). Se acota así:

- Solo `extractors/` la importa, detrás de una interfaz propia `Extractor`.
- Versión fijada en el archivo de bloqueo; actualizar solo tras pasar las pruebas de extracción.
- El grafo se guarda en nuestro esquema: quitar graphify no afecta a los datos ya guardados.
- Plan de salida: copiar su código respetando la licencia, o escribir extractores propios sobre tree-sitter.
- Probado el 2026-12-05 (0.9.108): `graphify.extract.extract(paths, cache_root=...)` sobre un `.cpp` y un `.ts` devolvió nodos y relaciones `contains`, `method` y `calls`, marcadas `EXTRACTED`.
- `cache_root` debe apuntar dentro de `data/`, para no escribir en los proyectos analizados.
- Licencia: Apache 2.0 con partes MIT. Si se redistribuye su código, incluir `LICENSE`, `LICENSE-MIT` y `NOTICE`, y señalar los archivos modificados.

## 7. Mediciones disponibles

| Medida | Resultado |
|---|---|
| `sqlite-vec`, 50.000 vectores aleatorios de 384 dim. | 43 ms global, 9 ms por proyecto |
| DeepSeek 4 bits, páginas reales | 19 a 42 s por página |
| VRAM reservada (pico) | 4,9 GiB de 8 |
| Impresos claros | Cerca del 98-99 % de las palabras |
| Tabla densa a baja resolución | 4 cifras erróneas y cabecera descuadrada |
| Mecanografiado defectuoso | Cerca del 70 % |

Detalle en [`experiments/ocr/README.md`](../experiments/ocr/README.md). Las páginas reales no se incluyen en el repositorio.

## 8. Riesgos

| Riesgo | Respuesta |
|---|---|
| Dos almacenes divergen en comportamiento | Interfaz única y las mismas pruebas para ambos |
| La GPU no se ve desde Docker | Prueba al inicio de la fase 6; el OCR local sigue sirviendo |
| Falta VRAM con OBS u otros programas | Carga bajo demanda, aviso y respaldo en CPU |
| graphify cambia su API | Versión fija y adaptador aislado |
| `sqlite-vec` es 0.1.x y compara todo contra todo | Versión fija; restaurar en modo Docker con Qdrant si crece |
| Cifras mal leídas por OCR | Original siempre disponible y texto marcado |
| Proyectos con mucho código de terceros | Exclusiones por proyecto antes de indexar |
