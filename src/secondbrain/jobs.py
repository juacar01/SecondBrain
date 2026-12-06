"""Cola de ingesta en segundo plano: un trabajo cada vez (el OCR es pesado) y estado consultable.

Solo vive en memoria: si el servicio se reinicia se pierde la lista, pero los archivos subidos siguen en el inbox
del proyecto y `secondbrain ingest` (sin archivo) los ingiere.
"""

from __future__ import annotations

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

    def submit(self, project: str, file: str, ocr: bool) -> dict[str, Any]:
        job = {"id": uuid.uuid4().hex[:8], "project": project, "name": Path(file).name, "file": file, "ocr": ocr,
               "state": "queued", "result": None, "error": "", "at": datetime.now().isoformat(timespec="seconds")}
        with self._lock:
            self._jobs[job["id"]] = job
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
