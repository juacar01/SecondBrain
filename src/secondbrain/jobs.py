"""Cola de ingesta en segundo plano: un trabajo cada vez (el OCR es pesado) y estado consultable.

La lista se guarda en `<datos>/jobs.json`: si el servicio se reinicia, los trabajos que estaban en cola o a medias
vuelven a ejecutarse y los terminados siguen visibles. Si el archivo ya no existe, el trabajo acaba en error.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from secondbrain import documents
from secondbrain.semantic import SemanticIndex
from secondbrain.store import Store

KEEP = 100  # trabajos terminados que se recuerdan


class IngestQueue:
    def __init__(self, store: Store, data_dir: Path, semantic: SemanticIndex | None) -> None:
        self.store, self.data_dir, self.semantic = store, data_dir, semantic
        self._jobs: dict[str, dict[str, Any]] = {}
        self._queue: queue.Queue[str] = queue.Queue()
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._path = data_dir / "jobs.json"
        self._restore()

    def _restore(self) -> None:
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return  # sin archivo o ilegible: se empieza vacio
        pending = []
        for job in saved if isinstance(saved, list) else []:
            if not isinstance(job, dict) or not {"id", "project", "name", "file", "ocr", "state"} <= job.keys():
                continue
            job.setdefault("result", None), job.setdefault("error", ""), job.setdefault("at", "")
            if job["state"] in ("queued", "running"):  # lo interrumpido se repite
                job["state"] = "queued"
                pending.append(job["id"])
            self._jobs[job["id"]] = job
        for job_id in pending:
            self._queue.put(job_id)
        if pending:
            self._worker = threading.Thread(target=self._run, daemon=True, name="ingest-queue")
            self._worker.start()

    def _save(self) -> None:
        """Llamar con el cerrojo tomado. Escritura atomica; un fallo de disco no debe romper la cola."""
        keep = [{k: j[k] for k in ("id", "project", "name", "file", "ocr", "state", "error", "at")}
                | {"result": {"warnings": (j["result"] or {}).get("warnings", []),
                              "sections": (j["result"] or {}).get("sections")} if j["result"] else None}
                for j in self._jobs.values()]
        try:
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            pass

    def submit(self, project: str, file: str, ocr: bool) -> dict[str, Any]:
        job = {"id": uuid.uuid4().hex[:8], "project": project, "name": Path(file).name, "file": file, "ocr": ocr,
               "state": "queued", "result": None, "error": "", "at": datetime.now().isoformat(timespec="seconds")}
        with self._lock:
            self._jobs[job["id"]] = job
            self._save()
            done = [i for i, j in self._jobs.items() if j["state"] in ("done", "error")]
            for old in done[:-KEEP]:
                del self._jobs[old]
            if self._worker is None:
                self._worker = threading.Thread(target=self._run, daemon=True, name="ingest-queue")
                self._worker.start()
        self._queue.put(job["id"])
        return self._public(job)

    def list(self, project: str) -> list[dict[str, Any]]:
        with self._lock:
            return [self._public(j) for j in self._jobs.values() if j["project"] == project]

    @staticmethod
    def _public(job: dict[str, Any]) -> dict[str, Any]:
        return {k: job[k] for k in ("id", "project", "name", "ocr", "state", "error", "at")} | {
            "warnings": (job["result"] or {}).get("warnings", []), "sections": (job["result"] or {}).get("sections")}

    def _run(self) -> None:
        while True:
            job_id = self._queue.get()  # hilo daemon: espera sin caducar, asi no puede perder un trabajo
            with self._lock:
                job = self._jobs.get(job_id)
                if job:
                    job["state"] = "running"
                    self._save()
            if not job:
                continue
            try:
                result = documents.ingest(self.store, self.data_dir, job["project"], job["file"], job["ocr"])
                if self.semantic:
                    self.semantic.schedule(job["project"])
                state, error = "done", ""
            except Exception as exc:  # el hilo no debe morir por un archivo malo
                result, state, error = None, "error", str(exc)[:500]
            with self._lock:
                job.update(state=state, result=result, error=error)
                self._save()
