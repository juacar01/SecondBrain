"""Instalacion de la skill de Claude Code en una carpeta temporal."""

import pytest

from secondbrain.skill import install


def test_instala_y_no_pisa_una_ajena(tmp_path):
    target = install(tmp_path / "s")
    text = target.read_text(encoding="utf-8")
    assert text.startswith("---\nname: secondbrain\n") and "{{COMANDO}}" not in text and "/secondbrain" in text
    assert install(tmp_path / "s") == target  # reinstalar la propia
    target.write_text("---\nname: otra\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="otra skill"):
        install(tmp_path / "s")
    assert "name: otra" in target.read_text(encoding="utf-8")
