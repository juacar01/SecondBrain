"""Hooks de git de punta a punta: un commit real avisa al servicio real."""

import json
import subprocess
import threading
import time

import pytest

from secondbrain import background, hooks
from test_commands import ok, run
from test_service import Server


@pytest.fixture(autouse=True)
def aislado(tmp_path, monkeypatch):
    """Los hooks que dispara git deben hablar con el servicio de la prueba, nunca con el del usuario."""
    monkeypatch.setenv("SECONDBRAIN_HOME", str(tmp_path))
    (tmp_path / "secondbrain.local.json").write_text('{"data_dir": "data", "port": 1}', encoding="utf-8")


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert result.returncode == 0, result.stderr
    return result.stdout


def repo(path):
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    return path


def commit(root, name):
    (root / f"{name}.py").write_text(f"def {name}():\n    pass\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", name)


def wait_for(check, seconds=60):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if value := check():
            return value
        time.sleep(0.5)
    raise AssertionError("no llego a tiempo")


def test_commit_y_cambio_de_rama_sincronizan(tmp_path):
    service = Server(tmp_path)
    root = repo(tmp_path / "Mi App")
    service.start()
    try:
        ok(service, root, "init")
        assert "instalados" in ok(service, root, "hook", "install")
        commit(root, "primera")
        found = lambda word: "py" in ok(service, root, "query", word)  # noqa: E731
        wait_for(lambda: found("primera"))
        auto = json.loads(ok(service, root, "projects", "--json"))[0]["last_auto_sync"]
        assert auto["ok"] and "sync automatica" in ok(service, root, "projects")

        git(root, "switch", "-q", "-c", "otra")
        commit(root, "segunda")
        wait_for(lambda: found("segunda"))
        git(root, "switch", "-q", "main")  # segunda.py desaparece
        wait_for(lambda: not found("segunda"))
    finally:
        service.stop()
    commit(root, "tercera")  # con el servicio parado, git no falla


def test_instalar_respeta_hooks_ajenos(tmp_path):
    root = repo(tmp_path / "r")
    mine = root / ".git" / "hooks" / "post-commit"
    original = "#!/bin/sh\necho propio >> marca.txt\nexit 0\n"
    mine.write_bytes(original.encode())
    mine.chmod(0o755)
    hooks.install(root, "demo con espacio")
    first = mine.read_bytes()
    hooks.install(root, "demo con espacio")
    assert mine.read_bytes() == first and b"\r\n" not in first
    assert first.index(b"secondbrain-hook-start") < first.index(b"echo propio")  # corre antes del exit
    assert all(hooks.status(root).values())
    commit(root, "a")
    assert "propio" in (root / "marca.txt").read_text()
    assert hooks.uninstall(root) == list(hooks.NAMES)
    assert mine.read_bytes() == original.encode() and not (mine.parent / "post-merge").exists()


def test_no_toca_hooks_versionados_ni_de_otro_lenguaje(tmp_path):
    root = repo(tmp_path / "r")
    (root / ".git" / "hooks" / "post-merge").write_bytes(b"#!/usr/bin/env python\nprint(1)\n")
    with pytest.raises(ValueError, match="shell"):
        hooks.install(root, "demo")
    assert not (root / ".git" / "hooks" / "post-commit").exists()
    git(root, "config", "core.hooksPath", ".husky")
    with pytest.raises(ValueError, match="core.hooksPath"):
        hooks.install(root, "demo")
    assert not (root / ".husky").exists()
    with pytest.raises(ValueError, match="repositorio"):
        hooks.status(tmp_path)


def test_avisos_seguidos_se_juntan(monkeypatch):
    runs, release = [], threading.Event()
    syncer = background.Syncer(None, None, None)
    monkeypatch.setattr(syncer, "_run", lambda project: (runs.append(project), release.wait(10)))
    for _ in range(5):
        syncer.request("demo")
    release.set()
    wait_for(lambda: not syncer._running, 10)
    assert runs == ["demo", "demo"]


def test_fondo_con_servicio_parado_falla_rapido(tmp_path):
    result = run(Server(tmp_path), tmp_path, "sync", "--background", "--project=x")
    assert result.returncode == 3
