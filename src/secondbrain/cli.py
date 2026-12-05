"""Punto de entrada: configurar, arrancar y mostrar la conexion MCP."""

from __future__ import annotations

import argparse
import json
import sys

import uvicorn

from secondbrain import __version__
from secondbrain.app import HOST, create_app
from secondbrain.config import DEFAULT_PORT, Config, load_config, save_config
from secondbrain.store import SqliteStore


def client_help(config: Config) -> str:
    generic = json.dumps({"mcpServers": {"secondbrain": {"url": config.url}}}, indent=2)
    return (f"Claude Code:\n  claude mcp add --transport http secondbrain {config.url}\n\n"
            f"Cursor y otros clientes con MCP por HTTP:\n{generic}\n")


def _ask(question: str, default: str) -> str:
    if not sys.stdin.isatty():
        return default
    try:
        return input(f"{question} [{default}]: ").strip() or default
    except EOFError:  # en Windows, NUL cuenta como terminal
        return default


def setup() -> Config:
    """Configurador basico. El completo (almacen Docker y OCR) llega en fases posteriores."""
    current = load_config()
    print("Configuracion de SecondBrain\n")
    data_dir = _ask("Carpeta de datos", str(current.data_dir) if current else "data")
    while True:
        answer = _ask("Puerto", str(current.port if current else DEFAULT_PORT))
        if answer.isdigit() and 1024 <= int(answer) <= 65535:
            break
        print("Indica un numero entre 1024 y 65535.")
    config = save_config(data_dir, int(answer))
    print(f"\nDatos en: {config.data_dir}\n\n{client_help(config)}")
    return config


def serve(config: Config) -> None:
    store = SqliteStore(config.database)
    print(f"SecondBrain {__version__} en {config.url}  (Ctrl+C para salir)", flush=True)
    try:
        uvicorn.run(create_app(store, config.data_dir), host=HOST, port=config.port, log_level="warning")
    finally:
        store.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="secondbrain")
    parser.add_argument("command", nargs="?", default="start", choices=["start", "setup", "serve", "mcp-config"],
                        help="start (por defecto): configura la primera vez y arranca")
    command = parser.parse_args(argv).command
    if command == "setup":
        setup()
        return
    config = load_config() or setup()
    if command == "mcp-config":
        print(client_help(config))
        return
    serve(config)
