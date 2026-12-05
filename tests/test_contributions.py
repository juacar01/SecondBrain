"""aportes.jsonl: el archivo manda y no se pierde nada."""

import json
import threading

import pytest

from secondbrain import contributions
from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store import SqliteStore
from secondbrain.sync import sync_project


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "app"
    folder.mkdir()
    (folder / "a.py").write_text("def uno(): pass\n", encoding="utf-8")
    return folder


def make_store(tmp_path, root, name="base"):
    store = SqliteStore(tmp_path / f"{name}.db")
    store.create_project("demo", root_path=str(root))
    return store


def add(store, node_id, **fields):
    node = NodeIn(id=node_id, name=fields.pop("name", node_id), **fields)
    return contributions.write(store, "demo", lambda: store.upsert_nodes("demo", [node], "ai"))


def file_of(root):
    return root / ".SecondBrain" / "aportes.jsonl"


def ids(root):
    records = [json.loads(line) for line in file_of(root).read_text(encoding="utf-8").splitlines()]
    return [r["id"] for r in records if r["type"] == "node"]


def test_base_nueva_no_pisa_el_archivo(tmp_path, root):
    old = make_store(tmp_path, root)
    add(old, "uno")
    add(old, "dos")
    new = make_store(tmp_path, root, "nueva")
    add(new, "tres")  # antes de sincronizar nada
    assert ids(root) == ["dos", "tres", "uno"]
    assert new.get_node("demo", "uno")["origin"] == "ai"


def test_archivo_borrado_se_recrea_sin_borrar(tmp_path, root):
    store = make_store(tmp_path, root)
    add(store, "uno")
    file_of(root).unlink()
    stats = sync_project(store, "demo", tmp_path / "data")["aportes"]
    assert "Faltaba" in stats["warning"] and ids(root) == ["uno"]


def test_edicion_externa_anade_y_borra(tmp_path, root):
    store = make_store(tmp_path, root)
    add(store, "uno")
    add(store, "dos")
    lines = [line for line in file_of(root).read_text(encoding="utf-8").splitlines() if '"id": "uno"' not in line]
    lines.append(json.dumps({"type": "node", "id": "tres", "name": "tres", "origin": "ai:otra"}))
    file_of(root).write_text("\n".join(lines) + "\n", encoding="utf-8")
    sync_project(store, "demo", tmp_path / "data")
    assert store.get_node("demo", "uno") is None and store.get_node("demo", "tres")["origin"] == "ai:otra"
    assert ids(root) == ["dos", "tres"]


def test_relacion_con_codigo_aun_no_extraido(tmp_path, root):
    first = make_store(tmp_path, root)
    sync_project(first, "demo", tmp_path / "data")
    function = first.find_symbols("uno", "demo")[0]["id"]
    add(first, "decision")
    contributions.write(first, "demo", lambda: first.upsert_edges(
        "demo", [EdgeIn(source="decision", target=function, relation="afecta")], "ai"))
    saved = file_of(root).read_bytes()

    fresh = make_store(tmp_path, root, "nueva")
    add(fresh, "decision")  # carga el archivo antes de que exista el codigo
    assert file_of(root).read_bytes() == saved
    assert fresh.neighbors("demo", "decision")["neighbors"] == []
    sync_project(fresh, "demo", tmp_path / "data2")
    assert [n["id"] for n in fresh.neighbors("demo", "decision")["neighbors"]] == [function]
    assert file_of(root).read_bytes() == saved


def test_conflicto_de_git_no_toca_nada(tmp_path, root):
    store = make_store(tmp_path, root)
    add(store, "uno")
    file_of(root).write_text("<<<<<<< HEAD\n" + file_of(root).read_text(encoding="utf-8"), encoding="utf-8")
    broken = file_of(root).read_bytes()
    with pytest.raises(ValueError, match="lineas"):
        add(store, "dos")
    assert "error" in sync_project(store, "demo", tmp_path / "data")["aportes"]
    assert file_of(root).read_bytes() == broken and store.get_node("demo", "dos") is None


def test_claves_rechazadas_una_a_una(tmp_path, root):
    store = make_store(tmp_path, root)
    add(store, "uno")
    before = file_of(root).read_bytes()
    result = add(store, "malo", doc="token ghp_" + "a" * 36)
    assert result["saved"] == [] and result["skipped"]
    assert file_of(root).read_bytes() == before


def test_borrar_y_proyecto_recreado(tmp_path, root):
    store = make_store(tmp_path, root)
    add(store, "uno")
    add(store, "dos")
    contributions.write(store, "demo", lambda: store.delete_nodes("demo", ["uno"]))
    assert ids(root) == ["dos"]
    assert contributions.saved_in_file(store, "demo")
    store.delete_project("demo", force=True)
    store.create_project("demo", root_path=str(root))
    add(store, "tres")
    assert ids(root) == ["dos", "tres"]


def test_fallo_al_exportar_no_borra_despues(tmp_path, root, monkeypatch):
    store = make_store(tmp_path, root)
    add(store, "uno")
    real = contributions.writer.write

    def fail(*args):
        raise PermissionError("ocupado")

    monkeypatch.setattr(contributions.writer, "write", fail)
    assert "no en aportes.jsonl" in add(store, "dos")["warning"]
    assert not contributions.saved_in_file(store, "demo")
    monkeypatch.setattr(contributions.writer, "write", real)
    extra = json.dumps({"type": "node", "id": "tres", "name": "tres", "origin": "ai"})
    file_of(root).write_text(file_of(root).read_text(encoding="utf-8") + extra + "\n", encoding="utf-8")
    sync_project(store, "demo", tmp_path / "data")
    assert ids(root) == ["dos", "tres", "uno"]


def test_determinista_y_a_la_vez(tmp_path, root):
    store = make_store(tmp_path, root)
    threads = [threading.Thread(target=add, args=(store, f"n{i}")) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert ids(root) == [f"n{i}" for i in range(8)]
    before = file_of(root).read_bytes()
    add(store, "n3")
    sync_project(store, "demo", tmp_path / "data")
    assert file_of(root).read_bytes() == before and b"\r" not in before


def test_un_extractor_no_se_queda_con_un_nodo_de_ia(tmp_path, root):
    store = make_store(tmp_path, root)
    store.upsert_nodes("demo", [NodeIn(id="a_uno", name="mio")], "ai")
    stats = sync_project(store, "demo", tmp_path / "data")
    assert stats["kept_ai"] == 1 and store.get_node("demo", "a_uno")["origin"] == "ai"


def test_sin_carpeta_solo_en_la_base(tmp_path):
    store = SqliteStore(tmp_path / "x.db")
    store.create_project("demo")
    assert "solo queda en la base" in add(store, "uno")["note"]
