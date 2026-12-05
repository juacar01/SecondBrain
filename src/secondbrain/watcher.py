"""`secondbrain watch`: como `graphify watch`, vigila una carpeta desde una terminal y pide sincronizar."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path

from graphify.detect import CODE_EXTENSIONS, DOC_EXTENSIONS
from watchfiles import Change, watch

from secondbrain.extractors.code import is_excluded
from secondbrain.vault.location import HOME_DIR, find_vault

QUIET_MS = 3000  # espera sin cambios antes de sincronizar, como graphify
EXTENSIONS = CODE_EXTENSIONS | DOC_EXTENSIONS | {".json", ".jsonl"}
SKIP_DIRS = {".git", "node_modules", "target", "dist", "build", ".venv", "venv", "__pycache__",
             "graphify-out", "worktrees", ".obsidian", ".vault-meta"}


def _note_dirs(root: Path) -> tuple[str, ...]:
    vault = find_vault(root)
    return (HOME_DIR + "/",) + ((vault.path.relative_to(root).as_posix() + "/",) if vault else ())


def is_candidate(root: Path, change: Change, path: Path) -> bool:
    try:
        relative = path.relative_to(root).as_posix()
    except ValueError:
        return False
    if SKIP_DIRS.intersection(relative.split("/")):
        return False
    if relative.startswith(_note_dirs(root)):
        return path.suffix.lower() in (".md", ".json", ".jsonl") or path.is_dir()
    if is_excluded(relative):
        return False
    if path.suffix.lower() in EXTENSIONS:
        return True
    # carpetas creadas, movidas o borradas: solo llega el aviso de la carpeta
    return change != Change.modified and not path.suffix and (path.is_dir() or not path.exists())


def not_ignored(root: Path, paths: Iterable[Path]) -> list[str]:
    """Quita lo que git ignora (registros, salidas). Las notas cuentan aunque esten ignoradas."""
    relative = sorted({p.relative_to(root).as_posix() for p in paths})
    notes = _note_dirs(root)
    ask = [r for r in relative if not r.startswith(notes)]
    ignored: set[str] = set()
    if ask:
        try:
            result = subprocess.run(["git", "-C", str(root), "check-ignore", "-z", "--stdin"], capture_output=True,
                                    input="\0".join(ask).encode("utf-8"), timeout=30)
            ignored = set(result.stdout.decode("utf-8", errors="replace").split("\0"))
        except (OSError, subprocess.TimeoutExpired):
            pass  # sin git no se filtra
    return [r for r in relative if r not in ignored]


def _say(message: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {message}", flush=True)


def run(root: Path, sync: Callable[[], dict], quiet_ms: int = QUIET_MS) -> None:
    def trigger(reason: str) -> None:
        try:
            stats = sync()
            _say(f"Sincronizado ({reason}): {stats['files']} archivos")
        except Exception as exc:  # el servicio puede reiniciarse: se sigue vigilando
            _say(f"No se sincronizo ({reason}): {exc}")

    root = root.resolve()
    changes = watch(root, watch_filter=lambda change, path: is_candidate(root, change, Path(path)),
                    step=quiet_ms, debounce=max(60_000, quiet_ms), rust_timeout=500, yield_on_timeout=True)
    started = False
    try:
        for batch in changes:
            if not started:  # el vigilante ya escucha: lo que cambie desde ahora no se pierde
                started = True
                trigger("al empezar")
                _say(f"Vigilando {root}  (Ctrl+C para salir)")
            if batch and (paths := not_ignored(root, (Path(p) for _, p in batch))):
                trigger(paths[0] if len(paths) == 1 else f"{len(paths)} cambios")
    except KeyboardInterrupt:
        pass
    _say("Fin de la vigilancia")
