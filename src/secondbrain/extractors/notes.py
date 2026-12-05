"""Notas del vault -> nodos, secciones y enlaces (entre notas y hacia el codigo)."""

from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path
from typing import Any

from secondbrain.files import SENSITIVE_RE
from secondbrain.vault.markdown import (CODE_SPAN_RE, FENCE_RE, WIKILINK_RE, link_target, sections,
                                        split_frontmatter)

ORIGIN = "extractor:notes"
MAX_FILE_BYTES = 2_000_000
MAX_DOC_CHARS = 4000
SKIP_DIRS = {"99-templates", "node_modules"}
SUMMARY_KEYS = ("id", "aliases", "summary", "description", "status", "estado", "priority", "prioridad", "tags")


def note_files(vault: Path, root: Path) -> list[Path]:
    """Todas las notas, diga lo que diga .gitignore: el vault se indexa siempre."""
    found: list[Path] = []
    for folder, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS]
        for name in files:
            path = Path(folder) / name
            if (name.lower().endswith(".md") and path.resolve().is_relative_to(root)
                    and not SENSITIVE_RE.search(path.relative_to(root).as_posix())
                    and path.stat().st_size <= MAX_FILE_BYTES):
                found.append(path)
    return sorted(found)


def _node(node_id: str, name: str, kind: str, relative: str, start: int, end: int, title: str,
          doc: str) -> dict[str, Any]:
    return {"id": node_id, "name": name[:200] or "nota", "kind": kind, "qualname": f"{relative}::{name[:200]}",
            "source_type": "document", "file_path": relative, "start_line": start, "end_line": max(start, end),
            "signature": title[:200], "doc": doc[:MAX_DOC_CHARS]}


def _list(value: Any) -> list[str]:
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


class CodeIndex:
    """Resuelve una mencion al codigo solo si no hay ambiguedad."""

    def __init__(self, nodes: list[dict[str, Any]]) -> None:
        self.files: dict[str, set[str]] = defaultdict(set)
        self.names: dict[str, set[str]] = defaultdict(set)
        for node in nodes:
            path = node["file_path"]
            if node["kind"] in ("file", "data") and path:
                parts = path.split("/")
                for size in range(1, len(parts) + 1):
                    self.files["/".join(parts[-size:])].add(node["id"])
            elif node["kind"] not in ("external", "heading", "page", "rationale", "section"):
                self.names[node["name"]].add(node["id"])

    def find(self, mention: str) -> str | None:
        clean = mention.strip().removesuffix("()").replace("\\", "/").split(":")[0].lstrip("./")
        found = self.files.get(clean) or self.names.get(clean) or set()
        return next(iter(found)) if len(found) == 1 else None


def extract_notes(vault: Path, root: Path, code_nodes: list[dict[str, Any]]) -> dict[str, Any]:
    code = CodeIndex(code_nodes)
    nodes: list[dict[str, Any]] = []
    edges: dict[tuple[str, str, str], dict[str, Any]] = {}
    pending: list[dict[str, str]] = []
    by_name: dict[str, set[str]] = defaultdict(set)
    notes: list[tuple[str, str, dict[str, Any], str]] = []

    def link(source: str, target: str, relation: str, confidence: str = "EXTRACTED") -> None:
        if source != target:
            edges[(source, target, relation)] = {"source": source, "target": target, "relation": relation,
                                                 "confidence": confidence}

    for path in note_files(vault, root):
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        meta, body, first_line = split_frontmatter(text)
        parts = sections(body, first_line)
        note_id = f"md:{relative}"
        total = max(1, len(text.splitlines()))
        title = parts[0][0] if parts else ""
        summary = "; ".join(f"{k}: {', '.join(_list(meta[k]))}" for k in SUMMARY_KEYS if meta.get(k))
        kind = str(meta.get("type") or meta.get("tipo") or "note")
        nodes.append(_node(note_id, path.stem, kind, relative, 1, total, title, f"{summary}\n{body.strip()}".strip()))
        seen: dict[str, int] = defaultdict(int)
        for heading, start, end, content in parts:
            # por titulo y no por linea: insertar texto arriba no debe cambiar los identificadores
            seen[heading] += 1
            if content:
                section_id = f"{note_id}#{heading[:120]}" + (f"~{seen[heading]}" if seen[heading] > 1 else "")
                nodes.append(_node(section_id, heading, "section", relative, start, end, path.stem, content))
                link(note_id, section_id, "contains")
        for name in [path.stem, *_list(meta.get("aliases"))]:
            by_name[name.lower()].add(note_id)
        notes.append((note_id, relative, meta, text))

    for note_id, relative, meta, text in notes:
        prose = FENCE_RE.sub("", text)
        for raw in WIKILINK_RE.findall(prose):
            target = link_target(raw)
            found = by_name.get(target, set())
            if len(found) == 1:
                link(note_id, next(iter(found)), "links_to")
            elif target:
                pending.append({"file_path": relative, "source": note_id, "relation": "links_to",
                                "target_name": target})
        for reference in _list(meta.get("code_refs") or meta.get("code_ref")):
            target = code.find(reference)
            if target:
                link(note_id, target, "documents")
            else:
                pending.append({"file_path": relative, "source": note_id, "relation": "documents",
                                "target_name": reference})
        for mention in CODE_SPAN_RE.findall(prose):
            if target := code.find(mention):
                link(note_id, target, "mentions", "INFERRED")

    unique = list({(r["source"], r["relation"], r["target_name"]): r for r in pending}.values())
    return {"nodes": nodes, "edges": list(edges.values()), "pending": unique, "files": len(notes)}
