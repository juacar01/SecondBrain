"""Busqueda por significado con un modelo falso: las pruebas no descargan nada."""

import asyncio

import pytest
from fastmcp import Client

from secondbrain.mcp_server import build_mcp
from secondbrain.models import NodeIn
from secondbrain.semantic import WINDOW, SemanticIndex, chunks_for, fuse

TOPICS = (("sesion", "login", "acceso"), ("video", "grafica", "pantalla"), ("maquillaje", "sombra", "ojos"))


class FakeEmbedder:
    """Un eje por tema: textos con sinonimos del mismo tema quedan cerca sin compartir palabras."""

    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += len(texts)
        return [[float(sum(w in t.lower() for w in topic)) for topic in TOPICS] + [0.01] + [0.0] * 380
                for t in texts]


class Broken:
    def embed(self, texts):
        raise OSError("sin modelo")


@pytest.fixture
def index(store):
    store.create_project("demo")
    store.upsert_nodes("demo", [NodeIn(id="a", name="Control de acceso", doc="comprueba el acceso"),
                                NodeIn(id="b", name="Render", doc="dibuja video en la pantalla")], "ai")
    instance = SemanticIndex(store, FakeEmbedder())
    instance.schedule("demo")
    assert instance.wait()
    yield instance
    instance.close()


def test_encuentra_sin_compartir_palabras(index):
    assert index.store.search("login") == []
    top = index.search("login")[0]
    assert (top["id"], top["match"]) == ("a", "significado")
    assert index.search("login", "demo")[0]["id"] == "a"
    assert index.status("demo") == "2/2"


def test_solo_recalcula_lo_que_cambia_y_limpia_lo_borrado(index):
    store, calls = index.store, index.embedder.calls
    index.schedule("demo")
    assert index.wait() and index.embedder.calls == calls
    store.upsert_nodes("demo", [NodeIn(id="a", name="Control de acceso", doc="sombra de ojos")], "ai")
    index.schedule("demo")
    assert index.wait() and index.embedder.calls == calls + 1
    assert index.search("maquillaje")[0]["id"] == "a"
    store.delete_nodes("demo", ["a"])
    assert store.chunk_progress("demo") == (1, 1)
    assert [r["id"] for r in index.search("maquillaje")] == ["b"]
    store.delete_project("demo", force=True)
    assert store.vector_search([1.0] + [0.0] * 383, None, 5) == []
    assert store._rows("SELECT count(*) AS n FROM chunk_vectors")[0]["n"] == 0


def test_sin_modelo_se_busca_por_palabras(store):
    store.create_project("demo")
    store.upsert_nodes("demo", [NodeIn(id="a", name="sesion")], "ai")
    index = SemanticIndex(store, Broken())
    index.schedule("demo")
    assert index.wait()
    assert index.search("sesion")[0]["match"] == "palabras"
    assert "no disponible" in index.status("demo")
    index.close()


def test_troceado():
    base = {"id": "md:a.md#Larga", "kind": "section", "name": "Larga", "signature": "", "file_path": "a.md",
            "source_type": "document", "doc": "palabra " * 200}
    pieces = chunks_for(base)
    assert len(pieces) > 3 and all(len(p) <= WINDOW + 1 and p.startswith("Larga") for p in pieces)
    assert len(chunks_for(base | {"id": "md:a.md"})) == 1
    assert chunks_for(base | {"kind": "external"}) == []
    code = chunks_for(base | {"id": "x", "kind": "function", "source_type": "code", "name": "hasFace_now",
                              "doc": "", "file_path": "src/face.rs"})
    assert code == ["has Face now.  src face rs"]


def test_fusion_prefiere_lo_que_sale_en_ambas():
    a, b, c = ({"project": "p", "id": i} for i in "abc")
    assert [r["id"] for r in fuse([a, b], [c, b], 3)][0] == "b"


def test_por_mcp_en_memoria(index, tmp_path):
    async def scenario():
        async with Client(build_mcp(index.store, tmp_path, index)) as client:
            await client.call_tool("upsert_nodes", {"project": "demo", "nodes": [{"id": "c", "name": "Sombra de ojos"}]})
            assert index.wait()
            found = (await client.call_tool("search", {"query": "maquillaje"})).structured_content["result"]
            projects = (await client.call_tool("list_projects", {})).structured_content["result"]
        return found, projects

    found, projects = asyncio.run(scenario())
    assert (found[0]["id"], found[0]["match"]) == ("c", "significado")
    assert projects[0]["semantic"] == "3/3"
