"""Copia de seguridad del cerebro: un zip con los datos y las notas, sin modelos ni codigo.

No se guarda el estado de `aportes.jsonl`: asi, tras restaurar, un archivo mas antiguo se une
sin borrar lo que solo tenga la copia.
"""

from __future__ import annotations

import io
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

import re

from secondbrain import __version__, converter, documents, links
from secondbrain.files import SENSITIVE_RE, check_root
from secondbrain.store import Store
from secondbrain.vault.location import HOME_DIR, PROJECT_FILE, find_vault

FORMAT = 1
MAX_FILE_BYTES = 2_000_000
SMALL_FILES = (f"{HOME_DIR}/{PROJECT_FILE}", f"{HOME_DIR}/aportes.jsonl")
MAX_DOCUMENT_BYTES = 100_000_000  # originales y texto de los documentos ingeridos, en total
DOCUMENT_MEMBER_RE = re.compile(r"documents/(\d+)/([0-9a-f]{16})/(meta\.json|document\.md|original\.[a-z0-9]{1,5})")


def _project_files(root: Path) -> tuple[str, list[Path], int]:
    """(carpeta del vault, archivos, notas omitidas por tamano)."""
    skipped = 0
    files = [root / name for name in SMALL_FILES if (root / name).is_file()]
    vault = find_vault(root)
    if not vault:
        return "", files, 0
    for folder, dirs, names in os.walk(vault.path):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in names:
            path = Path(folder) / name
            if (name.lower().endswith(".md") and path.resolve().is_relative_to(root)
                    and not SENSITIVE_RE.search(path.relative_to(root).as_posix())):
                if path.stat().st_size <= MAX_FILE_BYTES:
                    files.append(path)
                else:
                    skipped += 1
    return vault.path.relative_to(root).as_posix(), files, skipped


def _document_files(data_dir: Path | None, project: str) -> tuple[list[tuple[Path, str]], int]:
    """(archivo, ruta en la copia sin prefijo) de los documentos ingeridos, y cuantos no caben en el limite."""
    if not data_dir:
        return [], 0
    found: list[tuple[Path, str]] = []
    skipped = used = 0
    for meta in sorted(documents.documents_dir(data_dir, project).glob("*/meta.json")):
        folder = meta.parent
        files = [meta, folder / "document.md", *sorted(folder.glob("original.*"))]
        files = [f for f in files if f.is_file()]
        size = sum(f.stat().st_size for f in files)
        if used + size > MAX_DOCUMENT_BYTES:
            skipped += 1
            continue
        used += size
        found += [(f, f"{folder.name}/{f.name}") for f in files]
    return found, skipped


def create(store: Store, data_dir: Path | None = None, only: str = "") -> tuple[bytes, dict[str, Any]]:
    """La copia de todos los proyectos, o solo de `only`."""
    records = list(store.export_records())
    if only:
        store.get_project(only)  # falla si no existe
        records = [r for r in records if r["type"] == "header"
                   or (r["type"] == "project" and r["name"] == only) or (r["type"] != "project" and r["project"] == only)]
    # relaciones entre proyectos: solo las que tienen sus dos extremos en la copia
    names = {r["name"] for r in records if r["type"] == "project"}
    records += [{"type": "project_link", **x} for x in links.list_links(store)
                if x["source"] in names and x["target"] in names]
    manifest: dict[str, Any] = {"format": FORMAT, "version": __version__,
                                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projects": []}
    buffer = io.BytesIO()
    total = skipped = doc_files = doc_skipped = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("records.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
        for index, project in enumerate(p for p in records if p["type"] == "project"):
            entry = {"index": index, "name": project["name"], "root_path": project["root_path"], "vault": ""}
            root = Path(project["root_path"]) if project["root_path"] else None
            if root and root.is_dir():
                root = root.resolve()
                entry["vault"], files, too_big = _project_files(root)
                skipped += too_big
                for path in files:
                    archive.write(path, f"files/{index}/{path.relative_to(root).as_posix()}")
                total += len(files)
            manifest["projects"].append(entry)
            files, too_many = _document_files(data_dir, project["name"])
            doc_skipped += too_many
            for path, relative in files:
                archive.write(path, f"documents/{index}/{relative}")
            doc_files += len(files)
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return buffer.getvalue(), {"projects": len(manifest["projects"]), "files": total, "skipped": skipped,
                               "nodes": sum(r["type"] == "node" for r in records),
                               "document_files": doc_files, "documents_skipped": doc_skipped}


def _read(data: bytes) -> tuple[zipfile.ZipFile, dict[str, Any], list[dict[str, Any]]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        manifest = json.loads(archive.read("manifest.json"))
        if manifest["format"] != FORMAT:
            raise ValueError("version no admitida")
        records = [json.loads(line) for line in archive.read("records.jsonl").decode("utf-8").splitlines()]
    except (zipfile.BadZipFile, KeyError, ValueError, TypeError) as exc:
        raise ValueError(f"No es una copia de SecondBrain valida: {exc}") from exc
    return archive, manifest, records


def _find_root(entry: dict[str, Any], roots: dict[str, str], base: str) -> str:
    """Carpeta del proyecto en este equipo, o cadena vacia si no aparece."""
    name, old = entry["name"], entry["root_path"]
    if name in roots:
        return check_root(str(Path(roots[name]).resolve()))
    candidates = [old]
    if base and old:  # lo indicado a mano manda sobre la ruta antigua
        candidates.insert(0, str(Path(base).resolve() / old.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]))
    for candidate in candidates:
        if candidate and Path(candidate).is_dir():
            return check_root(candidate)
    return ""


def _target(root: Path, relative: str, vault: str) -> Path:
    """Destino de un archivo de la copia. Nada fuera de la raiz ni distinto de lo que se guarda."""
    pure = PurePosixPath(relative)
    expected = relative in SMALL_FILES or (vault and relative.startswith(vault + "/") and relative.endswith(".md"))
    path = root / relative
    if ("\\" in relative or ":" in relative or pure.is_absolute() or ".." in pure.parts or not expected
            or SENSITIVE_RE.search(relative) or not path.resolve().is_relative_to(root)):
        raise ValueError(f"La copia contiene una ruta no permitida: {relative}")
    return path


def _document_writes(archive: zipfile.ZipFile, manifest: dict[str, Any], data_dir: Path | None) -> list[tuple[Path, str]]:
    """Destinos de los documentos de la copia. Cualquier ruta que no sea exactamente lo esperado la rechaza."""
    names = {int(p["index"]): p["name"] for p in manifest["projects"]}
    writes: list[tuple[Path, str]] = []
    for member in archive.namelist():
        if not member.startswith("documents/"):
            continue
        match = DOCUMENT_MEMBER_RE.fullmatch(member)
        if not match or int(match.group(1)) not in names:
            raise ValueError(f"La copia contiene una ruta no permitida: {member}")
        filename = match.group(3)
        if filename.startswith("original.") and "." + filename.split(".", 1)[1] not in converter.ALLOWED | converter.IMAGES:
            raise ValueError(f"La copia contiene un tipo de archivo no permitido: {member}")
        if data_dir:
            writes.append((documents.documents_dir(data_dir, names[int(match.group(1))]) / match.group(2) / filename,
                           member))
    return writes


def restore(store: Store, data: bytes, roots: dict[str, str] | None = None, base: str = "",
            dry_run: bool = False, data_dir: Path | None = None) -> dict[str, Any]:
    """Restaura en un almacen vacio. Nunca sobrescribe archivos ni anade notas a un vault que ya exista."""
    archive, manifest, records = _read(data)
    clash = sorted({p["name"] for p in manifest["projects"]} & {p["name"] for p in store.list_projects()})
    if clash:
        raise ValueError(f"Ya existen proyectos con estos nombres: {clash}. Solo se restaura en un almacen vacio "
                         "o con proyectos de otro nombre")
    roots = roots or {}
    unknown = set(roots) - {p["name"] for p in manifest["projects"]}
    if unknown:
        raise ValueError(f"La copia no tiene estos proyectos: {sorted(unknown)}")
    found = {p["name"]: _find_root(p, roots, base) for p in manifest["projects"]}
    missing = [{"name": p["name"], "root_path": p["root_path"]} for p in manifest["projects"]
               if p["root_path"] and not found[p["name"]]]

    # Se comprueban todas las rutas antes de escribir nada.
    writes: list[tuple[Path, str]] = []
    vault_dirs: list[Path] = []
    kept: list[str] = []
    for entry in manifest["projects"]:
        if not found[entry["name"]]:
            continue
        root = Path(found[entry["name"]]).resolve()
        vault = str(entry.get("vault") or "")
        if vault and not (vault == "vault" or (vault.startswith(HOME_DIR + "/") and ".." not in vault)):
            raise ValueError(f"La copia contiene un vault no permitido: {vault}")
        has_vault = find_vault(root) is not None or bool(vault and (root / vault).exists())
        prefix = f"files/{int(entry['index'])}/"
        for member in archive.namelist():
            if not member.startswith(prefix):
                continue
            relative = member[len(prefix):]
            path = _target(root, relative, vault)
            if path.exists() or (has_vault and relative not in SMALL_FILES):
                kept.append(f"{entry['name']}: {relative}")
            else:
                writes.append((path, member))
        if vault == "vault" and not has_vault:
            vault_dirs.append(root / vault / ".obsidian")  # sin ella no se reconoce como vault

    doc_writes = _document_writes(archive, manifest, data_dir)
    report = {"projects": [p["name"] for p in manifest["projects"]], "created": manifest["created"],
              "missing_folders": missing, "files_written": len(writes), "files_kept": len(kept),
              "document_files": len(doc_writes), "dry_run": dry_run}
    if dry_run:
        return report

    for record in records:
        if record.get("type") == "project" and found.get(record["name"]):
            record["root_path"] = found[record["name"]]
    project_links = [{k: v for k, v in r.items() if k != "type"} for r in records if r.get("type") == "project_link"]
    store.import_records([r for r in records if r.get("type") != "project_link"])
    report["project_links"] = links.restore(store, project_links)
    for folder in vault_dirs:
        folder.mkdir(parents=True, exist_ok=True)
    for path, member in writes + doc_writes:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as stream:  # nunca sobrescribe
                stream.write(archive.read(member))
        except FileExistsError:
            report["files_written"] -= 1
            report["files_kept"] += 1
    return report
