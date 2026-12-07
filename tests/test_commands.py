"""Comandos de terminal contra el servicio real, por las rutas /api (sin MCP)."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from test_service import Server


@pytest.fixture
def service(tmp_path):
    instance = Server(tmp_path)
    instance.start()
    yield instance
    instance.stop()


def run(service, cwd, *args):
    env = os.environ | {"SECONDBRAIN_HOME": str(service.home)}
    return subprocess.run([sys.executable, "-c", "import sys; from secondbrain.cli import main; main(sys.argv[1:])", *args],
                          cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=180)


def ok(service, cwd, *args):
    result = run(service, cwd, *args)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_comandos(service, tmp_path):
    root = tmp_path / "Mi App"
    (root / "src").mkdir(parents=True)
    (root / "src" / "auth.py").write_text(
        "def validar():\n    return True\n\ndef entrar():\n    return validar()\n", encoding="utf-8")
    (root / "src" / "otro.py").write_text("def validar_pago():\n    pass\n\ndef validar_envio():\n    pass\n",
                                          encoding="utf-8")

    assert "creado" in ok(service, root, "init")
    assert "ya registrado" in ok(service, root, "init")
    assert not (root / ".SecondBrain").exists()  # sin --vault no se escribe nada
    assert json.loads(ok(service, root / "src", "sync", "--json"))["files"] == 2  # desde una subcarpeta
    assert "src/auth.py" in ok(service, root, "query", "entrar")
    assert "entrar" in ok(service, tmp_path, "query", "entrar", "--all")
    assert "--calls--> validar" in ok(service, root, "path", "entrar", "validar")
    explained = ok(service, root, "explain", "validar")
    assert "return True" in explained and "<- calls" in explained
    assert "Mi App" in ok(service, root, "projects")

    ambiguous = run(service, root, "explain", "validar_")
    assert ambiguous.returncode == 4 and "src_otro_validar_pago" in ambiguous.stderr
    outside = run(service, tmp_path, "sync")
    assert outside.returncode == 1 and "init" in outside.stderr
    assert "vault" in ok(service, root, "init", "--vault") and (root / ".SecondBrain").is_dir()


class OtherApp(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<h1>Otra aplicacion</h1>"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *args):
        pass


def test_puerto_ocupado_por_otro_programa(tmp_path):
    service = Server(tmp_path)  # sin arrancar: su puerto lo ocupa otra aplicacion
    other = HTTPServer(("127.0.0.1", service.port), OtherApp)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    try:
        for args in (("query", "x"), ("serve",)):
            result = run(service, tmp_path, *args)
            assert result.returncode != 0 and "otro programa" in result.stderr
            assert "Traceback" not in result.stderr
    finally:
        other.shutdown()
        other.server_close()


def test_sin_servicio_y_sin_argumentos(tmp_path):
    service = Server(tmp_path)  # sin arrancar
    result = run(service, tmp_path, "query", "x")
    assert result.returncode == 3 and "start.bat" in result.stderr
    assert "comando" in ok(service, tmp_path)


def test_relaciones_entre_proyectos_por_comandos(service, tmp_path):
    for name in ("api", "web"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.py").write_text("def f(): pass\n", encoding="utf-8")
        ok(service, tmp_path / name, "init")
    assert "No hay relaciones" in ok(service, tmp_path, "links")
    assert "web --depende_de--> api" in ok(service, tmp_path, "link", "web", "api", "-r", "depende_de", "--note", "usa su API")
    assert "usa su API" in ok(service, tmp_path, "links")
    assert "api" in ok(service, tmp_path, "links", "--project", "web")
    assert "Quitadas 1" in ok(service, tmp_path, "unlink", "web", "api")
    assert run(service, tmp_path, "link", "web", "nada").returncode != 0
