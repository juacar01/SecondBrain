"""Aplicacion HTTP: MCP en /mcp y estado en /health."""

from __future__ import annotations

from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse

from secondbrain import __version__, api, web
from secondbrain.mcp_server import build_mcp
from secondbrain.semantic import SemanticIndex
from secondbrain.store import Store

HOST = "127.0.0.1"  # solo este equipo


def create_app(store: Store, data_dir: Path, semantic: SemanticIndex | None = None):
    mcp = build_mcp(store, data_dir, semantic)
    api.register(mcp, store, data_dir, semantic)
    web.register(mcp)

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__})

    # Rechaza peticiones con Host u Origin ajenos (webs que intenten llamar al servicio local).
    return mcp.http_app(path="/mcp", host_origin_protection=True)
