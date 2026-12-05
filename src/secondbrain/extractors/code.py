"""Adaptador de graphify: carpeta de un proyecto -> nodos, relaciones y enlaces sin resolver.

Se ejecuta en un proceso aparte (ver `sync.py`): graphify guarda estado por proyecto
y usa un grupo de procesos que no conviene dentro del servidor.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from secondbrain.extractors.data import extract_data
from secondbrain.files import SENSITIVE_RE
from secondbrain.vault.location import HOME_DIR, find_vault

ORIGIN = "extractor:graphify"
MAX_FILE_BYTES = 2_000_000
MAX_SYMBOL_LINES = 150

# Copias, dependencias y archivos de bloqueo que solo meten ruido en el grafo.
NOISE_RE = re.compile(r"(^|/)(\.claude|worktrees|vendor|third_party|graphify-out)(/|$)"
                      r"|(^|/)package-lock\.json$|\.lock\.json$", re.IGNORECASE)
# JSON que graphify si entiende (dependencias, extends); el resto son datos.
CONFIG_JSON_RE = re.compile(r"(^|/)(package|tsconfig[^/]*|jsconfig)\.json$", re.IGNORECASE)


def is_excluded(relative: str) -> bool:
    return bool(SENSITIVE_RE.search(relative) or NOISE_RE.search(relative))


def _line(location: Any) -> int:
    match = re.match(r"L(\d+)", str(location or ""))
    return int(match.group(1)) if match else 0


def _inside(source_file: Any) -> str:
    """Ruta relativa con `/`; vacia si apunta fuera del proyecto (el almacen la rechazaria)."""
    path = str(source_file or "").replace("\\", "/")
    outside = path.startswith("/") or re.match(r"[A-Za-z]:", path) or ".." in path.split("/")
    return "" if outside else path


def _kind(node: dict[str, Any], file_name: str) -> str:
    label = str(node.get("label") or "")
    if node.get("node_kind"):
        return str(node["node_kind"])
    if file_name and label == file_name:
        return "file"
    if node.get("file_type") == "document":
        return "section"
    if node.get("file_type") in ("rationale", "concept", "doc_ref"):
        return str(node["file_type"])
    if not file_name:
        return "external"
    if label.endswith("()"):
        return "method" if label.startswith(".") else "function"
    return "symbol"


def _end_lines(nodes: list[dict[str, Any]], children: dict[str, set[str]]) -> None:
    """graphify solo da la linea inicial: el final se estima con el siguiente simbolo que no sea hijo."""
    by_file: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        if node["file_path"] and node["start_line"] and node["kind"] != "file":
            by_file[node["file_path"]].append(node)
    for items in by_file.values():
        items.sort(key=lambda n: n["start_line"])
        for index, node in enumerate(items):
            limit = node["start_line"] + MAX_SYMBOL_LINES - 1
            for following in items[index + 1:]:
                if following["start_line"] > node["start_line"] and following["id"] not in children[node["id"]]:
                    limit = min(limit, following["start_line"] - 1)
                    break
            node["end_line"] = limit


def convert(raw: dict[str, Any]) -> dict[str, Any]:
    """Traduce la salida de graphify al esquema de SecondBrain."""
    nodes: dict[str, dict[str, Any]] = {}
    for item in raw.get("nodes", []):
        path = _inside(item.get("source_file"))
        file_name = path.rsplit("/", 1)[-1]
        label = str(item.get("label") or "")
        # graphify puede dar elementos sin nombre (visto en C++): uno raro no debe tumbar la sincronizacion
        name = label.removeprefix(".").removesuffix("()") or label or str(item["id"])
        nodes[item["id"]] = {
            "id": item["id"], "name": name, "kind": _kind(item, file_name),
            "qualname": f"{path}::{name}" if path else name,
            "source_type": "document" if item.get("file_type") == "document" else "code",
            "file_path": path, "start_line": _line(item.get("source_location")), "end_line": 0,
            "signature": label if label and label != name else "", "doc": ""}

    edges: dict[tuple[str, str, str], dict[str, Any]] = {}
    pending: list[dict[str, str]] = []
    children: dict[str, set[str]] = defaultdict(set)
    for item in raw.get("edges", []):
        source, target, relation = item["source"], item["target"], item["relation"]
        if not relation:
            continue
        if source in nodes and target in nodes:
            confidence = item.get("confidence")
            edges[(source, target, relation)] = {
                "source": source, "target": target, "relation": relation,
                "confidence": confidence if confidence in ("EXTRACTED", "INFERRED") else "AMBIGUOUS"}
            if relation in ("contains", "method", "defines", "case_of"):
                children[source].add(target)
        else:
            pending.append({"file_path": (item.get("source_file") or "").replace("\\", "/"),
                            "source": source, "relation": relation, "target_name": target})
    result = list(nodes.values())
    _end_lines(result, children)
    return {"nodes": result, "edges": list(edges.values()), "pending": pending}


def extract_project(root: Path, cache_dir: Path) -> dict[str, Any]:
    from graphify.extract import collect_files, extract

    root = root.resolve()
    vault = find_vault(root)
    # las notas las lee el extractor de notas: aqui saldrian duplicadas
    notes_dirs = [HOME_DIR + "/"] + ([vault.path.relative_to(root).as_posix() + "/"] if vault else [])
    files: list[Path] = []
    data_files: list[Path] = []
    excluded = 0
    for path in collect_files(root, root=root):  # respeta .gitignore y .graphifyignore
        relative = path.relative_to(root).as_posix()
        if relative.startswith(tuple(notes_dirs)):
            continue
        if is_excluded(relative) or path.stat().st_size > MAX_FILE_BYTES:
            excluded += 1
        elif path.suffix.lower() == ".json" and not CONFIG_JSON_RE.search(relative):
            data_files.append(path)
        else:
            files.append(path)
    # cache_root fuera del proyecto: no se escribe nada en la carpeta analizada.
    raw = extract(files, root=root, cache_root=cache_dir) if files else {"nodes": [], "edges": []}
    result = convert(raw)
    data_nodes, data_edges, data_failed = extract_data(root, data_files)
    result["nodes"] += data_nodes
    result["edges"] += data_edges
    result["files"] = len(files) + len(data_files)
    result["excluded_files"] = excluded
    result["failed_files"] = len(raw.get("failed_sources") or []) + data_failed
    return result


def main() -> None:
    """Uso: python -m secondbrain.extractors.code <raiz> <cache> <salida.json>"""
    root, cache_dir, output = (Path(a) for a in sys.argv[1:4])
    output.write_text(json.dumps(extract_project(root, cache_dir)), encoding="utf-8")


if __name__ == "__main__":
    main()
