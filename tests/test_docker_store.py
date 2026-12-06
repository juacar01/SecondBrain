"""Pruebas propias del modo Docker (y de la copia entre modos). Sin SECONDBRAIN_TEST_DOCKER se omiten."""

import pytest

from secondbrain import backup
from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store import SqliteStore
from tests.conftest import make_store

pytestmark = pytest.mark.docker


@pytest.fixture
def docker(tmp_path):
    instance, finish = make_store("docker", tmp_path)
    yield instance
    finish(instance)


def test_dos_espacios_no_se_ven(docker, tmp_path):
    other, finish = make_store("docker", tmp_path, "otro")
    try:
        docker.create_project("demo")
        docker.upsert_nodes("demo", [NodeIn(id="x", name="solo mio")], "ai")
        assert other.list_projects() == [] and other.search("solo") == []
        other.create_project("demo")  # mismo nombre en otro namespace: no choca
        other.wipe_namespace()
        assert docker.get_node("demo", "x")["name"] == "solo mio"
    finally:
        finish(other)


def test_no_se_borra_el_espacio_real(tmp_path):
    from secondbrain.store.docker_store import DockerStore
    import json, os
    if not os.environ.get("SECONDBRAIN_TEST_DOCKER"):
        pytest.skip("sin par Docker de pruebas")
    credentials = json.loads(open(os.environ["SECONDBRAIN_TEST_DOCKER"], encoding="utf-8").read())
    real = DockerStore(credentials, tmp_path / "l.db", namespace="main")
    try:
        with pytest.raises(RuntimeError):
            real.wipe_namespace()
    finally:
        real.close()


def test_vectores_y_limpieza_al_desaparecer_el_nodo(docker):
    docker.create_project("demo")
    docker.upsert_nodes("demo", [NodeIn(id="a", name="a"), NodeIn(id="b", name="b")], "ai")
    docker.replace_chunks("demo", [("a", "h1", "texto de a"), ("b", "h2", "texto de b")], [])
    pending = docker.pending_chunks(10)
    assert len(pending) == 2
    docker.save_vectors([(c, [1.0 if c["hash"] == "h1" else 0.0] + [0.0] * 383 if c["hash"] == "h1"
                          else [0.0, 1.0] + [0.0] * 382) for c in pending])
    assert docker.chunk_progress("demo") == (2, 2)
    best = docker.vector_search([1.0] + [0.0] * 383, "demo", 5)
    assert [r["id"] for r in best][0] == "a" and best[0]["doc"] == "texto de a"
    docker.delete_nodes("demo", ["a"])  # sin disparador: el almacen limpia a mano
    assert docker.chunk_progress("demo") == (1, 1)
    assert [r["id"] for r in docker.vector_search([1.0] + [0.0] * 383, "demo", 5)] == ["b"]
    docker.delete_project("demo", force=True)
    assert docker.vector_search([1.0] + [0.0] * 383, None, 5) == []


def test_relaciones_de_ia_esperan_y_vuelven(docker):
    docker.create_project("demo")
    docker.replace_extraction("demo", "extractor:g", [{"id": "f", "name": "f", "kind": "function"},
                                                      {"id": "g", "name": "g", "kind": "function"}], [], [])
    docker.upsert_edges("demo", [EdgeIn(source="f", target="g", relation="usa")], "ai")
    stats = docker.replace_extraction("demo", "extractor:g", [{"id": "f", "name": "f", "kind": "function"}], [], [])
    assert stats["removed"] == 1 and stats["orphan_edges"] == 1
    stats = docker.replace_extraction("demo", "extractor:g", [{"id": "f", "name": "f", "kind": "function"},
                                                              {"id": "g", "name": "g", "kind": "function"}], [], [])
    assert stats["orphan_edges"] == 0 and docker.neighbors("demo", "f")["edges"]


def test_busqueda_con_raices_y_nombre_primero(docker):
    docker.create_project("demo")
    docker.upsert_nodes("demo", [NodeIn(id="1", name="guardar_nota", doc="persiste en disco"),
                                 NodeIn(id="2", name="otra", doc="se puede guardar algo")], "ai")
    assert [r["id"] for r in docker.search("guardado de notas")][:1] == ["1"]
    assert docker.search("", "demo") == []


def test_copia_entre_modos_en_los_dos_sentidos(docker, tmp_path):
    docker.create_project("demo", "d")
    docker.upsert_nodes("demo", [NodeIn(id="a", name="a"), NodeIn(id="b", name="b")], "ai")
    docker.upsert_edges("demo", [EdgeIn(source="a", target="b", relation="usa")], "ai")
    sqlite = SqliteStore(tmp_path / "s.db")
    data, _ = backup.create(docker)
    backup.restore(sqlite, data)
    assert [r["name"] for r in sqlite.find_symbols("a")] == ["a"] and sqlite.list_projects()[0]["edges"] == 1
    other, finish = make_store("docker", tmp_path, "dos")
    try:
        sqlite_data, _ = backup.create(sqlite)
        backup.restore(other, sqlite_data)
        assert [r for r in other.export_records() if r["type"] != "node"] == \
               [r for r in docker.export_records() if r["type"] != "node"]
    finally:
        finish(other)
        sqlite.close()


def test_no_escribe_en_proyecto_no_declarado(docker):
    docker.create_project("viejo")
    bad = [{"type": "header", "format": 1}, {"type": "project", "name": "nuevo"},
           {"type": "node", "project": "viejo", "origin": "ai", "id": "x", "kind": "k", "name": "x"}]
    with pytest.raises(ValueError, match="sin declararlo"):
        docker.import_records(bad)
    assert docker.get_node("viejo", "x") is None
