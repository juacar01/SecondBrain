"""Abre el almacen que elige la configuracion. Nunca cambia de uno a otro por su cuenta."""

from __future__ import annotations

from secondbrain.config import Config
from secondbrain.store.base import Store
from secondbrain.store.sqlite import SqliteStore


class StoreUnavailable(RuntimeError):
    """El almacen elegido no responde. No se usa SQLite en su lugar: los datos estan en el otro."""


def open_store(config: Config) -> Store:
    if config.store != "docker":
        return SqliteStore(config.database)
    from secondbrain.store import docker_env

    try:
        from secondbrain.store.docker_store import DockerStore
    except ImportError as exc:
        raise StoreUnavailable("El modo Docker necesita sus paquetes: uv sync --extra docker") from exc
    try:
        credentials = docker_env.load_credentials(docker_env.credentials_path(config.data_dir, docker_env.REAL))
        return DockerStore(credentials, config.data_dir / "docker-local.db")
    except docker_env.DockerError as exc:
        raise StoreUnavailable(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - neo4j y qdrant lanzan sus propios tipos
        raise StoreUnavailable(
            f"El almacen Docker no responde ({type(exc).__name__}). Ejecuta 'secondbrain docker up'. "
            "SecondBrain no usa SQLite en su lugar: tus datos estan en Neo4j y Qdrant.") from exc
