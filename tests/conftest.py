import pytest

from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store import SqliteStore


@pytest.fixture
def store(tmp_path):
    """Las pruebas del contrato Store se ejecutaran tambien contra el almacen Docker (fase 6)."""
    instance = SqliteStore(tmp_path / "test.db")
    yield instance
    instance.close()


@pytest.fixture
def graph(store):
    store.create_project("demo")
    store.upsert_nodes("demo", [NodeIn(id=i, name=i) for i in "abcd"], "ai")
    store.upsert_edges("demo", [EdgeIn(source=s, target=t, relation="calls")
                                for s, t in (("a", "b"), ("b", "c"), ("d", "b"))], "ai")
    return store
