"""Relaciones entre proyectos (de proyecto a proyecto, no de nodo a nodo).

Se guardan en `meta` (clave `project_links`), que tienen los dos almacenes: no cambian el esquema. Cada una
lleva quien la creo (`origin`) y una nota. Entran en la copia de seguridad cuando sus dos proyectos van en ella.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from secondbrain.store.base import Store

KEY = "project_links"
_LOCK = threading.Lock()


def _load(store: Store) -> list[dict[str, str]]:
    raw = store.get_meta(KEY)
    return json.loads(raw) if raw else []


def _save(store: Store, links: list[dict[str, str]]) -> None:
    store.set_meta(KEY, json.dumps(sorted(links, key=lambda x: (x["source"], x["target"], x["relation"])),
                                   ensure_ascii=False))


def list_links(store: Store, project: str = "") -> list[dict[str, str]]:
    """Todas las relaciones, o las que tocan a `project` (con `direction` desde su punto de vista)."""
    links = _load(store)
    if not project:
        return links
    store.get_project(project)
    return [{**x, "direction": "out" if x["source"] == project else "in"}
            for x in links if project in (x["source"], x["target"])]


def link(store: Store, source: str, target: str, relation: str = "relacionado_con", note: str = "",
         origin: str = "user") -> dict[str, str]:
    relation = relation.strip()
    if not relation:
        raise ValueError("La relacion no puede estar vacia")
    if source == target:
        raise ValueError("Un proyecto no se relaciona consigo mismo")
    store.get_project(source)
    store.get_project(target)
    item = {"source": source, "target": target, "relation": relation, "note": note.strip()[:500], "origin": origin}
    with _LOCK:
        links = [x for x in _load(store) if (x["source"], x["target"], x["relation"]) != (source, target, relation)]
        _save(store, [*links, item])
    return item


def unlink(store: Store, source: str, target: str, relation: str = "") -> dict[str, Any]:
    """Quita la relacion (o todas las de ese par si no se indica cual)."""
    with _LOCK:
        links = _load(store)
        keep = [x for x in links if not (x["source"] == source and x["target"] == target
                                         and (not relation or x["relation"] == relation))]
        _save(store, keep)
    return {"removed": len(links) - len(keep)}


def forget_project(store: Store, name: str) -> int:
    """Al borrar un proyecto desaparecen sus relaciones."""
    with _LOCK:
        links = _load(store)
        keep = [x for x in links if name not in (x["source"], x["target"])]
        if len(keep) != len(links):
            _save(store, keep)
        return len(links) - len(keep)


def restore(store: Store, items: list[dict[str, str]]) -> int:
    """Aplica las de una copia; ignora las que apuntan a un proyecto que no existe aqui."""
    count = 0
    for item in items:
        try:
            link(store, item["source"], item["target"], item["relation"], item.get("note", ""),
                 item.get("origin", "user"))
            count += 1
        except (ValueError, KeyError):
            continue
    return count
