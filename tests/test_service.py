"""Servidor real por HTTP: criterio de la fase 1."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest
from fastmcp import Client


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, home):
        self.home, self.port = home, _free_port()
        (home / "secondbrain.local.json").write_text(
            json.dumps({"data_dir": "data", "port": self.port}), encoding="utf-8")
        self.url = f"http://127.0.0.1:{self.port}"
        self.process = None

    def start(self):
        env = os.environ | {"SECONDBRAIN_HOME": str(self.home)}
        self.process = subprocess.Popen(
            [sys.executable, "-c", "from secondbrain.cli import main; main(['serve'])"], env=env)
        for _ in range(150):
            try:
                urllib.request.urlopen(self.url + "/health", timeout=1)
                return
            except OSError:
                assert self.process.poll() is None, "el servidor termino al arrancar"
                time.sleep(0.1)
        raise AssertionError("el servidor no respondio")

    def stop(self):
        self.process.terminate()
        self.process.wait(timeout=10)


@pytest.fixture
def server(tmp_path):
    instance = Server(tmp_path)
    instance.start()
    yield instance
    instance.stop()


async def _writer(url, author, count):
    async with Client(url + "/mcp") as client:
        for i in range(count):
            await client.call_tool("upsert_nodes", {
                "project": "demo", "author": author,
                "nodes": [{"id": f"{author}{i}", "name": f"nodo {author} {i}"}]})
        await client.call_tool("upsert_edges", {
            "project": "demo", "author": author,
            "edges": [{"source": f"{author}0", "target": f"{author}1", "relation": "usa",
                       "confidence": "EXTRACTED"}]})


async def _scenario(url):
    async with Client(url + "/mcp") as client:
        await client.call_tool("create_project", {"name": "demo"})
    await asyncio.gather(_writer(url, "uno", 25), _writer(url, "dos", 25))


async def _read(url):
    async with Client(url + "/mcp") as client:
        projects = (await client.call_tool("list_projects", {})).data
        near = (await client.call_tool("get_neighbors", {"project": "demo", "node_id": "uno0"})).data
        found = (await client.call_tool("search", {"query": "nodo dos 7"})).data
    return projects, near, found


def test_dos_clientes_a_la_vez_y_datos_tras_reiniciar(server):
    asyncio.run(_scenario(server.url))
    server.stop()
    server.start()
    projects, near, found = asyncio.run(_read(server.url))
    assert (projects[0]["nodes"], projects[0]["edges"]) == (50, 2)
    assert near["edges"][0]["confidence"] == "INFERRED"  # una IA no puede declarar EXTRACTED
    assert any(r["id"] == "dos7" for r in found)


async def _sync_con_otro_cliente(url, root):
    async with Client(url + "/mcp") as one, Client(url + "/mcp") as two:
        await one.call_tool("create_project", {"name": "codigo", "root_path": root})
        syncing = asyncio.create_task(one.call_tool("sync_project", {"name": "codigo"}))
        await asyncio.sleep(0.5)
        started = time.monotonic()
        await two.call_tool("list_projects", {})
        answered, still_syncing = time.monotonic() - started, not syncing.done()
        return (await syncing).data, answered, still_syncing


def test_sincroniza_por_mcp_sin_bloquear_a_otros(server, tmp_path):
    root = tmp_path / "codigo"
    root.mkdir()
    for i in range(200):  # suficientes para que la sincronizacion siga en curso
        (root / f"m{i}.py").write_text(f"def f{i}():\n    return {i}\n", encoding="utf-8")
    stats, answered, still_syncing = asyncio.run(_sync_con_otro_cliente(server.url, str(root)))
    assert stats["files"] == 200 and stats["nodes"] == 400
    assert still_syncing and answered < 2


@pytest.mark.parametrize("header", [{"Origin": "http://pagina-ajena.example"}, {"Host": "pagina-ajena.example"}])
def test_rechaza_origen_o_host_ajenos(server, header):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}).encode()
    base = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    ok = urllib.request.urlopen(urllib.request.Request(server.url + "/mcp", body, base), timeout=10)
    assert ok.status == 200
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(urllib.request.Request(server.url + "/mcp", body, base | header), timeout=10)
    assert 400 <= error.value.code < 500
