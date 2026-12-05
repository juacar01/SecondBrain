"""Configuracion local: carpeta de datos y puerto."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PORT = 8765


def home_dir() -> Path:
    """Carpeta del repositorio si se ejecuta desde el; si no, ~/.secondbrain."""
    override = os.environ.get("SECONDBRAIN_HOME")
    if override:
        return Path(override)
    repo = Path(__file__).resolve().parents[2]
    return repo if (repo / "pyproject.toml").is_file() else Path.home() / ".secondbrain"


@dataclass
class Config:
    data_dir: Path
    port: int = DEFAULT_PORT
    semantic: bool = True

    @property
    def database(self) -> Path:
        return self.data_dir / "secondbrain.db"

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"


def config_file() -> Path:
    return home_dir() / "secondbrain.local.json"


def load_config() -> Config | None:
    path = config_file()
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    data_dir = Path(raw.get("data_dir", "data"))
    # Una ruta relativa se resuelve contra la carpeta de SecondBrain, para poder moverla.
    if not data_dir.is_absolute():
        data_dir = home_dir() / data_dir
    return Config(data_dir, int(raw.get("port", DEFAULT_PORT)), bool(raw.get("semantic_search", True)))


def save_config(data_dir: str, port: int, semantic: bool = True) -> Config:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"data_dir": data_dir, "port": port, "semantic_search": semantic}, indent=2), encoding="utf-8")
    config = load_config()
    assert config is not None
    return config
