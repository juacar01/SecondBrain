"""Acceso a archivos de los proyectos, limitado a su raiz."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 2_000_000
MAX_LINES = 300
SECRET_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36,}"
    r"|\bgithub_pat_\w{40,}|\bsk-[A-Za-z0-9_-]{20,}|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}")
SECRET_DIRS = {".ssh", ".aws", ".gnupg"}

# Nunca se indexan ni se leen, aunque el proyecto no los excluya.
SENSITIVE_RE = re.compile(
    r"(^|/)(claves?|licencias?|licenses?|secrets?|credentials?|private|certs?|\.ssh|\.aws)(/|$)"
    r"|\.(pem|key|pfx|p12|keystore)$"
    r"|(^|/)\.env"
    r"|(clave|secret|password|passwd|credential|token|licencia|private)[^/]*\.(json|ya?ml|toml|ini|cfg|txt)$",
    re.IGNORECASE)


def check_root(root_path: str) -> str:
    """Valida la raiz de un proyecto. Rechaza discos enteros y la carpeta de usuario o superiores."""
    if not root_path:
        return ""
    root = Path(root_path).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise ValueError(f"root_path debe ser una carpeta existente con ruta absoluta: {root_path}")
    root = root.resolve()
    if root.parent == root or Path.home().resolve().is_relative_to(root):
        raise ValueError("root_path es demasiado amplia: indica la carpeta del proyecto")
    if SECRET_DIRS & {part.lower() for part in root.parts} or SENSITIVE_RE.search(root.name):
        raise ValueError("root_path parece una carpeta de claves o credenciales")
    return str(root)


def read_node_content(project: dict[str, Any], node: dict[str, Any], context_lines: int = 3) -> dict[str, Any]:
    """Devuelve solo las lineas del nodo."""
    if not project["root_path"] or not node["file_path"]:
        raise ValueError("El proyecto no tiene root_path o el nodo no tiene file_path")
    root = Path(project["root_path"]).resolve()
    path = (root / node["file_path"]).resolve()  # resolve sigue enlaces antes de comprobar
    if not path.is_relative_to(root):
        raise ValueError("El archivo queda fuera de la raiz del proyecto")
    if SENSITIVE_RE.search(path.relative_to(root).as_posix()):
        raise ValueError(f"Archivo sensible: no se lee {node['file_path']}")
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"No se puede leer (no existe o es demasiado grande): {node['file_path']}")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    context_lines = max(0, min(context_lines, 20))
    start = max(1, (node["start_line"] or 1) - context_lines)
    last = node["end_line"] or node["start_line"] or len(lines)
    end = min(len(lines), last + context_lines, start + MAX_LINES - 1)
    return {"file_path": node["file_path"], "line_range": f"{start}-{end}",
            "content": "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))}
