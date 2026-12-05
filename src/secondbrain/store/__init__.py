"""Almacenes de SecondBrain."""

from secondbrain.store.base import Store
from secondbrain.store.sqlite import SqliteStore

__all__ = ["Store", "SqliteStore"]
