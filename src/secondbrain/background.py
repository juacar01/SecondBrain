"""Sincronizaciones encargadas (hooks de git y vigilante): responden al momento y se agrupan."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from secondbrain import ops
from secondbrain.semantic import SemanticIndex
from secondbrain.store import Store


def _key(project: str) -> str:
    return f"auto:{project}"  # en `meta`, que no entra en las copias


def last(store: Store, project: str) -> dict[str, Any] | None:
    raw = store.get_meta(_key(project))
    return json.loads(raw) if raw else None


class Syncer:
    """Un hilo por proyecto con trabajo. Lo que llega mientras sincroniza se junta en una sola repeticion."""

    def __init__(self, store: Store, data_dir: Path, semantic: SemanticIndex | None) -> None:
        self.store, self.data_dir, self.semantic = store, data_dir, semantic
        self._lock = threading.Lock()
        self._running: dict[str, bool] = {}  # proyecto -> hay que repetir

    def running(self, project: str) -> bool:
        with self._lock:
            return project in self._running

    def request(self, project: str) -> None:
        with self._lock:
            if project in self._running:
                self._running[project] = True
                return
            self._running[project] = False
        threading.Thread(target=self._work, args=(project,), daemon=True, name=f"sync-{project}").start()

    def _work(self, project: str) -> None:
        while True:
            self._run(project)
            with self._lock:
                if not self._running[project]:
                    del self._running[project]
                    return
                self._running[project] = False

    def _run(self, project: str) -> None:
        try:
            stats = ops.sync(self.store, project, self.data_dir, self.semantic)
            error = (stats.get("aportes") or {}).get("error", "")
            result = {"ok": not error, "error": error, "files": stats["files"]}
        except Exception as exc:  # los hooks no muestran nada: el fallo tiene que quedar a la vista
            result = {"ok": False, "error": str(exc)[:500]}
        try:
            self.store.set_meta(_key(project), json.dumps(
                result | {"at": datetime.now().isoformat(timespec="seconds")}))
        except Exception as exc:  # el servicio se esta cerrando
            print(f"No se pudo anotar la sincronizacion de '{project}': {exc}", flush=True)
        if result["error"]:
            print(f"Sincronizacion automatica de '{project}': {result['error']}", flush=True)
