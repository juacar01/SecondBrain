"""Crear el vault y escribir notas."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from secondbrain.vault import backlog, writer
from secondbrain.vault.location import HOME_DIR, PROJECT_FILE, Vault, default_path, find_vault
from secondbrain.vault.writer import yaml_value

FOLDERS = ("00-Dashboard/Backlog", "01-Requerimientos (ISO-29148)", "02-Arquitectura (arc42-C4)",
           "03-Decisiones (ADRs)", "04-Bitacoras-y-Changelog/Bitacoras", "05-Guias-y-Manuales (Diataxis)",
           "06-Testing-y-QA", "07-Resources-y-Base-Conocimiento", "99-Templates")
# tipo -> (carpeta, prefijo numerado)
KINDS = {"decision": ("03-Decisiones (ADRs)", "ADR", 4),
         "requisito": ("01-Requerimientos (ISO-29148)", "REQ", 3),
         "arquitectura": ("02-Arquitectura (arc42-C4)", "", 0),
         "guia": ("05-Guias-y-Manuales (Diataxis)", "", 0),
         "prueba": ("06-Testing-y-QA", "", 0),
         "recurso": ("07-Resources-y-Base-Conocimiento", "", 0),
         "bitacora": ("04-Bitacoras-y-Changelog/Bitacoras", "", 0),
         "nota": ("07-Resources-y-Base-Conocimiento", "", 0)}
MAX_READ_CHARS = 8000

HOME_NOTE = """---
tipo: dashboard
generated-by: secondbrain
---

# {name}

- [[Backlog]] · [[Backlog-Kanban]]
- Decisiones: carpeta `03-Decisiones (ADRs)`
- Bitacoras: carpeta `04-Bitacoras-y-Changelog`
"""
TEMPLATES = {
    "Template-ADR.md": "---\ntipo: decision\nestado: propuesta\n---\n\n# ADR-XXXX: titulo\n\n## Contexto\n\n"
                       "## Opciones\n\n## Decision\n\n## Consecuencias\n",
    "Template-Requerimiento.md": "---\ntipo: requisito\nestado: pendiente\nprioridad: media\n---\n\n"
                                 "# REQ-XXX: titulo\n\n## Descripcion\n\n## Criterios de aceptacion\n- [ ] \n",
    "Template-Bitacora.md": "---\ntipo: bitacora\n---\n\n# Bitacora AAAA-MM-DD\n\n## Hecho\n\n## Bloqueos\n\n## Siguiente\n",
    "Template-Backlog-Item.md": backlog.TEMPLATE,
}


def require_vault(project: dict[str, Any]) -> Vault:
    if not project["root_path"]:
        raise ValueError("El proyecto no tiene root_path: no puede tener vault")
    vault = find_vault(project["root_path"])
    if not vault:
        raise ValueError("El proyecto no tiene vault. Crea uno con init_vault si el usuario esta de acuerdo")
    return vault


def _create(path: Path, text: str) -> bool:
    if path.exists():
        return False
    writer.write(path, text)
    return True


def init_vault(project: dict[str, Any]) -> dict[str, Any]:
    """Crea `.SecondBrain/<carpeta>-vault`. Si ya hay un vault, no cambia nada de el."""
    if not project["root_path"]:
        raise ValueError("El proyecto no tiene root_path: no puede tener vault")
    root = Path(project["root_path"]).resolve()
    existing = find_vault(root)
    if existing and not existing.managed:
        return {"vault": existing.path.relative_to(root).as_posix(), "managed": False, "created": 0,
                "note": "Ya existia un vault: se usa tal cual y no se genera backlog en el"}
    vault = Vault(existing.path if existing else default_path(root), managed=True)
    if not vault.path.resolve().is_relative_to(root):
        raise ValueError("La carpeta .SecondBrain apunta fuera del proyecto")
    with writer.locks[vault.path]:
        for folder in FOLDERS:
            (vault.path / folder).mkdir(parents=True, exist_ok=True)
        created = sum((
            _create(root / HOME_DIR / PROJECT_FILE,
                    json.dumps({"name": project["name"], "vault": vault.path.name}, indent=2,
                               ensure_ascii=False) + "\n"),
            _create(vault.path / "00-Dashboard" / "00-Home.md", HOME_NOTE.format(name=project["name"])),
            *(_create(vault.path / "99-Templates" / n, t) for n, t in TEMPLATES.items())))
        if not (vault.path / backlog.TABLE).exists():
            backlog.regenerate(vault)
            created += 2
    return {"vault": vault.path.relative_to(root).as_posix(), "managed": True, "created": created}


def _next_number(folder: Path, prefix: str) -> int:
    numbers = [int(m.group(1)) for p in folder.glob(f"{prefix}-*.md")
               if (m := re.match(rf"{prefix}-(\d+)", p.name))]
    return max(numbers, default=0) + 1


def _protect_backlog(vault: Vault, path: Path) -> None:
    """En un vault que ya existia, el backlog lo escribe el propio proyecto."""
    if not vault.managed and any("backlog" in part.lower() for part in path.relative_to(vault.path).parts):
        raise ValueError("El backlog de este vault es de solo lectura para SecondBrain: "
                         "editalo con las normas del proyecto")


def _create_verbatim(vault: Vault, relative: str, content: str) -> dict[str, Any]:
    """En un vault que ya existia mandan sus normas: ruta y texto tal como llegan."""
    if not relative or not content.strip():
        folders = sorted(p.name for p in vault.path.iterdir() if p.is_dir() and not p.name.startswith("."))
        raise ValueError("Este vault ya existia: sigue las normas del proyecto (CLAUDE.md, AGENTS.md o su guia)"
                         f" e indica path (ruta de la nota) y content completo. Carpetas: {folders}")
    path = writer.note_path(vault, relative)
    _protect_backlog(vault, path)
    if not path.parent.is_dir():
        raise ValueError("La carpeta no existe en este vault: no se crean carpetas nuevas")
    with writer.locks[vault.path]:
        writer.write(path, content.rstrip() + "\n")
    return {"path": path.relative_to(vault.path).as_posix(), "link": f"[[{path.stem}]]"}


def create_note(project: dict[str, Any], title: str, content: str, kind: str = "nota", folder: str = "",
                code_refs: list[str] | None = None, path: str = "") -> dict[str, Any]:
    vault = require_vault(project)
    title = " ".join(title.split())
    writer.check_secrets(title, content, *(code_refs or []))
    if not vault.managed:
        return _create_verbatim(vault, path, content)
    if path:
        raise ValueError("En este vault la ruta se genera sola: usa title, kind y folder")
    kind = kind.strip().lower() or "nota"
    if kind not in KINDS:
        raise ValueError(f"Tipo no valido: {kind}. Usa uno de: {', '.join(KINDS)}")
    default_folder, prefix, digits = KINDS[kind]
    folder = folder.strip("/") or default_folder
    with writer.locks[vault.path]:
        heading = title
        if kind == "bitacora":
            name = date.today().isoformat()
        elif prefix:
            number = f"{prefix}-{_next_number(vault.path / folder, prefix):0{digits}d}"
            name, heading = f"{number}-{writer.slug(title)}", f"{number}: {title}"
        else:
            name = writer.file_name(title)
        path = writer.note_path(vault, f"{folder}/{name}")
        if kind == "bitacora" and path.exists():
            text, raw = writer.read(path)
            writer.write(path, writer.append_under(text, title, content), raw)
        else:
            lines = ["---", f"tipo: {kind}", f"creado: {date.today().isoformat()}"]
            if code_refs:
                lines.append(f"code_refs: {yaml_value(code_refs)}")
            if kind == "bitacora":
                heading, content = f"Bitacora {name}", f"## {title}\n\n{content.strip()}"
            text = "\n".join(lines) + f"\n---\n\n# {heading}\n\n{content.strip()}\n"
            writer.write(path, text)
    return {"path": path.relative_to(vault.path).as_posix(), "link": f"[[{path.stem}]]"}


def append_to_note(project: dict[str, Any], note: str, content: str, heading: str = "") -> dict[str, Any]:
    vault = require_vault(project)
    writer.check_secrets(content, heading)
    path = writer.note_path(vault, note)
    _protect_backlog(vault, path)
    with writer.locks[vault.path]:
        if not path.is_file():
            raise ValueError(f"No existe la nota '{note}'")
        text, raw = writer.read(path)
        writer.write(path, writer.append_under(text, heading, content), raw)
    return {"path": path.relative_to(vault.path).as_posix()}


def read_note(project: dict[str, Any], note: str, offset: int = 0) -> dict[str, Any]:
    vault = require_vault(project)
    path = writer.note_path(vault, note)
    if not path.is_file():
        raise ValueError(f"No existe la nota '{note}'")
    text, _ = writer.read(path)
    offset = max(0, offset)
    end = offset + MAX_READ_CHARS
    return {"path": path.relative_to(vault.path).as_posix(), "content": text[offset:end],
            "next_offset": end if len(text) > end else None}


def list_notes(project: dict[str, Any], limit: int = 500) -> dict[str, Any]:
    """Rutas (relativas al vault) de las notas que se pueden leer. Sin carpetas ocultas."""
    import os

    vault = require_vault(project)
    found: list[str] = []
    for folder, dirs, files in os.walk(vault.path):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if not name.lower().endswith(".md"):
                continue
            relative = (Path(folder) / name).relative_to(vault.path).as_posix()
            try:
                writer.note_path(vault, relative)  # mismas reglas que al leer
            except ValueError:
                continue
            found.append(relative)
    return {"notes": found[:limit], "truncated": len(found) > limit}
