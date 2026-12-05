from pathlib import Path

import pytest

from secondbrain.files import check_root, read_node_content


def test_raices_demasiado_amplias():
    home = Path.home()
    for bad in (str(home), str(home.parent), home.anchor, "relativa"):
        with pytest.raises(ValueError):
            check_root(bad)


def test_rechaza_carpetas_de_claves_como_raiz(tmp_path):
    for bad in (".ssh", "claves", ".aws/perfil"):
        (tmp_path / bad).mkdir(parents=True)
        with pytest.raises(ValueError, match="claves"):
            check_root(str(tmp_path / bad))


def test_lee_solo_dentro_de_la_raiz(tmp_path):
    root = tmp_path / "proyecto"
    root.mkdir()
    (root / "a.py").write_text("uno\ndos\ntres\n", encoding="utf-8")
    (tmp_path / "secreto.txt").write_text("no", encoding="utf-8")
    project = {"root_path": str(root)}
    node = {"file_path": "a.py", "start_line": 2, "end_line": 2}
    assert read_node_content(project, node, 0)["content"] == "2: dos"
    with pytest.raises(ValueError):
        read_node_content(project, node | {"file_path": "../secreto.txt"})
    (root / ".env").write_text("CLAVE=1", encoding="utf-8")
    with pytest.raises(ValueError, match="sensible"):
        read_node_content(project, node | {"file_path": ".env"})
