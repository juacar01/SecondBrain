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


def test_ensure_up_no_hace_nada_si_ya_corre(home, monkeypatch):
    from secondbrain.store import docker_env

    (home / "docker.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(docker_env, "container_state", lambda name: "running")
    monkeypatch.setattr(docker_env, "up", lambda *a, **k: pytest.fail("no debia tocar los contenedores"))
    assert docker_env.ensure_up(home) is False


def test_ensure_up_levanta_los_contenedores_parados_o_que_faltan(home, monkeypatch):
    from secondbrain.store import docker_env

    monkeypatch.setattr(docker_env, "container_state", lambda name: "")
    llamadas = []
    monkeypatch.setattr(docker_env, "up", lambda data_dir, stack=docker_env.REAL: llamadas.append(data_dir))
    assert docker_env.ensure_up(home) is True
    assert llamadas == [home]


def test_serve_con_docker_lo_levanta_y_si_falla_no_cae_a_sqlite(home, monkeypatch):
    from secondbrain import cli
    from secondbrain.store import docker_env

    config = save_config("data", 8765, store="docker")

    def falla(data_dir):
        raise docker_env.DockerError("Docker no responde")

    monkeypatch.setattr(docker_env, "ensure_up", falla)
    monkeypatch.setattr(cli.client, "port_owner", lambda port: "libre")
    with pytest.raises(SystemExit, match="no usa SQLite"):
        cli.serve(config)
    assert not config.database.exists()


def test_el_configurador_conserva_docker_y_lo_crea_solo(home, monkeypatch):
    from secondbrain import cli
    from secondbrain.store import docker_env

    import sys
    import types

    for modulo in ("neo4j", "qdrant_client"):  # el extra puede no estar instalado (CI)
        monkeypatch.setitem(sys.modules, modulo, types.ModuleType(modulo))
    pedidos = []
    monkeypatch.setattr(cli, "_ask", lambda question, default: "docker" if question.startswith("Almacen") else default)
    monkeypatch.setattr(docker_env, "container_state", lambda name: "")
    monkeypatch.setattr(docker_env, "up", lambda data_dir, stack=docker_env.REAL: pedidos.append(data_dir))
    config = cli.setup()
    assert config.store == "docker" and len(pedidos) == 1
    # volver a configurar sin cambiar el almacen no lo pierde
    monkeypatch.setattr(cli, "_ask", lambda question, default: default)
    monkeypatch.setattr(docker_env, "container_state", lambda name: "running")
    (config.data_dir).mkdir(parents=True, exist_ok=True)
    (config.data_dir / "docker.json").write_text("{}", encoding="utf-8")
    assert cli.setup().store == "docker"
