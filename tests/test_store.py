import pytest

from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store import SqliteStore


def test_proyectos(store):
    store.create_project("uno", "primero")
    assert [p["name"] for p in store.list_projects()] == ["uno"]
    with pytest.raises(ValueError):
        store.create_project("uno")
    with pytest.raises(ValueError):
        store.create_project("../fuera")
    with pytest.raises(ValueError):
        store.upsert_nodes("no-existe", [NodeIn(name="x")], "ai")


def test_los_proyectos_no_se_mezclan(store):
    for name in ("uno", "dos"):
        store.create_project(name)
        store.upsert_nodes(name, [NodeIn(id="x", name=f"nodo {name}")], "ai")
    assert [r["project"] for r in store.search("nodo", "dos")] == ["dos"]
    store.upsert_nodes("uno", [NodeIn(id="y", name="y")], "ai")
    result = store.upsert_edges("dos", [EdgeIn(source="x", target="y", relation="usa")], "ai")
    assert result["saved"] == 0 and result["skipped"]


def test_busqueda_sin_tildes_y_actualizada(store):
    store.create_project("demo")
    store.upsert_nodes("demo", [NodeIn(id="v", name="validar", doc="Validación de tokens de sesión")], "ai")
    assert store.search("validacion sesion")[0]["id"] == "v"
    assert store.search('comillas " AND ( raras validacion')[0]["id"] == "v"
    store.upsert_nodes("demo", [NodeIn(id="v", name="validar", doc="Otra cosa")], "ai")
    assert store.search("sesion") == []
    store.delete_nodes("demo", ["v"])
    assert store.search("validar") == []


def test_find_symbols_no_trata_comodines(store):
    store.create_project("demo")
    store.upsert_nodes("demo", [NodeIn(name="mi_funcion"), NodeIn(name="miXfuncion")], "ai")
    assert [r["name"] for r in store.find_symbols("mi_")] == ["mi_funcion"]


def test_consultas_del_grafo(graph):
    near = graph.neighbors("demo", "a", depth=2)
    assert {n["id"]: n["distance"] for n in near["neighbors"]} == {"b": 1, "c": 2, "d": 2}
    assert graph.neighbors("demo", "b", limit=1)["truncated"] is True
    path = graph.shortest_path("demo", "a", "d")
    assert [n["id"] for n in path["nodes"]] == ["a", "b", "d"]
    assert graph.shortest_path("demo", "a", "d", max_hops=1)["found"] is False
    assert graph.shortest_path("demo", "a", "a")["found"] is True
    top = graph.god_nodes("demo")[0]
    assert (top["id"], top["degree"]) == ("b", 3)


def test_una_ia_no_pisa_ni_borra_lo_del_extractor(store):
    store.create_project("demo")
    store.upsert_nodes("demo", [NodeIn(id="f", name="f")], "extractor:graphify")
    assert store.upsert_nodes("demo", [NodeIn(id="f", name="otro")], "ai")["skipped"]
    assert store.delete_nodes("demo", ["f"])["skipped"] == ["f"]
    assert store.get_node("demo", "f")["name"] == "f"


def test_rutas_solo_relativas():
    for bad in ("C:/Windows/win.ini", "/etc/passwd", "a/../../b", "..\\x"):
        with pytest.raises(ValueError):
            NodeIn(name="x", file_path=bad)


def test_persistencia_y_copia(graph, tmp_path):
    records = list(graph.export_records())
    other = SqliteStore(tmp_path / "otra.db")
    other.import_records(records)
    assert list(other.export_records()) == records
    assert other.find_symbols("a")
    with pytest.raises(ValueError):
        other.import_records(records)
    other.close()
    reopened = SqliteStore(tmp_path / "otra.db")
    assert reopened.list_projects()[0]["edges"] == 3
    reopened.close()


def test_una_copia_defectuosa_no_deja_datos_a_medias(store):
    bad = [{"type": "header", "format": 1}, {"type": "project", "name": "p"}, {"type": "node", "malo": 1}]
    with pytest.raises(ValueError):
        store.import_records(bad)
    assert store.list_projects() == []
