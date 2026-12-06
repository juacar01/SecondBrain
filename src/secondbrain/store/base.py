"""Interfaz comun de los almacenes (SQLite ahora; Neo4j + Qdrant en la fase 6)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from typing import Any

from secondbrain.models import EdgeIn, NodeIn

# Version del formato de intercambio usado por las copias de seguridad.
EXPORT_FORMAT = 1


class Store(ABC):
    """Todo dato pertenece a un proyecto. Las implementaciones deben ser seguras entre hilos."""

    @abstractmethod
    def close(self) -> None: ...

    # Proyectos
    @abstractmethod
    def create_project(self, name: str, description: str = "", root_path: str = "") -> dict[str, Any]: ...

    @abstractmethod
    def get_project(self, name: str) -> dict[str, Any]: ...

    @abstractmethod
    def list_projects(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def set_root(self, name: str, root_path: str) -> None: ...

    # Grafo. `origin` identifica quien escribe: "ai", "ai:<nombre>" o "extractor:<nombre>".
    @abstractmethod
    def upsert_nodes(self, project: str, nodes: Iterable[NodeIn], origin: str) -> dict[str, Any]: ...

    @abstractmethod
    def upsert_edges(self, project: str, edges: Iterable[EdgeIn], origin: str) -> dict[str, Any]: ...

    @abstractmethod
    def delete_nodes(self, project: str, ids: Iterable[str]) -> dict[str, Any]:
        """Borra nodos aportados por IA (y sus relaciones). Los de un extractor no se tocan."""

    @abstractmethod
    def replace_extraction(self, project: str, origin: str, nodes: list[dict[str, Any]],
                           edges: list[dict[str, Any]], pending: list[dict[str, str]]) -> dict[str, Any]:
        """Aplica el resultado completo de un extractor como diferencias.

        Solo toca lo que pertenece a `origin`. Las relaciones de otros autores que pierden un extremo
        se guardan y se recuperan si el nodo vuelve.
        """

    @abstractmethod
    def delete_project(self, name: str, force: bool = False) -> dict[str, Any]:
        """Borra el proyecto del almacen (no toca archivos). Sin `force`, no si tiene nodos de IA."""

    # Fragmentos y vectores (se pueden regenerar: no entran en copias ni en aportes)
    @abstractmethod
    def index_nodes(self, project: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def chunk_keys(self, project: str) -> dict[tuple[str, str], int]: ...

    @abstractmethod
    def replace_chunks(self, project: str, add: list[tuple[str, str, str]], remove: list[int]) -> None: ...

    @abstractmethod
    def pending_chunks(self, limit: int) -> list[dict[str, Any]]: ...

    @abstractmethod
    def save_vectors(self, items: list[tuple[dict[str, Any], list[float]]]) -> None: ...

    @abstractmethod
    def chunk_progress(self, project: str) -> tuple[int, int]: ...

    @abstractmethod
    def vector_search(self, vector: list[float], project: str | None, limit: int) -> list[dict[str, Any]]: ...

    # Aportes de las IA y estado interno
    @abstractmethod
    def contributions(self, project: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Nodos y relaciones creados por IA, incluidas las relaciones a la espera de un nodo."""

    @abstractmethod
    def apply_contributions(self, project: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]],
                            delete_missing: bool) -> dict[str, Any]: ...

    @abstractmethod
    def get_meta(self, key: str) -> str | None: ...

    @abstractmethod
    def set_meta(self, key: str, value: str) -> None: ...

    # Consultas
    @abstractmethod
    def list_nodes(self, project: str, origin: str) -> list[dict[str, Any]]:
        """id, nombre, tipo y archivo de los nodos de un autor."""

    @abstractmethod
    def get_node(self, project: str, node_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def search(self, query: str, project: str | None = None, limit: int = 8) -> list[dict[str, Any]]: ...

    @abstractmethod
    def find_symbols(self, query: str, project: str | None = None, limit: int = 15) -> list[dict[str, Any]]: ...

    @abstractmethod
    def neighbors(self, project: str, node_id: str, depth: int = 1, limit: int = 35) -> dict[str, Any]: ...

    @abstractmethod
    def shortest_path(self, project: str, source: str, target: str, max_hops: int = 6) -> dict[str, Any]: ...

    @abstractmethod
    def god_nodes(self, project: str, limit: int = 15) -> list[dict[str, Any]]: ...

    # Intercambio (base de las copias de seguridad, independiente del almacen)
    @abstractmethod
    def export_records(self) -> Iterator[dict[str, Any]]: ...

    @abstractmethod
    def import_records(self, records: Iterable[dict[str, Any]]) -> None:
        """Carga registros. Falla si alguno de sus proyectos ya existe; nunca escribe en un proyecto no declarado."""
