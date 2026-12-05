"""Donde esta el vault de un proyecto."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

HOME_DIR = ".SecondBrain"
PROJECT_FILE = "proyecto.json"


@dataclass(frozen=True)
class Vault:
    path: Path
    managed: bool  # creado por SecondBrain: se puede generar el backlog


def default_path(root: Path) -> Path:
    return root / HOME_DIR / f"{root.name}-vault"


def find_vault(root: str | Path) -> Vault | None:
    """Primero un vault que ya existiera (`vault/` de Obsidian); si no, el de `.SecondBrain`."""
    root = Path(root).resolve()
    existing = root / "vault"
    if (existing / ".obsidian").is_dir():
        return Vault(existing, managed=False)
    home = root / HOME_DIR
    recorded = None
    try:
        recorded = json.loads((home / PROJECT_FILE).read_text(encoding="utf-8")).get("vault")
    except (OSError, ValueError, AttributeError):
        pass
    candidates = [home / recorded] if isinstance(recorded, str) else []
    # tras clonar en una carpeta con otro nombre sigue valiendo el vault que venga
    candidates += [default_path(root), *sorted(home.glob("*-vault"))]
    for path in candidates:
        if path.is_dir() and path.resolve().is_relative_to(root):
            return Vault(path.resolve(), managed=True)
    return None
