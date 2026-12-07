# Modo Docker (opcional)

SecondBrain funciona al 100 % sin Docker. Este modo cambia el almacén de SQLite a **Neo4j** (grafo) + **Qdrant** (vectores) en contenedores.

## Cuándo tiene sentido

Grafos muy grandes o si quieres que los datos vivan en servicios independientes. Es algo más lento en las pruebas (sincronizar zod: 11,4 s frente a 9,2 s en SQLite).

## Requisitos

Docker Desktop (WSL2 en Windows) en marcha y el extra de Python:

```
uv sync --extra docker
```

## Activar

Elige `docker` como almacén en el configurador (`start.bat setup`). **No hay que hacer nada más**: al elegirlo, crea solo los contenedores (descarga unos 1,2 GB la primera vez) y, cada vez que arranque el servicio, los crea o arranca si estaban parados o faltaban. Si Docker Desktop no está en marcha, el servicio se detiene con un aviso (no lo arranca por ti). Al volver a ejecutar el configurador se conserva el almacén elegido. A mano también se puede:

```
secondbrain docker up        # crea/arranca los contenedores
secondbrain docker status
secondbrain docker stop      # los para y conserva los datos
secondbrain docker down      # los elimina (--borrar-datos borra también los volúmenes)
```

Contenedores `secondbrain-neo4j` (`neo4j:5.26.0-community`, 127.0.0.1:17687, 2 GB) y `secondbrain-qdrant` (`qdrant/qdrant:v1.12.4`, 127.0.0.1:16333, 1 GB); volúmenes `secondbrain_neo4j` y `secondbrain_qdrant`. Solo en `127.0.0.1`. Las credenciales se generan en `data/docker.json` (no lo compartas).

## Importante

- Si el almacén es Docker y Docker no responde, el servicio **se detiene con un mensaje**; **nunca** cae a SQLite por su cuenta.
- No hay vuelta atrás automática: usa `backup` y `restore`.
- Diferencias con SQLite: el orden exacto de la búsqueda por palabras puede variar; el estado local (configuración, cola) sigue en un SQLite.
