"""Subida desde la web y cola de ingesta en segundo plano, contra el servicio real."""

import base64
import http.client
import json
import time

import pytest

from secondbrain import documents
from test_documents import make_docx, make_scan
from test_service import Server


@pytest.fixture
def service(tmp_path):
    instance = Server(tmp_path)
    instance.start()
    root = tmp_path / "app"
    root.mkdir()
    post(instance, "init", {"cwd": str(root)})
    yield instance
    instance.stop()


def post(service, name, body, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", service.port, timeout=120)
    connection.request("POST", "/api/" + name, json.dumps(body), {"Content-Type": "application/json"} | (headers or {}))
    response = connection.getresponse()
    raw = response.read()
    connection.close()
    try:
        return response.status, json.loads(raw)
    except ValueError:
        return response.status, raw


def upload(service, path, name=None, ocr=False):
    data = base64.b64encode(path.read_bytes()).decode("ascii") if hasattr(path, "read_bytes") else path
    return post(service, "upload", {"project": "app", "name": name if name is not None else path.name, "data": data, "ocr": ocr})


def wait_for(service, state, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        jobs = post(service, "jobs", {"project": "app"})[1]["result"]
        if jobs and all(j["state"] in ("done", "error") for j in jobs):
            return jobs
        time.sleep(0.3)
    raise AssertionError("la cola no termino")


def test_subida_se_ingiere_en_segundo_plano(service, tmp_path):
    make_docx(tmp_path / "contrato.docx")
    status, body = upload(service, tmp_path / "contrato.docx")
    assert status == 200 and body["result"]["state"] in ("queued", "running", "done")  # responde sin esperar
    jobs = wait_for(service, "done")
    assert [j["state"] for j in jobs] == ["done"] and jobs[0]["sections"] >= 1
    found = post(service, "query", {"project": "app", "query": "fianza"})[1]["result"]["results"]
    assert any(r["file_path"] == "contrato.docx" for r in found)
    listed = post(service, "documents", {"project": "app"})[1]["result"]
    assert [d["name"] for d in listed] == ["contrato.docx"]
    assert (service.home / "data" / "inbox" / "app" / "contrato.docx").is_file()


def test_los_trabajos_se_hacen_de_uno_en_uno_y_los_fallos_se_ven(service, tmp_path):
    make_docx(tmp_path / "a.docx")
    (tmp_path / "roto.pdf").write_bytes(b"esto no es un pdf")
    assert upload(service, tmp_path / "a.docx")[0] == 200
    assert upload(service, tmp_path / "roto.pdf")[0] == 200
    jobs = {j["name"]: j for j in wait_for(service, "done")}
    assert jobs["a.docx"]["state"] == "done"
    assert jobs["roto.pdf"]["state"] == "error" and "convertir" in jobs["roto.pdf"]["error"]


def test_ocr_desde_la_subida(service, tmp_path):
    make_scan(tmp_path / "factura.png")
    assert upload(service, tmp_path / "factura.png")[0] == 400  # una imagen sin OCR se rechaza al subirla
    assert upload(service, tmp_path / "factura.png", ocr=True)[0] == 200
    assert wait_for(service, "done")[0]["state"] == "done"
    found = post(service, "query", {"project": "app", "query": "4821"})[1]["result"]["results"]
    assert found and "OCR" in found[0]["doc"]


@pytest.mark.parametrize("name", ["malware.exe", "sin_extension", "clave.txt", ".docx", ""])
def test_rechaza_nombres_y_tipos_no_admitidos(service, name):
    status, body = upload(service, base64.b64encode(b"x").decode(), name)
    assert status == 400 and "error" in body


def test_rechaza_base64_invalido_y_proyecto_inexistente(service):
    assert upload(service, "###no-es-base64###", "a.txt")[0] == 400
    status, _ = post(service, "upload", {"project": "no-existe", "name": "a.txt", "data": "eA=="})
    assert status == 400


def test_nombre_con_rutas_se_queda_en_el_inbox(service, tmp_path):
    bs = chr(92)
    for name in ("../../evil.txt", f"..{bs}..{bs}evil2.txt", f"C:{bs}Windows{bs}evil3.txt"):
        assert upload(service, base64.b64encode(b"hola").decode(), name)[0] == 200
    wait_for(service, "done")
    inbox = service.home / "data" / "inbox" / "app"
    assert sorted(p.name for p in inbox.iterdir()) == ["evil.txt", "evil2.txt", "evil3.txt"]
    assert not (tmp_path / "evil.txt").exists() and not (service.home / "evil.txt").exists()


def test_mismo_nombre_con_otro_contenido_no_pisa(tmp_path):
    first = documents.save_upload(tmp_path, "p", "nota.txt", b"uno", False)
    same = documents.save_upload(tmp_path, "p", "nota.txt", b"uno", False)
    other = documents.save_upload(tmp_path, "p", "nota.txt", b"dos", False)
    assert first == same and other != first
    assert first.read_bytes() == b"uno" and other.read_bytes() == b"dos"
    with pytest.raises(ValueError, match="supera"):
        documents.save_upload(tmp_path, "p", "grande.txt", b"x" * 50_000_001, False)


@pytest.mark.parametrize("header", [{"Origin": "http://pagina-ajena.example"}, {"Host": "pagina-ajena.example"}])
def test_rechaza_origen_ajeno(service, header):
    for name in ("upload", "jobs"):
        status, _ = post(service, name, {"project": "app", "name": "a.txt", "data": "eA=="}, header)
        assert 400 <= status < 500
