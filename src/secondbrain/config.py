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
    backup_hours: int = 0  # copias automaticas cada N horas; 0 = desactivadas
    backup_keep: int = 7
    store: str = "sqlite"  # "sqlite" o "docker" (Neo4j + Qdrant)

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
    return Config(data_dir, int(raw.get("port", DEFAULT_PORT)), bool(raw.get("semantic_search", True)),
                  max(0, int(raw.get("backup_hours", 0))), max(1, int(raw.get("backup_keep", 7))),
                  "docker" if raw.get("store") == "docker" else "sqlite")


def save_config(data_dir: str, port: int, semantic: bool = True, backup_hours: int = 0,
                backup_keep: int = 7, store: str = "sqlite") -> Config:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    values = {"data_dir": data_dir, "port": port, "semantic_search": semantic}
    if backup_hours:  # solo se escribe si se activa: el archivo de quien no la usa no cambia
        values |= {"backup_hours": backup_hours, "backup_keep": backup_keep}
    if store == "docker":
        values["store"] = "docker"
    path.write_text(json.dumps(values, indent=2), encoding="utf-8")
    config = load_config()
    assert config is not None
    return config
