# Prueba de DeepSeek-OCR-2 en Windows (2026-12-05)

Equipo: RTX 5060 8 GB, 63,5 GB RAM, Python 3.12, sin Docker, sin flash-attn.
Modelo: `data/models/DeepSeek-OCR-2`, revisión aaa02f3811945a91062062994c5c4a3f4c0af2b0 (sha256 de los pesos verificado).
Entorno: `requirements-probado.txt` (torch desde https://download.pytorch.org/whl/cu128).
Uso: `python -I run.py <carpeta_modelo> <carpeta_con_input> 4bit`

| Modo | VRAM reservada (pico) | Segundos por página | Error de caracteres (escaneada) | Celdas de tabla |
|---|---|---|---|---|
| 4 bits | 4,89 GiB | 11 (primera 27) | 0,29 % | 19/20 |
| 8 bits | 5,93 GiB | 40 (primera 57) | 0,29 % | 19/20 |

BF16 completo no se probó. Solo una página sintética en español; falta probar con documentos reales.

## Seguridad
`infer(save_results=True)` (el ejemplo oficial) llama a `eval()` sobre texto generado a partir del documento.
Usar siempre `eval_mode=True, save_results=False` y no evaluar nunca la salida del modelo.

## Páginas escaneadas reales (Wikisource en español, 4 bits)

| Página | Tamaño px | Segundos | Resultado (comparado con la transcripción revisada) |
|---|---|---|---|
| onu1969 (tabla impresa) | 1280x1658 | 21 | ~99 % de palabras; la tabla coincide con la imagen |
| diccionario (2 columnas) | 1280x1752 | 42 | ~98 % de palabras; fallos sobre todo de tildes |
| ferrocarril1910 (tabla densa) | 500x918 | 42 | 4 cifras erróneas (63→68, 279→270, 4,953→4,053, 4,684→4,054) y cabecera mal (columnas desplazadas) |
| vallejo_carta (mecanografiada, tipos defectuosos) | 960x1242 | 19 | ~70 % de palabras; texto poco fiable |

Pico de VRAM reservada: 4,89 GiB. Conclusión: los errores no se anuncian; conservar siempre el original y marcar el texto como OCR.
Las transcripciones de referencia pueden contener errores y la métrica de palabras es aproximada.
