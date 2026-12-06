"""Almacen del modo Docker: grafo en Neo4j, vectores en Qdrant y estado local (meta y fragmentos) en SQLite.

Mismo contrato y mismo comportamiento que `SqliteStore`: la logica de `replace_extraction`, `apply_contributions`,
`neighbors`, `shortest_path` y `god_nodes` es la misma, escrita en Python sobre consultas simples.

Aislamiento: todo dato lleva un `namespace` (el real es "main"). Cada consulta lo filtra y la limpieza de las
pruebas solo borra el suyo, asi que no puede tocar datos reales. Neo4j Community no tiene claves compuestas, por
eso cada nodo lleva una propiedad `key` = namespace + proyecto + id con restriccion de unicidad.

Diferencias conocidas con SQLite: la busqueda usa el indice de texto de Neo4j (Lucene) con las mismas raices de
palabra y el mismo peso del nombre, pero el orden exacto puede variar; las palabras con guion bajo se separan.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import unicodedata
import warnings
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from secondbrain.files import SECRET_RE
from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store.base import EXPORT_FORMAT, Store
from secondbrain.store.sqlite import (EMBEDDING_DIM, EMBEDDING_MODEL, NODE_FIELDS, PROJECT_NAME_RE, SCHEMA_VERSION,
                                      STOPWORDS, _stem)

SEP = "\x1f"
COLLECTION = "secondbrain_chunks"
NODE_RECORD_FIELDS = ("project", "origin", "updated_at", *NODE_FIELDS)
EDGE_FIELDS = ("project", "source", "target", "relation", "confidence", "origin", "note")
PROJECT_FIELDS = ("name", "description", "root_path", "created_at")
TEXT_FIELDS = ("name", "qualname", "signature", "doc")
AI = "(n.origin = 'ai' OR n.origin STARTS WITH 'ai:')"


def _key(ns: str, project: str, node_id: str) -> str:
    return f"{ns}{SEP}{project}{SEP}{node_id}"


def _token(prefix: str, *parts: str) -> str:
    return prefix + hashlib.sha1(SEP.join(parts).encode("utf-8")).hexdigest()[:16]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _words(text: str) -> str:
    """Texto para el indice: solo letras y numeros, asi `mi_funcion` y `a.b` se buscan por sus partes."""
    return re.sub(r"[\W_]+", " ", text)


class _Local:
    """Estado local: `meta` y los fragmentos (el texto de cada uno y si ya tiene vector)."""

    def __init__(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
            "CREATE TABLE IF NOT EXISTS chunks (pk INTEGER PRIMARY KEY, project TEXT NOT NULL, node_id TEXT NOT NULL,"
            " hash TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, embedded INTEGER NOT NULL DEFAULT 0);"
            "CREATE INDEX IF NOT EXISTS chunks_node ON chunks(project, node_id);"
            "CREATE INDEX IF NOT EXISTS chunks_pending ON chunks(embedded);")

    def rows(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, tuple(params)).fetchall()]


class DockerStore(Store):
    def __init__(self, credentials: dict[str, Any], local_path: str | Path, namespace: str = "main") -> None:
        from neo4j import GraphDatabase
        from qdrant_client import QdrantClient

        self.ns, self._nsid = namespace, _token("n", namespace)
        host = credentials.get("host", "127.0.0.1")
        self._driver = GraphDatabase.driver(f"bolt://{host}:{credentials['bolt_port']}",
                                            auth=("neo4j", credentials["neo4j_password"]),
                                            notifications_min_severity="OFF")
        # el servicio solo escucha en 127.0.0.1: la clave no sale del equipo
        warnings.filterwarnings("ignore", message="Api key is used with an insecure connection")
        self._qdrant = QdrantClient(url=f"http://{host}:{credentials['qdrant_port']}",
                                    api_key=credentials["qdrant_key"], timeout=30)
        self._local = _Local(Path(local_path))
        self._lock = threading.RLock()
        try:
            self._driver.verify_connectivity()
            self._setup()
        except Exception:
            self.close()
            raise

    # -- Preparacion ----------------------------------------------------------

    def _setup(self) -> None:
        statements = [
            "CREATE CONSTRAINT sb_project IF NOT EXISTS FOR (p:Project) REQUIRE p.key IS UNIQUE",
            "CREATE CONSTRAINT sb_node IF NOT EXISTS FOR (n:Node) REQUIRE n.key IS UNIQUE",
            "CREATE CONSTRAINT sb_orphan IF NOT EXISTS FOR (o:Orphan) REQUIRE o.key IS UNIQUE",
            "CREATE INDEX sb_node_scope IF NOT EXISTS FOR (n:Node) ON (n.ns, n.project)",
            "CREATE INDEX sb_orphan_scope IF NOT EXISTS FOR (o:Orphan) ON (o.ns, o.project)",
            "CREATE INDEX sb_pending_scope IF NOT EXISTS FOR (p:Pending) ON (p.ns, p.project)",
            "CREATE FULLTEXT INDEX sb_text IF NOT EXISTS FOR (n:Node) ON EACH "
            "[n.t_name, n.t_qualname, n.t_signature, n.t_doc, n.scope, n.nsid] "
            "OPTIONS {indexConfig: {`fulltext.analyzer`: 'standard-folding'}}",
        ]
        with self._driver.session() as session:
            for statement in statements:
                session.run(statement).consume()
            session.run("CALL db.awaitIndexes(60)").consume()
        from qdrant_client import models as qm

        names = {c.name for c in self._qdrant.get_collections().collections}
        if COLLECTION not in names:
            self._qdrant.create_collection(COLLECTION, vectors_config=qm.VectorParams(
                size=EMBEDDING_DIM, distance=qm.Distance.COSINE))
            for field in ("ns", "project"):
                self._qdrant.create_payload_index(COLLECTION, field, qm.PayloadSchemaType.KEYWORD)
        with self._local.lock, self._local.db:
            for key, value in (("schema_version", SCHEMA_VERSION), ("embedding_model", EMBEDDING_MODEL),
                               ("embedding_dim", str(EMBEDDING_DIM))):
                self._local.db.execute("INSERT OR IGNORE INTO meta VALUES (?, ?)", (key, value))
        stored = {r["key"]: r["value"] for r in self._local.rows("SELECT key, value FROM meta")}
        if stored["embedding_model"] != EMBEDDING_MODEL and stored["embedding_dim"] == str(EMBEDDING_DIM):
            # vectores de otro modelo: no se pueden comparar, se borran y se recalculan solos
            self._drop_all_chunks()
            self.set_meta("embedding_model", EMBEDDING_MODEL)
            stored["embedding_model"] = EMBEDDING_MODEL
        if (stored["schema_version"], stored["embedding_model"], stored["embedding_dim"]) != (
                SCHEMA_VERSION, EMBEDDING_MODEL, str(EMBEDDING_DIM)):
            self.close()
            raise RuntimeError(f"El almacen local es de otra version o modelo: {stored}")

    def close(self) -> None:
        for closer in (getattr(self, "_driver", None), getattr(self, "_qdrant", None)):
            try:
                if closer is not None:
                    closer.close()
            except Exception:  # noqa: BLE001 - cerrar nunca debe fallar
                pass
        local = getattr(self, "_local", None)
        if local is not None:
            with local.lock:
                try:
                    local.db.close()
                except sqlite3.Error:
                    pass

    # -- Ayudas ----------------------------------------------------------------

    def _read(self, query: str, **params: Any) -> list[dict[str, Any]]:
        def work(tx: Any) -> list[dict[str, Any]]:
            return [r.data() for r in tx.run(query, ns=self.ns, **params)]
        with self._driver.session() as session:
            return session.execute_read(work)

    def _write(self, work: Any) -> Any:
        with self._driver.session() as session:
            return session.execute_write(work)

    def _node_props(self, project: str, origin: str, data: dict[str, Any]) -> dict[str, Any]:
        props = {f: data[f] for f in NODE_FIELDS} | {
            "key": _key(self.ns, project, data["id"]), "ns": self.ns, "project": project, "origin": origin,
            "updated_at": data.get("updated_at") or _now(), "scope": _token("s", self.ns, project),
            "nsid": self._nsid}
        for field in TEXT_FIELDS:
            props[f"t_{field}"] = _words(str(data[field]))
        return props

    @staticmethod
    def _tx_rows(tx: Any, query: str, **params: Any) -> list[dict[str, Any]]:
        return [r.data() for r in tx.run(query, **params)]

    def _exists(self, tx: Any, project: str) -> None:
        if not self._tx_rows(tx, "MATCH (p:Project {key: $key}) RETURN 1", key=f"{self.ns}{SEP}{project}"):
            raise ValueError(f"No existe el proyecto '{project}'")

    # -- Proyectos --------------------------------------------------------------

    def create_project(self, name: str, description: str = "", root_path: str = "") -> dict[str, Any]:
        if not PROJECT_NAME_RE.match(name):
            raise ValueError("Nombre no valido: letras, numeros, espacios, punto o guion; maximo 64")

        def work(tx: Any) -> None:
            if self._tx_rows(tx, "MATCH (p:Project {key: $key}) RETURN 1", key=f"{self.ns}{SEP}{name}"):
                raise ValueError(f"El proyecto '{name}' ya existe")
            tx.run("CREATE (:Project {key: $key, ns: $ns, name: $name, description: $d, root_path: $r,"
                   " created_at: $at})", key=f"{self.ns}{SEP}{name}", ns=self.ns, name=name, d=description,
                   r=root_path, at=_now())
        self._write(work)
        return self.get_project(name)

    def get_project(self, name: str) -> dict[str, Any]:
        rows = self._read("MATCH (p:Project {key: $key}) RETURN p {.name, .description, .root_path, .created_at} AS p",
                          key=f"{self.ns}{SEP}{name}")
        if not rows:
            raise ValueError(f"No existe el proyecto '{name}'")
        return rows[0]["p"]

    def list_projects(self) -> list[dict[str, Any]]:
        projects = self._read("MATCH (p:Project {ns: $ns}) RETURN p.name AS name, p.description AS description, "
                              "p.root_path AS root_path ORDER BY name")
        nodes = {r["project"]: r["c"] for r in self._read(
            "MATCH (n:Node {ns: $ns}) RETURN n.project AS project, count(n) AS c")}
        edges = {r["project"]: r["c"] for r in self._read(
            "MATCH ()-[r:REL {ns: $ns}]->() RETURN r.project AS project, count(r) AS c")}
        return [p | {"nodes": nodes.get(p["name"], 0), "edges": edges.get(p["name"], 0)} for p in projects]

    def set_root(self, name: str, root_path: str) -> None:
        def work(tx: Any) -> None:
            self._exists(tx, name)
            tx.run("MATCH (p:Project {key: $key}) SET p.root_path = $r", key=f"{self.ns}{SEP}{name}", r=root_path)
        self._write(work)

    # -- Escritura del grafo ------------------------------------------------------

    def upsert_nodes(self, project: str, nodes: Iterable[NodeIn], origin: str) -> dict[str, Any]:
        items = list(nodes)

        def work(tx: Any) -> dict[str, Any]:
            self._exists(tx, project)
            keys = [_key(self.ns, project, n.resolved_id()) for n in items]
            owners = {r["key"]: r["origin"] for r in self._tx_rows(
                tx, "MATCH (n:Node) WHERE n.key IN $keys RETURN n.key AS key, n.origin AS origin", keys=keys)}
            saved: list[str] = []
            skipped: list[dict[str, str]] = []
            rows: list[dict[str, Any]] = []
            for node in items:
                node_id = node.resolved_id()
                if origin.startswith("ai") and SECRET_RE.search(f"{node.name}\n{node.signature}\n{node.doc}"):
                    skipped.append({"id": node_id, "reason": "parece contener una clave o un token"})
                    continue
                owner = owners.get(_key(self.ns, project, node_id))
                if owner and owner.startswith("extractor:") and owner != origin:
                    skipped.append({"id": node_id, "reason": f"pertenece a {owner}"})
                    continue
                rows.append(self._node_props(project, origin, node.model_dump() | {"id": node_id}))
                owners[_key(self.ns, project, node_id)] = origin
                saved.append(node_id)
            if rows:
                tx.run("UNWIND $rows AS row MERGE (n:Node {key: row.key}) SET n += row", rows=rows)
            return {"saved": saved, "skipped": skipped}
        return self._write(work)

    def upsert_edges(self, project: str, edges: Iterable[EdgeIn], origin: str) -> dict[str, Any]:
        items = list(edges)

        def work(tx: Any) -> dict[str, Any]:
            self._exists(tx, project)
            ends = {_key(self.ns, project, i) for e in items for i in (e.source, e.target)}
            present = {r["key"] for r in self._tx_rows(
                tx, "MATCH (n:Node) WHERE n.key IN $keys RETURN n.key AS key", keys=list(ends))}
            skipped: list[dict[str, str]] = []
            rows: list[dict[str, Any]] = []
            for e in items:
                if SECRET_RE.search(f"{e.relation}\n{e.note}"):
                    skipped.append({"source": e.source, "target": e.target,
                                    "reason": "parece contener una clave o un token"})
                elif _key(self.ns, project, e.source) not in present or _key(self.ns, project, e.target) not in present:
                    skipped.append({"source": e.source, "target": e.target,
                                    "reason": "algun extremo no existe en el proyecto"})
                else:
                    rows.append({"a": _key(self.ns, project, e.source), "b": _key(self.ns, project, e.target),
                                 "relation": e.relation, "confidence": e.confidence, "note": e.note})
            if rows:
                tx.run("UNWIND $rows AS row MATCH (a:Node {key: row.a}), (b:Node {key: row.b}) "
                       "MERGE (a)-[r:REL {relation: row.relation, origin: $origin}]->(b) "
                       "SET r.ns = $ns, r.project = $project, r.confidence = row.confidence, r.note = row.note",
                       rows=rows, origin=origin, ns=self.ns, project=project)
            return {"saved": len(rows), "skipped": skipped}
        return self._write(work)

    def delete_nodes(self, project: str, ids: Iterable[str]) -> dict[str, Any]:
        wanted = list(dict.fromkeys(ids))

        def work(tx: Any) -> dict[str, Any]:
            self._exists(tx, project)
            deletable = {r["id"] for r in self._tx_rows(
                tx, f"MATCH (n:Node) WHERE n.key IN $keys AND {AI} RETURN n.id AS id",
                keys=[_key(self.ns, project, i) for i in wanted])}
            if deletable:
                tx.run("MATCH (n:Node) WHERE n.key IN $keys DETACH DELETE n",
                       keys=[_key(self.ns, project, i) for i in deletable])
                tx.run("MATCH (o:Orphan {ns: $ns, project: $project}) WHERE o.source IN $ids OR o.target IN $ids "
                       "DELETE o", ns=self.ns, project=project, ids=list(deletable))
            return {"deleted": [i for i in wanted if i in deletable], "skipped": [i for i in wanted if i not in deletable]}
        result = self._write(work)
        self._drop_chunks(project, result["deleted"])
        return result

    def replace_extraction(self, project: str, origin: str, nodes: list[dict[str, Any]],
                           edges: list[dict[str, Any]], pending: list[dict[str, str]]) -> dict[str, Any]:
        incoming = {n["id"]: NodeIn(**n).model_dump() for n in nodes}
        stats: dict[str, Any] = {"added": 0, "updated": 0, "removed": 0, "unchanged": 0}

        def work(tx: Any) -> list[str]:
            self._exists(tx, project)
            current = {r["n"]["id"]: r["n"] for r in self._tx_rows(
                tx, "MATCH (n:Node {ns: $ns, project: $project}) RETURN n {.*} AS n", ns=self.ns, project=project)}
            rows: list[dict[str, Any]] = []
            for node_id, node in incoming.items():
                old = current.get(node_id)
                if old and not old["origin"].startswith("extractor:"):
                    stats["kept_ai"] = stats.get("kept_ai", 0) + 1
                    continue
                if old and old["origin"] == origin and all(old[f] == node[f] for f in NODE_FIELDS):
                    stats["unchanged"] += 1
                    continue
                rows.append(self._node_props(project, origin, node))
                stats["updated" if old else "added"] += 1
            if rows:
                tx.run("UNWIND $rows AS row MERGE (n:Node {key: row.key}) SET n += row", rows=rows)
            gone = [i for i, n in current.items() if n["origin"] == origin and i not in incoming]
            if gone:
                gone_keys = [_key(self.ns, project, i) for i in gone]
                touching = self._tx_rows(
                    tx, "MATCH (a:Node)-[r:REL]->(b:Node) WHERE (a.key IN $keys OR b.key IN $keys) "
                        "AND NOT r.origin STARTS WITH 'extractor:' "
                        "RETURN a.id AS source, b.id AS target, r.relation AS relation, r.confidence AS confidence, "
                        "r.origin AS origin, r.note AS note", keys=gone_keys)
                self._store_orphans(tx, project, touching)
                tx.run("MATCH (n:Node) WHERE n.key IN $keys DETACH DELETE n", keys=gone_keys)
            stats["removed"] = len(gone)

            tx.run("MATCH (:Node {ns: $ns, project: $project})-[r:REL {origin: $origin}]->() DELETE r",
                   ns=self.ns, project=project, origin=origin)
            if edges:
                tx.run("UNWIND $rows AS row MATCH (a:Node {key: row.a}), (b:Node {key: row.b}) "
                       "MERGE (a)-[r:REL {relation: row.relation, origin: $origin}]->(b) "
                       "SET r.ns = $ns, r.project = $project, r.confidence = row.confidence, r.note = ''",
                       rows=[{"a": _key(self.ns, project, e["source"]), "b": _key(self.ns, project, e["target"]),
                              "relation": e["relation"], "confidence": e["confidence"]} for e in edges],
                       origin=origin, ns=self.ns, project=project)
            # relaciones de IA que esperaban un extremo: si ya estan los dos, vuelven
            tx.run("MATCH (o:Orphan {ns: $ns, project: $project}) MATCH (a:Node {key: o.akey}), (b:Node {key: o.bkey}) "
                   "MERGE (a)-[r:REL {relation: o.relation, origin: o.origin}]->(b) "
                   "ON CREATE SET r.ns = $ns, r.project = $project, r.confidence = o.confidence, r.note = o.note "
                   "DELETE o", ns=self.ns, project=project)
            tx.run("MATCH (p:Pending {ns: $ns, project: $project, origin: $origin}) DELETE p",
                   ns=self.ns, project=project, origin=origin)
            if pending:
                tx.run("UNWIND $rows AS row CREATE (:Pending {ns: $ns, project: $project, origin: $origin, "
                       "file_path: row.file_path, source: row.source, relation: row.relation, "
                       "target_name: row.target_name})",
                       rows=pending, ns=self.ns, project=project, origin=origin)
            stats["edges"] = self._tx_rows(
                tx, "MATCH (:Node {ns: $ns, project: $project})-[r:REL {origin: $origin}]->() RETURN count(r) AS c",
                ns=self.ns, project=project, origin=origin)[0]["c"]
            stats["orphan_edges"] = self._tx_rows(
                tx, "MATCH (o:Orphan {ns: $ns, project: $project}) RETURN count(o) AS c",
                ns=self.ns, project=project)[0]["c"]
            return gone

        gone = self._write(work)
        self._drop_chunks(project, gone)
        stats["nodes"] = len(incoming)
        stats["unresolved_links"] = len(pending)
        return stats

    def _store_orphans(self, tx: Any, project: str, edges: list[dict[str, Any]]) -> None:
        rows = [{"key": SEP.join((self.ns, project, e["source"], e["target"], e["relation"], e["origin"])),
                 "akey": _key(self.ns, project, e["source"]), "bkey": _key(self.ns, project, e["target"]),
                 "source": e["source"], "target": e["target"], "relation": e["relation"],
                 "confidence": e["confidence"], "origin": e["origin"], "note": e["note"]} for e in edges]
        if rows:
            tx.run("UNWIND $rows AS row MERGE (o:Orphan {key: row.key}) SET o += row, o.ns = $ns, o.project = $project",
                   rows=rows, ns=self.ns, project=project)

    def delete_project(self, name: str, force: bool = False) -> dict[str, Any]:
        self.get_project(name)
        ai = self._read(f"MATCH (n:Node {{ns: $ns, project: $project}}) WHERE {AI} RETURN count(n) AS c",
                        project=name)[0]["c"]
        if ai and not force:
            raise ValueError(f"'{name}' tiene {ai} nodos aportados por IA que no se pueden regenerar."
                             " Usa force=true solo si el usuario lo confirma.")

        def work(tx: Any) -> None:
            for label in ("Node", "Orphan", "Pending"):
                tx.run(f"MATCH (x:{label} {{ns: $ns, project: $project}}) DETACH DELETE x", ns=self.ns, project=name)
            tx.run("MATCH (p:Project {key: $key}) DELETE p", key=f"{self.ns}{SEP}{name}")
        self._write(work)
        self._drop_chunks(name, None)
        with self._local.lock, self._local.db:
            self._local.db.execute("DELETE FROM meta WHERE key = ?", (f"aportes:{name}",))
        return {"deleted": name, "ai_nodes_lost": ai}

    # -- Fragmentos y vectores ----------------------------------------------------

    def _filter(self, project: str | None = None) -> Any:
        from qdrant_client import models as qm

        must = [qm.FieldCondition(key="ns", match=qm.MatchValue(value=self.ns))]
        if project:
            must.append(qm.FieldCondition(key="project", match=qm.MatchValue(value=project)))
        return qm.Filter(must=must)

    def _drop_chunks(self, project: str, node_ids: list[str] | None) -> None:
        """Quita fragmentos y vectores de nodos que desaparecen (SQLite lo hacia con un disparador)."""
        from qdrant_client import models as qm

        with self._local.lock:
            if node_ids is None:
                pks = [r["pk"] for r in self._local.rows("SELECT pk FROM chunks WHERE project = ?", (project,))]
            else:
                pks = []
                for start in range(0, len(node_ids), 500):
                    part = node_ids[start:start + 500]
                    pks += [r["pk"] for r in self._local.rows(
                        f"SELECT pk FROM chunks WHERE project = ? AND node_id IN ({','.join('?' * len(part))})",
                        (project, *part))]
            if not pks:
                return
            with self._local.db:
                self._local.db.executemany("DELETE FROM chunks WHERE pk = ?", [(p,) for p in pks])
        self._qdrant.delete(COLLECTION, points_selector=qm.PointIdsList(points=pks))

    def _drop_all_chunks(self) -> None:
        with self._local.lock, self._local.db:
            self._local.db.execute("DELETE FROM chunks")
        self._qdrant.delete(COLLECTION, points_selector=self._filter())

    def index_nodes(self, project: str) -> list[dict[str, Any]]:
        return self._read("MATCH (n:Node {ns: $ns, project: $project}) RETURN n.id AS id, n.kind AS kind, "
                          "n.name AS name, n.signature AS signature, n.doc AS doc, n.source_type AS source_type, "
                          "n.file_path AS file_path", project=project)

    def chunk_keys(self, project: str) -> dict[tuple[str, str], int]:
        return {(r["node_id"], r["hash"]): r["pk"] for r in
                self._local.rows("SELECT pk, node_id, hash FROM chunks WHERE project = ?", (project,))}

    def replace_chunks(self, project: str, add: list[tuple[str, str, str]], remove: list[int]) -> None:
        from qdrant_client import models as qm

        with self._local.lock, self._local.db:
            self._local.db.executemany("DELETE FROM chunks WHERE pk = ?", [(pk,) for pk in remove])
            self._local.db.executemany("INSERT INTO chunks(project, node_id, hash, text) VALUES (?, ?, ?, ?)",
                                       [(project, *item) for item in add])
        if remove:
            self._qdrant.delete(COLLECTION, points_selector=qm.PointIdsList(points=list(remove)))

    def pending_chunks(self, limit: int) -> list[dict[str, Any]]:
        return self._local.rows("SELECT pk, project, hash, text FROM chunks WHERE embedded = 0 ORDER BY pk LIMIT ?",
                                (limit,))

    def save_vectors(self, items: list[tuple[dict[str, Any], list[float]]]) -> None:
        from qdrant_client import models as qm

        points = []
        with self._local.lock, self._local.db:
            for chunk, vector in items:
                # el fragmento pudo borrarse mientras se calculaba
                updated = self._local.db.execute(
                    "UPDATE chunks SET embedded = 1 WHERE pk = ? AND hash = ? AND project = ?",
                    (chunk["pk"], chunk["hash"], chunk["project"])).rowcount
                if updated:
                    points.append(qm.PointStruct(id=chunk["pk"], vector=list(vector),
                                                 payload={"ns": self.ns, "project": chunk["project"]}))
        if points:
            self._qdrant.upsert(COLLECTION, points=points, wait=True)

    def chunk_progress(self, project: str) -> tuple[int, int]:
        row = self._local.rows("SELECT count(*) AS total, coalesce(sum(embedded), 0) AS done FROM chunks"
                               " WHERE project = ?", (project,))[0]
        return row["done"], row["total"]

    def vector_search(self, vector: list[float], project: str | None, limit: int) -> list[dict[str, Any]]:
        hits = self._qdrant.query_points(COLLECTION, query=list(vector), query_filter=self._filter(project),
                                         limit=max(1, limit) * 3).points
        if not hits:
            return []
        chunks = {r["pk"]: r for r in self._local.rows(
            f"SELECT pk, project, node_id, text FROM chunks WHERE pk IN ({','.join('?' * len(hits))})",
            [h.id for h in hits])}
        keys = [_key(self.ns, c["project"], c["node_id"]) for c in chunks.values()]
        nodes = {r["key"]: r for r in self._read(
            "MATCH (n:Node) WHERE n.key IN $keys RETURN n.key AS key, n.project AS project, n.id AS id, "
            "n.kind AS kind, n.name AS name, n.qualname AS qualname, n.file_path AS file_path, "
            "n.start_line AS start_line", keys=keys)}
        unique: dict[tuple[str, str], dict[str, Any]] = {}
        for hit in hits:  # de mas parecido a menos; varios fragmentos del mismo nodo cuentan una vez
            chunk = chunks.get(hit.id)
            node = chunk and nodes.get(_key(self.ns, chunk["project"], chunk["node_id"]))
            if node:
                unique.setdefault((node["project"], node["id"]), {k: v for k, v in node.items() if k != "key"}
                                  | {"doc": chunk["text"][:300]})
        return list(unique.values())[:limit]

    # -- Estado y aportes -----------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        rows = self._local.rows("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        with self._local.lock, self._local.db:
            self._local.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def contributions(self, project: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return self._contributions(self._read, project)

    def _contributions(self, run: Any, project: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        fields = ", ".join(f"n.{f} AS {f}" for f in (*NODE_FIELDS, "origin"))
        nodes = run(f"MATCH (n:Node {{ns: $ns, project: $project}}) WHERE {AI} RETURN {fields}", project=project)
        edge_cols = ("a.id AS source, b.id AS target, r.relation AS relation, r.confidence AS confidence, "
                     "r.origin AS origin, r.note AS note")
        live = run("MATCH (a:Node {ns: $ns, project: $project})-[r:REL]->(b:Node) "
                   f"WHERE r.origin = 'ai' OR r.origin STARTS WITH 'ai:' RETURN {edge_cols}", project=project)
        waiting = run("MATCH (o:Orphan {ns: $ns, project: $project}) WHERE o.origin = 'ai' OR o.origin STARTS WITH 'ai:' "
                      "RETURN o.source AS source, o.target AS target, o.relation AS relation, "
                      "o.confidence AS confidence, o.origin AS origin, o.note AS note", project=project)
        unique = {(e["source"], e["target"], e["relation"], e["origin"]): e for e in (*live, *waiting)}
        return nodes, list(unique.values())

    def apply_contributions(self, project: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]],
                            delete_missing: bool) -> dict[str, Any]:
        key = ("source", "target", "relation", "origin")
        stats = {"imported_nodes": 0, "imported_edges": len(edges), "deleted_nodes": 0, "deleted_edges": 0}
        dropped: list[str] = []

        def work(tx: Any) -> None:
            self._exists(tx, project)

            def run(query: str, **params: Any) -> list[dict[str, Any]]:
                return self._tx_rows(tx, query, ns=self.ns, **params)
            old_nodes, old_edges = self._contributions(run, project)
            if delete_missing:
                keep = {n["id"] for n in nodes}
                for node in old_nodes:
                    if node["id"] not in keep:
                        tx.run("MATCH (n:Node {key: $key}) DETACH DELETE n", key=_key(self.ns, project, node["id"]))
                        dropped.append(node["id"])
                        stats["deleted_nodes"] += 1
                wanted = {tuple(e[k] for k in key) for e in edges}
                for edge in old_edges:
                    values = tuple(edge[k] for k in key)
                    if values not in wanted:
                        tx.run("MATCH (a:Node {key: $a})-[r:REL {relation: $rel, origin: $origin}]->(b:Node {key: $b}) "
                               "DELETE r", a=_key(self.ns, project, edge["source"]),
                               b=_key(self.ns, project, edge["target"]), rel=edge["relation"], origin=edge["origin"])
                        tx.run("MATCH (o:Orphan {key: $key}) DELETE o", key=SEP.join(
                            (self.ns, project, edge["source"], edge["target"], edge["relation"], edge["origin"])))
                        stats["deleted_edges"] += 1
            current = {n["id"]: n for n in old_nodes}
            owners = {r["id"]: r["origin"] for r in run(
                "MATCH (n:Node {ns: $ns, project: $project}) RETURN n.id AS id, n.origin AS origin", project=project)}
            rows = []
            for node in nodes:
                if current.get(node["id"]) == node:
                    continue
                owner = owners.get(node["id"])
                if owner and owner.startswith("extractor:"):
                    continue
                rows.append(self._node_props(project, node["origin"], node))
                owners[node["id"]] = node["origin"]
                stats["imported_nodes"] += 1
            if rows:
                tx.run("UNWIND $rows AS row MERGE (n:Node {key: row.key}) SET n += row", rows=rows)
            present = {r["id"] for r in run("MATCH (n:Node {ns: $ns, project: $project}) RETURN n.id AS id",
                                            project=project)}
            ready, waiting = [], []
            for edge in edges:
                (ready if {edge["source"], edge["target"]} <= present else waiting).append(edge)
            for edge in edges:  # un cambio de estado (en espera <-> viva) no deja la otra copia
                tx.run("MATCH (o:Orphan {key: $key}) DELETE o", key=SEP.join(
                    (self.ns, project, edge["source"], edge["target"], edge["relation"], edge["origin"])))
            for edge in waiting:
                tx.run("MATCH (a:Node {key: $a})-[r:REL {relation: $rel, origin: $origin}]->(b:Node {key: $b}) "
                       "DELETE r", a=_key(self.ns, project, edge["source"]), b=_key(self.ns, project, edge["target"]),
                       rel=edge["relation"], origin=edge["origin"])
            self._store_orphans(tx, project, waiting)
            if ready:
                tx.run("UNWIND $rows AS row MATCH (a:Node {key: row.a}), (b:Node {key: row.b}) "
                       "MERGE (a)-[r:REL {relation: row.relation, origin: row.origin}]->(b) "
                       "SET r.ns = $ns, r.project = $project, r.confidence = row.confidence, r.note = row.note",
                       rows=[{"a": _key(self.ns, project, e["source"]), "b": _key(self.ns, project, e["target"]),
                              "relation": e["relation"], "origin": e["origin"], "confidence": e["confidence"],
                              "note": e["note"]} for e in ready], ns=self.ns, project=project)
        self._write(work)
        self._drop_chunks(project, dropped)
        return stats

    # -- Consultas ------------------------------------------------------------------

    def list_nodes(self, project: str, origin: str) -> list[dict[str, Any]]:
        return self._read("MATCH (n:Node {ns: $ns, project: $project}) WHERE n.origin = $origin RETURN n.id AS id, "
                          "n.name AS name, n.kind AS kind, n.file_path AS file_path", project=project, origin=origin)

    def get_node(self, project: str, node_id: str) -> dict[str, Any] | None:
        rows = self._read("MATCH (n:Node {key: $key}) RETURN n {.project, .origin, " +
                          ", ".join(f".{f}" for f in NODE_FIELDS) + "} AS n", key=_key(self.ns, project, node_id))
        return rows[0]["n"] if rows else None

    def search(self, query: str, project: str | None = None, limit: int = 8) -> list[dict[str, Any]]:
        """Busqueda por palabras con el indice de texto de Neo4j: raices de palabra, sin tildes, el nombre pesa mas."""
        tokens = [t.lower() for t in re.findall(r"\w+", query)]
        if not tokens:
            return []
        stems = [_fold(_stem(t)) for t in [t for t in tokens if t not in STOPWORDS] or tokens]
        terms = [part for stem in stems for part in re.split(r"[\W_]+", stem) if part]
        if not terms:
            return []
        clause = " ".join(f"(t_name:{t}*^4 t_qualname:{t}* t_signature:{t}*^2 t_doc:{t}*)" for t in dict.fromkeys(terms))
        scope = f"+scope:{_token('s', self.ns, project)} " if project else ""
        lucene = f"+nsid:{self._nsid} {scope}+({clause})"
        return self._read(
            "CALL db.index.fulltext.queryNodes('sb_text', $q, {limit: $limit}) YIELD node AS n, score "
            "RETURN n.project AS project, n.id AS id, n.kind AS kind, n.name AS name, n.qualname AS qualname, "
            "n.file_path AS file_path, n.start_line AS start_line, substring(n.doc, 0, 300) AS doc "
            "ORDER BY score DESC", q=lucene, limit=max(1, min(limit, 100)))

    def find_symbols(self, query: str, project: str | None = None, limit: int = 15) -> list[dict[str, Any]]:
        return self._read(
            "MATCH (n:Node {ns: $ns}) WHERE ($project IS NULL OR n.project = $project) "
            "AND (toLower(n.name) CONTAINS $q OR toLower(n.qualname) CONTAINS $q) "
            "RETURN n.project AS project, n.id AS id, n.kind AS kind, n.name AS name, n.qualname AS qualname, "
            "n.file_path AS file_path, n.start_line AS start_line, n.signature AS signature "
            "ORDER BY size(n.name), n.name LIMIT $limit", project=project, q=query.lower(),
            limit=max(1, min(limit, 100)))

    def _adjacent_many(self, project: str, ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        keys = [_key(self.ns, project, i) for i in ids]
        cols = "a.id AS source, b.id AS target, r.relation AS relation, r.confidence AS confidence, r.origin AS origin"
        outgoing = self._read(f"MATCH (a:Node)-[r:REL]->(b:Node) WHERE a.key IN $keys RETURN {cols} "
                              "ORDER BY a.id, r.relation, b.id, r.origin", keys=keys)
        incoming = self._read(f"MATCH (a:Node)-[r:REL]->(b:Node) WHERE b.key IN $keys AND a <> b RETURN {cols} "
                              "ORDER BY b.id, r.relation, a.id, r.origin", keys=keys)
        found: dict[str, list[dict[str, Any]]] = {i: [] for i in ids}
        for edge in outgoing:
            found[edge["source"]].append(edge)
        for edge in incoming:
            found[edge["target"]].append(edge)
        return found

    def _require_node(self, project: str, node_id: str) -> dict[str, Any]:
        node = self.get_node(project, node_id)
        if node is None:
            raise ValueError(f"No existe el nodo '{node_id}' en '{project}'")
        return node

    def _briefs(self, project: str, ids: list[str]) -> dict[str, dict[str, Any]]:
        rows = self._read("MATCH (n:Node) WHERE n.key IN $keys RETURN n.id AS id, n.kind AS kind, n.name AS name, "
                          "n.file_path AS file_path, n.start_line AS start_line",
                          keys=[_key(self.ns, project, i) for i in ids])
        return {r["id"]: r for r in rows}

    def neighbors(self, project: str, node_id: str, depth: int = 1, limit: int = 35) -> dict[str, Any]:
        self._require_node(project, node_id)
        depth, limit = max(1, min(depth, 3)), max(1, min(limit, 200))
        distance = {node_id: 0}
        edges: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        frontier = [node_id]
        truncated = False
        for level in range(1, depth + 1):
            following: list[str] = []
            adjacent = self._adjacent_many(project, frontier)
            for current in frontier:
                for edge in adjacent[current]:
                    other = edge["target"] if edge["source"] == current else edge["source"]
                    if other not in distance:
                        if len(distance) > limit:  # el nodo de partida no cuenta
                            truncated = True
                            continue
                        distance[other] = level
                        following.append(other)
                    edges[(edge["source"], edge["target"], edge["relation"], edge["origin"])] = edge
            frontier = following
        briefs = self._briefs(project, [i for i in distance if i != node_id])
        found = [briefs[i] | {"distance": d} for i, d in distance.items() if i != node_id]
        return {"start": node_id, "neighbors": found, "edges": list(edges.values()), "truncated": truncated}

    def shortest_path(self, project: str, source: str, target: str, max_hops: int = 6) -> dict[str, Any]:
        """Camino mas corto sin tener en cuenta la direccion de las relaciones."""
        self._require_node(project, source)
        self._require_node(project, target)
        came_from: dict[str, tuple[str, dict[str, Any]]] = {}
        frontier = [source]
        for _ in range(max(1, min(max_hops, 10))):
            if target in came_from or source == target or not frontier:
                break
            following: list[str] = []
            adjacent = self._adjacent_many(project, frontier)
            for current in frontier:
                for edge in adjacent[current]:
                    other = edge["target"] if edge["source"] == current else edge["source"]
                    if other != source and other not in came_from:
                        came_from[other] = (current, edge)
                        following.append(other)
            frontier = following
        if source != target and target not in came_from:
            return {"found": False, "nodes": [], "edges": []}
        ids, edges = [target], []
        while ids[-1] != source:
            previous, edge = came_from[ids[-1]]
            edges.append(edge)
            ids.append(previous)
        briefs = self._briefs(project, ids)
        return {"found": True, "nodes": [briefs[i] for i in reversed(ids)], "edges": edges[::-1]}

    def god_nodes(self, project: str, limit: int = 15) -> list[dict[str, Any]]:
        self.get_project(project)
        return self._read(
            "MATCH (n:Node {ns: $ns, project: $project})-[:REL]-(m:Node) WHERE n <> m "
            "RETURN n.id AS id, n.kind AS kind, n.name AS name, n.file_path AS file_path, "
            "count(DISTINCT m) AS degree ORDER BY degree DESC, n.name LIMIT $limit",
            project=project, limit=max(1, min(limit, 100)))

    # -- Intercambio ----------------------------------------------------------------

    def export_records(self) -> Iterator[dict[str, Any]]:
        projects = self._read("MATCH (p:Project {ns: $ns}) RETURN p {.name, .description, .root_path, .created_at} AS r "
                              "ORDER BY p.name")
        nodes = self._read("MATCH (n:Node {ns: $ns}) RETURN n {" + ", ".join(f".{f}" for f in NODE_RECORD_FIELDS) +
                           "} AS r ORDER BY n.project, n.id")
        edge_q = ("MATCH (a:Node {ns: $ns})-[r:REL]->(b:Node) RETURN {project: a.project, source: a.id, target: b.id, "
                  "relation: r.relation, confidence: r.confidence, origin: r.origin, note: r.note} AS r "
                  "ORDER BY r.project, r.source, r.target, r.relation, r.origin")
        edges = self._read(edge_q.replace("r.project", "a.project").replace("r.source", "a.id").replace("r.target", "b.id"))
        orphans = self._read("MATCH (o:Orphan {ns: $ns}) RETURN o {.project, .source, .target, .relation, .confidence, "
                             ".origin, .note} AS r ORDER BY o.project, o.source, o.target, o.relation, o.origin")
        yield {"type": "header", "format": EXPORT_FORMAT}
        for kind, rows in (("project", projects), ("node", nodes), ("edge", edges), ("orphan_edge", orphans)):
            for row in rows:
                yield {"type": kind, **row["r"]}

    def import_records(self, records: Iterable[dict[str, Any]]) -> None:
        iterator = iter(records)
        header = next(iterator, None)
        if not header or header.get("type") != "header" or header.get("format") != EXPORT_FORMAT:
            raise ValueError("Formato de copia no reconocido")
        fields = {"project": PROJECT_FIELDS, "node": NODE_RECORD_FIELDS, "edge": EDGE_FIELDS,
                  "orphan_edge": EDGE_FIELDS}
        required = {"project": ("name",), "node": ("project", "origin", "id", "kind", "name"),
                    "edge": EDGE_FIELDS[:6], "orphan_edge": EDGE_FIELDS[:6]}
        grouped: dict[str, list[dict[str, Any]]] = {kind: [] for kind in fields}
        imported: set[str] = set()
        existing = {p["name"] for p in self.list_projects()}
        for record in iterator:
            kind = record.get("type", "")
            if kind not in fields:
                raise ValueError(f"Tipo de registro desconocido: {kind}")
            row = {k: v for k, v in record.items() if k != "type"}
            unknown = set(row) - set(fields[kind])
            if unknown or not row or any(k not in row for k in required[kind]):
                raise ValueError(f"Campos no validos en {kind}: {sorted(unknown)}")
            if kind == "project":
                if row["name"] in existing or row["name"] in imported:
                    raise ValueError(f"Ya existe el proyecto '{row['name']}': solo se restaura en un "
                                     "almacen vacio o con proyectos de otro nombre")
                imported.add(row["name"])
            elif row["project"] not in imported:
                # nunca se escribe en un proyecto que la copia no declara (ni en uno que ya existia)
                raise ValueError(f"La copia trae datos del proyecto '{row.get('project')}' sin declararlo")
            grouped[kind].append(row)
        ids = {(n["project"], n["id"]) for n in grouped["node"]}
        for edge in grouped["edge"]:
            if (edge["project"], edge["source"]) not in ids or (edge["project"], edge["target"]) not in ids:
                raise ValueError("La copia trae una relacion a un nodo que no existe")

        def work(tx: Any) -> None:
            tx.run("UNWIND $rows AS row CREATE (:Project {key: $ns + $sep + row.name, ns: $ns, name: row.name, "
                   "description: coalesce(row.description, ''), root_path: coalesce(row.root_path, ''), "
                   "created_at: coalesce(row.created_at, $now)})",
                   rows=grouped["project"], ns=self.ns, sep=SEP, now=_now())
            nodes = [self._node_props(n["project"], n["origin"], {f: n.get(f, "" if f not in ("start_line", "end_line")
                                                                          else 0) for f in NODE_FIELDS}
                                      | {"updated_at": n.get("updated_at")}) for n in grouped["node"]]
            if nodes:
                tx.run("UNWIND $rows AS row CREATE (n:Node) SET n = row", rows=nodes)
            edge_rows = [{"a": _key(self.ns, e["project"], e["source"]), "b": _key(self.ns, e["project"], e["target"]),
                          "project": e["project"], "relation": e["relation"], "confidence": e["confidence"],
                          "origin": e["origin"], "note": e.get("note", "")} for e in grouped["edge"]]
            if edge_rows:
                tx.run("UNWIND $rows AS row MATCH (a:Node {key: row.a}), (b:Node {key: row.b}) "
                       "MERGE (a)-[r:REL {relation: row.relation, origin: row.origin}]->(b) "
                       "SET r.ns = $ns, r.project = row.project, r.confidence = row.confidence, r.note = row.note",
                       rows=edge_rows, ns=self.ns)
            for project in {e["project"] for e in grouped["orphan_edge"]}:
                self._store_orphans(tx, project, [{**e, "note": e.get("note", "")} for e in grouped["orphan_edge"]
                                                  if e["project"] == project])
        self._write(work)

    # -- Pruebas --------------------------------------------------------------------

    def wipe_namespace(self) -> None:
        """Borra todo lo de ESTE namespace (grafo, vectores y estado local). Solo lo usan las pruebas."""
        if self.ns == "main":
            raise RuntimeError("No se borra el namespace real")

        def work(tx: Any) -> None:
            for label in ("Node", "Orphan", "Pending", "Project"):
                tx.run(f"MATCH (x:{label} {{ns: $ns}}) DETACH DELETE x", ns=self.ns)
        self._write(work)
        self._drop_all_chunks()
        with self._local.lock, self._local.db:
            self._local.db.execute("DELETE FROM meta WHERE key NOT IN ('schema_version', 'embedding_model', 'embedding_dim')")
