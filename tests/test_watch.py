"""Vigilante: que filtra, que no se dispara solo y de punta a punta."""

import os
import subprocess
import sys
import threading

from watchfiles import Change

from secondbrain import contributions, watcher
from secondbrain.models import NodeIn
from secondbrain.store import SqliteStore
from secondbrain.sync import sync_project
from secondbrain.vault import notes
from test_commands import ok
from test_hooks import git, repo, wait_for
from test_service import Server


def test_filtro(tmp_path):
    root = repo(tmp_path / "r")
    (root / ".gitignore").write_text("salida/\nvault/\n", encoding="utf-8")
    (root / "vault" / ".obsidian").mkdir(parents=True)
    yes = lambda p, c=Change.modified: watcher.is_candidate(root, c, root / p)  # noqa: E731
    assert yes("src/a.py") and yes("docs/b.md") and yes(".SecondBrain/aportes.jsonl") and yes("vault/n.md")
    assert yes("carpeta_borrada", Change.deleted)
    for noise in ("target/debug/a.rs", "node_modules/x/i.js", ".git/index", "registro.log", "vault/.obsidian/w.json",
                  ".env"):
        assert not yes(noise), noise
    for relative in ("salida/x.json", "src/a.py", "vault/n.md", "terceros/x.py"):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).touch()
    kept = watcher.not_ignored(root, [root / "salida/x.json", root / "src/a.py", root / "vault/n.md"])
    assert kept == ["src/a.py", "vault/n.md"]
    (root / ".graphifyignore").write_text("terceros/\n", encoding="utf-8")
    assert watcher.not_ignored(root, [root / "terceros/x.py", root / "src/a.py"]) == ["src/a.py"]
    assert yes(".graphifyignore")


def test_sincronizar_sin_cambios_no_escribe_nada(tmp_path):
    """Si una sincronizacion tocara archivos del proyecto, el vigilante se dispararia sin parar."""
    root = tmp_path / "App"
    root.mkdir()
    (root / "a.py").write_text("def uno(): pass\n", encoding="utf-8")
    store = SqliteStore(tmp_path / "x.db")
    store.create_project("app", root_path=str(root))
    notes.init_vault(store.get_project("app"))
    contributions.write(store, "app", lambda: store.upsert_nodes("app", [NodeIn(id="n", name="n")], "ai"))
    sync_project(store, "app", tmp_path / "data")
    snapshot = lambda: {p: p.stat().st_mtime_ns for p in root.rglob("*")}  # noqa: E731
    before = snapshot()
    sync_project(store, "app", tmp_path / "data")
    assert snapshot() == before


def test_vigila_de_punta_a_punta(tmp_path):
    service = Server(tmp_path)
    root = repo(tmp_path / "App")
    (root / ".gitignore").write_text("salida/\n", encoding="utf-8")
    (root / "salida").mkdir()
    service.start()
    lines: list[str] = []
    try:
        ok(service, root, "init")
        process = subprocess.Popen(
            [sys.executable, "-c", "from secondbrain.cli import main; main(['watch'])"], cwd=root,
            env=os.environ | {"SECONDBRAIN_HOME": str(service.home)}, stdout=subprocess.PIPE, text=True,
            encoding="utf-8")
        threading.Thread(target=lambda: lines.extend(iter(process.stdout.readline, "")), daemon=True).start()
        try:
            wait_for(lambda: any("Vigilando" in line for line in lines))
            (root / "salida" / "ruido.json").write_text("{}", encoding="utf-8")
            (root / "nuevo.py").write_text("def recien():\n    pass\n", encoding="utf-8")
            wait_for(lambda: any("nuevo.py" in line for line in lines))
            assert "nuevo.py" in ok(service, root, "query", "recien")
            seen = len(lines)
            threading.Event().wait(5)  # sin cambios nuevos no vuelve a sincronizar
            assert len(lines) == seen and not any("ruido" in line for line in lines)
        finally:
            process.terminate()
            process.wait(timeout=30)
    finally:
        service.stop()
