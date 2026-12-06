"""Interfaz web local: archivos estaticos del paquete, sin CDN ni compilacion.

Los datos que muestra vienen de codigo y notas de terceros: la pagina los pinta solo con textContent y la
politica de seguridad impide cargar o ejecutar nada que no sea de este mismo servicio.
"""

from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import Response

WEB_DIR = Path(__file__).parent / "static"
ASSETS = {  # ruta publica -> (archivo, tipo). Lista cerrada: no se sirve nada mas.
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
}
HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                                "form-action 'none'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def register(mcp: FastMCP) -> None:
    def serve(file: str, media: str):
        async def handler(_: Request) -> Response:
            return Response((WEB_DIR / file).read_bytes(), media_type=media, headers=HEADERS)
        return handler

    for route, (file, media) in ASSETS.items():
        mcp.custom_route(route, methods=["GET"])(serve(file, media))
