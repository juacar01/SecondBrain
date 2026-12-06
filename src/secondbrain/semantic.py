"""Busqueda por significado: trocear, calcular vectores en segundo plano y combinar con la de palabras."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

from secondbrain.store import Store
from secondbrain.store.sqlite import EMBEDDING_DIM, EMBEDDING_MODEL

# El modelo lee hasta 512 tokens: lo demas se ignoraria.
WINDOW, OVERLAP, MAX_WINDOWS = 1600, 150, 12
BATCH = 32
# Candidatos de cada lista y peso de cada una al unirlas (elegidos con preguntas de prueba).
CANDIDATES = 100
WORDS_WEIGHT, MEANING_WEIGHT = 1.0, 2.0
CODE_KINDS = ("function", "method", "symbol", "class", "file", "struct", "enum", "trait", "interface")
log = logging.getLogger("secondbrain")


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedder:
    """Modelo local (ONNX, CPU). Se descarga una vez; despues funciona sin red."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
                from fastembed import TextEmbedding
                from fastembed.common.model_description import ModelSource, PoolingType
                from loguru import logger

                try:  # fastembed no lo trae de serie
                    TextEmbedding.add_custom_model(
                        model=EMBEDDING_MODEL, pooling=PoolingType.MEAN, normalization=True, dim=EMBEDDING_DIM,
                        sources=ModelSource(hf=EMBEDDING_MODEL), model_file="onnx/model.onnx")
                except ValueError:
                    pass  # ya registrado en este proceso
                options = {"cache_dir": str(self.cache_dir), "threads": max(1, (os.cpu_count() or 2) // 2)}
                try:
                    logger.disable("fastembed")  # si aun no esta descargado no es un error
                    try:
                        self._model = TextEmbedding(EMBEDDING_MODEL, local_files_only=True, **options)
                    finally:
                        logger.enable("fastembed")
                except Exception:
                    log.warning("Descargando el modelo de busqueda (unos 490 MB, solo la primera vez)...")
                    self._model = TextEmbedding(EMBEDDING_MODEL, **options)
            return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._vectors([f"passage: {text}" for text in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._vectors([f"query: {text}"])[0]

    def _vectors(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._load().embed(texts, batch_size=BATCH)]


def _words(name: str) -> str:
    """`snapjm_face_tracker.hasFace` -> `snapjm face tracker has Face`."""
    return " ".join(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ").replace(".", " ").split())


def chunks_for(node: dict[str, Any]) -> list[str]:
    """Textos de un nodo que merece la pena comparar por significado."""
    kind, name, doc = node["kind"], node["name"], node["doc"].strip()
    if kind == "external":
        return []
    if node["source_type"] == "code" and kind in CODE_KINDS:
        return [f"{_words(name)}. {node['signature']} {_words(node['file_path'].replace('/', ' '))}".strip()[:WINDOW]]
    header = name if node["signature"] in ("", name) else f"{name}. {node['signature']}"
    header = header[:120]
    # el nodo de una nota repite lo que ya cubren sus secciones: basta su comienzo
    is_whole_note = node["id"].startswith("md:") and "#" not in node["id"]
    size = WINDOW - len(header)
    pieces = [doc[i:i + size] for i in range(0, max(len(doc) - OVERLAP, 1), size - OVERLAP)]
    return [f"{header}\n{piece}".strip() for piece in pieces[:1 if is_whole_note else MAX_WINDOWS]]


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class SemanticIndex:
    """Un hilo calcula los vectores pendientes; la busqueda usa lo que ya este listo."""

    def __init__(self, store: Store, embedder: Embedder) -> None:
        self.store, self.embedder = store, embedder
        self.ready = False
        self.error = ""
        self._pending: set[str] = set()
        self._wake = threading.Event()
        self._idle = threading.Event()
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="semantic", daemon=True)
        self._thread.start()

    def schedule(self, project: str) -> None:
        self._pending.add(project)
        self._idle.clear()
        self._wake.set()

    def wait(self, timeout: float = 60) -> bool:
        return self._idle.wait(timeout)

    def close(self) -> None:
        self._stop = True
        self._wake.set()
        self._thread.join(timeout=30)

    def status(self, project: str) -> str:
        done, total = self.store.chunk_progress(project)
        if self.error:
            return f"no disponible: {self.error}"
        return f"{done}/{total}" if self.ready else f"cargando el modelo ({done}/{total})"

    def refresh(self, project: str) -> None:
        """Ajusta los fragmentos a los nodos; solo se recalcula lo que cambio."""
        wanted = {(node["id"], _hash(text)): text
                  for node in self.store.index_nodes(project) for text in chunks_for(node)}
        current = self.store.chunk_keys(project)
        self.store.replace_chunks(project, [(node, digest, text) for (node, digest), text in wanted.items()
                                            if (node, digest) not in current],
                                  [pk for key, pk in current.items() if key not in wanted])

    def _run(self) -> None:
        try:
            self.embedder.embed(["inicio"])
            self.ready = True
        except Exception as exc:  # sin modelo se sigue buscando por palabras
            self.error = str(exc)[:200]
            log.warning("Busqueda por significado no disponible: %s", self.error)
        while not self._stop:
            self._wake.wait()
            self._wake.clear()
            try:
                while self._pending and not self._stop:
                    self.refresh(self._pending.pop())
                while self.ready and not self._stop and (batch := self.store.pending_chunks(BATCH)):
                    vectors = self.embedder.embed([c["text"] for c in batch])
                    self.store.save_vectors(list(zip(batch, vectors)))
                    if self._pending:
                        break
            except Exception as exc:
                log.warning("Fallo al indexar por significado: %s", exc)
            if self._pending:
                self._wake.set()
            else:
                self._idle.set()

    def search(self, query: str, project: str | None = None, limit: int = 8) -> list[dict[str, Any]]:
        """Une los resultados por palabras y por significado (fusion por posicion, sin umbrales)."""
        limit = max(1, min(limit, 50))
        by_words = self.store.search(query, project, CANDIDATES)
        by_meaning: list[dict[str, Any]] = []
        if self.ready and query.strip():
            try:
                by_meaning = self.store.vector_search(self.embedder.embed_query(query), project, CANDIDATES)
            except Exception as exc:
                log.warning("Fallo la busqueda por significado: %s", exc)
        return fuse(by_words, by_meaning, limit)


def fuse(by_words: Iterable[dict[str, Any]], by_meaning: Iterable[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Primero el mejor resultado de cada archivo, en el orden de los archivos; despues el resto.

    Un archivo puntua con sus dos mejores resultados de cada lista, para que uno con muchos trozos no acapare.
    """
    found: dict[tuple[str, str], dict[str, Any]] = {}
    scores: dict[tuple[str, str], float] = {}
    files: dict[tuple[str, str], float] = {}
    members: dict[tuple[str, str], dict[tuple[str, str], None]] = {}
    for label, weight, results in (("palabras", WORDS_WEIGHT, by_words), ("significado", MEANING_WEIGHT, by_meaning)):
        used: dict[tuple[str, str], int] = {}
        for rank, result in enumerate(results):
            key = (result["project"], result["id"])
            group = (result["project"], result.get("file_path") or result["id"])
            points = weight / (60 + rank)
            scores[key] = scores.get(key, 0) + points
            members.setdefault(group, {})[key] = None
            files.setdefault(group, 0)
            if used.get(group, 0) < 2:
                files[group] += points / (1 + used.get(group, 0))
                used[group] = used.get(group, 0) + 1
            if key not in found:
                found[key] = result | {"match": label}
            elif found[key]["match"] != label:
                found[key]["match"] = "ambas"
    first = [max(members[group], key=scores.__getitem__) for group in sorted(files, key=lambda g: -files[g])]
    rest = sorted(set(scores) - set(first), key=lambda k: (-scores[k], k))
    return [found[key] for key in (first + rest)[:limit]]
