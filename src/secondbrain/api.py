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

from secondbrain import background, backup, documents, jobs, links, ops
from secondbrain.vault import backlog, notes
from secondbrain.semantic import SemanticIndex
from secondbrain.store import Store


def register(mcp: FastMCP, store: Store, data_dir: Path, semantic: SemanticIndex | None) -> None:
    syncer = background.Syncer(store, data_dir, semantic)
    ingester = jobs.IngestQueue(store, data_dir, semantic)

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
            item["syncing"] = syncer.running(item["name"])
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

    def make_backup(body: dict[str, Any]) -> dict[str, Any]:
        data, summary = backup.create(store, data_dir, str(body.get("project") or ""))
        # el archivo lo escribe el comando: el servicio no recibe rutas donde guardar
        return summary | {"archive": base64.b64encode(data).decode("ascii")}

    def restore(body: dict[str, Any]) -> dict[str, Any]:
        report = backup.restore(store, base64.b64decode(body["archive"], validate=True), body.get("roots") or {},
                                body.get("base", ""), bool(body.get("dry_run")), data_dir)
        if semantic and not report["dry_run"]:
            for name in report["projects"]:
                semantic.schedule(name)
        return report

    BRIEF = ("id", "kind", "name", "file_path", "start_line")

    def graph(body: dict[str, Any]) -> dict[str, Any]:
        """Vecindad de un nodo, siempre acotada: la web nunca recibe el grafo entero."""
        name = project(body)
        node = ops.resolve_node(store, name, body["node"])
        depth = max(1, min(int(body.get("depth", 1)), 2))
        near = store.neighbors(name, node["id"], depth, max(1, min(int(body.get("limit", 60)), 120)))
        found = [{k: node[k] for k in BRIEF} | {"distance": 0}] + [{k: n[k] for k in BRIEF + ("distance",)}
                                                                   for n in near["neighbors"]]
        ids = {n["id"] for n in found}
        edges = [{k: e[k] for k in ("source", "target", "relation", "confidence")}
                 for e in near["edges"] if e["source"] in ids and e["target"] in ids]
        return {"project": name, "start": node["id"], "nodes": found, "edges": edges, "truncated": near["truncated"]}

    def top(body: dict[str, Any]) -> dict[str, Any]:
        name = project(body)
        return {"project": name, "nodes": store.god_nodes(name, max(1, min(int(body.get("limit", 25)), 60)))}

    def list_notes(body: dict[str, Any]) -> dict[str, Any]:
        return notes.list_notes(store.get_project(project(body)))

    def read_note(body: dict[str, Any]) -> dict[str, Any]:
        return notes.read_note(store.get_project(project(body)), str(body["note"]), int(body.get("offset", 0)))

    def list_backlog(body: dict[str, Any]) -> list[dict[str, Any]]:
        return backlog.list_tasks(notes.require_vault(store.get_project(project(body))), str(body.get("status", "")))

    def ingest(body: dict[str, Any]) -> dict[str, Any]:
        name = project(body)
        if body.get("file"):
            file = Path(body["file"])
            if not file.is_absolute():
                file = Path(body.get("cwd", ".")) / file
            result: dict[str, Any] = documents.ingest(store, data_dir, name, str(file), bool(body.get("ocr")))
        else:
            result = documents.ingest_inbox(store, data_dir, name, bool(body.get("ocr")))
        if semantic:
            semantic.schedule(name)
        return result

    MAX_UPLOAD_B64 = 70_000_000  # 50 MB en base64

    def upload(body: dict[str, Any]) -> dict[str, Any]:
        name = project(body)
        data = str(body["data"])
        if len(data) > MAX_UPLOAD_B64:
            raise ValueError("El archivo es demasiado grande")
        ocr = bool(body.get("ocr"))
        target = documents.save_upload(data_dir, name, str(body["name"]), base64.b64decode(data, validate=True), ocr)
        return ingester.submit(name, str(target), ocr)

    route("upload", upload)
    route("jobs", lambda b: ingester.list(project(b)))
    route("ingest", ingest)
    route("documents", lambda b: documents.list_documents(data_dir, project(b)))
    route("delete_document", lambda b: documents.delete(store, data_dir, project(b), str(b["document"])))
    route("graph", graph)
    route("top", top)
    route("notes", list_notes)
    route("note", read_note)
    route("backlog", list_backlog)
    route("backup", make_backup)
    route("restore", restore)
    route("projects", projects)
    route("links", lambda b: links.list_links(store, b.get("project", "")))
    route("link", lambda b: links.link(store, b["source"], b["target"], b.get("relation") or "relacionado_con",
                                       b.get("note", "")))
    route("unlink", lambda b: links.unlink(store, b["source"], b["target"], b.get("relation", "")))
    route("resolve", resolve)
    route("query", query)
    route("sync", sync)
    route("init", init)
    route("path", lambda b: ops.path(store, project(b), b["source"], b["target"]))
    route("explain", lambda b: ops.explain(store, project(b), b["name"]))
