import json
import os
import uuid

import pytest

from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store import SqliteStore

# Ruta al archivo de credenciales de un par Neo4j + Qdrant DESECHABLE (nunca el real). Sin ella, solo SQLite.
DOCKER_ENV = "SECONDBRAIN_TEST_DOCKER"


def _kinds():
    return ["sqlite", pytest.param("docker", marks=pytest.mark.docker)]


def _make(kind, tmp_path, name="test"):
    """Un almacen limpio del tipo pedido. El Docker usa un namespace propio y lo borra al terminar."""
    if kind == "sqlite":
        return SqliteStore(tmp_path / f"{name}.db"), lambda s: s.close()
    path = os.environ.get(DOCKER_ENV)
    if not path:
        pytest.skip(f"Define {DOCKER_ENV} con las credenciales de un par Docker de pruebas")
    from secondbrain.store.docker_store import DockerStore

    credentials = json.loads(open(path, encoding="utf-8").read())
    assert credentials.get("stack") != "secondbrain", "Las pruebas no pueden usar el par real"
    instance = DockerStore(credentials, tmp_path / f"{name}-local.db", namespace="t" + uuid.uuid4().hex[:12])

    def finish(s):
        s.wipe_namespace()
        s.close()
    return instance, finish


@pytest.fixture
def make_store(tmp_path):
    """Fabrica de almacenes limpios: make_store("sqlite" | "docker", nombre) -> (almacen, cerrar)."""
    return lambda kind, name="test": _make(kind, tmp_path, name)


@pytest.fixture(params=_kinds())
def store(request, tmp_path):
    """Las pruebas del contrato Store corren contra SQLite y, si hay un par de pruebas, contra Docker."""
    instance, finish = _make(request.param, tmp_path)
    yield instance
    finish(instance)


@pytest.fixture
def graph(store):
    store.create_project("demo")
    store.upsert_nodes("demo", [NodeIn(id=i, name=i) for i in "abcd"], "ai")
    store.upsert_edges("demo", [EdgeIn(source=s, target=t, relation="calls")
                                for s, t in (("a", "b"), ("b", "c"), ("d", "b"))], "ai")
    return store
