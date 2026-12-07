"""La cola de ingesta sobrevive a un reinicio del servicio."""

import json
import time

from secondbrain import documents
from secondbrain.jobs import IngestQueue
from secondbrain.store import SqliteStore


def esperar(queue, project, estados, segundos=60):
    fin = time.time() + segundos
    while time.time() < fin:
        trabajos = queue.list(project)
        if trabajos and all(j["state"] in estados for j in trabajos):
            return trabajos
        time.sleep(0.2)
    raise AssertionError(queue.list(project))


def test_lo_pendiente_se_repite_y_lo_terminado_se_conserva(tmp_path):
    data = tmp_path / "data"
    store = SqliteStore(tmp_path / "x.db")
    store.create_project("app")
    inbox = documents.inbox_dir(data, "app")
    inbox.mkdir(parents=True)
    (inbox / "uno.txt").write_text("El hangar cuatro cierra los lunes.", encoding="utf-8")
    (inbox / "dos.txt").write_text("La llave esta en recepcion.", encoding="utf-8")

    primera = IngestQueue(store, data, None)
    primera.submit("app", str(inbox / "uno.txt"), False)
    assert [j["state"] for j in esperar(primera, "app", {"done"})] == ["done"]
    assert (data / "jobs.json").is_file()

    # el servicio "se cae" con un trabajo a medias y otro en cola
    saved = json.loads((data / "jobs.json").read_text(encoding="utf-8"))
    base = {"project": "app", "ocr": False, "error": "", "at": "", "result": None}
    saved += [{**base, "id": "aaaa0001", "name": "dos.txt", "file": str(inbox / "dos.txt"), "state": "running"},
              {**base, "id": "aaaa0002", "name": "no-existe.txt", "file": str(inbox / "no-existe.txt"),
               "state": "queued"}]
    (data / "jobs.json").write_text(json.dumps(saved), encoding="utf-8")

    segunda = IngestQueue(store, data, None)
    trabajos = {j["name"]: j for j in esperar(segunda, "app", {"done", "error"})}
    assert trabajos["uno.txt"]["state"] == "done"            # lo terminado sigue visible
    assert trabajos["dos.txt"]["state"] == "done"            # lo interrumpido se repitio
    assert trabajos["no-existe.txt"]["state"] == "error"     # si el archivo ya no esta, falla sin romper la cola


def test_un_archivo_de_trabajos_roto_no_impide_arrancar(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "jobs.json").write_text("{esto no es json", encoding="utf-8")
    store = SqliteStore(tmp_path / "x.db")
    assert IngestQueue(store, data, None).list("app") == []
    (data / "jobs.json").write_text(json.dumps([{"id": 1}, "x", 5]), encoding="utf-8")
    assert IngestQueue(store, data, None).list("app") == []
