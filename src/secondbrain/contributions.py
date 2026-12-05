"""`.SecondBrain/aportes.jsonl`: lo que las IA anaden al grafo, en texto y junto al proyecto.

El archivo manda. Regla que evita perder datos: nunca se exporta desde una base que no haya
leido antes el archivo.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from secondbrain.files import check_root
from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store import Store
from secondbrain.vault import writer
from secondbrain.vault.location import HOME_DIR

FILE_NAME = "aportes.jsonl"
FORMAT, ID_SCHEME = 1, 1
_locks: dict[str, threading.RLock] = defaultdict(threading.RLock)


def _path(store: Store, project: str) -> Path | None:
    root_path = store.get_project(project)["root_path"]
    if not root_path:
        return None
    try:
        root = Path(check_root(root_path))
    except ValueError:
        return None  # la carpeta ya no esta
    path = root / HOME_DIR / FILE_NAME
    if not path.resolve().is_relative_to(root):
        raise ValueError(f"{HOME_DIR} apunta fuera del proyecto")
    return path


def _key(project: str) -> str:
    return f"aportes:{project}"


def _state(store: Store, project: str) -> dict[str, Any]:
    return json.loads(store.get_meta(_key(project)) or "{}")


def _save_state(store: Store, project: str, digest: str | None, dirty: bool = False) -> None:
    store.set_meta(_key(project), json.dumps({"hash": digest, "dirty": dirty}))


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _origin(value: Any) -> str:
    if value == "ai" or (isinstance(value, str) and value.startswith("ai:")):
        return value
    raise ValueError("origin no valido")


def _parse(raw: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Todo o nada: una linea ilegible (p. ej. marcas de conflicto de Git) detiene la lectura."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    bad: list[int] = []
    for number, line in enumerate(raw.decode("utf-8-sig", errors="replace").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            kind = record.pop("type")
            if kind == "header":
                if record["format"] != FORMAT or record["ids"] != ID_SCHEME:
                    raise ValueError("version no admitida")
            elif kind == "node":
                origin = _origin(record.pop("origin"))
                node = NodeIn(**record)
                nodes.append(node.model_dump() | {"id": node.resolved_id(), "origin": origin})
            elif kind == "edge":
                origin = _origin(record.pop("origin"))
                edges.append(EdgeIn(**record).model_dump() | {"origin": origin})
            else:
                raise ValueError("tipo desconocido")
        except (ValueError, KeyError, TypeError, AttributeError):
            bad.append(number)
    if bad:
        raise ValueError(f"{HOME_DIR}/{FILE_NAME} tiene lineas que no se entienden: {bad[:10]}. "
                         "No se ha cambiado nada; corrige el archivo (¿conflicto de Git?)")
    return nodes, edges


def _serialize(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    records = [{"type": "header", "format": FORMAT, "ids": ID_SCHEME},
               *({"type": "node", **n} for n in sorted(nodes, key=lambda n: n["id"])),
               *({"type": "edge", **e}
                 for e in sorted(edges, key=lambda e: (e["source"], e["target"], e["relation"], e["origin"])))]
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in records)


def _absorb(store: Store, project: str, path: Path) -> dict[str, Any]:
    """Si el archivo cambio fuera (o la base es nueva), lo carga en la base."""
    state = _state(store, project)
    if not path.is_file():
        return {"warning": f"Faltaba {FILE_NAME}: se vuelve a crear desde la base"} if state.get("hash") else {}
    raw = path.read_bytes()
    if _hash(raw) == state.get("hash"):
        return {}
    nodes, edges = _parse(raw)
    # Solo se borra si ya conociamos el archivo y no quedaba nada sin guardar en el.
    delete_missing = bool(state.get("hash")) and not state.get("dirty")
    stats = store.apply_contributions(project, nodes, edges, delete_missing)
    _save_state(store, project, _hash(raw))
    if state.get("dirty"):
        stats["warning"] = f"{FILE_NAME} cambio con aportes sin guardar: se han unido sin borrar nada"
    return stats


def _export(store: Store, project: str, path: Path) -> bool:
    nodes, edges = store.contributions(project)
    previous = path.read_bytes() if path.is_file() else None
    if previous is None and not nodes and not edges and not _state(store, project).get("hash"):
        return False
    text = _serialize(nodes, edges)
    if previous is None or previous.decode("utf-8-sig", errors="replace").replace("\r\n", "\n") != text:
        writer.write(path, text, previous)
    _save_state(store, project, _hash(path.read_bytes()))
    return True


def _try_export(store: Store, project: str, path: Path) -> str:
    try:
        _export(store, project, path)
        return ""
    except (OSError, ValueError) as exc:
        _save_state(store, project, _state(store, project).get("hash"), dirty=True)
        return f"Guardado en la base, pero no en {FILE_NAME}: {exc}"


def sync(store: Store, project: str) -> dict[str, Any]:
    with _locks[project]:
        path = _path(store, project)
        if path is None:
            return {}
        stats = _absorb(store, project, path)
        if warning := _try_export(store, project, path):
            stats["warning"] = warning
        return stats


def write(store: Store, project: str, action: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Envuelve una escritura de la IA: leer el archivo, escribir en la base, exportar."""
    with _locks[project]:
        path = _path(store, project)
        if path is None:
            return action() | {"note": "El proyecto no tiene carpeta: esto solo queda en la base de datos"}
        absorbed = _absorb(store, project, path)
        result = action()
        if warning := _try_export(store, project, path) or absorbed.get("warning", ""):
            result["warning"] = warning
        return result


def saved_in_file(store: Store, project: str) -> bool:
    """Verdadero si todo lo aportado esta en el archivo del proyecto."""
    path = _path(store, project)
    state = _state(store, project)
    return bool(path and path.is_file() and not state.get("dirty") and _hash(path.read_bytes()) == state.get("hash"))
