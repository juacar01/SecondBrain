"""Copia de seguridad: ida y vuelta a otra carpeta, sin perder ni sobrescribir."""

import io
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from secondbrain import backup, contributions
from secondbrain.models import NodeIn
from secondbrain.store import SqliteStore
from secondbrain.sync import sync_project
from secondbrain.vault import notes
from test_commands import ok, run
from test_service import Server


def build(tmp_path):
    root = tmp_path / "viejo" / "App"
    root.mkdir(parents=True)
    (root / "a.py").write_text("def uno(): pass\n", encoding="utf-8")
    store = SqliteStore(tmp_path / "viejo.db")
    store.create_project("app", root_path=str(root))
    notes.init_vault(store.get_project("app"))
    notes.create_note(store.get_project("app"), "Decision uno", "Usamos colas.", "decision")
    (root / ".SecondBrain" / "App-vault" / ".obsidian").mkdir()
    (root / ".SecondBrain" / "App-vault" / ".obsidian" / "x.json").write_text("{}", encoding="utf-8")
    sync_project(store, "app", tmp_path / "data")
    contributions.write(store, "app", lambda: store.upsert_nodes("app", [NodeIn(id="uno", name="uno")], "ai"))
    older = (root / ".SecondBrain" / "aportes.jsonl").read_bytes()
    contributions.write(store, "app", lambda: store.upsert_nodes("app", [NodeIn(id="dos", name="dos")], "ai"))
    return store, root, older


def test_ida_y_vuelta_sin_perder_aportes(tmp_path):
    old, root, older = build(tmp_path)
    data, summary = backup.create(old)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert any(n.endswith("ADR-0001-decision-uno.md") for n in names)
    assert not any(".obsidian" in n or n.endswith("a.py") for n in names)

    new_root = tmp_path / "nuevo" / "App"
    new_root.mkdir(parents=True)
    shutil.copy(root / "a.py", new_root / "a.py")  # el codigo llega por git
    (new_root / ".SecondBrain").mkdir()
    (new_root / ".SecondBrain" / "aportes.jsonl").write_bytes(older)  # y una version anterior de los aportes
    shutil.rmtree(root.parent)

    new = SqliteStore(tmp_path / "nuevo.db")
    assert backup.restore(new, data, dry_run=True)["missing_folders"][0]["name"] == "app"
    assert new.list_projects() == []
    report = backup.restore(new, data, base=str(tmp_path / "nuevo"))
    assert report["missing_folders"] == [] and report["files_kept"] == 1
    assert new.get_project("app")["root_path"] == str(new_root)
    assert (new_root / ".SecondBrain" / "aportes.jsonl").read_bytes() == older  # no se sobrescribe
    assert new.search("colas")

    sync_project(new, "app", tmp_path / "data2")
    assert new.get_node("app", "uno") and new.get_node("app", "dos")
    assert b'"dos"' in (new_root / ".SecondBrain" / "aportes.jsonl").read_bytes()
    with pytest.raises(ValueError, match="vacio"):
        backup.restore(new, data)


def test_no_resucita_notas_en_un_vault_existente(tmp_path):
    old, root, _ = build(tmp_path)
    data, _ = backup.create(old)
    note = next(root.rglob("ADR-0001-*.md"))
    note.unlink()
    report = backup.restore(SqliteStore(tmp_path / "n.db"), data)
    assert not note.exists() and report["files_written"] == 0


@pytest.mark.parametrize("evil", ["../fuera.md", ".SecondBrain/../../x.md", "C:/x.md", "src/a.py",
                                  ".SecondBrain/App-vault/.env"])
def test_rechaza_rutas_peligrosas_sin_cambiar_nada(tmp_path, evil):
    old, root, _ = build(tmp_path)
    data, _ = backup.create(old)
    shutil.rmtree(root / ".SecondBrain")
    buffer = io.BytesIO(data)
    with zipfile.ZipFile(buffer, "a") as archive:
        archive.writestr(f"files/0/{evil}", "malo")
    new = SqliteStore(tmp_path / "n.db")
    with pytest.raises(ValueError, match="no permitid"):
        backup.restore(new, buffer.getvalue())
    assert new.list_projects() == [] and not (root / ".SecondBrain").exists()


def test_vault_con_nombre_propio_se_reconoce(tmp_path):
    root = tmp_path / "App"
    (root / "vault" / ".obsidian").mkdir(parents=True)
    (root / "vault" / "n.md").write_text("# nota\n", encoding="utf-8")
    old = SqliteStore(tmp_path / "v.db")
    old.create_project("app", root_path=str(root))
    data, _ = backup.create(old)
    shutil.rmtree(root / "vault")
    backup.restore(SqliteStore(tmp_path / "n.db"), data)
    assert (root / "vault" / "n.md").is_file() and (root / "vault" / ".obsidian").is_dir()


def test_comandos_de_copia(tmp_path):
    work = tmp_path / "work"
    (work / "App").mkdir(parents=True)
    (work / "App" / "a.py").write_text("def uno(): pass\n", encoding="utf-8")
    first, second = tmp_path / "s1", tmp_path / "s2"
    first.mkdir(), second.mkdir()
    one = Server(first)
    one.start()
    try:
        ok(one, work / "App", "init")
        ok(one, work / "App", "sync")
        assert "Copia creada" in ok(one, work, "backup", "copia.zip")
        assert run(one, work, "backup", "copia.zip").returncode == 1  # no sobrescribe
        inside = run(one, work / "App", "backup", "dentro.zip")
        assert inside.returncode == 1 and "--aqui" in inside.stderr and not (work / "App" / "dentro.zip").exists()
        ok(one, work / "App", "backup", "dentro.zip", "--aqui")
        (work / "App" / "dentro.zip").unlink()
        by_default = json.loads(ok(one, work / "App", "backup", "--json"))
        assert Path(by_default["file"]).parent.name == "backups" and not list((work / "App").glob("*.zip"))
    finally:
        one.stop()
    shutil.move(work / "App", tmp_path / "movido")
    two = Server(second)
    two.start()
    try:
        refused = run(two, work, "restore", "copia.zip")
        assert refused.returncode == 1 and "--base" in refused.stderr
        result = json.loads(ok(two, work, "restore", "copia.zip", "--ruta", f"App={tmp_path / 'movido'}", "--json"))
        assert result["projects"] == ["App"]
        assert "a.py" in ok(two, tmp_path / "movido", "query", "uno")
    finally:
        two.stop()


def test_avisa_de_notas_demasiado_grandes(tmp_path, monkeypatch):
    old, _, _ = build(tmp_path)
    monkeypatch.setattr(backup, "MAX_FILE_BYTES", 10)
    assert backup.create(old)[1]["skipped"] > 0
