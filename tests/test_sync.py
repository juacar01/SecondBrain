"""Extraccion real con graphify sobre un proyecto de ejemplo."""

import json

import pytest

from secondbrain.extractors.code import convert, is_excluded
from secondbrain.models import EdgeIn, NodeIn
from secondbrain.sync import sync_project

AUTH_CPP = "bool login(const char* user) {\n    return user != nullptr;\n}\n\nint main() {\n    return login(\"a\") ? 0 : 1;\n}\n"
TOKEN_TS = "export class TokenService {\n  verify(t: string) { return check(t); }\n}\nfunction check(t: string) { return t.length > 0; }\n"


@pytest.fixture
def project(store, tmp_path):
    root = tmp_path / "proyecto"
    (root / "src").mkdir(parents=True)
    (root / "claves").mkdir()
    (root / "src" / "auth.cpp").write_text(AUTH_CPP, encoding="utf-8")
    (root / "src" / "token.ts").write_text(TOKEN_TS, encoding="utf-8")
    (root / "claves" / "privada.py").write_text("def secreto():\n    pass\n", encoding="utf-8")
    store.create_project("demo", root_path=str(root))
    return root


def _sync(store, tmp_path):
    return sync_project(store, "demo", tmp_path / "data")


def _id(store, name):
    return next(r["id"] for r in store.find_symbols(name, "demo") if r["name"] == name)


def test_exclusiones_por_defecto():
    for bad in ("claves/a.py", "x/licencias/b.ts", ".env.local", "k/server.pem", "cfg/secret_prod.yaml",
                "ui/package-lock.json", ".claude/worktrees/w/a.py"):
        assert is_excluded(bad), bad
    for good in ("src/auth.cpp", "presets/natural.json", "ui/src/tokenizer.ts", "docs/claveles.md"):
        assert not is_excluded(good), good


def test_extrae_sin_escribir_en_el_proyecto(store, project, tmp_path):
    before = sorted(p.relative_to(project).as_posix() for p in project.rglob("*"))
    stats = _sync(store, tmp_path)
    assert (stats["files"], stats["excluded_files"], stats["failed_files"]) == (2, 1, 0)
    assert sorted(p.relative_to(project).as_posix() for p in project.rglob("*")) == before
    assert store.find_symbols("secreto", "demo") == []
    path = store.shortest_path("demo", _id(store, "main"), _id(store, "login"))
    assert [e["relation"] for e in path["edges"]] == ["calls"]
    login = store.get_node("demo", _id(store, "login"))
    assert (login["file_path"], login["start_line"], login["end_line"]) == ("src/auth.cpp", 1, 4)


def test_reindexar_no_pierde_lo_de_la_ia(store, project, tmp_path):
    _sync(store, tmp_path)
    login, check = _id(store, "login"), _id(store, "check")
    store.upsert_nodes("demo", [NodeIn(id="decision:jwt", name="Usar JWT", kind="decision")], "ai")
    store.upsert_edges("demo", [EdgeIn(source="decision:jwt", target=login, relation="afecta"),
                                EdgeIn(source="decision:jwt", target=check, relation="afecta")], "ai")

    again = _sync(store, tmp_path)
    assert (again["added"], again["updated"], again["removed"]) == (0, 0, 0)

    # cambia un archivo: las relaciones hacia los demas se conservan
    (project / "src" / "token.ts").write_text(TOKEN_TS.replace("> 0", "> 1") + "function extra() {}\n",
                                              encoding="utf-8")
    changed = _sync(store, tmp_path)
    assert changed["added"] == 1 and changed["removed"] == 0
    assert len(store.neighbors("demo", "decision:jwt")["neighbors"]) == 2

    # el simbolo desaparece y vuelve: la relacion de la IA se recupera
    (project / "src" / "auth.cpp").write_text("int main() { return 0; }\n", encoding="utf-8")
    removed = _sync(store, tmp_path)
    assert removed["orphan_edges"] == 1
    assert [n["id"] for n in store.neighbors("demo", "decision:jwt")["neighbors"]] == [check]
    assert any(r["type"] == "orphan_edge" for r in store.export_records())
    (project / "src" / "auth.cpp").write_text(AUTH_CPP, encoding="utf-8")
    assert _sync(store, tmp_path)["orphan_edges"] == 0
    assert len(store.neighbors("demo", "decision:jwt")["neighbors"]) == 2


def test_los_json_de_datos_son_nodos_relacionados(store, tmp_path):
    root = tmp_path / "proyecto"
    for relative, data in {
        "looks/dia/look.json": {"name": "Look de dia", "category": "natural", "pieces": [{"piece": "sombra/nude"}]},
        "piezas/sombra/nude/pieza.json": {"id": "nude", "color": "#8d725a"},
        "presets/estudio.json": {"name": "Estudio", "api_token": "NO-GUARDAR", "light": {"contrast": 1.1}},
    }.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(json.dumps(data), encoding="utf-8")
    (root / "roto.json").write_text("{", encoding="utf-8")
    store.create_project("demo", root_path=str(root))
    stats = _sync(store, tmp_path)
    assert (stats["files"], stats["nodes"], stats["edges"], stats["failed_files"]) == (4, 3, 1, 1)
    look = "data:looks/dia/look.json"
    assert [n["id"] for n in store.neighbors("demo", look)["neighbors"]] == ["data:piezas/sombra/nude/pieza.json"]
    assert store.search("contrast estudio", "demo")[0]["name"] == "Estudio"
    assert store.search("GUARDAR", "demo") == []


def test_sin_carpeta_no_se_puede_sincronizar(store, tmp_path):
    store.create_project("vacio")
    with pytest.raises(ValueError):
        sync_project(store, "vacio", tmp_path)


def test_graphifyignore_excluye_y_se_puede_deshacer(store, project, tmp_path):
    _sync(store, tmp_path)
    check = _id(store, "check")
    store.upsert_nodes("demo", [NodeIn(id="nota", name="Nota")], "ai")
    store.upsert_edges("demo", [EdgeIn(source="nota", target=check, relation="afecta")], "ai")
    rules = project / ".graphifyignore"
    rules.write_text("src/token.ts\n", encoding="utf-8")
    assert _sync(store, tmp_path)["orphan_edges"] == 1
    assert store.find_symbols("TokenService", "demo") == [] and store.find_symbols("login", "demo")
    rules.unlink()
    assert _sync(store, tmp_path)["orphan_edges"] == 0
    assert store.neighbors("demo", "nota")["neighbors"][0]["id"] == check


def test_cambiar_un_archivo_no_toca_lo_demas(store, tmp_path):
    """Criterio de la fase 2: solo cambia ese archivo; se conservan las relaciones entrantes y lo de la IA."""
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.py").write_text("def base():\n    return 1\n", encoding="utf-8")
    (root / "b.py").write_text("from a import base\n\ndef usa():\n    return base()\n", encoding="utf-8")
    store.create_project("demo", root_path=str(root))
    _sync(store, tmp_path)
    base, usa = _id(store, "base"), _id(store, "usa")
    store.upsert_nodes("demo", [NodeIn(id="nota", name="Nota")], "ai")
    store.upsert_edges("demo", [EdgeIn(source="nota", target=base, relation="afecta")], "ai")
    def snapshot():
        return {n["id"]: n for n in store.list_nodes("demo", "extractor:graphify") if n["file_path"] == "b.py"}
    untouched = snapshot()

    (root / "a.py").write_text("def base():\n    return 2\n\n\ndef otra():\n    pass\n", encoding="utf-8")
    stats = _sync(store, tmp_path)
    assert (stats["added"], stats["removed"]) == (1, 0)
    assert snapshot() == untouched
    around = {n["id"] for n in store.neighbors("demo", base)["neighbors"]}
    assert {usa, "nota"} <= around and store.get_node("demo", "nota")


def test_no_ejecuta_codigo_del_proyecto(store, project, tmp_path, monkeypatch):
    marker = tmp_path / "ejecutado.txt"
    (project / "fnmatch.py").write_text(f"open({str(marker)!r}, 'w').close()", encoding="utf-8")
    monkeypatch.chdir(project)
    _sync(store, tmp_path)
    assert not marker.exists()


def test_un_elemento_raro_no_tumba_la_sincronizacion(store):
    raw = {"nodes": [{"id": "vacio", "label": "", "source_file": "a.cpp"},
                     {"id": "fuera", "label": "x", "source_file": "../otro/b.cpp"},
                     {"id": "abs", "label": "y", "source_file": "C:/lib/c.h"}],
           "edges": [{"source": "vacio", "target": "fuera", "relation": "calls"},
                     {"source": "vacio", "target": "abs", "relation": ""}]}
    result = convert(raw)
    assert [(n["name"], n["file_path"]) for n in result["nodes"]] == [("vacio", "a.cpp"), ("x", ""), ("y", "")]
    store.create_project("demo")
    stats = store.replace_extraction("demo", "extractor:graphify", result["nodes"], result["edges"], result["pending"])
    assert (stats["nodes"], stats["edges"]) == (3, 1)
