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

ALLOWED = {".docx", ".xlsx", ".pptx", ".epub", ".pdf", ".html", ".htm", ".csv", ".txt", ".md"}
IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}  # solo con OCR
MAX_OCR_PAGES = 100
MAX_BYTES = 50_000_000
MAX_PAGES = 1000
TIMEOUT_SECONDS = 600
OCR_TIMEOUT_SECONDS = 3600


def _pdf(path: Path, warnings: list[str], ocr: bool = False) -> tuple[str, dict[str, Any]]:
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
    info: dict[str, Any] = {"pages": count, "empty_pages": empty}
    if empty and ocr:
        info |= _ocr_pages(path, empty, parts, warnings)
    elif empty:
        shown = ", ".join(map(str, empty[:20])) + ("…" if len(empty) > 20 else "")
        warnings.append(f"{len(empty)} pagina(s) sin texto ({shown}): pueden ser imagenes; usa --ocr para leerlas")
    return "\n\n".join(parts), info


def _marked(text: str, confidence: float) -> str:
    return f"_Texto reconocido por OCR (confianza media {confidence:.2f})_\n\n{text}"


def _ocr_pages(path: Path, empty: list[int], parts: list[str], warnings: list[str]) -> dict[str, Any]:
    import pypdfium2 as pdfium

    from secondbrain import ocr

    done: list[int] = []
    low: list[int] = []
    document = pdfium.PdfDocument(str(path))
    try:
        for number in empty[:MAX_OCR_PAGES]:
            text, confidence = ocr.recognize(ocr.render_page(document, number - 1))
            if not text:
                continue
            parts[number - 1] = f"## Página {number}\n\n{_marked(text, confidence)}"
            done.append(number)
            if confidence < ocr.LOW_CONFIDENCE:
                low.append(number)
    finally:
        document.close()
    if len(empty) > MAX_OCR_PAGES:
        warnings.append(f"Solo se leyeron con OCR las primeras {MAX_OCR_PAGES} paginas sin texto")
    if done:
        warnings.append(ocr.NOTICE)
    if low:
        warnings.append(f"Confianza baja en las paginas {', '.join(map(str, low[:20]))}: el texto puede ser poco fiable")
    if skipped := [n for n in empty[:MAX_OCR_PAGES] if n not in done]:
        warnings.append(f"Sin texto tras el OCR en las paginas {', '.join(map(str, skipped[:20]))}")
    return {"ocr_pages": done}


def _image(path: Path, warnings: list[str]) -> tuple[str, dict[str, Any]]:
    from secondbrain import ocr

    text, confidence = ocr.recognize(str(path))
    if not text:
        warnings.append("No se reconocio texto en la imagen")
        return "", {"ocr_pages": []}
    warnings.append(ocr.NOTICE)
    if confidence < ocr.LOW_CONFIDENCE:
        warnings.append("Confianza baja: el texto puede ser poco fiable")
    return _marked(text, confidence), {"ocr_pages": [1]}


def convert_file(path: Path, ocr: bool = False) -> dict[str, Any]:
    ext = path.suffix.lower()
    if ext in IMAGES and not ocr:
        raise ValueError("Es una imagen: solo se puede leer con OCR (--ocr)")
    if ext not in ALLOWED | IMAGES:
        raise ValueError(f"Tipo de archivo no admitido: {ext or 'sin extension'}")
    warnings: list[str] = []
    info: dict[str, Any] = {}
    if ext in IMAGES:
        body, info = _image(path, warnings)
        engine = "rapidocr"
    elif ext == ".pdf":
        body, info = _pdf(path, warnings, ocr)
        engine = "pdfminer+rapidocr" if info.get("ocr_pages") else "pdfminer"
    else:
        from markitdown import MarkItDown

        body = MarkItDown(enable_plugins=False).convert(str(path)).text_content
        engine = "markitdown"
    if not body.strip():
        warnings.append("No se obtuvo texto")
    return {"markdown": body, "engine": engine, "warnings": warnings, **info}


def run(path: Path, ocr: bool = False) -> dict[str, Any]:
    """Convierte en un proceso aparte, desde una carpeta vacia y sin la actual en las rutas de importacion."""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"El archivo supera {MAX_BYTES // 1_000_000} MB")
    with tempfile.TemporaryDirectory() as tmp:
        output, log = Path(tmp) / "salida.json", Path(tmp) / "registro.txt"
        with log.open("w", encoding="utf-8") as stream:
            try:
                process = subprocess.run(
                    [sys.executable, "-P", "-m", "secondbrain.converter", str(path.resolve()), str(output)]
                    + (["ocr"] if ocr else []),
                    cwd=tmp, env=os.environ | {"PYTHONSAFEPATH": "1"}, stdout=stream, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, timeout=OCR_TIMEOUT_SECONDS if ocr else TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("La conversion tardo demasiado y se cancelo") from exc
        if process.returncode != 0 or not output.is_file():
            tail = log.read_text(encoding="utf-8", errors="replace")[-600:]
            raise RuntimeError(f"No se pudo convertir {path.name}:\n{tail}")
        return json.loads(output.read_text(encoding="utf-8"))


def main() -> None:
    source, output = (Path(a) for a in sys.argv[1:3])
    result = convert_file(source, ocr="ocr" in sys.argv[3:])
    output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
