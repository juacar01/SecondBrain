"""Contenedores del modo Docker: Neo4j (grafo) y Qdrant (vectores), con la CLI de Docker.

Reglas: nombres, puertos y volumenes propios (nunca los de otros proyectos); todo publicado solo en 127.0.0.1;
imagenes con version fija; contrasena y clave generadas, guardadas en un archivo de credenciales local y pasadas
a Docker por archivo temporal (no por la linea de comandos); limites de memoria para no ahogar el equipo.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

NEO4J_IMAGE = "neo4j:5.26.0-community"
QDRANT_IMAGE = "qdrant/qdrant:v1.12.4"
HOST = "127.0.0.1"


@dataclass(frozen=True)
class Stack:
    """Un par Neo4j + Qdrant. `real` es el de uso diario; `test` es desechable y sin volumenes con nombre."""

    prefix: str
    bolt_port: int
    qdrant_port: int
    persistent: bool

    @property
    def neo4j(self) -> str:
        return f"{self.prefix}-neo4j"

    @property
    def qdrant(self) -> str:
        return f"{self.prefix}-qdrant"

    @property
    def volumes(self) -> list[str]:
        return [f"{self.prefix.replace('-', '_')}_neo4j", f"{self.prefix.replace('-', '_')}_qdrant"] \
            if self.persistent else []


REAL = Stack("secondbrain", 17687, 16333, True)
TEST = Stack("secondbrain-test", 27687, 26333, False)


class DockerError(RuntimeError):
    pass


def _docker(*args: str, check: bool = True, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout)
    except FileNotFoundError as exc:
        raise DockerError("No encuentro Docker: instala Docker Desktop y arrancalo") from exc
    except subprocess.TimeoutExpired as exc:
        raise DockerError(f"Docker no respondio a tiempo ({' '.join(args[:2])})") from exc
    if check and result.returncode != 0:
        raise DockerError(f"docker {' '.join(args[:2])}: {(result.stderr or result.stdout).strip()[-400:]}")
    return result


def container_state(name: str) -> str:
    """'running', 'exited'... o '' si no existe."""
    result = _docker("inspect", "-f", "{{.State.Status}}", name, check=False, timeout=30)
    return result.stdout.strip() if result.returncode == 0 else ""


def credentials_path(data_dir: Path, stack: Stack) -> Path:
    return data_dir / ("docker.json" if stack.persistent else f"{stack.prefix}.json")


def load_credentials(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DockerError(f"No hay credenciales en {path}: ejecuta 'secondbrain docker up'") from exc


def _write_secret_file(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)  # en Windows no tiene efecto; la carpeta de datos es del usuario
    except OSError:
        pass


def _run_container(stack: Stack, name: str, image: str, ports: dict[int, int], env: dict[str, str], memory: str,
                   volume: str | None, mount: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False, encoding="utf-8") as handle:
        handle.write("".join(f"{k}={v}\n" for k, v in env.items()))
        env_file = handle.name
    try:
        args = ["run", "-d", "--name", name, "--memory", memory, "--restart", "unless-stopped",
                "--label", "secondbrain=1", "--env-file", env_file]
        for host_port, container_port in ports.items():
            args += ["-p", f"{HOST}:{host_port}:{container_port}"]  # nunca 0.0.0.0
        if volume:
            args += ["-v", f"{volume}:{mount}"]
        _docker(*args, image)
    finally:
        os.unlink(env_file)


def wait_ready(stack: Stack, credentials: dict[str, Any], timeout: float = 120) -> None:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        try:
            from neo4j import GraphDatabase

            with GraphDatabase.driver(f"bolt://{HOST}:{stack.bolt_port}",
                                      auth=("neo4j", credentials["neo4j_password"])) as driver:
                driver.verify_connectivity()
            request = urllib.request.Request(f"http://{HOST}:{stack.qdrant_port}/collections",
                                             headers={"api-key": credentials["qdrant_key"]})
            with urllib.request.urlopen(request, timeout=3):
                return
        except (OSError, urllib.error.URLError, Exception) as exc:  # noqa: BLE001 - se reintenta
            last = str(exc)[:120]
            time.sleep(1)
    raise DockerError(f"Los contenedores no respondieron en {timeout:.0f} s ({last})")


def up(data_dir: Path, stack: Stack = REAL) -> dict[str, Any]:
    """Crea (o arranca) los contenedores y espera a que respondan. Repetirlo no duplica nada."""
    path = credentials_path(data_dir, stack)
    created: list[str] = []
    if path.exists():
        credentials = load_credentials(path)
    else:
        if container_state(stack.neo4j) or container_state(stack.qdrant):
            raise DockerError(f"Ya existen contenedores '{stack.prefix}-*' pero no tengo sus credenciales ({path}): "
                              "no los toco. Quitalos con 'secondbrain docker down --borrar-datos' si son tuyos")
        credentials = {"neo4j_password": secrets.token_urlsafe(24), "qdrant_key": secrets.token_urlsafe(32),
                       "bolt_port": stack.bolt_port, "qdrant_port": stack.qdrant_port, "stack": stack.prefix}
        _write_secret_file(path, credentials)
    if container_state(stack.neo4j) == "":
        _run_container(
            stack, stack.neo4j, NEO4J_IMAGE, {stack.bolt_port: 7687},
            {"NEO4J_AUTH": f"neo4j/{credentials['neo4j_password']}",
             "NEO4J_server_memory_heap_initial__size": "512m", "NEO4J_server_memory_heap_max__size": "1g",
             "NEO4J_server_memory_pagecache_size": "512m"},
            "2g", stack.volumes[0] if stack.persistent else None, "/data")
        created.append(stack.neo4j)
    elif container_state(stack.neo4j) != "running":
        _docker("start", stack.neo4j)
    if container_state(stack.qdrant) == "":
        _run_container(stack, stack.qdrant, QDRANT_IMAGE, {stack.qdrant_port: 6333},
                       {"QDRANT__SERVICE__API_KEY": credentials["qdrant_key"]}, "1g",
                       stack.volumes[1] if stack.persistent else None, "/qdrant/storage")
        created.append(stack.qdrant)
    elif container_state(stack.qdrant) != "running":
        _docker("start", stack.qdrant)
    wait_ready(stack, credentials)
    return {"created": created, "credentials": str(path), "bolt": f"bolt://{HOST}:{stack.bolt_port}",
            "qdrant": f"http://{HOST}:{stack.qdrant_port}"}


def ensure_up(data_dir: Path, stack: Stack = REAL) -> bool:
    """Deja los contenedores funcionando: los crea o arranca si hace falta. Devuelve True si hizo algo."""
    if (credentials_path(data_dir, stack).exists() and container_state(stack.neo4j) == "running"
            and container_state(stack.qdrant) == "running"):
        return False
    up(data_dir, stack)
    return True


def down(data_dir: Path, stack: Stack = REAL, delete_data: bool = False) -> dict[str, Any]:
    """Para y quita los contenedores. Los volumenes (los datos) solo se borran con delete_data."""
    removed = []
    for name in (stack.neo4j, stack.qdrant):
        if container_state(name):
            _docker("stop", "-t", "60", name, check=False, timeout=120)
            _docker("rm", "-f", "-v", name)  # -v solo quita volumenes anonimos; los con nombre son los datos
            removed.append(name)
    deleted = []
    if delete_data:
        for volume in stack.volumes:
            if _docker("volume", "rm", volume, check=False).returncode == 0:
                deleted.append(volume)
        credentials_path(data_dir, stack).unlink(missing_ok=True)
    return {"removed": removed, "volumes_deleted": deleted}


def stop(stack: Stack = REAL) -> list[str]:
    stopped = []
    for name in (stack.neo4j, stack.qdrant):
        if container_state(name) == "running":
            _docker("stop", "-t", "60", name, timeout=120)  # parada limpia: Neo4j necesita mas de 10 s
            stopped.append(name)
    return stopped


def status(data_dir: Path, stack: Stack = REAL) -> dict[str, Any]:
    return {"neo4j": container_state(stack.neo4j) or "no existe", "qdrant": container_state(stack.qdrant) or "no existe",
            "credentials": credentials_path(data_dir, stack).exists(), "volumes": stack.volumes,
            "bolt": f"bolt://{HOST}:{stack.bolt_port}", "qdrant_url": f"http://{HOST}:{stack.qdrant_port}"}
