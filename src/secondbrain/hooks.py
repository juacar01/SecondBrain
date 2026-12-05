"""Hooks de git, como `graphify hook`: tras commit, cambio de rama, merge o rebase piden sincronizar.

El hook solo avisa al servicio y nunca hace fallar a git. Se inserta tras la primera linea de
un hook existente, entre marcas, para que se ejecute aunque el resto termine con `exit`.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

from secondbrain.skill import command_path

NAMES = ("post-commit", "post-checkout", "post-merge", "post-rewrite")
START, END = "# secondbrain-hook-start", "# secondbrain-hook-end"
BLOCK_RE = re.compile(rf"^{START}\n.*?^{END}\n", re.MULTILINE | re.DOTALL)
SHELL_RE = re.compile(r"^#!.*\b(sh|bash|dash|zsh)\b")


def _git(folder: Path, *args: str) -> str:
    try:
        result = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True,
                                encoding="utf-8", timeout=30)
    except FileNotFoundError as exc:
        raise ValueError("No encuentro git") from exc
    if result.returncode != 0:
        raise ValueError(f"{folder} no es un repositorio de git")
    return result.stdout.strip()


def hooks_dir(folder: Path) -> Path:
    common = (folder / _git(folder, "rev-parse", "--git-common-dir")).resolve()
    hooks = (folder / _git(folder, "rev-parse", "--git-path", "hooks")).resolve()
    if not hooks.is_relative_to(common):  # p. ej. Husky: la carpeta forma parte del repositorio
        raise ValueError(f"Este repositorio guarda sus hooks en {hooks} (core.hooksPath), que puede subirse a git. "
                         "No se toca: anade alli a mano 'secondbrain sync --background'")
    return hooks


def _block(hook: str, project: str) -> str:
    lines = ["(", '  [ "${SECONDBRAIN_SKIP_HOOK:-0}" = "1" ] && exit 0',
             "  GIT_DIR=${GIT_DIR:-$(git rev-parse --git-dir 2>/dev/null)}",
             '  [ -f "$GIT_DIR/commondir" ] && exit 0  # worktree enlazado']
    if hook != "post-rewrite":  # post-rewrite llega al terminar el rebase, aun con sus carpetas
        lines += ['  [ -d "$GIT_DIR/rebase-merge" ] && exit 0', '  [ -d "$GIT_DIR/rebase-apply" ] && exit 0']
    if hook == "post-checkout":
        lines.append('  [ "$3" = "1" ] || exit 0  # solo al cambiar de rama')
    lines += [f"  {shlex.quote(command_path().as_posix())} sync --background --project={shlex.quote(project)}"
              " </dev/null >/dev/null 2>&1 || true", ")"]
    return "\n".join([START, *lines, END]) + "\n"


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="surrogateescape") if path.is_file() else ""


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8", errors="surrogateescape"))
    path.chmod(path.stat().st_mode | 0o111)


def install(folder: Path, project: str) -> Path:
    if "\n" in project:
        raise ValueError("Nombre de proyecto no valido")
    directory = hooks_dir(folder)
    planned: list[tuple[Path, str]] = []
    for name in NAMES:  # primero se comprueban todos, para no dejar la instalacion a medias
        path = directory / name
        current = BLOCK_RE.sub("", _read(path))
        if current and not SHELL_RE.match(current):
            raise ValueError(f"{path} no es un script de shell: no se toca")
        first, _, rest = (current or "#!/bin/sh\n").partition("\n")
        planned.append((path, first + "\n" + _block(name, project) + rest))
    directory.mkdir(parents=True, exist_ok=True)
    for path, text in planned:
        if _read(path) != text:
            _write(path, text)
    return directory


def uninstall(folder: Path) -> list[str]:
    removed = []
    for name in NAMES:
        path = hooks_dir(folder) / name
        text = _read(path)
        rest = BLOCK_RE.sub("", text)
        if rest == text:
            continue
        if rest.strip() in ("", "#!/bin/sh"):
            path.unlink()
        else:
            _write(path, rest)
        removed.append(name)
    return removed


def status(folder: Path) -> dict[str, bool]:
    directory = hooks_dir(folder)
    return {name: bool(BLOCK_RE.search(_read(directory / name))) for name in NAMES}
