"""Copia de un solo proyecto, restauracion en un almacen con otros proyectos y copias automaticas."""

import os
import time

import pytest

from secondbrain import backup, scheduler
from secondbrain.config import load_config, save_config
from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store import SqliteStore
from test_commands import ok
from test_service import Server


@pytest.fixture
def two(tmp_path):
    store = SqliteStore(tmp_path / "a.db")
    for name in ("alfa", "beta"):
        store.create_project(name)
        store.upsert_nodes(name, [NodeIn(id=f"{name}1", name=f"nodo de {name}"), NodeIn(id=f"{name}2", name="otro")], "ai")
        store.upsert_edges(name, [EdgeIn(source=f"{name}1", target=f"{name}2", relation="usa")], "ai")
    yield store
    store.close()


def test_copia_de_un_solo_proyecto(two, tmp_path):
    data, summary = backup.create(two, only="alfa")
    assert summary["projects"] == 1 and summary["nodes"] == 2
    fresh = SqliteStore(tmp_path / "solo.db")
    backup.restore(fresh, data)
    assert [p["name"] for p in fresh.list_projects()] == ["alfa"]  # beta no viaja
    fresh.close()
    with pytest.raises(ValueError):
        backup.create(two, only="no-existe")


def test_se_restaura_en_un_almacen_que_ya_tiene_otros_proyectos(two, tmp_path):
    data, _ = backup.create(two, only="alfa")
    target = SqliteStore(tmp_path / "b.db")
    target.create_project("gamma")
    target.upsert_nodes("gamma", [NodeIn(id="g1", name="propio")], "ai")
    report = backup.restore(target, data)
    assert report["projects"] == ["alfa"]
    assert target.get_node("alfa", "alfa1") and target.get_node("gamma", "g1")
    assert target.get_node("alfa", "alfa2")
    assert [n["id"] for n in target.list_nodes("gamma", "ai")] == ["g1"]  # lo de gamma sigue igual
    with pytest.raises(ValueError, match="vacio"):  # el nombre ya existe: no se mezcla ni se pisa
        backup.restore(target, data)
    assert len(target.list_projects()) == 2
    target.close()


def test_una_copia_no_puede_escribir_en_proyectos_que_no_declara(two, tmp_path):
    """Una copia manipulada con nodos de un proyecto existente no debe inyectarlos."""
    records = list(two.export_records())
    evil = [r for r in records if r["type"] == "header"]
    evil += [r for r in records if r["type"] == "project" and r["name"] == "alfa"]
    evil += [r for r in records if r["type"] == "node" and r["project"] == "beta"]  # beta no declarado
    target = SqliteStore(tmp_path / "c.db")
    target.create_project("beta")
    with pytest.raises(ValueError, match="sin declararlo"):
        target.import_records(evil)
    assert target.list_nodes("beta", "ai") == [] and [p["name"] for p in target.list_projects()] == ["beta"]
    target.close()


def test_comando_backup_con_proyecto(tmp_path):
    service = Server(tmp_path)
    service.start()
    try:
        for name in ("uno", "dos"):
            folder = tmp_path / name
            folder.mkdir()
            (folder / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
            ok(service, folder, "init")
        out = tmp_path / "copia.zip"
        text = ok(service, tmp_path, "backup", str(out), "--proyecto", "uno", "--aqui")
        assert "1 proyectos" in text and out.is_file()
    finally:
        service.stop()


# ---- copias automaticas ---------------------------------------------------------------------------

def test_copia_automatica_rota_y_no_toca_las_manuales(two, tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    manual = folder / "secondbrain-20200101-000000.zip"
    manual.write_bytes(b"mia")
    made = []
    for _ in range(4):
        made.append(scheduler.run_once(two, tmp_path, keep=2))
        time.sleep(1.1)  # el nombre lleva segundos
    kept = scheduler.auto_backups(folder)
    assert [p.name for p in kept] == [m.name for m in made[-2:]]
    assert manual.read_bytes() == b"mia"
    assert not list(folder.glob("*.tmp"))
    restored = SqliteStore(tmp_path / "r.db")
    assert backup.restore(restored, kept[-1].read_bytes())["projects"] == ["alfa", "beta"]
    restored.close()


def test_cuando_toca_una_copia(two, tmp_path):
    folder = tmp_path / "backups"
    assert scheduler.due(folder, 6)  # no hay ninguna
    path = scheduler.run_once(two, tmp_path, keep=3)
    assert not scheduler.due(folder, 6)
    old = time.time() - 7 * 3600
    os.utime(path, (old, old))
    assert scheduler.due(folder, 6) and not scheduler.due(folder, 8)


def test_el_servicio_hace_copias_si_se_activa(tmp_path):
    import json

    server = Server(tmp_path)
    config = json.loads((tmp_path / "secondbrain.local.json").read_text(encoding="utf-8"))
    (tmp_path / "secondbrain.local.json").write_text(json.dumps(config | {"backup_hours": 1}), encoding="utf-8")
    server.start()
    try:
        deadline = time.time() + 30
        while time.time() < deadline and not scheduler.auto_backups(tmp_path / "data" / "backups"):
            time.sleep(0.3)
        assert len(scheduler.auto_backups(tmp_path / "data" / "backups")) == 1
    finally:
        server.stop()


def test_configuracion_de_copias(tmp_path, monkeypatch):
    monkeypatch.setenv("SECONDBRAIN_HOME", str(tmp_path))
    save_config("data", 8800)
    assert "backup" not in (tmp_path / "secondbrain.local.json").read_text(encoding="utf-8")
    assert load_config().backup_hours == 0
    save_config("data", 8800, True, 12, 3)
    config = load_config()
    assert (config.backup_hours, config.backup_keep) == (12, 3)
