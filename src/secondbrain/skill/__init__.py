"""Instala la skill /secondbrain de Claude Code."""

from __future__ import annotations

import sys
from pathlib import Path

MARK = "instalado por 'secondbrain skill'"
SOURCE = Path(__file__).with_name("SKILL.md")


def default_dir() -> Path:
    return Path.home() / ".claude" / "skills" / "secondbrain"


def command_path() -> Path:
    """El ejecutable de esta instalacion: sirve sin depender del PATH."""
    return Path(sys.executable).with_name("secondbrain.exe" if sys.platform == "win32" else "secondbrain")


def install(folder: Path | None = None) -> Path:
    """Escribe SKILL.md con la ruta del comando de esta instalacion. No pisa una skill ajena."""
    target = (folder or default_dir()) / "SKILL.md"
    if target.exists() and MARK not in target.read_text(encoding="utf-8", errors="replace"):
        raise ValueError(f"Ya hay otra skill en {target}: muevela antes de instalar")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(SOURCE.read_text(encoding="utf-8").replace("{{COMANDO}}", command_path().as_posix()),
                      encoding="utf-8", newline="\n")
    return target
