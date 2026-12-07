"""Relaciones entre proyectos: se guardan, se consultan, entran en la copia y se van con el proyecto."""

import pytest

from secondbrain import backup, links


@pytest.fixture
def two(store):
    store.create_project("a")
    store.create_project("b")
    store.create_project("c")
    return store


def test_relacionar_consultar_y_quitar(two):
    links.link(two, "a", "b", "depende_de", "usa su API")
    links.link(two, "a", "b", "depende_de", "nota nueva")  # la misma relacion no se duplica
    links.link(two, "c", "a")
    assert [x["note"] for x in links.list_links(two) if x["source"] == "a"] == ["nota nueva"]
    vistas = links.list_links(two, "a")
    assert {(x["direction"], x["relation"]) for x in vistas} == {("out", "depende_de"), ("in", "relacionado_con")}
    assert links.unlink(two, "a", "b", "otra") == {"removed": 0}
    assert links.unlink(two, "a", "b") == {"removed": 1}
    assert len(links.list_links(two)) == 1


def test_rechaza_lo_invalido(two):
    with pytest.raises(ValueError):
        links.link(two, "a", "a")
    with pytest.raises(ValueError):
        links.link(two, "a", "b", "  ")
    with pytest.raises(ValueError):
        links.link(two, "a", "no-existe")


def test_borrar_un_proyecto_borra_sus_relaciones(two):
    links.link(two, "a", "b")
    links.link(two, "b", "c")
    assert links.forget_project(two, "b") == 2
    assert links.list_links(two) == []


def test_en_la_copia_solo_van_las_que_tienen_sus_dos_extremos(two, tmp_path):
    links.link(two, "a", "b", "depende_de", "x")
    links.link(two, "a", "c")
    data, _ = backup.create(two, tmp_path)
    solo, _ = backup.create(two, tmp_path, only="a")
    from secondbrain.store import SqliteStore

    nuevo = SqliteStore(tmp_path / "nuevo.db")
    report = backup.restore(nuevo, data, data_dir=tmp_path / "d1")
    assert report["project_links"] == 2
    assert {(x["source"], x["target"], x["relation"]) for x in links.list_links(nuevo)} == {
        ("a", "b", "depende_de"), ("a", "c", "relacionado_con")}
    parcial = SqliteStore(tmp_path / "parcial.db")
    assert backup.restore(parcial, solo, data_dir=tmp_path / "d2")["project_links"] == 0


def test_la_web_tiene_la_pestana_de_relaciones():
    from pathlib import Path

    import secondbrain

    static = Path(secondbrain.__file__).parent / "static"
    assert 'data-tab="links"' in (static / "index.html").read_text(encoding="utf-8")
    assert 'api("links"' in (static / "app.js").read_text(encoding="utf-8")
