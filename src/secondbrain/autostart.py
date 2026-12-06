"""Arranque opcional con la sesion de Windows: un .vbs en la carpeta Inicio que lanza `start.bat serve` oculto.

No se instala solo: lo pide el usuario con `secondbrain autostart install`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from secondbrain.config import home_dir

NAME = "SecondBrain.vbs"
MARK = "' SecondBrain autostart"


def startup_folder() -> Path:
    appdata = os.environ.get("APPDATA")
    if sys.platform != "win32" or not appdata:
        raise ValueError("El arranque automatico solo esta disponible en Windows (o indica --carpeta)")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _target(folder: Path | None) -> Path:
    return (folder or startup_folder()) / NAME


def script() -> str:
    bat = home_dir() / "start.bat"
    if not bat.is_file():
        raise ValueError(f"No encuentro {bat}")
    command = f'cmd /c ""{bat}" serve"'
    return (f'{MARK}\r\nCreateObject("WScript.Shell").Run "{command.replace(chr(34), chr(34) * 2)}", 0, False\r\n')


def status(folder: Path | None = None) -> bool:
    path = _target(folder)
    return path.is_file() and MARK in path.read_text(encoding="utf-8", errors="replace")


def install(folder: Path | None = None) -> Path:
    path = _target(folder)
    if path.exists() and not status(folder):
        raise ValueError(f"{path} existe y no es de SecondBrain: no lo toco")
    text = script()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")
    return path


def uninstall(folder: Path | None = None) -> bool:
    path = _target(folder)
    if not path.exists():
        return False
    if not status(folder):
        raise ValueError(f"{path} no es de SecondBrain: no lo toco")
    path.unlink()
    return True
