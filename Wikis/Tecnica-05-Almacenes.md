# Almacenes

Todo el acceso a datos pasa por la interfaz `Store` (`store/base.py`): proyectos, nodos, relaciones, fragmentos y vectores, aportes, metadatos, búsqueda, vecinos, camino más corto y exportar/importar registros (copias).

## SQLite (por defecto)

- `store/sqlite.py`: tablas de proyectos, nodos, relaciones y fragmentos; FTS5 para palabras; `sqlite-vec` (0.1.x, versión fija) para vectores; modo WAL.
- Limpieza de fragmentos de nodos borrados mediante disparador.

## Docker (opcional)

- `store/docker_store.py`: grafo en **Neo4j 5.26 Community**, vectores en **Qdrant 1.12**. Extra `docker` (`neo4j==5.28.2`, `qdrant-client==1.12.1`).
- Neo4j Community no tiene claves compuestas: cada nodo lleva una clave única `namespace+proyecto+id`.
- La limpieza de fragmentos de nodos borrados es explícita; configuración, `meta` y fragmentos siguen en un SQLite local.
- `store/factory.py` abre el almacén según `config.store`. Si es `docker` y no responde lanza `StoreUnavailable`: no hay *fallback* a SQLite.
- Rendimiento medido (zod, 7516 nodos, 12346 relaciones): sync 11,4 s (Docker) vs 9,2 s (SQLite); búsqueda 36 ms vs 2 ms.

## Relaciones entre proyectos

Se guardan en `meta` (clave `project_links`, JSON) mediante `links.py`, que tienen los dos almacenes: no cambian el esquema ni `Store`. En la copia van como registros `project_link`, solo si sus dos proyectos están en ella.

## Contrato de pruebas

`tests/test_store.py` está parametrizado: la misma batería corre contra ambos. Las pruebas Docker usan un par desechable (puertos 27687/26333) y un *namespace* propio por prueba, y solo borran lo suyo.

## Añadir otro almacén

Implementa `Store`, regístralo en `factory.py` y pasa la batería de contrato. Para cambiar de almacén con datos: `backup` + `restore`.
