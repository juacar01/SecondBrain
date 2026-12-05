"""El cliente de terminal frente a un servidor de mentira."""

import http.server
import json
import socket
import threading
from contextlib import contextmanager

import pytest

from secondbrain import client
from secondbrain.config import Config


@contextmanager
def serving(answer):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            answer(self)

        def do_GET(self):  # /health: asi el cliente sabe que al otro lado sigue SecondBrain
            body = b'{"status": "ok", "version": "t"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield Config(data_dir=None, port=server.server_port)
    finally:
        server.shutdown()
        server.server_close()


def test_respuesta_grande_sin_pedir_cierre_de_conexion():
    seen = {}

    def answer(handler):
        seen["connection"] = handler.headers.get("Connection")
        body = json.dumps({"result": "x" * 3_500_000}).encode()
        handler.send_response(200)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    with serving(answer) as config:
        assert len(client.call(config, "backup", {})) == 3_500_000
    # con 'Connection: close' algunos equipos cortan las respuestas grandes
    assert (seen["connection"] or "").lower() != "close"


def test_conexion_cortada_no_se_confunde_con_servicio_parado():
    def answer(handler):
        handler.close_connection = True

    with serving(answer) as config, pytest.raises(client.CommandError) as error:
        client.call(config, "backup", {})
    assert "Se corto la conexion" in str(error.value)
    assert error.value.code == client.NOT_RUNNING


def test_sin_servicio_pide_arrancarlo():
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    with pytest.raises(client.CommandError) as error:
        client.call(Config(data_dir=None, port=port), "projects", {})
    assert error.value.code == client.NOT_RUNNING
    assert "start.bat" in str(error.value)
