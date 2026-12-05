"""Operaciones comunes a las herramientas MCP y a los comandos de terminal."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from secondbrain.files import check_root, read_node_content
from secondbrain.semantic import SemanticIndex
from secondbrain.store import Store
from secondbrain.sync import sync_project
from secondbrain.vault import notes
from secondbrain.vault.location import HOME_DIR, PROJECT_FILE, find_vault

# al elegir entre homonimos, estos tipos no compiten con definiciones reales
SECONDARY_KINDS = ("external", "section", "heading", "rationale", "page")


class Ambiguous(ValueError):
    def __init__(self, name: str, candidates: list[dict[str, Any]]) -> None:
        super().__init__(f"Hay varios elementos llamados '{name}': indica el id de uno")
        self.candidates = candidates


def sync(store: Store, name: str, data_dir: Path, semantic: SemanticIndex | None) -> dict[str, Any]:
    stats = sync_project(store, name, data_dir)
    if semantic:
        semantic.schedule(name)  # los vectores se calculan despues, sin hacer esperar
    return stats


def search(store: Store, semantic: SemanticIndex | None, query: str, project: str | None,
           limit: int = 8) -> list[dict[str, Any]]:
    if project:
        store.get_project(project)
    return (semantic.search if semantic else store.search)(query, project, limit)


def resolve_project(store: Store, folder: str) -> str:
    """El proyecto cuya carpeta contiene `folder` (el mas interno); si no, el de `.SecondBrain/proyecto.json`."""
    here = Path(folder).resolve()
    projects = store.list_projects()
    inside = [p for p in projects if p["root_path"] and here.is_relative_to(Path(p["root_path"]).resolve())]
    if inside:
        return max(inside, key=lambda p: len(p["root_path"]))["name"]
    names = {p["name"] for p in projects}
    for parent in (here, *here.parents):
        name = _recorded_name(parent)
        if name in names:
            return name
    raise ValueError("Esta carpeta no pertenece a ningun proyecto: usa 'secondbrain init' o --project")


def _recorded_name(root: Path) -> str:
    import json

    try:
        name = json.loads((root / HOME_DIR / PROJECT_FILE).read_text(encoding="utf-8")).get("name", "")
        return name if isinstance(name, str) else ""
    except (OSError, ValueError, AttributeError):
        return ""


def init(store: Store, folder: str, name: str = "", create_vault: bool = False) -> dict[str, Any]:
    """Registra la carpeta como proyecto. Si ya lo esta, no duplica. El vault solo se crea si se pide."""
    root = check_root(str(Path(folder).resolve()))
    projects = {p["name"]: p for p in store.list_projects()}
    existing = next((p for p in projects.values() if p["root_path"] and Path(p["root_path"]) == Path(root)), None)
    if existing:
        if name and name != existing["name"]:
            raise ValueError(f"La carpeta ya es del proyecto '{existing['name']}'")
        name, state = existing["name"], "ya registrado"
    else:
        clean = re.sub(r"[^\w .-]+", " ", Path(root).name).strip(" .-_")[:64]
        name = name or _recorded_name(Path(root)) or clean or "proyecto"
        previous = projects.get(name)
        if previous and previous["root_path"] and Path(previous["root_path"]).is_dir():
            raise ValueError(f"Ya existe un proyecto '{name}' en otra carpeta: usa --name")
        if previous:
            store.set_root(name, root)
            state = "carpeta actualizada"
        else:
            store.create_project(name, root_path=root)
            state = "creado"
    result = {"project": name, "root": root, "state": state}
    if create_vault:
        result["vault"] = notes.init_vault(store.get_project(name))
    else:
        vault = find_vault(root)
        result["vault"] = {"vault": vault.path.relative_to(Path(root)).as_posix()} if vault else None
    return result


def resolve_node(store: Store, project: str, name: str) -> dict[str, Any]:
    """Un nombre (o un id) -> un nodo. Si hay varios candidatos, se listan."""
    if node := store.get_node(project, name):
        return node
    found = store.find_symbols(name, project, 100)
    wanted = name.removesuffix("()").lower()
    exact = [r for r in found if r["name"].lower() == wanted]
    primary = [r for r in exact if r["kind"] not in SECONDARY_KINDS]
    matches = primary or exact or found
    if not matches:
        raise ValueError(f"No encuentro '{name}' en '{project}'")
    if len(matches) > 1:
        raise Ambiguous(name, [{k: r[k] for k in ("id", "kind", "name", "file_path", "start_line")}
                               for r in matches[:15]])
    return store.get_node(project, matches[0]["id"])


def path(store: Store, project: str, source: str, target: str) -> dict[str, Any]:
    first, second = resolve_node(store, project, source), resolve_node(store, project, target)
    return store.shortest_path(project, first["id"], second["id"], max_hops=10)


def explain(store: Store, project: str, name: str) -> dict[str, Any]:
    node = resolve_node(store, project, name)
    near = store.neighbors(project, node["id"], depth=1, limit=60)
    names = {n["id"]: n for n in near["neighbors"]}
    relations = []
    for edge in near["edges"]:
        outgoing = edge["source"] == node["id"]
        other = names.get(edge["target"] if outgoing else edge["source"])
        if other:
            relations.append({"relation": edge["relation"], "outgoing": outgoing, "confidence": edge["confidence"],
                              **{k: other[k] for k in ("id", "kind", "name", "file_path", "start_line")}})
    content = ""
    try:
        if node["file_path"]:
            content = read_node_content(store.get_project(project), node, context_lines=0)["content"]
    except (ValueError, OSError):
        pass
    return {"node": {k: node[k] for k in ("id", "kind", "name", "signature", "file_path", "start_line", "doc")},
            "relations": relations, "truncated": near["truncated"], "content": "\n".join(content.split("\n")[:20])}
