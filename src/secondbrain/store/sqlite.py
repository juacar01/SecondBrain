"""Almacen embebido: SQLite con FTS5 y sqlite-vec."""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import sqlite_vec

from secondbrain.files import SECRET_RE
from secondbrain.models import EdgeIn, NodeIn
from secondbrain.store.base import EXPORT_FORMAT, Store

SCHEMA_VERSION = "1"
EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
EMBEDDING_DIM = 384
PROJECT_NAME_RE = re.compile(r"^\w[\w .-]{0,63}$")
# Palabras que no ayudan a encontrar nada en una pregunta en español.
STOPWORDS = frozenset(
    "a al algo como cómo con cual cuál cuando cuándo de del dentro donde dónde el ella en entre es eso esa ese esta "
    "está este esto hace hacer hay la las le les lo los más mas me mi mis no nos o para pero poder por porque "
    "pasa qué que quien quién se ser si sin sobre son su sus también te un una uno unos y ya yo".split())
ENDINGS = ("aciones", "ación", "amiento", "imiento", "ando", "iendo", "arse", "irse", "es", "ar", "er", "ir",
           "as", "os", "s", "a", "o")


def _stem(word: str) -> str:
    """Recorta la terminacion; con la busqueda por prefijo une "guardar", "guardado" y "guarda"."""
    for ending in ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word

NODE_FIELDS = ("id", "kind", "name", "qualname", "source_type", "file_path",
               "start_line", "end_line", "signature", "doc")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projects (
    name TEXT PRIMARY KEY, description TEXT NOT NULL DEFAULT '', root_path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS nodes (
    pk INTEGER PRIMARY KEY,
    project TEXT NOT NULL REFERENCES projects(name) ON DELETE CASCADE,
    id TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, qualname TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'knowledge', file_path TEXT NOT NULL DEFAULT '',
    start_line INTEGER NOT NULL DEFAULT 0, end_line INTEGER NOT NULL DEFAULT 0,
    signature TEXT NOT NULL DEFAULT '', doc TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (project, id));
CREATE INDEX IF NOT EXISTS nodes_name ON nodes(project, name);
CREATE INDEX IF NOT EXISTS nodes_file ON nodes(project, file_path);
CREATE TABLE IF NOT EXISTS edges (
    project TEXT NOT NULL, source TEXT NOT NULL, target TEXT NOT NULL, relation TEXT NOT NULL,
    confidence TEXT NOT NULL, origin TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (project, source, target, relation, origin),
    FOREIGN KEY (project, source) REFERENCES nodes(project, id) ON DELETE CASCADE,
    FOREIGN KEY (project, target) REFERENCES nodes(project, id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS edges_target ON edges(project, target);

CREATE VIRTUAL TABLE IF NOT EXISTS nodes_fts USING fts5(
    name, qualname, signature, doc, content='nodes', content_rowid='pk',
    tokenize="unicode61 remove_diacritics 2");
CREATE TRIGGER IF NOT EXISTS nodes_after_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts(rowid, name, qualname, signature, doc)
    VALUES (new.pk, new.name, new.qualname, new.signature, new.doc); END;
CREATE TRIGGER IF NOT EXISTS nodes_after_delete AFTER DELETE ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, name, qualname, signature, doc)
    VALUES ('delete', old.pk, old.name, old.qualname, old.signature, old.doc); END;
CREATE TRIGGER IF NOT EXISTS nodes_after_update AFTER UPDATE ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, name, qualname, signature, doc)
    VALUES ('delete', old.pk, old.name, old.qualname, old.signature, old.doc);
    INSERT INTO nodes_fts(rowid, name, qualname, signature, doc)
    VALUES (new.pk, new.name, new.qualname, new.signature, new.doc); END;

-- Preparadas para la fase 2 (fragmentos, enlaces por resolver y vectores).
CREATE TABLE IF NOT EXISTS chunks (
    pk INTEGER PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(name) ON DELETE CASCADE,
    node_id TEXT NOT NULL, text TEXT NOT NULL, page INTEGER);
CREATE TABLE IF NOT EXISTS pending_links (
    project TEXT NOT NULL REFERENCES projects(name) ON DELETE CASCADE,
    file_path TEXT NOT NULL, source TEXT NOT NULL, relation TEXT NOT NULL, target_name TEXT NOT NULL,
    origin TEXT NOT NULL DEFAULT '');
-- Relaciones de IA cuyo extremo desaparecio al reindexar; se recuperan si vuelve.
CREATE TABLE IF NOT EXISTS orphan_edges (
    project TEXT NOT NULL REFERENCES projects(name) ON DELETE CASCADE,
    source TEXT NOT NULL, target TEXT NOT NULL, relation TEXT NOT NULL,
    confidence TEXT NOT NULL, origin TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (project, source, target, relation, origin));
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vectors USING vec0(
    project TEXT partition key, embedding float[{EMBEDDING_DIM}] distance_metric=cosine);
"""

# vec0 no admite borrado en cascada: al desaparecer un nodo se limpian sus fragmentos y vectores.
CHUNK_SCHEMA = """
CREATE INDEX IF NOT EXISTS chunks_node ON chunks(project, node_id);
CREATE INDEX IF NOT EXISTS chunks_pending ON chunks(embedded);
CREATE TRIGGER IF NOT EXISTS nodes_drop_chunks AFTER DELETE ON nodes BEGIN
    DELETE FROM chunk_vectors WHERE rowid IN
        (SELECT pk FROM chunks WHERE project = old.project AND node_id = old.id);
    DELETE FROM chunks WHERE project = old.project AND node_id = old.id; END;
"""


class SqliteStore(Store):
    """Una sola conexion protegida por un cerrojo: el servicio es el unico que escribe."""

    def __init__(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.enable_load_extension(True)
        sqlite_vec.load(self._db)
        self._db.enable_load_extension(False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript(SCHEMA)
        if not any(r["name"] == "origin" for r in self._db.execute("PRAGMA table_info(pending_links)")):
            self._db.execute("ALTER TABLE pending_links ADD COLUMN origin TEXT NOT NULL DEFAULT ''")
        columns = {r["name"] for r in self._db.execute("PRAGMA table_info(chunks)")}
        for column, kind in (("hash", "TEXT NOT NULL DEFAULT ''"), ("embedded", "INTEGER NOT NULL DEFAULT 0")):
            if column not in columns:
                self._db.execute(f"ALTER TABLE chunks ADD COLUMN {column} {kind}")
        self._db.executescript(CHUNK_SCHEMA)
        with self._db:
            for key, value in (("schema_version", SCHEMA_VERSION), ("embedding_model", EMBEDDING_MODEL),
                               ("embedding_dim", str(EMBEDDING_DIM))):
                self._db.execute("INSERT OR IGNORE INTO meta VALUES (?, ?)", (key, value))
        stored = dict(self._db.execute("SELECT key, value FROM meta").fetchall())
        if stored["embedding_model"] != EMBEDDING_MODEL and stored["embedding_dim"] == str(EMBEDDING_DIM):
            # los vectores de otro modelo no se pueden comparar: se borran y se recalculan solos
            with self._db:
                self._db.execute("DELETE FROM chunk_vectors")
                self._db.execute("DELETE FROM chunks")
                self._db.execute("UPDATE meta SET value = ? WHERE key = 'embedding_model'", (EMBEDDING_MODEL,))
            stored["embedding_model"] = EMBEDDING_MODEL
        expected = (SCHEMA_VERSION, EMBEDDING_MODEL, str(EMBEDDING_DIM))
        if (stored["schema_version"], stored["embedding_model"], stored["embedding_dim"]) != expected:
            self._db.close()
            raise RuntimeError(f"La base de datos {path} es de otra version o modelo: {stored}")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _rows(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, tuple(params)).fetchall()]

    # -- Proyectos --------------------------------------------------------

    def create_project(self, name: str, description: str = "", root_path: str = "") -> dict[str, Any]:
        if not PROJECT_NAME_RE.match(name):
            raise ValueError("Nombre no valido: letras, numeros, espacios, punto o guion; maximo 64")
        with self._lock:
            try:
                with self._db:
                    self._db.execute("INSERT INTO projects(name, description, root_path) VALUES (?, ?, ?)",
                                     (name, description, root_path))
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"El proyecto '{name}' ya existe") from exc
        return self.get_project(name)

    def get_project(self, name: str) -> dict[str, Any]:
        rows = self._rows("SELECT * FROM projects WHERE name = ?", (name,))
        if not rows:
            raise ValueError(f"No existe el proyecto '{name}'")
        return rows[0]

    def list_projects(self) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT p.name, p.description, p.root_path,"
            " (SELECT count(*) FROM nodes n WHERE n.project = p.name) AS nodes,"
            " (SELECT count(*) FROM edges e WHERE e.project = p.name) AS edges"
            " FROM projects p ORDER BY p.name")

    def set_root(self, name: str, root_path: str) -> None:
        with self._lock:
            self.get_project(name)
            with self._db:
                self._db.execute("UPDATE projects SET root_path = ? WHERE name = ?", (root_path, name))

    # -- Escritura del grafo ----------------------------------------------

    def upsert_nodes(self, project: str, nodes: Iterable[NodeIn], origin: str) -> dict[str, Any]:
        saved: list[str] = []
        skipped: list[dict[str, str]] = []
        columns = ", ".join(NODE_FIELDS)
        marks = ", ".join("?" for _ in NODE_FIELDS)
        updates = ", ".join(f"{f} = excluded.{f}" for f in NODE_FIELDS if f != "id")
        sql = (f"INSERT INTO nodes(project, origin, {columns}) VALUES (?, ?, {marks})"
               f" ON CONFLICT(project, id) DO UPDATE SET {updates}, origin = excluded.origin,"
               " updated_at = datetime('now')")
        with self._lock:
            self.get_project(project)
            with self._db:
                for node in nodes:
                    node_id = node.resolved_id()
                    if origin.startswith("ai") and SECRET_RE.search(f"{node.name}\n{node.signature}\n{node.doc}"):
                        skipped.append({"id": node_id, "reason": "parece contener una clave o un token"})
                        continue
                    owner = self._db.execute("SELECT origin FROM nodes WHERE project = ? AND id = ?",
                                             (project, node_id)).fetchone()
                    if owner and owner["origin"].startswith("extractor:") and owner["origin"] != origin:
                        skipped.append({"id": node_id, "reason": f"pertenece a {owner['origin']}"})
                        continue
                    data = node.model_dump() | {"id": node_id}
                    self._db.execute(sql, (project, origin, *(data[f] for f in NODE_FIELDS)))
                    saved.append(node_id)
        return {"saved": saved, "skipped": skipped}

    def upsert_edges(self, project: str, edges: Iterable[EdgeIn], origin: str) -> dict[str, Any]:
        saved = 0
        skipped: list[dict[str, str]] = []
        with self._lock:
            self.get_project(project)
            with self._db:
                for e in edges:
                    if SECRET_RE.search(f"{e.relation}\n{e.note}"):
                        skipped.append({"source": e.source, "target": e.target,
                                        "reason": "parece contener una clave o un token"})
                        continue
                    try:
                        self._db.execute(
                            "INSERT INTO edges(project, source, target, relation, confidence, origin, note)"
                            " VALUES (?, ?, ?, ?, ?, ?, ?)"
                            " ON CONFLICT(project, source, target, relation, origin)"
                            " DO UPDATE SET confidence = excluded.confidence, note = excluded.note",
                            (project, e.source, e.target, e.relation, e.confidence, origin, e.note))
                        saved += 1
                    except sqlite3.IntegrityError:
                        skipped.append({"source": e.source, "target": e.target,
                                        "reason": "algun extremo no existe en el proyecto"})
        return {"saved": saved, "skipped": skipped}

    def delete_nodes(self, project: str, ids: Iterable[str]) -> dict[str, Any]:
        deleted: list[str] = []
        skipped: list[str] = []
        with self._lock:
            self.get_project(project)
            with self._db:
                for node_id in ids:
                    cur = self._db.execute(
                        "DELETE FROM nodes WHERE project = ? AND id = ? AND (origin = 'ai' OR origin LIKE 'ai:%')",
                        (project, node_id))
                    (deleted if cur.rowcount else skipped).append(node_id)
                    if cur.rowcount:
                        self._db.execute("DELETE FROM orphan_edges WHERE project = ? AND (source = ? OR target = ?)",
                                         (project, node_id, node_id))
        return {"deleted": deleted, "skipped": skipped}

    def replace_extraction(self, project: str, origin: str, nodes: list[dict[str, Any]],
                           edges: list[dict[str, Any]], pending: list[dict[str, str]]) -> dict[str, Any]:
        incoming = {n["id"]: NodeIn(**n).model_dump() for n in nodes}
        columns = ", ".join(NODE_FIELDS)
        updates = ", ".join(f"{f} = excluded.{f}" for f in NODE_FIELDS if f != "id")
        upsert = (f"INSERT INTO nodes(project, origin, {columns}) VALUES (?, ?, {', '.join('?' * len(NODE_FIELDS))})"
                  f" ON CONFLICT(project, id) DO UPDATE SET {updates}, origin = excluded.origin,"
                  " updated_at = datetime('now')")
        edge_columns = "project, source, target, relation, confidence, origin, note"
        stats = {"added": 0, "updated": 0, "removed": 0, "unchanged": 0}
        with self._lock:
            self.get_project(project)
            with self._db:  # todo o nada
                current = {r["id"]: dict(r) for r in self._db.execute(
                    f"SELECT origin, {columns} FROM nodes WHERE project = ?", (project,))}
                for node_id, node in incoming.items():
                    old = current.get(node_id)
                    if old and not old["origin"].startswith("extractor:"):
                        stats["kept_ai"] = stats.get("kept_ai", 0) + 1
                        continue
                    if old and old["origin"] == origin and all(old[f] == node[f] for f in NODE_FIELDS):
                        stats["unchanged"] += 1
                        continue
                    self._db.execute(upsert, (project, origin, *(node[f] for f in NODE_FIELDS)))
                    stats["updated" if old else "added"] += 1
                gone = [i for i, n in current.items() if n["origin"] == origin and i not in incoming]
                for node_id in gone:
                    self._db.execute(
                        f"INSERT OR REPLACE INTO orphan_edges({edge_columns}) SELECT {edge_columns} FROM edges"
                        " WHERE project = ? AND (source = ? OR target = ?) AND origin NOT LIKE 'extractor:%'",
                        (project, node_id, node_id))
                    self._db.execute("DELETE FROM nodes WHERE project = ? AND id = ?", (project, node_id))
                stats["removed"] = len(gone)

                self._db.execute("DELETE FROM edges WHERE project = ? AND origin = ?", (project, origin))
                self._db.executemany(
                    f"INSERT OR REPLACE INTO edges({edge_columns}) VALUES (?, ?, ?, ?, ?, ?, '')",
                    [(project, e["source"], e["target"], e["relation"], e["confidence"], origin) for e in edges])

                present = ("EXISTS (SELECT 1 FROM nodes n WHERE n.project = o.project AND n.id = o.source)"
                           " AND EXISTS (SELECT 1 FROM nodes n WHERE n.project = o.project AND n.id = o.target)")
                self._db.execute(
                    f"INSERT OR IGNORE INTO edges({edge_columns}) SELECT {edge_columns} FROM orphan_edges o"
                    f" WHERE o.project = ? AND {present}", (project,))
                self._db.execute(f"DELETE FROM orphan_edges AS o WHERE o.project = ? AND {present}", (project,))

                self._db.execute("DELETE FROM pending_links WHERE project = ? AND origin = ?", (project, origin))
                self._db.executemany(
                    "INSERT INTO pending_links(project, file_path, source, relation, target_name, origin)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    [(project, p["file_path"], p["source"], p["relation"], p["target_name"], origin) for p in pending])
            stats["nodes"] = len(incoming)
            stats["edges"] = self._db.execute("SELECT count(*) FROM edges WHERE project = ? AND origin = ?",
                                              (project, origin)).fetchone()[0]
            stats["unresolved_links"] = len(pending)
            stats["orphan_edges"] = self._db.execute("SELECT count(*) FROM orphan_edges WHERE project = ?",
                                                     (project,)).fetchone()[0]
        return stats

    def delete_project(self, name: str, force: bool = False) -> dict[str, Any]:
        with self._lock:
            self.get_project(name)
            ai = self._db.execute("SELECT count(*) FROM nodes WHERE project = ? AND (origin = 'ai' OR origin LIKE 'ai:%')",
                                  (name,)).fetchone()[0]
            if ai and not force:
                raise ValueError(f"'{name}' tiene {ai} nodos aportados por IA que no se pueden regenerar."
                                 " Usa force=true solo si el usuario lo confirma.")
            with self._db:
                self._db.execute("DELETE FROM nodes WHERE project = ?", (name,))
                self._db.execute("DELETE FROM meta WHERE key = ?", (f"aportes:{name}",))
                self._db.execute("DELETE FROM projects WHERE name = ?", (name,))
        return {"deleted": name, "ai_nodes_lost": ai}

    # -- Fragmentos y vectores --------------------------------------------

    def index_nodes(self, project: str) -> list[dict[str, Any]]:
        return self._rows("SELECT id, kind, name, signature, doc, source_type, file_path FROM nodes"
                          " WHERE project = ?", (project,))

    def chunk_keys(self, project: str) -> dict[tuple[str, str], int]:
        return {(r["node_id"], r["hash"]): r["pk"] for r in
                self._rows("SELECT pk, node_id, hash FROM chunks WHERE project = ?", (project,))}

    def replace_chunks(self, project: str, add: list[tuple[str, str, str]], remove: list[int]) -> None:
        with self._lock, self._db:
            for pk in remove:
                self._db.execute("DELETE FROM chunk_vectors WHERE rowid = ?", (pk,))
                self._db.execute("DELETE FROM chunks WHERE pk = ?", (pk,))
            self._db.executemany("INSERT INTO chunks(project, node_id, hash, text) VALUES (?, ?, ?, ?)",
                                 [(project, *item) for item in add])

    def pending_chunks(self, limit: int) -> list[dict[str, Any]]:
        return self._rows("SELECT pk, project, hash, text FROM chunks WHERE embedded = 0 ORDER BY pk LIMIT ?",
                          (limit,))

    def save_vectors(self, items: list[tuple[dict[str, Any], list[float]]]) -> None:
        with self._lock, self._db:
            for chunk, vector in items:
                # el fragmento pudo borrarse mientras se calculaba
                updated = self._db.execute("UPDATE chunks SET embedded = 1 WHERE pk = ? AND hash = ? AND project = ?",
                                           (chunk["pk"], chunk["hash"], chunk["project"])).rowcount
                if updated:
                    self._db.execute("DELETE FROM chunk_vectors WHERE rowid = ?", (chunk["pk"],))
                    self._db.execute("INSERT INTO chunk_vectors(rowid, project, embedding) VALUES (?, ?, ?)",
                                     (chunk["pk"], chunk["project"], sqlite_vec.serialize_float32(vector)))

    def chunk_progress(self, project: str) -> tuple[int, int]:
        row = self._rows("SELECT count(*) AS total, coalesce(sum(embedded), 0) AS done FROM chunks"
                         " WHERE project = ?", (project,))[0]
        return row["done"], row["total"]

    def vector_search(self, vector: list[float], project: str | None, limit: int) -> list[dict[str, Any]]:
        where = " AND project = ?" if project else ""
        params: list[Any] = [sqlite_vec.serialize_float32(vector), max(1, limit) * 3]
        if project:
            params.append(project)
        rows = self._rows(
            "WITH hits AS (SELECT rowid, distance FROM chunk_vectors WHERE embedding MATCH ? AND k = ?"
            f"{where}) SELECT n.project, n.id, n.kind, n.name, n.qualname, n.file_path, n.start_line,"
            " substr(c.text, 1, 300) AS doc FROM hits JOIN chunks c ON c.pk = hits.rowid"
            " JOIN nodes n ON n.project = c.project AND n.id = c.node_id ORDER BY hits.distance", params)
        unique: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows:  # varios fragmentos del mismo nodo cuentan una vez
            unique.setdefault((row["project"], row["id"]), row)
        return list(unique.values())[:limit]

    # -- Consultas --------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        rows = self._rows("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def contributions(self, project: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        columns = "source, target, relation, confidence, origin, note"
        with self._lock:
            nodes = self._rows(f"SELECT {', '.join(NODE_FIELDS)}, origin FROM nodes WHERE project = ? AND (origin = 'ai' OR origin LIKE 'ai:%')",
                               (project,))
            edges = self._rows(f"SELECT {columns} FROM edges WHERE project = ? AND (origin = 'ai' OR origin LIKE 'ai:%')"
                               f" UNION SELECT {columns} FROM orphan_edges WHERE project = ? AND (origin = 'ai' OR origin LIKE 'ai:%')",
                               (project, project))
        return nodes, edges

    def apply_contributions(self, project: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]],
                            delete_missing: bool) -> dict[str, Any]:
        columns = "project, source, target, relation, confidence, origin, note"
        key = ("source", "target", "relation", "origin")
        match = "project = ? AND source = ? AND target = ? AND relation = ? AND origin = ?"
        insert_node = (f"INSERT INTO nodes(project, origin, {', '.join(NODE_FIELDS)})"
                       f" VALUES (?, ?, {', '.join('?' * len(NODE_FIELDS))}) ON CONFLICT(project, id) DO UPDATE SET "
                       f"{', '.join(f'{f} = excluded.{f}' for f in NODE_FIELDS if f != 'id')},"
                       " origin = excluded.origin, updated_at = datetime('now')")
        stats = {"imported_nodes": 0, "imported_edges": len(edges), "deleted_nodes": 0, "deleted_edges": 0}
        with self._lock:
            self.get_project(project)
            with self._db:
                old_nodes, old_edges = self.contributions(project)
                if delete_missing:
                    keep = {n["id"] for n in nodes}
                    for node in old_nodes:
                        if node["id"] not in keep:
                            self._db.execute("DELETE FROM nodes WHERE project = ? AND id = ?", (project, node["id"]))
                            stats["deleted_nodes"] += 1
                    wanted = {tuple(e[k] for k in key) for e in edges}
                    for edge in old_edges:
                        values = tuple(edge[k] for k in key)
                        if values not in wanted:
                            for table in ("edges", "orphan_edges"):
                                self._db.execute(f"DELETE FROM {table} WHERE {match}", (project, *values))
                            stats["deleted_edges"] += 1
                current = {n["id"]: n for n in old_nodes}
                for node in nodes:
                    if current.get(node["id"]) == node:
                        continue
                    owner = self._db.execute("SELECT origin FROM nodes WHERE project = ? AND id = ?",
                                             (project, node["id"])).fetchone()
                    if owner and owner["origin"].startswith("extractor:"):
                        continue
                    self._db.execute(insert_node, (project, node["origin"], *(node[f] for f in NODE_FIELDS)))
                    stats["imported_nodes"] += 1
                for edge in edges:
                    values = tuple(edge[k] for k in key)
                    present = self._db.execute(
                        "SELECT count(*) FROM nodes WHERE project = ? AND id IN (?, ?)",
                        (project, edge["source"], edge["target"])).fetchone()[0]
                    ready = present == len({edge["source"], edge["target"]})
                    # sin algun extremo (aun no extraido) queda en espera en lugar de perderse
                    table, other = ("edges", "orphan_edges") if ready else ("orphan_edges", "edges")
                    self._db.execute(f"DELETE FROM {other} WHERE {match}", (project, *values))
                    self._db.execute(
                        f"INSERT OR REPLACE INTO {table}({columns}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (project, edge["source"], edge["target"], edge["relation"], edge["confidence"],
                         edge["origin"], edge["note"]))
        return stats

    def list_nodes(self, project: str, origin: str) -> list[dict[str, Any]]:
        return self._rows("SELECT id, name, kind, file_path FROM nodes WHERE project = ? AND origin = ?",
                          (project, origin))

    def get_node(self, project: str, node_id: str) -> dict[str, Any] | None:
        rows = self._rows(f"SELECT project, origin, {', '.join(NODE_FIELDS)} FROM nodes"
                          " WHERE project = ? AND id = ?", (project, node_id))
        return rows[0] if rows else None

    def search(self, query: str, project: str | None = None, limit: int = 8) -> list[dict[str, Any]]:
        """Busqueda por palabras (FTS5): cualquiera de las que aportan algo; el nombre pesa mas."""
        tokens = [t.lower() for t in re.findall(r"\w+", query)]
        if not tokens:
            return []
        terms = [f'"{_stem(t)}"*' for t in [t for t in tokens if t not in STOPWORDS] or tokens]
        sql = ("SELECT n.project, n.id, n.kind, n.name, n.qualname, n.file_path, n.start_line,"
               " substr(n.doc, 1, 300) AS doc FROM nodes_fts JOIN nodes n ON n.pk = nodes_fts.rowid"
               " WHERE nodes_fts MATCH ? AND (? IS NULL OR n.project = ?)"
               " ORDER BY bm25(nodes_fts, 4, 1, 2, 1) LIMIT ?")
        return self._rows(sql, (" OR ".join(terms), project, project, max(1, min(limit, 100))))

    def find_symbols(self, query: str, project: str | None = None, limit: int = 15) -> list[dict[str, Any]]:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self._rows(
            "SELECT project, id, kind, name, qualname, file_path, start_line, signature FROM nodes"
            " WHERE (name LIKE ? ESCAPE '\\' OR qualname LIKE ? ESCAPE '\\') AND (? IS NULL OR project = ?)"
            " ORDER BY length(name), name LIMIT ?",
            (like, like, project, project, max(1, min(limit, 100))))

    def _adjacent(self, project: str, node_id: str) -> list[dict[str, Any]]:
        columns = "source, target, relation, confidence, origin"
        return self._rows(
            f"SELECT {columns} FROM edges WHERE project = ? AND source = ?"
            f" UNION ALL SELECT {columns} FROM edges WHERE project = ? AND target = ? AND source <> target",
            (project, node_id, project, node_id))

    def _require_node(self, project: str, node_id: str) -> dict[str, Any]:
        node = self.get_node(project, node_id)
        if node is None:
            raise ValueError(f"No existe el nodo '{node_id}' en '{project}'")
        return node

    def _brief(self, project: str, node_id: str) -> dict[str, Any]:
        node = self._require_node(project, node_id)
        return {k: node[k] for k in ("id", "kind", "name", "file_path", "start_line")}

    def neighbors(self, project: str, node_id: str, depth: int = 1, limit: int = 35) -> dict[str, Any]:
        with self._lock:
            self._require_node(project, node_id)
            depth, limit = max(1, min(depth, 3)), max(1, min(limit, 200))
            distance = {node_id: 0}
            edges: dict[tuple[str, str, str, str], dict[str, Any]] = {}
            frontier = [node_id]
            truncated = False
            for level in range(1, depth + 1):
                following: list[str] = []
                for current in frontier:
                    for edge in self._adjacent(project, current):
                        other = edge["target"] if edge["source"] == current else edge["source"]
                        if other not in distance:
                            if len(distance) > limit:  # el nodo de partida no cuenta
                                truncated = True
                                continue
                            distance[other] = level
                            following.append(other)
                        edges[(edge["source"], edge["target"], edge["relation"], edge["origin"])] = edge
                frontier = following
            found = [self._brief(project, i) | {"distance": d} for i, d in distance.items() if i != node_id]
        return {"start": node_id, "neighbors": found, "edges": list(edges.values()), "truncated": truncated}

    def shortest_path(self, project: str, source: str, target: str, max_hops: int = 6) -> dict[str, Any]:
        """Camino mas corto sin tener en cuenta la direccion de las relaciones."""
        with self._lock:
            self._require_node(project, source)
            self._require_node(project, target)
            came_from: dict[str, tuple[str, dict[str, Any]]] = {}
            frontier = [source]
            for _ in range(max(1, min(max_hops, 10))):
                if target in came_from or source == target:
                    break
                following: list[str] = []
                for current in frontier:
                    for edge in self._adjacent(project, current):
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
            return {"found": True, "nodes": [self._brief(project, i) for i in reversed(ids)],
                    "edges": edges[::-1]}

    def god_nodes(self, project: str, limit: int = 15) -> list[dict[str, Any]]:
        self.get_project(project)
        return self._rows(
            "SELECT n.id, n.kind, n.name, n.file_path, count(DISTINCT x.other) AS degree FROM ("
            "  SELECT source AS id, target AS other FROM edges WHERE project = ?"
            "  UNION ALL SELECT target, source FROM edges WHERE project = ?) x"
            " JOIN nodes n ON n.project = ? AND n.id = x.id"
            " WHERE x.id <> x.other GROUP BY n.pk ORDER BY degree DESC, n.name LIMIT ?",
            (project, project, project, max(1, min(limit, 100))))

    # -- Intercambio ------------------------------------------------------

    def export_records(self) -> Iterator[dict[str, Any]]:
        with self._lock:  # instantanea coherente antes de devolver nada
            projects = self._rows("SELECT * FROM projects ORDER BY name")
            nodes = self._rows(f"SELECT project, origin, updated_at, {', '.join(NODE_FIELDS)} FROM nodes"
                               " ORDER BY project, id")
            edges = self._rows("SELECT * FROM edges ORDER BY project, source, target, relation, origin")
            orphans = self._rows("SELECT * FROM orphan_edges ORDER BY project, source, target, relation, origin")
        # `meta` no se exporta: sin el hash de aportes.jsonl, tras restaurar se une sin borrar
        yield {"type": "header", "format": EXPORT_FORMAT}
        for kind, rows in (("project", projects), ("node", nodes), ("edge", edges), ("orphan_edge", orphans)):
            for row in rows:
                yield {"type": kind, **row}

    def import_records(self, records: Iterable[dict[str, Any]]) -> None:
        iterator = iter(records)
        header = next(iterator, None)
        if not header or header.get("type") != "header" or header.get("format") != EXPORT_FORMAT:
            raise ValueError("Formato de copia no reconocido")
        tables = {"project": "projects", "node": "nodes", "edge": "edges", "orphan_edge": "orphan_edges"}
        with self._lock:
            allowed = {t: {r["name"] for r in self._db.execute(f"PRAGMA table_info({t})")}
                       for t in tables.values()}
            with self._db:  # todo o nada
                imported: set[str] = set()
                for record in iterator:
                    table = tables.get(record.get("type", ""))
                    if table is None:
                        raise ValueError(f"Tipo de registro desconocido: {record.get('type')}")
                    row = {k: v for k, v in record.items() if k != "type"}
                    if table == "projects":
                        if self._db.execute("SELECT 1 FROM projects WHERE name = ?", (row.get("name"),)).fetchone():
                            raise ValueError(f"Ya existe el proyecto '{row.get('name')}': solo se restaura en un "
                                             "almacen vacio o con proyectos de otro nombre")
                        imported.add(str(row.get("name")))
                    elif row.get("project") not in imported:
                        # nunca se escribe en un proyecto que la copia no declara (ni en uno que ya existia)
                        raise ValueError(f"La copia trae datos del proyecto '{row.get('project')}' sin declararlo")
                    unknown = set(row) - allowed[table]
                    if unknown or not row:
                        raise ValueError(f"Campos no validos en {table}: {sorted(unknown)}")
                    marks = ", ".join("?" * len(row))
                    self._db.execute(f"INSERT INTO {table}({', '.join(row)}) VALUES ({marks})", tuple(row.values()))
