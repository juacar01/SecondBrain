"""Escritura en el vault: notas y backlog."""

from datetime import date

import pytest

from secondbrain.sync import reindex_notes
from secondbrain.vault import backlog, notes
from secondbrain.vault.location import find_vault


@pytest.fixture
def project(store, tmp_path):
    root = tmp_path / "MiApp"
    root.mkdir()
    store.create_project("miapp", root_path=str(root))
    return store.get_project("miapp")


def _snapshot(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_crear_vault_dos_veces(store, project, tmp_path):
    first = notes.init_vault(project)
    assert first["vault"] == ".SecondBrain/MiApp-vault" and first["managed"]
    before = _snapshot(tmp_path / "MiApp")
    assert notes.init_vault(project)["created"] == 0
    assert _snapshot(tmp_path / "MiApp") == before
    assert reindex_notes(store, "miapp")["unresolved_links"] == 0


def test_notas(store, project, tmp_path):
    notes.init_vault(project)
    one = notes.create_note(project, "Usar tokens cortos", "Porque si. Ver [[Backlog]].", "decision",
                            code_refs=["src/a.py"])
    two = notes.create_note(project, "Otra: decision?", "Texto", "decision")
    assert one["path"] == "03-Decisiones (ADRs)/ADR-0001-usar-tokens-cortos.md"
    assert two["path"].startswith("03-Decisiones (ADRs)/ADR-0002-")
    notes.create_note(project, "Manana", "uno", "bitacora")
    log = notes.create_note(project, "Tarde", "dos", "bitacora")
    assert log["path"].endswith(f"{date.today()}.md")
    text = notes.read_note(project, log["path"])["content"]
    assert text.index("## Manana") < text.index("uno") < text.index("## Tarde") < text.index("dos")

    notes.append_to_note(project, one["path"], "Nuevo parrafo", "Seguimiento")
    notes.append_to_note(project, one["path"], "Otro mas", "Seguimiento")
    text = notes.read_note(project, one["path"])["content"]
    assert text.count("## Seguimiento") == 1 and text.index("Nuevo parrafo") < text.index("Otro mas")
    reindex_notes(store, "miapp")
    assert store.search("parrafo", "miapp")


def test_la_escritura_no_sale_del_vault_ni_guarda_claves(project, tmp_path):
    notes.init_vault(project)
    for bad in ("../../fuera", "/tmp/x", "C:/x", ".obsidian/x", "a/.oculta", "CON", "nota. /x"):
        with pytest.raises(ValueError):
            notes.append_to_note(project, bad, "x")
    with pytest.raises(ValueError):
        notes.create_note(project, "x", "x", folder="../../..")
    with pytest.raises(ValueError, match="clave"):
        notes.create_note(project, "x", "token ghp_" + "a" * 36)
    with pytest.raises(ValueError):
        notes.create_note(project, "unica", "a") and notes.create_note(project, "unica", "b")
    assert not list((tmp_path / "MiApp").rglob("*.tmp"))


def test_conserva_saltos_de_linea_y_bom(project, tmp_path):
    notes.init_vault(project)
    path = find_vault(project["root_path"]).path / "07-Resources-y-Base-Conocimiento" / "w.md"
    path.write_bytes(b"\xef\xbb\xbf# W\r\nuno\r\n")
    notes.append_to_note(project, "07-Resources-y-Base-Conocimiento/w", "dos")
    assert path.read_bytes() == b"\xef\xbb\xbf# W\r\nuno\r\n\r\ndos\r\n"


def test_notas_largas_secciones_estables_y_fechas(store, project):
    notes.init_vault(project)
    made = notes.create_note(project, "Larga", "## Fin\n" + "palabra " * 3000, "nota")
    first = notes.read_note(project, made["path"])
    rest = notes.read_note(project, made["path"], first["next_offset"])
    assert len(first["content"]) == 8000 and rest["content"]
    reindex_notes(store, "miapp")
    section = next(r["id"] for r in store.list_nodes("miapp", "extractor:notes") if r["id"].endswith("#Fin"))
    path = find_vault(project["root_path"]).path / made["path"]
    path.write_text(path.read_text(encoding="utf-8").replace("## Fin", "## Antes\nnuevo\n\n## Fin"), encoding="utf-8")
    reindex_notes(store, "miapp")
    assert store.get_node("miapp", section)
    vault = find_vault(project["root_path"])
    task = backlog.add_task(vault, "Fechas")
    backlog.update_task(vault, task["id"], status="Ready")
    assert f"updated: {date.today()}\n" in (vault.path / task["path"]).read_text(encoding="utf-8")


def test_backlog(store, project):
    notes.init_vault(project)
    vault = find_vault(project["root_path"])
    first = backlog.add_task(vault, "Login | con [tokens]", "P1", criteria=["valida", "caduca"], status="In Progress")
    backlog.add_task(vault, "Segunda", status="In Progress")
    with pytest.raises(ValueError, match="WIP"):
        backlog.add_task(vault, "Tercera", status="In Progress")
    third = backlog.add_task(vault, "Tercera")
    assert (first["id"], third["id"]) == ("BL-001", "BL-003")
    with pytest.raises(ValueError):
        backlog.update_task(vault, "BL-001", completed_criteria=[3])

    backlog.update_task(vault, "bl-1", done="hecho el validador", found="falta caducidad",
                        next_step="caducar", completed_criteria=[1])
    result = backlog.update_task(vault, "BL-001", status="Done", done="terminado", completed_criteria=[2])
    assert result == {"id": "BL-001", "status": "Done", "progress": "2/2"}

    note = (vault.path / first["path"]).read_text(encoding="utf-8")
    assert "- [x] valida" in note and "- **Estado actual:** terminado" in note
    rows = [line for line in note.splitlines() if line.startswith(f"| {date.today()}")]
    assert len(rows) == 2 and f"|---|---|---|---|\n{rows[0]}\n{rows[1]}\n" in note
    board = (vault.path / backlog.BOARD).read_text(encoding="utf-8")
    assert "kanban-plugin: board" in board and "- [x] [[BL-001-login-con-tokens|BL-001]]" in board
    assert "next_id: 4" in (vault.path / backlog.TABLE).read_text(encoding="utf-8")
    assert [t["id"] for t in backlog.list_tasks(vault)] == ["BL-002", "BL-003"]
    (vault.path / third["path"]).unlink()
    assert backlog.add_task(vault, "Cuarta")["id"] == "BL-004"  # los numeros no se reutilizan
    assert reindex_notes(store, "miapp")["unresolved_links"] == 0


def test_un_vault_existente_no_se_reorganiza(store, project, tmp_path):
    root = tmp_path / "MiApp"
    (root / "vault" / ".obsidian").mkdir(parents=True)
    (root / "vault" / "00-Dashboard").mkdir()
    (root / "vault" / "00-Dashboard" / "Backlog.md").write_text("# Mi backlog a mano\n", encoding="utf-8")
    before = _snapshot(root)
    assert notes.init_vault(project)["managed"] is False
    vault = find_vault(root)
    for action in (lambda: backlog.add_task(vault, "x"), lambda: backlog.list_tasks(vault),
                   lambda: notes.create_note(project, "x", "y")):
        with pytest.raises(ValueError):
            action()
    assert _snapshot(root) == before
    own = "---\ntype: adr\ncreated: 2026-01-02\n---\n\n# Mia\n"
    made = notes.create_note(project, "", own, path="00-Dashboard/ADR-0007-mia")
    assert (root / "vault" / made["path"]).read_text(encoding="utf-8") == own
    with pytest.raises(ValueError, match="ya existe"):
        notes.create_note(project, "", own, path="00-Dashboard/ADR-0007-mia")
    with pytest.raises(ValueError, match="no existe"):
        notes.create_note(project, "", own, path="Carpeta-nueva/x")

    (root / "vault" / "00-Dashboard" / "Backlog").mkdir()
    (root / "vault" / "00-Dashboard" / "Backlog" / "BL-009-algo.md").write_text(
        "---\nstatus: Ready\npriority: P1\n---\n\n# BL-009: Algo pendiente\n", encoding="utf-8")
    assert [(t["id"], t["title"], t["status"]) for t in backlog.list_tasks(vault)] == [
        ("BL-009", "Algo pendiente", "Ready")]
    with pytest.raises(ValueError):
        backlog.update_task(vault, "BL-009", status="Done")
    for action in (lambda: notes.append_to_note(project, "00-Dashboard/Backlog.md", "x"),
                   lambda: notes.append_to_note(project, "00-Dashboard/Backlog/BL-009-algo", "x"),
                   lambda: notes.create_note(project, "", "x", path="00-Dashboard/Backlog/BL-010")):
        with pytest.raises(ValueError, match="solo lectura"):
            action()
    for number, status in ((10, "In Review"), (11, "En pausa")):
        (root / "vault" / "00-Dashboard" / "Backlog" / f"BL-0{number}-x.md").write_text(
            f"---\nstatus: {status}\n---\n\n# BL-0{number}: X\n", encoding="utf-8")
    assert [t["status"] for t in backlog.list_tasks(vault)] == ["Ready", "In Review / QA", "En pausa"]
