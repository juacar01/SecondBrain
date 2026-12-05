"""Indexado del vault."""

import pytest

from secondbrain.models import EdgeIn, NodeIn
from secondbrain.sync import sync_project
from secondbrain.vault.location import find_vault

LOGIN_PY = "def validar_sesion(token):\n    return bool(token)\n"
NOTE = """---
tipo: componente
aliases: [AUTH]
code_refs:
  - src/login.py
  - no/existe.py
---

# Autenticacion

## Sesiones
La funcion `validar_sesion()` revisa el token. Ver [[decision-tokens|la decision]] y [[nota-pendiente]].

```
[[dentro-de-un-bloque]]
```
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def project(store, tmp_path):
    root = tmp_path / "proyecto"
    write(root / "src" / "login.py", LOGIN_PY)
    write(root / ".gitignore", "vault/\n")
    write(root / "vault" / ".obsidian" / "app.json", "{}")
    write(root / "vault" / "auth.md", NOTE)
    write(root / "vault" / "decision-tokens.md", "# Tokens\nSe usan tokens cortos. Volver a [[AUTH]].\n")
    write(root / "vault" / "99-Templates" / "plantilla.md", "# {{date}}\n")
    write(root / ".SecondBrain" / "proyecto.json", '{"name": "demo"}')
    store.create_project("demo", root_path=str(root))
    return root


def _edges(store):
    return {(r["source"], r["relation"], r["target"]) for r in store.export_records() if r["type"] == "edge"}


def test_indexa_el_vault_una_sola_vez_y_enlaza_el_codigo(store, project, tmp_path):
    stats = sync_project(store, "demo", tmp_path / "data")
    assert (stats["notes"]["files"], stats["notes"]["vault"], stats["notes"]["unresolved_links"]) == (2, "vault", 2)
    assert stats["files"] == 1  # ni las notas ni proyecto.json pasan por el extractor de codigo
    edges = _edges(store)
    login_file = next(r["id"] for r in store.list_nodes("demo", "extractor:graphify") if r["kind"] == "file")
    function = store.find_symbols("validar_sesion", "demo")[0]["id"]
    assert ("md:vault/auth.md", "documents", login_file) in edges
    assert ("md:vault/auth.md", "mentions", function) in edges
    assert ("md:vault/auth.md", "links_to", "md:vault/decision-tokens.md") in edges
    assert ("md:vault/decision-tokens.md", "links_to", "md:vault/auth.md") in edges  # por alias
    assert store.search("revisa token", "demo")[0]["kind"] in ("section", "componente")
    assert sync_project(store, "demo", tmp_path / "data")["notes"]["added"] == 0


def test_un_enlace_quitado_de_la_nota_no_resucita(store, project, tmp_path):
    sync_project(store, "demo", tmp_path / "data")
    function = store.find_symbols("validar_sesion", "demo")[0]["id"]
    store.upsert_nodes("demo", [NodeIn(id="d:1", name="decision")], "ai")
    store.upsert_edges("demo", [EdgeIn(source="d:1", target=function, relation="afecta")], "ai")

    write(project / "src" / "login.py", "def otra():\n    return 1\n")
    write(project / "vault" / "auth.md", "# Autenticacion\nSin referencias.\n")
    sync_project(store, "demo", tmp_path / "data")
    write(project / "src" / "login.py", LOGIN_PY)
    sync_project(store, "demo", tmp_path / "data")

    edges = _edges(store)
    assert ("d:1", "afecta", function) in edges  # lo de la IA vuelve
    assert not any(s == "md:vault/auth.md" and r == "mentions" for s, r, _ in edges)  # lo de la nota no


def test_donde_esta_el_vault(tmp_path):
    root = tmp_path / "App"
    root.mkdir()
    assert find_vault(root) is None
    (root / "vault").mkdir()  # una carpeta cualquiera llamada vault no es un vault de Obsidian
    assert find_vault(root) is None
    (root / ".SecondBrain" / "Otro-vault").mkdir(parents=True)
    assert find_vault(root).managed and find_vault(root).path.name == "Otro-vault"
    (root / "vault" / ".obsidian").mkdir()
    assert not find_vault(root).managed and find_vault(root).path.name == "vault"


def test_borrar_proyecto(store, project, tmp_path):
    sync_project(store, "demo", tmp_path / "data")
    store.upsert_nodes("demo", [NodeIn(name="aporte")], "ai")
    with pytest.raises(ValueError, match="IA"):
        store.delete_project("demo")
    assert store.delete_project("demo", force=True)["ai_nodes_lost"] == 1
    assert store.list_projects() == [] and store.search("tokens") == []
    assert (project / "vault" / "auth.md").is_file()
    store.create_project("demo")
    assert store.search("tokens") == []
