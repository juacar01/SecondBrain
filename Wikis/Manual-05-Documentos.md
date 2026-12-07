# Documentos y OCR

SecondBrain convierte documentos a texto y los hace buscables, enlazados con su original.

## Formatos

`docx`, `xlsx`, `pptx`, `epub`, `pdf`, `html`, `csv`, `txt`, `md` (hasta 50 MB). Imágenes (`png`, `jpg`, `tif`, `bmp`, `webp`) solo con OCR.

## Ingerir

```
secondbrain ingest ruta/al/archivo.docx
secondbrain ingest                       # ingiere lo que haya en el inbox del proyecto
secondbrain documents                    # lista los documentos
secondbrain documents --borrar doc:...   # quita uno (no toca tu archivo)
```

- Solo se admiten archivos de la carpeta del proyecto o de su **inbox** (`<datos>/inbox/<proyecto>/`), y nunca los de nombre sensible.
- El original y el Markdown se guardan en `<datos>/documents/`, **no** en tu proyecto.
- Cada sección o página es un nodo enlazado al documento. Ingerir el mismo archivo otra vez no duplica nada.
- Los PDF se leen página a página; si una no tiene texto (imagen escaneada) se avisa.
- La conversión corre en un proceso aparte y sin red.
- Las IA usan `ingest_file`, `list_documents` y `delete_document`.

## OCR en CPU (opcional)

```
secondbrain ingest --ocr archivo.pdf
```

Lee con RapidOCR las páginas sin texto y las imágenes: ~3 s por página, sin GPU y sin descargar nada. Es un **respaldo**: no reconoce tildes ni la eñe y las cifras pueden fallar. El texto queda marcado como OCR y el original se conserva.

## Desde la web

Pestaña **Documentos**: sube un archivo (hasta 50 MB) y marca «Leer con OCR». Se guarda en el inbox y se ingiere en segundo plano, de uno en uno; la pestaña muestra el estado. La cola se guarda en `<datos>/jobs.json`: si reinicias el servicio, lo que estaba en cola o a medias se repite y lo terminado sigue visible. Si el archivo ya no existe, el trabajo acaba en error.

## Copia de seguridad

La copia incluye los originales y el texto convertido (tope de 100 MB en total; si no caben, lo avisa).
