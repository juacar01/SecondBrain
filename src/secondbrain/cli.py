"""Punto de entrada: configurar, arrancar y los comandos de consulta."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from secondbrain import __version__, client
from secondbrain.config import DEFAULT_PORT, Config, home_dir, load_config, save_config


def client_help(config: Config) -> str:
    generic = json.dumps({"mcpServers": {"secondbrain": {"url": config.url}}}, indent=2)
    return (f"Claude Code:\n  claude mcp add --scope user --transport http secondbrain {config.url}\n\n"
            f"Cursor y otros clientes con MCP por HTTP:\n{generic}\n")


def _ask(question: str, default: str) -> str:
    if not sys.stdin.isatty():
        return default
    try:
        return input(f"{question} [{default}]: ").strip() or default
    except EOFError:  # en Windows, NUL cuenta como terminal
        return default


def _ask_store(current: str, data_dir: Path) -> str:
    """Pregunta el almacen. Elegir Docker comprueba que se puede usar; si no, se queda en el que habia."""
    while True:
        answer = _ask("Almacen de datos: sqlite (sin instalar nada) o docker (Neo4j + Qdrant, necesita Docker)",
                      current).lower()
        if answer in ("sqlite", "docker"):
            break
        print("Escribe sqlite o docker.")
    if answer == "sqlite":
        return "sqlite"
    from secondbrain.store import docker_env

    try:
        import neo4j  # noqa: F401
        import qdrant_client  # noqa: F401
    except ImportError:
        print("Falta el extra de Docker: ejecuta 'uv sync --extra docker' y vuelve a configurar. Se mantiene "
              f"el almacen {current}.")
        return current
    try:
        states = (docker_env.container_state(docker_env.REAL.neo4j), docker_env.container_state(docker_env.REAL.qdrant))
    except docker_env.DockerError as exc:
        print(f"{exc}. Se mantiene el almacen {current}.")
        return current
    if not all(states) or not docker_env.credentials_path(data_dir, docker_env.REAL).exists():
        print("Elegir Docker crea ahora los contenedores secondbrain-neo4j y secondbrain-qdrant (solo 127.0.0.1; "
              "descarga unos 1,2 GB si faltan las imagenes). Puede tardar unos minutos...")
        try:
            docker_env.up(data_dir)
        except docker_env.DockerError as exc:
            print(f"{exc}. Se mantiene el almacen {current}.")
            return current
    return "docker"


def setup() -> Config:
    """Configurador basico. El completo (almacen Docker y OCR) llega en fases posteriores."""
    current = load_config()
    print("Configuracion de SecondBrain\n")
    data_dir = _ask("Carpeta de datos", str(current.data_dir) if current else "data")
    while True:
        answer = _ask("Puerto", str(current.port if current else DEFAULT_PORT))
        if answer.isdigit() and 1024 <= int(answer) <= 65535:
            break
        print("Indica un numero entre 1024 y 65535.")
    default = "n" if current and not current.semantic else "s"
    semantic = _ask("Busqueda por significado (descarga unos 490 MB la primera vez) s/n", default)
    while True:
        hours = _ask("Copia de seguridad automatica cada cuantas horas (0 = no)", str(current.backup_hours if current else 0))
        if hours.isdigit() and int(hours) <= 24 * 30:
            break
        print("Indica un numero de horas entre 0 y 720.")
    store = _ask_store(current.store if current else "sqlite", Path(data_dir) if Path(data_dir).is_absolute()
                       else home_dir() / data_dir)
    config = save_config(data_dir, int(answer), semantic.lower().startswith("s"), int(hours),
                         current.backup_keep if current else 7, store)
    print(f"\nDatos en: {config.data_dir}\n\n{client_help(config)}")
    return config


def serve(config: Config) -> None:
    # importaciones aqui: los comandos de consulta no deben cargar el servidor
    owner = client.port_owner(config.port)
    if owner == "secondbrain":
        raise SystemExit(f"SecondBrain ya esta arrancado en {config.url}")
    if owner == "otro":
        raise SystemExit(client.occupied_message(config.port))

    if config.store == "docker":  # el almacen elegido se levanta solo: crea o arranca los contenedores si hace falta
        from secondbrain.store import docker_env

        try:
            if docker_env.ensure_up(config.data_dir):
                print("Contenedores de Docker listos.", flush=True)
        except docker_env.DockerError as exc:
            raise SystemExit(f"{exc}\nSecondBrain no usa SQLite en su lugar: tus datos estan en Neo4j y Qdrant.") from exc

    import truststore
    import uvicorn

    from secondbrain.app import HOST, create_app
    from secondbrain.semantic import FastEmbedder, SemanticIndex
    from secondbrain.store.factory import StoreUnavailable, open_store

    truststore.inject_into_ssl()  # usa los certificados del sistema, como el navegador
    try:
        store = open_store(config)
    except StoreUnavailable as exc:
        raise SystemExit(str(exc)) from exc
    semantic = None
    if config.semantic:
        semantic = SemanticIndex(store, FastEmbedder(config.data_dir / "models" / "fastembed"))
        for project in store.list_projects():
            semantic.schedule(project["name"])
    print(f"SecondBrain {__version__} en {config.url}  (Ctrl+C para salir)", flush=True)
    from secondbrain.scheduler import BackupScheduler

    scheduler = BackupScheduler(store, config.data_dir, config.backup_hours, config.backup_keep)
    scheduler.start()
    try:
        uvicorn.run(create_app(store, config.data_dir, semantic), host=HOST, port=config.port,
                    log_level="warning")
    finally:
        scheduler.stop()
        if semantic:
            semantic.close()
        store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="secondbrain", description="Segundo cerebro local para las IA")
    commands = parser.add_subparsers(dest="command", metavar="comando")

    def add(name: str, help_text: str, project: bool = False, output: bool = True) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text, description=help_text)
        if project:
            sub.add_argument("--project", "-p", default="", help="proyecto (por defecto, el de esta carpeta)")
        if output:
            sub.add_argument("--json", action="store_true", help="salida en JSON")
        return sub

    add("start", "configura la primera vez y arranca el servicio", output=False)
    add("serve", "arranca el servicio", output=False)
    add("setup", "vuelve a configurar", output=False)
    add("mcp-config", "como conectar una IA", output=False)
    skill = add("skill", "instala la skill /secondbrain de Claude Code", output=False)
    skill.add_argument("--dir", default="", help="carpeta de destino")
    auto = add("autostart", "arranca SecondBrain con la sesion de Windows (opcional)", output=False)
    auto.add_argument("action", choices=["install", "uninstall", "status"])
    auto.add_argument("--carpeta", default="", help="carpeta de destino (por defecto, Inicio de Windows)")
    dock = add("docker", "contenedores Neo4j y Qdrant del modo Docker (opcional)", output=False)
    dock.add_argument("action", choices=["up", "down", "stop", "status"])
    dock.add_argument("--borrar-datos", action="store_true", help="con down: borra tambien los volumenes (los datos)")
    add("projects", "lista los proyectos")
    lnk = add("link", "relaciona dos proyectos (A -relacion-> B)")
    lnk.add_argument("source", help="proyecto de origen")
    lnk.add_argument("target", help="proyecto de destino")
    lnk.add_argument("--relation", "-r", default="relacionado_con", help="p. ej. depende_de, comparte_datos_con")
    lnk.add_argument("--note", default="", help="para que sirve la relacion")
    unl = add("unlink", "quita la relacion entre dos proyectos")
    unl.add_argument("source")
    unl.add_argument("target")
    unl.add_argument("--relation", "-r", default="", help="solo esa relacion (por defecto, todas las del par)")
    add("links", "relaciones entre proyectos (de uno con --project, o todas)", project=True)
    make = add("backup", "guarda todo el cerebro en un zip")
    make.add_argument("file", nargs="?", default="", help="destino (por defecto, data/backups)")
    make.add_argument("--proyecto", default="", help="solo este proyecto (por defecto, todos)")
    make.add_argument("--aqui", action="store_true", help="permite guardarla dentro de un proyecto")
    back = add("restore", "restaura una copia en un cerebro vacio")
    back.add_argument("file", help="copia .zip")
    back.add_argument("--base", default="", help="carpeta donde estan ahora los proyectos")
    back.add_argument("--ruta", action="append", default=[], metavar="nombre=carpeta")
    back.add_argument("--sin-carpeta", action="store_true", help="restaura aunque falten carpetas")
    init = add("init", "registra la carpeta actual como proyecto")
    init.add_argument("--name", default="", help="nombre del proyecto")
    init.add_argument("--vault", action="store_true", help="crea ademas el vault en .SecondBrain/")
    sync = add("sync", "extrae e indexa lo que cambio", project=True)
    sync.add_argument("--background", action="store_true", help="lo encarga y no espera")
    add("watch", "vigila el proyecto y sincroniza al cambiar", project=True, output=False)
    hook = add("hook", "hooks de git que sincronizan solos", project=True, output=False)
    hook.add_argument("action", choices=["install", "uninstall", "status"])
    ingest = add("ingest", "convierte un documento a texto buscable (sin archivo: el inbox del proyecto)", project=True)
    ingest.add_argument("file", nargs="?", default="", help="docx, xlsx, pptx, epub, pdf, html, csv, txt, md o imagen (con --ocr)")
    ingest.add_argument("--ocr", action="store_true", help="lee con OCR en CPU las paginas sin texto y las imagenes")
    docs = add("documents", "lista los documentos ingeridos", project=True)
    docs.add_argument("--borrar", default="", metavar="ID", help="quita un documento ingerido (id doc:...)")
    query = add("query", "busca por palabras y significado", project=True)
    query.add_argument("query", help="que buscar")
    query.add_argument("--all", action="store_true", help="en todos los proyectos")
    query.add_argument("--limit", type=int, default=8)
    path = add("path", "camino entre dos elementos", project=True)
    path.add_argument("source")
    path.add_argument("target")
    explain = add("explain", "que es un elemento y con que se relaciona", project=True)
    explain.add_argument("name")
    return parser


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # los datos llevan acentos y otros alfabetos
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return
    if args.command == "setup":
        setup()
        return
    if args.command == "skill":
        from secondbrain.skill import install

        try:
            target = install(Path(args.dir) if args.dir else None)
        except (ValueError, OSError) as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Skill instalada en {target}\nAbre una sesion nueva de Claude Code y escribe /secondbrain")
        return
    if args.command == "autostart":
        from secondbrain import autostart

        folder = Path(args.carpeta) if args.carpeta else None
        try:
            if args.action == "install":
                print(f"Instalado: {autostart.install(folder)}")
                print("SecondBrain arrancara al iniciar sesion, sin ventana.")
            elif args.action == "uninstall":
                print("Quitado." if autostart.uninstall(folder) else "No estaba instalado.")
            else:
                print("Instalado" if autostart.status(folder) else "No instalado")
        except (ValueError, OSError) as exc:
            raise SystemExit(str(exc)) from exc
        return
    if args.command == "docker":
        from secondbrain.store import docker_env

        config = load_config() or setup()
        try:
            if args.action == "up":
                result = docker_env.up(config.data_dir)
                print("Contenedores listos." if not result["created"] else f"Creados: {', '.join(result['created'])}")
                print(f"Neo4j (bolt) {result['bolt']} - Qdrant {result['qdrant']}")
                print(f"Credenciales: {result['credentials']}")
            elif args.action == "down":
                result = docker_env.down(config.data_dir, delete_data=args.borrar_datos)
                print(f"Quitados: {', '.join(result['removed']) or 'ninguno'}")
                print(f"Volumenes borrados: {', '.join(result['volumes_deleted'])}" if args.borrar_datos
                      else "Los datos (volumenes) se conservan; para borrarlos: down --borrar-datos")
            elif args.action == "stop":
                print(f"Parados: {', '.join(docker_env.stop()) or 'ninguno'}")
            else:
                for key, value in docker_env.status(config.data_dir).items():
                    print(f"{key}: {value}")
        except docker_env.DockerError as exc:
            raise SystemExit(str(exc)) from exc
        return
    config = load_config() or setup()
    if args.command == "mcp-config":
        print(client_help(config))
    elif args.command in ("start", "serve"):
        serve(config)
    else:
        try:
            if text := client.run(config, args.command, args):
                print(text)
        except client.CommandError as exc:
            print(exc, file=sys.stderr)
            raise SystemExit(exc.code) from exc
