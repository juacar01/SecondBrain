"""Comandos de terminal: hablan con el servicio arrancado. Sin dependencias pesadas."""

from __future__ import annotations

import base64
import http.client
import json
import os
import socket
import urllib.request
from datetime import datetime
from pathlib import Path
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


def _not_running(port: int) -> CommandError:
    return CommandError(f"El servicio no responde en el puerto {port}: arrancalo con start.bat", NOT_RUNNING)


def _post(port: int, path: str, payload: bytes, timeout: float) -> tuple[int, bytes]:
    # No usar urllib: siempre pide 'Connection: close' y en algunos equipos eso corta las respuestas grandes
    # (la copia de seguridad). http.client no la pide y tampoco pasa nunca por un proxy.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        try:
            connection.connect()
        except OSError as exc:
            raise _not_running(port) from exc
        try:
            connection.request("POST", path, payload, {"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, response.read()
        except TimeoutError as exc:
            raise CommandError(f"El servicio no ha contestado en {timeout:g} s; puede que siga trabajando",
                               NOT_RUNNING) from exc
        except (OSError, http.client.HTTPException) as exc:
            if port_owner(port) == "otro":
                raise CommandError(occupied_message(port), NOT_RUNNING) from exc
            raise CommandError(f"Se corto la conexion con el servicio antes de recibir la respuesta "
                               f"({type(exc).__name__}). Comprueba que sigue arrancado y repite",
                               NOT_RUNNING) from exc
    finally:
        connection.close()


def call(config: Config, command: str, body: dict[str, Any], timeout: float = 60) -> Any:
    status, raw = _post(config.port, f"/api/{command}", json.dumps(body).encode(), timeout)
    if status == 200:
        try:
            return json.loads(raw)["result"]
        except (ValueError, KeyError, TypeError) as exc:  # respondio algo que no es nuestro JSON
            raise CommandError(occupied_message(config.port), NOT_RUNNING) from exc
    if port_owner(config.port) == "otro":
        raise CommandError(occupied_message(config.port), NOT_RUNNING)
    try:
        detail = json.loads(raw)
    except ValueError:
        detail = {"error": f"El servicio respondio {status}. ¿Esta actualizado? Reinicialo"}
    lines = [detail.get("error", f"Error {status}")]
    lines += [f"  {c['id']}  ({c['kind']}, {_where(c)})" for c in detail.get("candidates", [])]
    raise CommandError("\n".join(lines), AMBIGUOUS if "candidates" in detail else 1)


def _where(item: dict[str, Any]) -> str:
    if not item.get("file_path"):
        return "-"
    return f"{item['file_path']}:{item['start_line']}" if item.get("start_line") else item["file_path"]


def _warnings(item: dict[str, Any]) -> str:
    return "".join(f"{chr(10)}    aviso: {w}" for w in item["warnings"])


def _documents(result: list[dict[str, Any]]) -> str:
    lines = []
    for d in result:
        pages = f", {d['pages']} paginas" if d["pages"] else ""
        lines.append(f"{d['name']}  ({d['chars']} caracteres{pages})" + _warnings(d))
    return chr(10).join(lines) or "Sin documentos"


def _ingest(result: dict[str, Any]) -> str:
    items = result["ingested"] if "ingested" in result else [result]
    lines = [f"{i['name']}: {i['state']}, {i['sections']} secciones" + _warnings(i) for i in items]
    lines += [f"{f['file']}: ERROR {f['error']}" for f in result.get("failed", [])]
    if not lines:
        lines = [f"Inbox vacio: deja archivos en {result['inbox']}"]
    return chr(10).join(lines)


def _render(command: str, result: Any) -> str:
    if command == "projects":
        lines = []
        for p in result:
            lines.append(f"{p['name']}  nodos={p['nodes']} relaciones={p['edges']}"
                         f"{'  semantica=' + p['semantic'] if 'semantic' in p else ''}  {p['root_path']}")
            if auto := p.get("last_auto_sync"):
                lines.append(f"    sync automatica {auto['at']}: {'bien' if auto['ok'] else auto['error']}")
        return "\n".join(lines) or "No hay proyectos: usa 'secondbrain init' en la carpeta de uno"
    if command == "links":
        return chr(10).join(f"{x['source']} --{x['relation']}--> {x['target']}" + (f"  ({x['note']})" if x["note"] else "")
                         for x in result) or "No hay relaciones entre proyectos: usa 'secondbrain link A B'"
    if command == "link":
        return f"{result['source']} --{result['relation']}--> {result['target']}"
    if command == "unlink":
        return f"Quitadas {result['removed']} relaciones"
    if command == "documents":
        return _documents(result)
    if command == "delete_document":
        return f"Quitado {result['name']} ({result['removed_nodes']} nodos)"
    if command == "ingest":
        return _ingest(result)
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


def _backup(config: Config, args: Any) -> str:
    name = f"secondbrain-{args.proyecto + '-' if getattr(args, 'proyecto', '') else ''}{datetime.now():%Y%m%d-%H%M%S}.zip"
    # por defecto en la carpeta de datos: la copia lleva TODOS los proyectos y no debe acabar en el git de uno
    target = Path(args.file).resolve() if args.file else (config.data_dir / "backups" / name).resolve()
    for project in call(config, "projects", {}):
        root = project["root_path"]
        if getattr(args, "proyecto", "") and project["name"] != args.proyecto:
            continue
        if args.file and not args.aqui and root and target.is_relative_to(Path(root).resolve()):
            raise CommandError(f"Ese destino esta dentro del proyecto '{project['name']}' y la copia lleva "
                               "todos tus proyectos. Elige otra carpeta, o anade --aqui")
    if target.exists():
        raise CommandError(f"Ya existe {target}: indica otro nombre")
    result = call(config, "backup", {"project": args.proyecto} if getattr(args, "proyecto", "") else {}, timeout=600)
    data = base64.b64decode(result.pop("archive"))
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    except OSError as exc:
        raise CommandError(f"No se pudo escribir {target}: {exc}") from exc
    result |= {"file": str(target), "bytes": len(data)}
    if args.json:
        return json.dumps(result, ensure_ascii=False)
    return (f"Copia creada: {target} ({len(data) / 1e6:.1f} MB)\n"
            f"{result['projects']} proyectos, {result['nodes']} nodos, {result['files']} archivos de notas.\n"
            + (f"AVISO: {result['skipped']} notas de mas de 2 MB no entran en la copia.\n" if result["skipped"] else "")
            +             "Contiene tus notas y aportes: guardala como algo privado. No incluye codigo ni modelos.")


def _restore(config: Config, args: Any) -> str:
    try:
        archive = base64.b64encode(Path(args.file).read_bytes()).decode("ascii")
        roots = dict(item.split("=", 1) for item in args.ruta)
    except OSError as exc:
        raise CommandError(f"No se puede leer {args.file}: {exc}") from exc
    except ValueError as exc:
        raise CommandError("--ruta se escribe como nombre=carpeta") from exc
    body = {"archive": archive, "roots": {k: str(Path(v).resolve()) for k, v in roots.items()},
            "base": str(Path(args.base).resolve()) if args.base else ""}
    preview = call(config, "restore", body | {"dry_run": True}, timeout=600)
    if preview["missing_folders"] and not args.sin_carpeta:
        lines = ["No encuentro en este equipo la carpeta de estos proyectos:"]
        lines += [f"  {m['name']}  (estaba en {m['root_path']})" for m in preview["missing_folders"]]
        lines.append("Indica --base carpeta, --ruta nombre=carpeta, o --sin-carpeta para restaurar solo sus datos"
                     " (sus notas no se escribiran). No se ha cambiado nada.")
        raise CommandError("\n".join(lines))
    report = call(config, "restore", body, timeout=1800)
    if args.json:
        return json.dumps(report, ensure_ascii=False)
    return (f"Restaurados {len(report['projects'])} proyectos: {', '.join(report['projects'])}\n"
            f"Archivos escritos: {report['files_written']}; ya existian y no se han tocado: {report['files_kept']}.\n"
            "Ejecuta 'secondbrain sync' en cada proyecto. Lo que borraras despues de hacer la copia puede reaparecer.")


def _hook(config: Config, args: Any) -> str:
    from secondbrain import hooks

    here = Path.cwd()
    try:
        if args.action == "install":
            body = {"cwd": str(here)} | ({"project": args.project} if args.project else {})
            name = call(config, "resolve", body)["project"]
            folder = hooks.install(here, name)
            return f"Hooks de '{name}' instalados en {folder}: {', '.join(hooks.NAMES)}"
        if args.action == "uninstall":
            removed = hooks.uninstall(here)
            return f"Quitados: {', '.join(removed)}" if removed else "No habia hooks de SecondBrain"
        return "\n".join(f"{n}: {'instalado' if ok else 'no'}" for n, ok in hooks.status(here).items())
    except (ValueError, OSError) as exc:
        raise CommandError(str(exc)) from exc


def _watch(config: Config, args: Any) -> str:
    from secondbrain import watcher  # carga graphify: solo para este comando

    body = {"cwd": os.getcwd()} | ({"project": args.project} if args.project else {})
    found = call(config, "resolve", body)
    if not found["root"] or not Path(found["root"]).is_dir():
        raise CommandError(f"El proyecto '{found['project']}' no tiene carpeta en este equipo")
    watcher.run(Path(found["root"]), lambda: call(config, "sync", {"project": found["project"]}, timeout=1800))
    return ""


def run(config: Config, command: str, args: Any) -> str:
    if command == "watch":
        return _watch(config, args)
    if command == "hook":
        return _hook(config, args)
    if command == "backup":
        return _backup(config, args)
    if command == "restore":
        return _restore(config, args)
    body: dict[str, Any] = {"cwd": os.getcwd()}
    if getattr(args, "project", ""):
        body["project"] = args.project
    for key in ("query", "source", "target", "name", "limit", "all", "vault", "file", "ocr", "relation", "note"):
        if (value := getattr(args, key, None)) not in (None, ""):
            body[key] = value
    # la primera sincronizacion de un proyecto grande puede tardar
    timeout = 3600 if command == "ingest" else 1800 if command in ("sync", "init") else 120
    if getattr(args, "background", False):
        body["background"], timeout = True, 3  # lo usan los hooks: no pueden hacer esperar a git
    if command == "documents" and getattr(args, "borrar", ""):
        command, body["document"] = "delete_document", args.borrar
    result = call(config, command, body, timeout=timeout)
    if args.json:
        return json.dumps(result, ensure_ascii=False)
    if command == "sync" and result.get("queued"):
        return f"Sincronizacion de '{result['project']}' encargada: mira 'secondbrain projects'"
    return _render(command, result)
