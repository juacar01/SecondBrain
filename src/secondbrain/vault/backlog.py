"""Backlog Kanban: la nota de cada tarea manda; la tabla y el tablero se generan de ellas."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from secondbrain.vault import writer
from secondbrain.vault.location import Vault
from secondbrain.vault.markdown import split_frontmatter
from secondbrain.vault.writer import yaml_value

TASKS = "00-Dashboard/Backlog"
TABLE = "00-Dashboard/Backlog.md"
BOARD = "00-Dashboard/Backlog-Kanban.md"
MARK = "generated-by: secondbrain"
STATUSES = ("Backlog", "Ready", "In Progress", "In Review / QA", "Blocked", "Done")
WIP_LIMITS = {"Ready": 7, "In Progress": 2, "In Review / QA": 3}
PRIORITIES = ("P0", "P1", "P2", "P3")
# nombres abreviados que aparecen en notas escritas a mano o por otras herramientas
STATUS_ALIASES = {s.lower(): s for s in STATUSES} | {"in review": "In Review / QA", "review": "In Review / QA"}

TEMPLATE = """---
id: BL-XXX
type: backlog-item
title: titulo
category: feature
area: ""
priority: P2
status: Backlog
progress: "0/0"
created: AAAA-MM-DD
updated: AAAA-MM-DD
tags: [backlog, task-context]
---

# BL-XXX: titulo

## 1. Contexto y Objetivo

## 2. Criterios de Aceptacion
- [ ]

## 3. Estado Actual y Proximo Paso (Handoff para IA)
- **Estado actual:** Sin iniciar.
- **Proximo paso inmediato:**

## 4. Archivos y Simbolos Clave

## 5. Registro de Sesiones
| Fecha | Que se hizo | Que se encontro | Siguiente paso |
|---|---|---|---|
"""


def _require_managed(vault: Vault) -> None:
    table = vault.path / TABLE
    if not vault.managed or (table.exists() and MARK not in table.read_text(encoding="utf-8-sig")):
        raise ValueError("El backlog de este vault no lo genera SecondBrain: no se modifica para no perder"
                         " su formato. Editalo con las normas del propio proyecto")


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _tasks(vault: Vault) -> list[dict[str, Any]]:
    tasks = []
    for path in sorted((vault.path / TASKS).glob("BL-*.md")):
        match = re.match(r"BL-(\d+)", path.name)
        if not match:
            continue
        meta = split_frontmatter(path.read_text(encoding="utf-8-sig"))[0]
        status = str(meta.get("status") or "")
        heading = re.search(r"(?m)^# (?:BL-\d+\s*[:·-]\s*)?(.+)$", path.read_text(encoding="utf-8-sig"))
        priority = str(meta.get("priority") or "")
        tasks.append({"id": f"BL-{int(match.group(1)):03d}", "number": int(match.group(1)), "path": path,
                      "title": _one_line(meta.get("title") or (heading.group(1) if heading else path.stem)), "note": path.stem,
                      "status": STATUS_ALIASES.get(status.strip().lower(), status.strip() or "Backlog"),
                      "priority": priority if priority in PRIORITIES else "P2",
                      "category": _one_line(meta.get("category") or ""), "area": _one_line(meta.get("area") or ""),
                      "progress": _one_line(meta.get("progress") or "0/0")})
    return sorted(tasks, key=lambda t: (t["priority"], t["number"]))


def _next_number(vault: Vault, tasks: list[dict[str, Any]]) -> int:
    table = vault.path / TABLE
    recorded = split_frontmatter(table.read_text(encoding="utf-8-sig"))[0].get("next_id") if table.exists() else 1
    return max([recorded if isinstance(recorded, int) else 1, *(t["number"] + 1 for t in tasks)])


def regenerate(vault: Vault, next_id: int = 0) -> None:
    _require_managed(vault)
    tasks = _tasks(vault)
    next_id = max(next_id, _next_number(vault, tasks))
    table = ["---", "type: backlog", MARK, f"next_id: {next_id}", "---", "", "# Backlog", "",
             "Generado por SecondBrain a partir de la nota de cada tarea. Tablero: [[Backlog-Kanban]]"]
    board = ["---", "kanban-plugin: board", MARK, "---", ""]
    for status in STATUSES:
        # un estado desconocido no puede hacer desaparecer la tarea del tablero
        items = [t for t in tasks if (t["status"] if t["status"] in STATUSES else "Backlog") == status]
        limit = f" (WIP: {len(items)}/{WIP_LIMITS[status]})" if status in WIP_LIMITS else ""
        table += ["", f"## {status}{limit}", ""]
        if items:
            table += ["| ID | Titulo | Prioridad | Tipo | Area | Progreso | Nota |", "|---|---|---|---|---|---|---|"]
            table += [f"| {t['id']} | {t['title'].replace('|', '/')} | {t['priority']} | {t['category']} |"
                      f" {t['area']} | {t['progress']} | [[{t['note']}]] |" for t in items]
        board += [f"## {status}", ""]
        check = "x" if status == "Done" else " "
        board += [f"- [{check}] [[{t['note']}|{t['id']}]] · {t['title']} `{t['priority']}` `[{t['progress']}]`"
                  for t in items]
        board += [""]
    board += ["%% kanban:settings", "```", '{"kanban-plugin":"board"}', "```", "%%"]
    for relative, lines in ((TABLE, table), (BOARD, board)):
        path = vault.path / relative
        previous = path.read_bytes() if path.exists() else None
        writer.write(path, "\n".join(lines) + "\n", previous)


def _check_wip(tasks: list[dict[str, Any]], status: str, priority: str, task_id: str = "") -> None:
    used = sum(t["status"] == status and t["id"] != task_id for t in tasks)
    if status in WIP_LIMITS and used >= WIP_LIMITS[status] and priority != "P0":
        raise ValueError(f"Limite WIP de '{status}' alcanzado ({used}/{WIP_LIMITS[status]}). "
                         "Cierra o aparta otra tarea, o pregunta al usuario")


def add_task(vault: Vault, title: str, priority: str = "P2", category: str = "feature", area: str = "",
             context: str = "", criteria: list[str] | None = None, status: str = "Backlog") -> dict[str, Any]:
    _require_managed(vault)
    title = _one_line(title).replace("[", "(").replace("]", ")").replace("|", "/")
    if not title:
        raise ValueError("Falta el titulo")
    if priority not in PRIORITIES or status not in STATUSES:
        raise ValueError(f"priority debe ser {PRIORITIES} y status uno de {STATUSES}")
    writer.check_secrets(title, context, *(criteria or []))
    with writer.locks[vault.path]:
        tasks = _tasks(vault)
        _check_wip(tasks, status, priority)
        number = _next_number(vault, tasks)
        task_id, today = f"BL-{number:03d}", date.today().isoformat()
        checks = "\n".join(f"- [ ] {_one_line(c)}" for c in criteria or []) or "- [ ]"
        text = TEMPLATE.replace("BL-XXX", task_id).replace("AAAA-MM-DD", today)
        text = writer.set_properties(text, {"title": title, "category": _one_line(category), "area": _one_line(area),
                                            "priority": priority, "status": status,
                                            "progress": f"0/{len(criteria or [])}"})
        text = text.replace(f"# {task_id}: titulo", f"# {task_id}: {title}")
        text = text.replace("Criterios de Aceptacion\n- [ ]", f"Criterios de Aceptacion\n{checks}", 1)
        text = text.replace("## 1. Contexto y Objetivo\n", f"## 1. Contexto y Objetivo\n{context.strip()}\n")
        path = writer.note_path(vault, f"{TASKS}/{task_id}-{writer.slug(title)}")
        writer.write(path, text)
        regenerate(vault, number + 1)
    return {"id": task_id, "path": path.relative_to(vault.path).as_posix(), "status": status}


def _find(tasks: list[dict[str, Any]], task_id: str) -> dict[str, Any]:
    match = re.fullmatch(r"(?:BL-)?0*(\d+)", task_id.strip(), re.IGNORECASE)
    for task in tasks:
        if match and task["number"] == int(match.group(1)):
            return task
    raise ValueError(f"No existe la tarea '{task_id}'")


def update_task(vault: Vault, task_id: str, status: str = "", done: str = "", found: str = "",
                next_step: str = "", completed_criteria: list[int] | None = None) -> dict[str, Any]:
    """Cambia estado, marca criterios (numerados desde 1) y registra la sesion en una sola llamada."""
    _require_managed(vault)
    if status and status not in STATUSES:
        raise ValueError(f"status debe ser uno de {STATUSES}")
    writer.check_secrets(done, found, next_step)
    with writer.locks[vault.path]:
        tasks = _tasks(vault)
        task = _find(tasks, task_id)
        if status and status != task["status"]:
            _check_wip(tasks, status, task["priority"], task["id"])
        text, raw = writer.read(task["path"])

        section = re.search(r"(## 2\. Criterios[^\n]*\n)(.*?)(?=\n## |\Z)", text, re.DOTALL)
        progress = task["progress"]
        if section:
            lines = section.group(2).split("\n")
            boxes = [i for i, line in enumerate(lines) if re.match(r"\s*- \[[ xX]\] \S", line)]
            for number in completed_criteria or []:
                if not 1 <= number <= len(boxes):
                    raise ValueError(f"La tarea tiene {len(boxes)} criterios; no existe el {number}")
                lines[boxes[number - 1]] = lines[boxes[number - 1]].replace("- [ ]", "- [x]", 1)
            progress = f"{sum('- [ ]' not in lines[i] for i in boxes)}/{len(boxes)}"
            text = text[:section.start(2)] + "\n".join(lines) + text[section.end(2):]

        today = date.today().isoformat()
        for label, value in (("Estado actual", done), ("Proximo paso inmediato", next_step)):
            if value:
                text = re.sub(rf"(?m)^- \*\*{label}:\*\*.*$", lambda _: f"- **{label}:** {_one_line(value)}", text, count=1)
        if done or found or next_step:
            row = " | ".join(_one_line(v).replace("|", "/") or "-" for v in (today, done, found, next_step))
            text = writer.append_under(text, "5. Registro de Sesiones", f"| {row} |")
            # las filas de la tabla van seguidas, sin linea en blanco entre ellas
            text = re.sub(r"(\|[^\n]*\|)\n\n(?=\| \d{4}-)", r"\1\n", text)
        new_status = status or task["status"]
        text = writer.set_properties(text, {"status": new_status, "progress": progress, "updated": today})
        writer.write(task["path"], text, raw)
        regenerate(vault)
    return {"id": task["id"], "status": new_status, "progress": progress}


def list_tasks(vault: Vault, status: str = "") -> list[dict[str, Any]]:
    """Solo lee, asi que sirve tambien en un vault que ya existia y use la misma carpeta de tareas."""
    if not vault.managed and not (vault.path / TASKS).is_dir():
        raise ValueError(f"Este vault no tiene {TASKS}: consulta sus tareas con search o read_note")
    return [{k: t[k] for k in ("id", "title", "status", "priority", "category", "area", "progress")}
            | {"note": f"{TASKS}/{t['note']}.md"}
            for t in _tasks(vault) if (t["status"] == status if status else t["status"] != "Done")]
