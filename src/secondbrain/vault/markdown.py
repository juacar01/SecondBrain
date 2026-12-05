"""Lectura de notas Markdown de Obsidian (sin gastar tokens)."""

from __future__ import annotations

import re
from typing import Any

import yaml

FRONTMATTER_RE = re.compile(r"\A﻿?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
WIKILINK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")
CODE_SPAN_RE = re.compile(r"`([^`\n]{3,120})`")
FENCE_RE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.DOTALL | re.MULTILINE)


def split_frontmatter(text: str) -> tuple[dict[str, Any], str, int]:
    """(propiedades, cuerpo, numero de linea donde empieza el cuerpo)."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text.removeprefix("﻿"), 1
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        meta = None
    return (meta if isinstance(meta, dict) else {}), text[match.end():], text[:match.end()].count("\n") + 1


def link_target(raw: str) -> str:
    """`carpeta/Nota#seccion|alias` -> `nota`."""
    target = raw.split("|", 1)[0].split("#", 1)[0].rstrip("\\").strip()
    return target.rsplit("/", 1)[-1].removesuffix(".md").lower()


def sections(body: str, first_line: int) -> list[tuple[str, int, int, str]]:
    """(titulo, linea inicial, linea final, texto) de cada encabezado."""
    found: list[tuple[str, int, int, str]] = []
    title, start, lines, fenced = "", first_line, [], False

    def close(end: int) -> None:
        if title:
            found.append((title, start, end, "\n".join(lines).strip()))

    number = first_line - 1
    for number, line in enumerate(body.splitlines(), first_line):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        heading = None if fenced else HEADING_RE.match(line)
        if heading:
            close(number - 1)
            title, start, lines = heading.group(2), number, []
        else:
            lines.append(line)
    close(number)
    return found
