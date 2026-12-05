"""Rutas JSON para los comandos de terminal.

No usan MCP a proposito: en algunos equipos un programa altera ese trafico.
La proteccion de Host y Origin de FastMCP las cubre igual que a `/mcp`.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from secondbrain import background, backup, ops
from secondbrain.semantic import SemanticIndex
from secondbrain.store import Store


def register(mcp: FastMCP, store: Store, data_dir: Path, semantic: SemanticIndex | None) -> None:
    syncer = background.Syncer(store, data_dir, semantic)

    def route(name: str, action: Callable[[dict[str, Any]], Any]) -> None:
        @mcp.custom_route(f"/api/{name}", methods=["POST"])
        async def handler(request: Request) -> JSONResponse:
            # exigir JSON obliga a una web ajena a pedir permiso (preflight), que no se concede
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return JSONResponse({"error": "Se requiere Content-Type: application/json"}, 415)
            try:
                body = await request.json()
                return JSONResponse({"result": await anyio.to_thread.run_sync(action, body)})
            except ops.Ambiguous as exc:
                return JSONResponse({"error": str(exc), "candidates": exc.candidates}, 409)
            except (ValueError, KeyError, TypeError, RuntimeError, OSError) as exc:
                return JSONResponse({"error": str(exc)}, 400)

    def project(body: dict[str, Any]) -> str:
        if body.get("project"):
            store.get_project(body["project"])
            return body["project"]
        return ops.resolve_project(store, body["cwd"])

    def projects(_: dict[str, Any]) -> list[dict[str, Any]]:
        result = store.list_projects()
        for item in result:
            item["last_auto_sync"] = background.last(store, item["name"])
        if semantic:
            for item in result:
                item["semantic"] = semantic.status(item["name"])
        return result

    def query(body: dict[str, Any]) -> dict[str, Any]:
        name = None if body.get("all") else project(body)
        return {"project": name, "results": ops.search(store, semantic, body["query"], name, int(body.get("limit", 8)))}

    def sync(body: dict[str, Any]) -> dict[str, Any]:
        name = project(body)
        if body.get("background"):
            syncer.request(name)
            return {"project": name, "queued": True}
        return {"project": name} | ops.sync(store, name, data_dir, semantic)

    def resolve(body: dict[str, Any]) -> dict[str, Any]:
        name = project(body)
        return {"project": name, "root": store.get_project(name)["root_path"]}

    def init(body: dict[str, Any]) -> dict[str, Any]:
        result = ops.init(store, body["cwd"], body.get("name", ""), bool(body.get("vault")))
        if semantic:
            semantic.schedule(result["project"])
        return result

    def make_backup(_: dict[str, Any]) -> dict[str, Any]:
        data, summary = backup.create(store)
        # el archivo lo escribe el comando: el servicio no recibe rutas donde guardar
        return summary | {"archive": base64.b64encode(data).decode("ascii")}

    def restore(body: dict[str, Any]) -> dict[str, Any]:
        report = backup.restore(store, base64.b64decode(body["archive"], validate=True), body.get("roots") or {},
                                body.get("base", ""), bool(body.get("dry_run")))
        if semantic and not report["dry_run"]:
            for name in report["projects"]:
                semantic.schedule(name)
        return report

    route("backup", make_backup)
    route("restore", restore)
    route("projects", projects)
    route("resolve", resolve)
    route("query", query)
    route("sync", sync)
    route("init", init)
    route("path", lambda b: ops.path(store, project(b), b["source"], b["target"]))
    route("explain", lambda b: ops.explain(store, project(b), b["name"]))
