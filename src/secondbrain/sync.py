"""Sincroniza el codigo de un proyecto con el almacen."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any

from secondbrain import contributions
from secondbrain.extractors.code import ORIGIN
from secondbrain.extractors.notes import ORIGIN as NOTES_ORIGIN
from secondbrain.extractors.notes import extract_notes
from secondbrain.files import check_root
from secondbrain.store import Store
from secondbrain.vault.location import find_vault

TIMEOUT_SECONDS = 1800
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


def _run_extractor(root: str, cache_dir: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        output, log = Path(tmp) / "salida.json", Path(tmp) / "registro.txt"
        with log.open("w", encoding="utf-8") as stream:
            # Desde una carpeta vacia y sin la carpeta actual en las rutas de importacion: un archivo del
            # proyecto analizado (p. ej. `fnmatch.py`) nunca debe poder ejecutarse.
            process = subprocess.run(
                [sys.executable, "-P", "-m", "secondbrain.extractors.code", root, str(cache_dir.resolve()),
                 str(output)],
                cwd=tmp, env=os.environ | {"PYTHONSAFEPATH": "1"}, stdout=stream, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, timeout=TIMEOUT_SECONDS)
        if process.returncode != 0 or not output.is_file():
            tail = log.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise RuntimeError(f"La extraccion fallo (codigo {process.returncode}):\n{tail}")
        return json.loads(output.read_text(encoding="utf-8"))


def _index_notes(store: Store, name: str, root: str) -> dict[str, Any]:
    vault = find_vault(root)
    result = (extract_notes(vault.path, Path(root), store.list_nodes(name, ORIGIN)) if vault
              else {"nodes": [], "edges": [], "pending": [], "files": 0})
    stats = store.replace_extraction(name, NOTES_ORIGIN, result["nodes"], result["edges"], result["pending"])
    return {"files": result["files"], "vault": vault.path.relative_to(root).as_posix() if vault else "",
            **{k: stats[k] for k in ("nodes", "edges", "added", "updated", "removed", "unresolved_links")}}


def reindex_notes(store: Store, name: str) -> dict[str, Any]:
    """Solo las notas: se usa despues de escribir en el vault."""
    root = check_root(store.get_project(name)["root_path"])
    with _locks[name]:
        return _index_notes(store, name, root)


def sync_project(store: Store, name: str, data_dir: Path) -> dict[str, Any]:
    project = store.get_project(name)
    if not project["root_path"]:
        raise ValueError(f"El proyecto '{name}' no tiene root_path: no hay codigo que indexar")
    root = check_root(project["root_path"])
    lock = _locks[name]
    if not lock.acquire(timeout=TIMEOUT_SECONDS):  # espera a la que este en marcha
        raise ValueError(f"Ya hay una sincronizacion de '{name}' en curso")
    try:
        cache_dir = data_dir / "cache" / "extract" / re.sub(r"[^\w.-]", "_", name)
        cache_dir.mkdir(parents=True, exist_ok=True)
        result = _run_extractor(root, cache_dir)
        stats = store.replace_extraction(name, ORIGIN, result["nodes"], result["edges"], result["pending"])
        stats.update({k: result[k] for k in ("files", "excluded_files", "failed_files")})
        stats["notes"] = _index_notes(store, name, root)  # despues del codigo, para enlazarlo
        try:
            stats["aportes"] = contributions.sync(store, name)  # al final: ya existen los nodos que citan
        except (OSError, ValueError) as exc:
            stats["aportes"] = {"error": str(exc)}
        return stats
    finally:
        lock.release()
