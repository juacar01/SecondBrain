"""Interfaz web: archivos estaticos, rutas de lectura y su seguridad. Contra el servicio real."""

import http.client
import json

import pytest

from test_service import Server


@pytest.fixture
def service(tmp_path):
    instance = Server(tmp_path)
    instance.start()
    yield instance
    instance.stop()


def request(service, method, path, body=None, headers=None):
    # http.client mantiene la conexion: no pide 'Connection: close', que en algunos equipos se corta
    connection = http.client.HTTPConnection("127.0.0.1", service.port, timeout=30)
    try:
        send = {"Content-Type": "application/json"} | (headers or {}) if method == "POST" else (headers or {})
        connection.request(method, path, json.dumps(body or {}) if method == "POST" else None, send)
        response = connection.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
    finally:
        connection.close()


def api(service, name, body=None, **kwargs):
    status, _, data = request(service, "POST", "/api/" + name, body, **kwargs)
    return status, json.loads(data)


def ok(service, name, body=None):
    status, data = api(service, name, body)
    assert status == 200, data
    return data["result"]


@pytest.fixture
def project(service, tmp_path):
    root = tmp_path / "Mi App"
    (root / "src").mkdir(parents=True)
    # un nodo central del que dependen 300 funciones: la web nunca debe recibirlas todas
    lines = ["def central():\n    return 1\n"]
    lines += [f"def usa_{i}():\n    return central()\n" for i in range(300)]
    (root / "src" / "mod.py").write_text("\n".join(lines), encoding="utf-8")
    ok(service, "init", {"cwd": str(root), "vault": True})
    ok(service, "sync", {"project": "Mi App"})
    return "Mi App", root


def test_sirve_la_pagina_con_politica_de_seguridad(service):
    status, headers, body = request(service, "GET", "/")
    assert status == 200 and headers["content-type"].startswith("text/html")
    assert b"/static/app.js" in body
    policy = headers["content-security-policy"]
    assert "default-src 'self'" in policy and "unsafe" not in policy and "frame-ancestors 'none'" in policy
    assert headers["x-content-type-options"] == "nosniff"
    for path, kind in (("/static/app.js", "javascript"), ("/static/app.css", "css")):
        status, headers, _ = request(service, "GET", path)
        assert status == 200 and kind in headers["content-type"]


def test_no_sirve_otros_archivos(service):
    for path in ("/static/", "/static/../app.py", "/static/index.html", "/web.py", "/static/%2e%2e/web.py"):
        assert request(service, "GET", path)[0] == 404


def test_funciona_con_localhost(service):
    # quien abre http://localhost:puerto tambien debe poder usar la web
    host = {"Host": f"localhost:{service.port}"}
    assert request(service, "GET", "/", headers=host)[0] == 200
    assert api(service, "projects", headers=host)[0] == 200


def test_la_pagina_no_inserta_html(service):
    # todo el texto de terceros se pinta con textContent
    _, _, js = request(service, "GET", "/static/app.js")
    text = js.decode("utf-8")
    for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert forbidden not in text


def test_la_vecindad_esta_acotada(service, project):
    name, _ = project
    top = ok(service, "top", {"project": name})
    assert top["nodes"][0]["name"] == "central"
    started = ok(service, "graph", {"project": name, "node": "central", "limit": 5000, "depth": 9})
    assert started["start"].endswith("central")
    assert len(started["nodes"]) <= 122 and started["truncated"] is True
    ids = {n["id"] for n in started["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in started["edges"])
    assert started["nodes"][0]["distance"] == 0


def test_graph_con_nombre_ambiguo_o_inexistente(service, project):
    name, _ = project
    status, data = api(service, "graph", {"project": name, "node": "no_existe"})
    assert status == 400 and "No encuentro" in data["error"]
    status, data = api(service, "graph", {"project": name, "node": "usa_"})
    assert status == 409 and data["candidates"]


def test_notas_y_backlog_son_de_lectura(service, project):
    name, root = project
    vault = next((root / ".SecondBrain").glob("*-vault"))
    (vault / "Decisiones").mkdir(exist_ok=True)
    (vault / "Decisiones" / "uno.md").write_text("# <img src=x onerror=alert(1)>\ntexto", encoding="utf-8")
    (vault / ".obsidian" / "oculto.md").parent.mkdir(exist_ok=True)
    (vault / ".obsidian" / "oculto.md").write_text("no", encoding="utf-8")
    listed = ok(service, "notes", {"project": name})["notes"]
    assert "Decisiones/uno.md" in listed and not any(p.startswith(".") for p in listed)
    note = ok(service, "note", {"project": name, "note": "Decisiones/uno.md"})
    assert "texto" in note["content"]  # el contenido se devuelve tal cual; la pagina lo pinta como texto
    for bad in ("../fuera.md", ".obsidian/oculto.md", "/etc/passwd"):
        assert api(service, "note", {"project": name, "note": bad})[0] == 400
    assert ok(service, "backlog", {"project": name}) == []


def test_sin_vault_notas_y_backlog_avisan(service, tmp_path):
    root = tmp_path / "sin vault"
    root.mkdir()
    (root / "a.py").write_text("def a():\n    pass\n", encoding="utf-8")
    ok(service, "init", {"cwd": str(root)})
    assert api(service, "notes", {"project": "sin vault"})[0] == 400
    assert api(service, "backlog", {"project": "sin vault"})[0] == 400


def test_estado_de_sincronizacion_desde_la_web(service, project):
    name, _ = project
    entry = next(p for p in ok(service, "projects") if p["name"] == name)
    assert entry["syncing"] is False and entry["nodes"] > 300
    assert ok(service, "sync", {"project": name, "background": True})["queued"] is True


@pytest.mark.parametrize("header", [{"Origin": "http://pagina-ajena.example"}, {"Host": "pagina-ajena.example"}])
def test_las_rutas_nuevas_rechazan_origen_ajeno(service, header):
    for name in ("graph", "top", "notes", "note", "backlog"):
        status, _, _ = request(service, "POST", "/api/" + name, {"project": "x"}, header)
        assert 400 <= status < 500
    assert request(service, "GET", "/", headers=header)[0] >= 400
