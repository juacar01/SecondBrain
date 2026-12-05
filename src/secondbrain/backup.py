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

from secondbrain import __version__
from secondbrain.files import SENSITIVE_RE, check_root
from secondbrain.store import Store
from secondbrain.vault.location import HOME_DIR, PROJECT_FILE, find_vault

FORMAT = 1
MAX_FILE_BYTES = 2_000_000
SMALL_FILES = (f"{HOME_DIR}/{PROJECT_FILE}", f"{HOME_DIR}/aportes.jsonl")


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


def create(store: Store) -> tuple[bytes, dict[str, Any]]:
    records = list(store.export_records())
    manifest: dict[str, Any] = {"format": FORMAT, "version": __version__,
                                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "projects": []}
    buffer = io.BytesIO()
    total = skipped = 0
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
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return buffer.getvalue(), {"projects": len(manifest["projects"]), "files": total, "skipped": skipped,
                               "nodes": sum(r["type"] == "node" for r in records)}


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


def restore(store: Store, data: bytes, roots: dict[str, str] | None = None, base: str = "",
            dry_run: bool = False) -> dict[str, Any]:
    """Restaura en un almacen vacio. Nunca sobrescribe archivos ni anade notas a un vault que ya exista."""
    archive, manifest, records = _read(data)
    if store.list_projects():
        raise ValueError("Solo se puede restaurar en un almacen vacio: ya hay proyectos")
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

    report = {"projects": [p["name"] for p in manifest["projects"]], "created": manifest["created"],
              "missing_folders": missing, "files_written": len(writes), "files_kept": len(kept),
              "dry_run": dry_run}
    if dry_run:
        return report

    for record in records:
        if record.get("type") == "project" and found.get(record["name"]):
            record["root_path"] = found[record["name"]]
    store.import_records(records)
    for folder in vault_dirs:
        folder.mkdir(parents=True, exist_ok=True)
    for path, member in writes:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as stream:  # nunca sobrescribe
                stream.write(archive.read(member))
        except FileExistsError:
            report["files_written"] -= 1
            report["files_kept"] += 1
    return report
