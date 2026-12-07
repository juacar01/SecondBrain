"""Construye la carpeta portable de Windows: dist/SecondBrain (Python propio + dependencias + lanzadores).

Uso:  uv run python scripts/build_portable.py [--zip]
No incluye datos, modelos ni credenciales: los modelos se descargan al usarlos y los datos viven en
`datos/` junto a la carpeta. Copiala a otra ruta u otro PC y se abre con SecondBrain.cmd.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "SecondBrain"

LAUNCHER = r"""@echo off
rem Lanzador portable de SecondBrain: todo vive junto a este archivo.
set "SECONDBRAIN_HOME=%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
"%~dp0python\python.exe" -c "from secondbrain.cli import main; main()" %*
"""

START = r"""@echo off
rem Arranca el servicio (la primera vez pregunta la configuracion).
call "%~dp0SecondBrain.cmd" start
pause
"""

README = """SecondBrain portable
====================

* Doble clic en Iniciar.cmd arranca el servicio (la primera vez pregunta la configuracion).
* En una consola de esta carpeta: SecondBrain.cmd projects | query | sync ... (igual que `secondbrain`).
* Los datos estan en la subcarpeta `data` (tambien secondbrain.local.json). Para mover SecondBrain a otra
  ruta o PC, copia la carpeta entera: arranca con sus datos.
* Las carpetas de tus proyectos NO viajan: en otro PC, registralas con `SecondBrain.cmd init` o restaura una
  copia (`SecondBrain.cmd restore copia.zip --base <carpeta donde estan ahora>`).
* No incluye modelos: la busqueda por significado descarga unos 490 MB la primera vez (se puede desactivar
  en la configuracion). Si usas el modo Docker, necesitas Docker instalado aparte.
"""


def run(*args: str) -> None:
    subprocess.run(list(args), check=True)


def base_python() -> Path:
    for line in (ROOT / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8").splitlines():
        if line.startswith("home"):
            return Path(line.split("=", 1)[1].strip())
    raise SystemExit("No encuentro el Python base del proyecto (.venv/pyvenv.cfg): ejecuta `uv sync` antes")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", action="store_true", help="crea ademas dist/SecondBrain-portable.zip")
    parser.add_argument("--extra", action="append", default=[], help="extra opcional a incluir (p. ej. docker)")
    args = parser.parse_args()

    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    python = OUT / "python"
    shutil.copytree(base_python(), python, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    site = python / "Lib" / "site-packages"
    with tempfile.TemporaryDirectory() as tmp:
        requirements = Path(tmp) / "requirements.txt"
        export = ["uv", "export", "--locked", "--no-dev", "--no-hashes", "--no-emit-project", "-o", str(requirements)]
        for extra in args.extra:
            export += ["--extra", extra]
        run(*export)
        wheel_dir = Path(tmp) / "wheel"
        run("uv", "build", "--wheel", "--out-dir", str(wheel_dir), "--system-certs")
        wheel = next(wheel_dir.glob("secondbrain-*.whl"))
        run("uv", "pip", "install", "--system-certs", "--python", str(python / "python.exe"), "--target", str(site),
            "-r", str(requirements), str(wheel))
    (OUT / "SecondBrain.cmd").write_text(LAUNCHER, encoding="utf-8", newline="\r\n")
    (OUT / "Iniciar.cmd").write_text(START, encoding="utf-8", newline="\r\n")
    (OUT / "LEEME.txt").write_text(README, encoding="utf-8", newline="\r\n")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"Listo: {OUT} ({size:.0f} MB)")
    if args.zip:
        target = OUT.parent / "SecondBrain-portable.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in OUT.rglob("*"):
                if file.is_file():
                    archive.write(file, Path("SecondBrain") / file.relative_to(OUT))
        print(f"Zip: {target} ({target.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    sys.exit(main())
