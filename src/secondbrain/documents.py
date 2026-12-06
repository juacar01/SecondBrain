"""Ingesta de documentos: el original se conserva, el texto convertido se indexa y cada seccion o pagina es un nodo.

Original, Markdown e informe viven en `<datos>/documents/<proyecto>/<huella>/`, nunca en la carpeta del proyecto.
Cada documento tiene su propio `origin` en el grafo: ingerir uno no toca a los demas y la copia de seguridad
(que guarda todos los nodos) conserva su texto. Los originales aun no entran en la copia.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from secondbrain import converter
from secondbrain.files import SENSITIVE_RE, check_root
from secondbrain.store import Store
from secondbrain.vault.markdown import sections

ORIGIN_PREFIX = "extractor:document:"
MAX_PART_CHARS = 3500  # cabe en el campo `doc` del nodo y en un fragmento de busqueda
INBOX = "inbox"


def _safe(name: str) -> str:
    return re.sub(r"[^\w.-]", "_", name)[:80] or "proyecto"


def documents_dir(data_dir: Path, project: str) -> Path:
    return data_dir / "documents" / _safe(project)


def inbox_dir(data_dir: Path, project: str) -> Path:
    return data_dir / INBOX / _safe(project)


def _allowed_source(store: Store, data_dir: Path, project: str, path: Path) -> Path:
    """Solo archivos de la carpeta del proyecto o de su inbox, y nunca claves ni credenciales."""
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"No existe el archivo: {path.name}")
    roots = [inbox_dir(data_dir, project).resolve()]
    if root := store.get_project(project)["root_path"]:
        roots.append(Path(check_root(root)))
    if not any(path.is_relative_to(r) for r in roots):
        raise ValueError("Solo se ingieren archivos de la carpeta del proyecto o de su inbox "
                         f"({inbox_dir(data_dir, project)})")
    if SENSITIVE_RE.search(path.name):
        raise ValueError(f"Archivo sensible: no se ingiere {path.name}")
    return path


def _parts(text: str, limit: int = MAX_PART_CHARS) -> list[str]:
    """Trozos de como mucho `limit` caracteres, cortando en saltos de linea."""
    if len(text) <= limit:
        return [text]
    chunks, current = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(current) + len(line) > limit:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)
    return chunks


def build_nodes(meta: dict[str, Any], markdown: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    doc_id, name = f"doc:{meta['sha256'][:16]}", meta["name"]
    summary = f"{meta['name']} ({meta['ext'].lstrip('.')}, {meta['chars']} caracteres"
    summary += f", {meta['pages']} paginas)" if meta.get("pages") else ")"
    if meta.get("ocr_pages"):
        summary += "\nLeido con OCR en las paginas: " + ", ".join(map(str, meta["ocr_pages"][:30]))
    if meta["warnings"]:
        summary += "\nAvisos: " + "; ".join(meta["warnings"])
    nodes = [{"id": doc_id, "name": name[:200], "kind": "document", "qualname": f"documento::{name}",
              "source_type": "document", "file_path": name, "start_line": 1,
              "end_line": max(1, len(markdown.splitlines())), "signature": meta["ext"], "doc": summary}]
    edges: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for heading, start, end, content in sections(markdown, 1):
        if not content:
            continue
        for number, part in enumerate(_parts(content), 1):
            title = heading if number == 1 else f"{heading} (parte {number})"
            seen[title] = seen.get(title, 0) + 1
            node_id = f"{doc_id}#{title[:120]}" + (f"~{seen[title]}" if seen[title] > 1 else "")
            nodes.append({"id": node_id, "name": title[:200], "kind": "section", "qualname": f"{name}::{title[:200]}",
                          "source_type": "document", "file_path": name, "start_line": start, "end_line": end,
                          "signature": name[:200], "doc": part})
            edges.append({"source": doc_id, "target": node_id, "relation": "contains", "confidence": "EXTRACTED"})
    return nodes, edges


def ingest(store: Store, data_dir: Path, project: str, file: str, ocr: bool = False) -> dict[str, Any]:
    source = _allowed_source(store, data_dir, project, Path(file))
    if source.suffix.lower() not in converter.ALLOWED | converter.IMAGES:
        raise ValueError(f"Tipo de archivo no admitido: {source.suffix or 'sin extension'} "
                         f"(admitidos: {', '.join(sorted(converter.ALLOWED))}; imagenes con --ocr)")
    if source.suffix.lower() in converter.IMAGES and not ocr:
        raise ValueError(f"{source.name} es una imagen: solo se puede leer con OCR (--ocr)")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    folder = documents_dir(data_dir, project) / digest[:16]
    meta_file = folder / "meta.json"
    existing = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else None
    # con --ocr se vuelve a convertir un documento ya ingerido sin OCR que tenia paginas sin texto
    redo = bool(existing and ocr and not existing.get("ocr") and existing.get("empty_pages"))
    if existing and not redo:
        meta, state = existing, "ya ingerido"
    else:
        result = converter.run(source, ocr)
        markdown = f"# {source.name}\n\n{result['markdown']}\n"
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, folder / f"original{source.suffix.lower()}")
        (folder / "document.md").write_text(markdown, encoding="utf-8")
        meta = {"name": source.name, "sha256": digest, "ext": source.suffix.lower(), "size": source.stat().st_size,
                "engine": result["engine"], "warnings": result["warnings"], "pages": result.get("pages", 0),
                "empty_pages": result.get("empty_pages", []), "ocr": ocr, "ocr_pages": result.get("ocr_pages", []),
                "chars": len(result["markdown"]), "ingested": datetime.now().isoformat(timespec="seconds")}
        meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        state = "reconvertido con OCR" if redo else "ingerido"
    markdown = (folder / "document.md").read_text(encoding="utf-8")
    nodes, edges = build_nodes(meta, markdown)
    stats = store.replace_extraction(project, ORIGIN_PREFIX + digest[:16], nodes, edges, [])
    return {"project": project, "document": f"doc:{digest[:16]}", "name": meta["name"], "state": state,
            "sections": len(nodes) - 1, "chars": meta["chars"], "pages": meta["pages"], "warnings": meta["warnings"],
            "ocr_pages": meta.get("ocr_pages", []),
            "nodes": stats["added"] + stats["updated"] + stats["unchanged"]}


def ingest_inbox(store: Store, data_dir: Path, project: str, ocr: bool = False) -> dict[str, Any]:
    """Ingiere los archivos admitidos de la carpeta inbox del proyecto. No los borra ni los mueve."""
    store.get_project(project)
    folder = inbox_dir(data_dir, project)
    folder.mkdir(parents=True, exist_ok=True)
    done, failed = [], []
    for path in sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in converter.ALLOWED | converter.IMAGES):
        try:
            done.append(ingest(store, data_dir, project, str(path), ocr))
        except (ValueError, RuntimeError, OSError) as exc:
            failed.append({"file": path.name, "error": str(exc)})
    return {"project": project, "inbox": str(folder), "ingested": done, "failed": failed}


def list_documents(data_dir: Path, project: str) -> list[dict[str, Any]]:
    folder = documents_dir(data_dir, project)
    if not folder.is_dir():
        return []
    result = []
    for meta_file in sorted(folder.glob("*/meta.json")):
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        result.append({k: meta[k] for k in ("name", "ext", "size", "pages", "chars", "warnings", "ingested")}
                      | {"ocr_pages": meta.get("ocr_pages", [])}
                      | {"id": f"doc:{meta['sha256'][:16]}"})
    return result


def delete(store: Store, data_dir: Path, project: str, document: str) -> dict[str, Any]:
    """Quita un documento: sus nodos y su carpeta (original y texto). No toca el archivo de origen."""
    match = re.fullmatch(r"(?:doc:)?([0-9a-f]{16})", document.strip())
    if not match:
        raise ValueError("Indica el id del documento (doc:xxxxxxxxxxxxxxxx), como lo da 'documents'")
    digest = match.group(1)
    folder = documents_dir(data_dir, project) / digest
    store.get_project(project)
    if not (folder / "meta.json").is_file():
        raise ValueError(f"No existe el documento doc:{digest} en '{project}'")
    name = json.loads((folder / "meta.json").read_text(encoding="utf-8"))["name"]
    stats = store.replace_extraction(project, ORIGIN_PREFIX + digest, [], [], [])
    shutil.rmtree(folder)
    return {"project": project, "document": f"doc:{digest}", "name": name, "removed_nodes": stats["removed"]}


UPLOAD_NAME_RE = re.compile(r"[^\w .()\-]+")


def upload_name(raw: str, ocr: bool) -> str:
    """Nombre seguro para un archivo subido: sin carpetas, sin caracteres raros, tipo admitido y no sensible."""
    name = UPLOAD_NAME_RE.sub("_", Path(raw.replace("\\", "/")).name).strip(" .")[:120]
    suffix = Path(name).suffix.lower()
    if not name or not suffix:
        raise ValueError("El archivo necesita un nombre con extension")
    if suffix not in converter.ALLOWED | converter.IMAGES:
        raise ValueError(f"Tipo de archivo no admitido: {suffix} (admitidos: {', '.join(sorted(converter.ALLOWED))};"
                         " imagenes con OCR)")
    if suffix in converter.IMAGES and not ocr:
        raise ValueError(f"{name} es una imagen: solo se puede leer con OCR")
    if SENSITIVE_RE.search(name):
        raise ValueError(f"Archivo sensible: no se admite {name}")
    return name


def save_upload(data_dir: Path, project: str, raw_name: str, content: bytes, ocr: bool) -> Path:
    """Guarda lo subido en el inbox del proyecto. Nunca pisa un archivo distinto con el mismo nombre."""
    if len(content) > converter.MAX_BYTES:
        raise ValueError(f"El archivo supera {converter.MAX_BYTES // 1_000_000} MB")
    name = upload_name(raw_name, ocr)
    folder = inbox_dir(data_dir, project)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if target.exists() and target.read_bytes() != content:
        stem, suffix = target.stem, target.suffix
        target = folder / f"{stem}-{hashlib.sha256(content).hexdigest()[:8]}{suffix}"
    if not target.exists():
        target.write_bytes(content)
    return target
