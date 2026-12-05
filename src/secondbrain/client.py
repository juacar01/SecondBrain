"""Comandos de terminal: hablan con el servicio arrancado. Sin dependencias pesadas."""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from typing import Any

from secondbrain.config import Config

NOT_RUNNING = 3
AMBIGUOUS = 4


class CommandError(Exception):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))  # nunca por un proxy


def port_owner(port: int) -> str:
    """'libre', 'secondbrain' u 'otro' programa escuchando en el puerto."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    except OSError:
        return "libre"
    try:
        with _opener().open(f"http://127.0.0.1:{port}/health", timeout=5) as response:
            body = json.load(response)
        return "secondbrain" if body.get("status") == "ok" and "version" in body else "otro"
    except (OSError, ValueError, AttributeError):
        return "otro"


def occupied_message(port: int) -> str:
    return (f"El puerto {port} lo usa otro programa, no SecondBrain. Cierralo, o cambia el puerto con "
            "'start.bat setup' y vuelve a registrar el servicio en tus IA")


def call(config: Config, command: str, body: dict[str, Any], timeout: float = 60) -> Any:
    request = urllib.request.Request(f"http://127.0.0.1:{config.port}/api/{command}",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with _opener().open(request, timeout=timeout) as response:
            return json.load(response)["result"]
    except urllib.error.HTTPError as exc:
        if port_owner(config.port) == "otro":
            raise CommandError(occupied_message(config.port), NOT_RUNNING) from exc
        try:
            detail = json.load(exc)
        except ValueError:
            detail = {"error": f"El servicio respondio {exc.code}. ¿Esta actualizado? Reinicialo"}
        lines = [detail.get("error", f"Error {exc.code}")]
        lines += [f"  {c['id']}  ({c['kind']}, {_where(c)})" for c in detail.get("candidates", [])]
        raise CommandError("\n".join(lines), AMBIGUOUS if "candidates" in detail else 1) from exc
    except (ValueError, KeyError, TypeError) as exc:  # respondio algo que no es nuestro JSON
        raise CommandError(occupied_message(config.port), NOT_RUNNING) from exc
    except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
        raise CommandError(f"El servicio no responde en el puerto {config.port}: arrancalo con start.bat",
                           NOT_RUNNING) from exc


def _where(item: dict[str, Any]) -> str:
    if not item.get("file_path"):
        return "-"
    return f"{item['file_path']}:{item['start_line']}" if item.get("start_line") else item["file_path"]


def _render(command: str, result: Any) -> str:
    if command == "projects":
        return "\n".join(f"{p['name']}  nodos={p['nodes']} relaciones={p['edges']}"
                         f"{'  semantica=' + p['semantic'] if 'semantic' in p else ''}  {p['root_path']}"
                         for p in result) or "No hay proyectos: usa 'secondbrain init' en la carpeta de uno"
    if command == "query":
        lines = []
        for r in result["results"]:
            where = _where(r) + ("" if result["project"] else f"  [{r['project']}]")
            lines.append(f"{r['kind']:10} {r['name']}  ({where})")
            if text := " ".join(r.get("doc", "").split())[:160]:
                lines.append(f"           {text}")
        return "\n".join(lines) or "Sin resultados"
    if command == "path":
        if not result["found"]:
            return "No hay camino entre ambos"
        lines = [f"{result['nodes'][0]['name']}  ({_where(result['nodes'][0])})"]
        for previous, node, edge in zip(result["nodes"], result["nodes"][1:], result["edges"]):
            arrow = f"--{edge['relation']}-->" if edge["source"] == previous["id"] else f"<--{edge['relation']}--"
            lines.append(f"  {arrow} {node['name']}  ({_where(node)}) [{edge['confidence']}]")
        return "\n".join(lines)
    if command == "explain":
        node = result["node"]
        lines = [f"{node['name']}  [{node['kind']}]  {_where(node)}", f"id: {node['id']}"]
        if node["doc"]:
            lines.append(node["doc"][:600])
        if result["content"]:
            lines += ["", result["content"]]
        lines += ["", f"Relaciones ({len(result['relations'])}{'+' if result['truncated'] else ''}):"]
        lines += [f"  {'->' if r['outgoing'] else '<-'} {r['relation']:12} {r['name']}  ({_where(r)})"
                  for r in result["relations"]]
        return "\n".join(lines)
    return json.dumps(result, indent=2, ensure_ascii=False)


def run(config: Config, command: str, args: Any) -> str:
    body: dict[str, Any] = {"cwd": os.getcwd()}
    if getattr(args, "project", ""):
        body["project"] = args.project
    for key in ("query", "source", "target", "name", "limit", "all", "vault"):
        if (value := getattr(args, key, None)) not in (None, ""):
            body[key] = value
    # la primera sincronizacion de un proyecto grande puede tardar
    result = call(config, command, body, timeout=1800 if command in ("sync", "init") else 120)
    return json.dumps(result, ensure_ascii=False) if args.json else _render(command, result)
