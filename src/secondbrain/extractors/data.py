"""Archivos JSON de datos (presets, looks, manifiestos...): un nodo por archivo.

graphify solo entiende algunos JSON de configuracion; del resto no saca nada.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

MAX_DOC_CHARS = 1500
MAX_VALUE_CHARS = 200
# Valores que no se guardan aunque el archivo se indexe.
SECRET_KEY_RE = re.compile(r"key|secret|token|passw|clave|credential|licen|signature|firma", re.IGNORECASE)
# Nombres que se repiten en cada carpeta: sin "name" propio se anteponen la carpeta.
GENERIC_STEMS = {"manifest", "effect", "preset", "look", "pieza", "index", "config", "data"}


def _values(data: Any, prefix: str = "") -> Iterator[tuple[str, str]]:
    """Pares (ruta de la clave, valor) sin las claves que parecen secretas."""
    if isinstance(data, dict):
        for key, value in data.items():
            if not SECRET_KEY_RE.search(str(key)):
                yield from _values(value, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(data, list):
        for item in data:
            yield from _values(item, prefix)
    elif data is not None:
        text = str(data)
        # cadenas largas sin espacios: datos codificados o claves, no sirven para buscar
        if len(text) <= MAX_VALUE_CHARS or " " in text:
            yield prefix, text[:MAX_VALUE_CHARS]


def _node(relative: str, data: Any, values: list[tuple[str, str]]) -> dict[str, Any]:
    path = PurePosixPath(relative)
    name = data.get("name") or data.get("id") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name.strip():
        name = f"{path.parent.name}/{path.name}" if path.stem in GENERIC_STEMS and path.parent.name else path.stem
    first = ("name", "id", "description", "category", "type")
    ordered = sorted(values, key=lambda v: first.index(v[0]) if v[0] in first else len(first))
    return {"id": f"data:{relative}", "name": name.strip()[:200], "kind": "data",
            "qualname": f"{relative}::{name.strip()[:200]}", "source_type": "data", "file_path": relative,
            "start_line": 1, "end_line": 0, "signature": path.name,
            "doc": "; ".join(f"{key}: {value}" for key, value in ordered)[:MAX_DOC_CHARS]}


def extract_data(root: Path, files: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, str]], int]:
    """Devuelve nodos, relaciones y numero de archivos que no se pudieron leer."""
    nodes: list[dict[str, Any]] = []
    references: dict[str, list[str]] = {}
    # "shadow/nude" -> archivos cuya carpeta o ruta sin extension termina asi
    targets: dict[str, set[str]] = defaultdict(set)
    failed = 0
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError, RecursionError):
            failed += 1
            continue
        values = list(_values(data))
        node = _node(relative, data, values)
        nodes.append(node)
        references[node["id"]] = [value for _, value in values if "/" in value]
        pure = PurePosixPath(relative)
        keys = [pure.with_suffix("").parts]
        if pure.stem in GENERIC_STEMS:
            keys.append(pure.parent.parts)
        for parts in keys:
            for size in range(2, len(parts) + 1):
                targets["/".join(parts[-size:])].add(node["id"])

    edges = {}
    for source, values in references.items():
        for value in values:
            found = targets.get(value.removesuffix(".json"), set())
            if len(found) == 1 and (target := next(iter(found))) != source:  # solo si no hay ambiguedad
                edges[(source, target)] = {"source": source, "target": target,
                                           "relation": "references", "confidence": "INFERRED"}
    return nodes, list(edges.values()), failed
