"""Arranque con la sesion: solo contra una carpeta temporal, nunca la de Inicio real."""

import pytest

from secondbrain import autostart


def test_instalar_comprobar_y_quitar(tmp_path):
    assert autostart.status(tmp_path) is False
    path = autostart.install(tmp_path)
    assert path.name == "SecondBrain.vbs" and autostart.status(tmp_path)
    text = path.read_text(encoding="utf-8")
    assert "start.bat" in text and ", 0, False" in text  # ventana oculta, sin esperar
    assert autostart.install(tmp_path) == path  # repetir no falla
    assert autostart.uninstall(tmp_path) is True and not path.exists()
    assert autostart.uninstall(tmp_path) is False


def test_no_toca_un_archivo_ajeno(tmp_path):
    (tmp_path / "SecondBrain.vbs").write_text("MsgBox 1", encoding="utf-8")
    with pytest.raises(ValueError):
        autostart.install(tmp_path)
    with pytest.raises(ValueError):
        autostart.uninstall(tmp_path)
    assert (tmp_path / "SecondBrain.vbs").read_text(encoding="utf-8") == "MsgBox 1"


def test_comando(tmp_path):
    import subprocess
    import sys

    def run(*args):
        return subprocess.run([sys.executable, "-c", "import sys; from secondbrain.cli import main; main(sys.argv[1:])",
                               "autostart", *args, "--carpeta", str(tmp_path)], capture_output=True, text=True,
                              encoding="utf-8")
    assert run("status").stdout.strip() == "No instalado"
    assert run("install").returncode == 0 and run("status").stdout.strip() == "Instalado"
    assert run("uninstall").returncode == 0 and run("status").stdout.strip() == "No instalado"
