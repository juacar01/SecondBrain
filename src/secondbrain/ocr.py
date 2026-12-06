"""OCR en CPU con RapidOCR (modelos pequenos incluidos en el paquete; sin descargas ni GPU).

Es el respaldo: rapido (unos segundos por pagina) pero menos fiel que un modelo grande. Sus modelos no
reconocen tildes ni la enie y las cifras pueden fallar: el texto siempre se marca como OCR y el original se conserva.
Solo se usa dentro del proceso del conversor.
"""

from __future__ import annotations

from typing import Any

THREADS = 4  # no acaparar el equipo mientras se procesa
MAX_SIDE = 2600  # px del lado mayor al rasterizar un PDF
LOW_CONFIDENCE = 0.9
NOTICE = ("OCR en CPU (RapidOCR): no reconoce bien tildes ni la enie y las cifras pueden fallar. "
          "Conserva el original y revisa los datos importantes")

_engine: Any = None


def _load() -> Any:
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _engine = RapidOCR(intra_op_num_threads=THREADS, inter_op_num_threads=1)
    return _engine


def recognize(image: Any) -> tuple[str, float]:
    """(texto, confianza media 0-1) de una imagen (ruta, bytes, PIL o matriz)."""
    import numpy as np

    if hasattr(image, "convert"):  # PIL
        image = np.array(image.convert("RGB"))[:, :, ::-1]  # RapidOCR espera BGR, como OpenCV
    result, _ = _load()(image)
    if not result:
        return "", 0.0
    lines = [str(r[1]).strip() for r in result if str(r[1]).strip()]
    confidence = sum(float(r[2]) for r in result) / len(result)
    return "\n".join(lines), round(confidence, 3)


def render_page(document: Any, index: int) -> Any:
    page = document[index]
    width, height = page.get_size()
    scale = min(300 / 72, MAX_SIDE / max(width, height))
    return page.render(scale=scale).to_pil()
