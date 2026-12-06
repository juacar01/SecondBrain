"""Conversor de archivos a Markdown. Caja negra: archivo -> Markdown + informe.

Corre en un proceso aparte (`python -P -m secondbrain.converter entrada salida.json`): un documento
malformado no debe poder tumbar el servicio. Sin red ni servicios de pago. Los PDF se leen pagina a pagina;
una pagina sin texto se avisa (puede ser una imagen: la lee el OCR de una fase posterior).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ALLOWED = {".docx", ".xlsx", ".pdf", ".html", ".htm", ".csv", ".txt", ".md"}
MAX_BYTES = 50_000_000
MAX_PAGES = 1000
TIMEOUT_SECONDS = 600


def _pdf(path: Path, warnings: list[str]) -> tuple[str, dict[str, Any]]:
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer

    parts: list[str] = []
    empty: list[int] = []
    count = 0
    for count, layout in enumerate(extract_pages(str(path)), 1):
        if count > MAX_PAGES:
            count -= 1
            warnings.append(f"Solo se leyeron las primeras {MAX_PAGES} paginas")
            break
        text = "".join(el.get_text() for el in layout if isinstance(el, LTTextContainer)).strip()
        if not text:
            empty.append(count)
        parts.append(f"## Página {count}\n\n{text}")
    if empty:
        shown = ", ".join(map(str, empty[:20])) + ("…" if len(empty) > 20 else "")
        warnings.append(f"{len(empty)} pagina(s) sin texto ({shown}): pueden ser imagenes y necesitar OCR")
    return "\n\n".join(parts), {"pages": count, "empty_pages": empty}


def convert_file(path: Path) -> dict[str, Any]:
    ext = path.suffix.lower()
    if ext not in ALLOWED:
        raise ValueError(f"Tipo de archivo no admitido: {ext or 'sin extension'}")
    warnings: list[str] = []
    info: dict[str, Any] = {}
    if ext == ".pdf":
        body, info = _pdf(path, warnings)
        engine = "pdfminer"
    else:
        from markitdown import MarkItDown

        body = MarkItDown(enable_plugins=False).convert(str(path)).text_content
        engine = "markitdown"
    if not body.strip():
        warnings.append("No se obtuvo texto")
    return {"markdown": body, "engine": engine, "warnings": warnings, **info}


def run(path: Path) -> dict[str, Any]:
    """Convierte en un proceso aparte, desde una carpeta vacia y sin la actual en las rutas de importacion."""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"El archivo supera {MAX_BYTES // 1_000_000} MB")
    with tempfile.TemporaryDirectory() as tmp:
        output, log = Path(tmp) / "salida.json", Path(tmp) / "registro.txt"
        with log.open("w", encoding="utf-8") as stream:
            try:
                process = subprocess.run(
                    [sys.executable, "-P", "-m", "secondbrain.converter", str(path.resolve()), str(output)],
                    cwd=tmp, env=os.environ | {"PYTHONSAFEPATH": "1"}, stdout=stream, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, timeout=TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"La conversion tardo mas de {TIMEOUT_SECONDS} s") from exc
        if process.returncode != 0 or not output.is_file():
            tail = log.read_text(encoding="utf-8", errors="replace")[-600:]
            raise RuntimeError(f"No se pudo convertir {path.name}:\n{tail}")
        return json.loads(output.read_text(encoding="utf-8"))


def main() -> None:
    source, output = (Path(a) for a in sys.argv[1:3])
    output.write_text(json.dumps(convert_file(source), ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
