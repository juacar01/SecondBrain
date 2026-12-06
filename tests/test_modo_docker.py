"""El almacen elegido manda: Docker caido no se sustituye por SQLite. No necesitan contenedores."""

import json

import pytest

from secondbrain import config as config_module
from secondbrain.config import Config, load_config, save_config
from secondbrain.store import SqliteStore
from secondbrain.store.factory import StoreUnavailable, open_store


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SECONDBRAIN_HOME", str(tmp_path))
    return tmp_path


def test_el_almacen_por_defecto_es_sqlite_y_no_se_escribe(home):
    save_config("data", 8765)
    assert "store" not in json.loads(config_module.config_file().read_text(encoding="utf-8"))
    assert load_config().store == "sqlite"
    store = open_store(load_config())
    assert isinstance(store, SqliteStore)
    store.close()


def test_docker_se_guarda_y_se_lee(home):
    save_config("data", 8765, store="docker")
    assert load_config().store == "docker"
    assert load_config().data_dir == home / "data"


def test_docker_sin_credenciales_no_cae_a_sqlite(home):
    config = save_config("data", 8765, store="docker")
    with pytest.raises(StoreUnavailable, match="docker up"):
        open_store(config)
    assert not config.database.exists()  # no se creo una base SQLite por el camino


def test_docker_caido_no_cae_a_sqlite(home):
    config = save_config("data", 8765, store="docker")
    config.data_dir.mkdir(parents=True)
    (config.data_dir / "docker.json").write_text(json.dumps(
        {"neo4j_password": "x", "qdrant_key": "y", "bolt_port": 1, "qdrant_port": 1}), encoding="utf-8")
    with pytest.raises(StoreUnavailable, match="no usa SQLite"):
        open_store(config)
    assert not config.database.exists()


def test_un_valor_raro_de_almacen_vuelve_a_sqlite(home):
    config_module.config_file().write_text(json.dumps({"store": "otro"}), encoding="utf-8")
    assert load_config().store == "sqlite"
    assert isinstance(Config(home).store, str)
