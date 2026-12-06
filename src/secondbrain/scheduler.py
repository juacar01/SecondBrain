"""Copias de seguridad automaticas (opcionales: `backup_hours` en la configuracion, 0 = desactivadas).

Escribe `secondbrain-auto-<fecha>.zip` en `<datos>/backups` y solo borra, al rotar, las que lleva ese nombre:
las copias manuales no se tocan nunca.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from pathlib import Path

from secondbrain import backup
from secondbrain.store import Store

PREFIX = "secondbrain-auto-"
CHECK_SECONDS = 300


def auto_backups(folder: Path) -> list[Path]:
    """Las copias automaticas, de la mas antigua a la mas reciente."""
    return sorted(folder.glob(f"{PREFIX}*.zip"), key=lambda p: p.stat().st_mtime) if folder.is_dir() else []


def due(folder: Path, hours: int, now: float | None = None) -> bool:
    existing = auto_backups(folder)
    return not existing or (now or time.time()) - existing[-1].stat().st_mtime >= hours * 3600


def run_once(store: Store, data_dir: Path, keep: int) -> Path:
    folder = data_dir / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    data, _ = backup.create(store, data_dir)
    target = folder / f"{PREFIX}{datetime.now():%Y%m%d-%H%M%S}.zip"
    temp = target.with_suffix(".tmp")
    temp.write_bytes(data)
    os.replace(temp, target)  # una copia a medias nunca tiene nombre de copia
    for old in auto_backups(folder)[:-max(1, keep)]:
        old.unlink(missing_ok=True)
    return target


class BackupScheduler:
    def __init__(self, store: Store, data_dir: Path, hours: int, keep: int) -> None:
        self.store, self.data_dir, self.hours, self.keep = store, data_dir, hours, keep
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="backup-scheduler")

    def start(self) -> None:
        if self.hours > 0:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=10)  # que no cierre el almacen a mitad de una copia

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if due(self.data_dir / "backups", self.hours):
                    print(f"Copia automatica: {run_once(self.store, self.data_dir, self.keep).name}", flush=True)
            except Exception as exc:  # una copia fallida no debe parar el servicio
                print(f"Copia automatica fallida: {exc}", flush=True)
            self._stop.wait(CHECK_SECONDS)
