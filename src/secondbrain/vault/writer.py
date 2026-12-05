"""Escritura segura dentro de un vault."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from secondbrain.files import SENSITIVE_RE
from secondbrain.vault.location import Vault

SECRET_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36,}"
    r"|\bgithub_pat_\w{40,}|\bsk-[A-Za-z0-9_-]{20,}|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}")
RESERVED_RE = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.IGNORECASE)
MAX_PART = 100

locks: dict[Path, threading.RLock] = defaultdict(threading.RLock)


def check_secrets(*texts: str) -> None:
    if any(SECRET_RE.search(t or "") for t in texts):
        raise ValueError("El texto parece contener una clave o un token: no se guarda en el vault")


def file_name(title: str, limit: int = 70) -> str:
    """Titulo -> nombre de archivo valido en Windows y Obsidian."""
    clean = unicodedata.normalize("NFC", title)
    clean = re.sub(r'[<>:"/\\|?*#^\[\]\x00-\x1f]+', " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip(" .")[:limit].strip(" .")
    if not clean or RESERVED_RE.match(clean):
        raise ValueError(f"No se puede crear un nombre de archivo a partir de: {title!r}")
    return clean


def slug(title: str, limit: int = 50) -> str:
    ascii_text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:limit].strip("-") or "tarea"


def note_path(vault: Vault, relative: str) -> Path:
    """Ruta de una nota dentro del vault. Nunca fuera, ni en carpetas ocultas."""
    pure = PurePosixPath(relative.replace("\\", "/").strip())
    parts = list(pure.parts)
    if not parts or pure.is_absolute():
        raise ValueError(f"Ruta de nota no valida: {relative!r}")
    if not parts[-1].lower().endswith(".md"):
        parts[-1] += ".md"
    for part in parts:
        if (part.startswith(".") or part != part.rstrip(" .") or len(part) > MAX_PART
                or re.search(r'[<>:"|?*\x00-\x1f]', part) or RESERVED_RE.match(part)):
            raise ValueError(f"Ruta de nota no valida: {relative!r}")
    path = vault.path.joinpath(*parts)
    if not path.resolve().is_relative_to(vault.path.resolve()) or SENSITIVE_RE.search("/".join(parts)):
        raise ValueError(f"Ruta de nota no permitida: {relative!r}")
    return path


def read(path: Path) -> tuple[str, bytes]:
    """(texto con saltos \\n y sin BOM, bytes originales)."""
    raw = path.read_bytes()
    return raw.decode("utf-8-sig").replace("\r\n", "\n"), raw


def write(path: Path, text: str, previous: bytes | None = None) -> None:
    """Escritura atomica. `previous` es lo leido antes; si es None el archivo no debe existir.

    Conserva los saltos de linea y el BOM del original.
    """
    check_secrets(text)
    if previous is not None:
        if b"\r\n" in previous:
            text = text.replace("\n", "\r\n")
        encoded = (b"\xef\xbb\xbf" if previous.startswith(b"\xef\xbb\xbf") else b"") + text.encode("utf-8")
    else:
        encoded = text.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    if previous is None and path.exists():
        raise ValueError(f"'{path.name}' ya existe: leela con read_note o amplia con append_to_note")
    temp = path.with_name(f".{path.stem[:40]}.{os.getpid()}.tmp")
    temp.write_bytes(encoded)
    try:
        current = path.read_bytes() if path.exists() else None
        if current != previous:
            raise ValueError(f"'{path.name}' cambio mientras se escribia: leela de nuevo antes de repetir")
        _replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _replace(temp: Path, path: Path) -> None:
    """En Windows un antivirus o la sincronizacion pueden retener el archivo un instante."""
    for attempt in range(5):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.2 * (attempt + 1))


def yaml_value(value: Any) -> str:
    """JSON es YAML valido: evita sorpresas con `:`, `#` o comillas. Las fechas, sin comillas."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    return json.dumps(value, ensure_ascii=False)


def set_properties(text: str, values: dict[str, Any]) -> str:
    """Cambia solo las propiedades indicadas, sin reescribir el resto del bloque."""
    match = re.match(r"\A---\n(.*?)\n---(\n|\Z)", text, re.DOTALL)
    if not match:
        raise ValueError("La nota no tiene propiedades (frontmatter)")
    lines = match.group(1).split("\n")
    for key, value in values.items():
        new = f"{key}: {yaml_value(value)}"
        for index, line in enumerate(lines):
            if line.startswith(f"{key}:"):
                lines[index] = new
                break
        else:
            lines.append(new)
    return "---\n" + "\n".join(lines) + "\n---" + match.group(2) + text[match.end():]


def append_under(text: str, heading: str, addition: str) -> str:
    """Anade al final de la seccion `heading` (o al final de la nota, creando el encabezado)."""
    addition = addition.strip("\n")
    if not heading:
        return f"{text.rstrip()}\n\n{addition}\n"
    lines = text.rstrip("\n").split("\n")
    fenced, start, level = False, None, 0
    for index, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        match = None if fenced else re.match(r"(#{1,6})\s+(.*?)\s*$", line)
        if not match:
            continue
        if start is None and match.group(2).lower() == heading.strip().lstrip("# ").lower():
            start, level = index, len(match.group(1))
        elif start is not None and len(match.group(1)) <= level:
            before = "\n".join(lines[:index]).rstrip()
            return f"{before}\n\n{addition}\n\n" + "\n".join(lines[index:]) + "\n"
    if start is None:
        return f"{text.rstrip()}\n\n## {heading.strip().lstrip('# ')}\n\n{addition}\n"
    return "\n".join(lines).rstrip() + f"\n\n{addition}\n"
