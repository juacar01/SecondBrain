"""Sincroniza el codigo de un proyecto con el almacen."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any

from secondbrain.extractors.code import ORIGIN
from secondbrain.files import check_root
from secondbrain.store import Store

TIMEOUT_SECONDS = 1800
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


def _run_extractor(root: str, cache_dir: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        output, log = Path(tmp) / "salida.json", Path(tmp) / "registro.txt"
        with log.open("w", encoding="utf-8") as stream:
            process = subprocess.run(
                [sys.executable, "-m", "secondbrain.extractors.code", root, str(cache_dir), str(output)],
                stdout=stream, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=TIMEOUT_SECONDS)
        if process.returncode != 0 or not output.is_file():
            tail = log.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise RuntimeError(f"La extraccion fallo (codigo {process.returncode}):\n{tail}")
        return json.loads(output.read_text(encoding="utf-8"))


def sync_project(store: Store, name: str, data_dir: Path) -> dict[str, Any]:
    project = store.get_project(name)
    if not project["root_path"]:
        raise ValueError(f"El proyecto '{name}' no tiene root_path: no hay codigo que indexar")
    root = check_root(project["root_path"])
    lock = _locks[name]
    if not lock.acquire(blocking=False):
        raise ValueError(f"Ya hay una sincronizacion de '{name}' en curso")
    try:
        cache_dir = data_dir / "cache" / "extract" / re.sub(r"[^\w.-]", "_", name)
        cache_dir.mkdir(parents=True, exist_ok=True)
        result = _run_extractor(root, cache_dir)
        stats = store.replace_extraction(name, ORIGIN, result["nodes"], result["edges"], result["pending"])
        stats.update({k: result[k] for k in ("files", "excluded_files", "failed_files")})
        return stats
    finally:
        lock.release()
