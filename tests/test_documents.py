"""Conversor e ingesta de documentos. Los archivos de prueba se generan aqui, sin dependencias nuevas."""

import json
import zipfile

import openpyxl
import pytest

from secondbrain import converter, documents
from secondbrain.store import SqliteStore
from test_service import Server

DOCX_FILES = {
    "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
    "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
    "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
    "word/styles.xml": '<?xml version="1.0" encoding="UTF-8"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style></w:styles>',
    "word/document.xml": '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Contrato de alquiler</w:t></w:r></w:p><w:p><w:r><w:t>La fianza es de dos mensualidades.</w:t></w:r></w:p></w:body></w:document>',
}


def make_docx(path):
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in DOCX_FILES.items():
            archive.writestr(name, content)


def make_xlsx(path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Gastos"
    sheet.append(["concepto", "importe"])
    sheet.append(["Electricidad", 42])
    book.save(path)


def make_pdf(path, pages):
    """PDF minimo escrito a mano; una pagina con None queda sin texto (como una imagen escaneada)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        page, content = len(objects) + 1, len(objects) + 2
        kids.append(f"{page} 0 R")
        stream = f"BT /F1 14 Tf 72 700 Td ({text}) Tj ET" if text else ""
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content} 0 R "
                       "/Resources << /Font << /F1 3 0 R >> >> >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("latin-1"))


def test_convierte_docx_xlsx_y_texto(tmp_path):
    make_docx(tmp_path / "a.docx")
    make_xlsx(tmp_path / "b.xlsx")
    (tmp_path / "c.txt").write_text("Hola mundo", encoding="utf-8")
    word = converter.convert_file(tmp_path / "a.docx")["markdown"]
    assert "# Contrato de alquiler" in word and "fianza" in word
    sheet = converter.convert_file(tmp_path / "b.xlsx")["markdown"]
    assert "Gastos" in sheet and "Electricidad" in sheet and "42" in sheet
    assert "Hola mundo" in converter.convert_file(tmp_path / "c.txt")["markdown"]


def test_pdf_por_paginas_y_aviso_de_pagina_sin_texto(tmp_path):
    make_pdf(tmp_path / "x.pdf", ["Primera pagina uno", None, "Tercera pagina tres"])
    result = converter.convert_file(tmp_path / "x.pdf")
    assert result["pages"] == 3 and result["empty_pages"] == [2]
    assert "## Página 1" in result["markdown"] and "Tercera pagina tres" in result["markdown"]
    assert any("ocr" in w.lower() for w in result["warnings"])


def test_rechaza_tipos_no_admitidos(tmp_path):
    (tmp_path / "a.exe").write_bytes(b"MZ")
    with pytest.raises(ValueError):
        converter.convert_file(tmp_path / "a.exe")


@pytest.fixture
def setup(tmp_path):
    store = SqliteStore(tmp_path / "t.db")
    root = tmp_path / "proyecto"
    root.mkdir()
    store.create_project("demo", root_path=str(root))
    yield store, tmp_path / "data", root
    store.close()


def test_ingesta_conserva_original_e_indexa_secciones(setup):
    store, data, root = setup
    make_docx(root / "contrato.docx")
    result = documents.ingest(store, data, "demo", str(root / "contrato.docx"))
    assert result["state"] == "ingerido" and result["sections"] >= 1
    folder = next((data / "documents" / "demo").iterdir())
    assert (folder / "original.docx").read_bytes() == (root / "contrato.docx").read_bytes()
    assert "fianza" in (folder / "document.md").read_text(encoding="utf-8")
    found = store.search("fianza", "demo")
    assert found and found[0]["file_path"] == "contrato.docx"
    again = documents.ingest(store, data, "demo", str(root / "contrato.docx"))
    assert again["state"] == "ya ingerido" and again["nodes"] == result["nodes"]
    assert [d["name"] for d in documents.list_documents(data, "demo")] == ["contrato.docx"]


def test_cada_documento_es_independiente(setup):
    store, data, root = setup
    (root / "uno.txt").write_text("# Titulo\nalpha beta", encoding="utf-8")
    (root / "dos.txt").write_text("# Otro\ngamma delta", encoding="utf-8")
    documents.ingest(store, data, "demo", str(root / "uno.txt"))
    documents.ingest(store, data, "demo", str(root / "dos.txt"))
    (root / "uno.txt").write_text("# Titulo\nalpha cambiado", encoding="utf-8")
    documents.ingest(store, data, "demo", str(root / "uno.txt"))  # contenido nuevo = documento nuevo
    assert store.search("gamma", "demo")  # el otro documento sigue ahi
    assert len(documents.list_documents(data, "demo")) == 3


def test_pdf_ingerido_enlaza_cada_trozo_con_su_pagina(setup):
    store, data, root = setup
    make_pdf(root / "informe.pdf", ["Resumen ejecutivo", None, "Conclusiones finales"])
    result = documents.ingest(store, data, "demo", str(root / "informe.pdf"))
    assert result["pages"] == 3 and any("ocr" in w.lower() for w in result["warnings"])
    hit = store.search("Conclusiones", "demo")[0]
    assert hit["name"] == "Página 3" and hit["file_path"] == "informe.pdf"


def test_seccion_larga_se_parte_sin_perder_texto(setup):
    store, data, root = setup
    body = "\n".join(f"linea {i} palabra{i}" for i in range(1000))
    (root / "largo.txt").write_text(body, encoding="utf-8")
    documents.ingest(store, data, "demo", str(root / "largo.txt"))
    assert store.search("palabra999", "demo") and store.search("palabra0", "demo")
    assert all(len(n["doc"]) <= 4000 for n in store.index_nodes("demo"))


def test_solo_archivos_del_proyecto_o_del_inbox(setup, tmp_path):
    store, data, root = setup
    outside = tmp_path / "fuera.txt"
    outside.write_text("secreto", encoding="utf-8")
    with pytest.raises(ValueError, match="carpeta del proyecto"):
        documents.ingest(store, data, "demo", str(outside))
    (root / "clave-privada.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="sensible"):
        documents.ingest(store, data, "demo", str(root / "clave-privada.txt"))
    (root / "malware.exe").write_bytes(b"MZ")
    with pytest.raises(ValueError, match="no admitido"):
        documents.ingest(store, data, "demo", str(root / "malware.exe"))


def test_inbox_ingiere_lo_admitido_y_avisa_de_lo_demas(setup):
    store, data, _ = setup
    inbox = documents.inbox_dir(data, "demo")
    inbox.mkdir(parents=True)
    (inbox / "nota.txt").write_text("contenido del inbox", encoding="utf-8")
    (inbox / "raro.bin").write_bytes(b"\x00")
    (inbox / "roto.pdf").write_bytes(b"esto no es un pdf")
    result = documents.ingest_inbox(store, data, "demo")
    assert [i["name"] for i in result["ingested"]] == ["nota.txt"]
    assert [f["file"] for f in result["failed"]] == ["roto.pdf"]
    assert (inbox / "nota.txt").exists()  # no se mueve ni se borra


def test_por_el_servicio_real(tmp_path):
    import http.client

    service = Server(tmp_path)
    service.start()
    try:
        root = tmp_path / "app"
        root.mkdir()
        make_docx(root / "contrato.docx")

        def post(name, body):
            connection = http.client.HTTPConnection("127.0.0.1", service.port, timeout=120)
            connection.request("POST", "/api/" + name, json.dumps(body), {"Content-Type": "application/json"})
            response = connection.getresponse()
            data = json.loads(response.read())
            connection.close()
            return response.status, data

        assert post("init", {"cwd": str(root)})[0] == 200
        status, data = post("ingest", {"project": "app", "file": str(root / "contrato.docx")})
        assert status == 200 and data["result"]["state"] == "ingerido"
        status, data = post("query", {"project": "app", "query": "fianza"})
        assert any(r["file_path"] == "contrato.docx" for r in data["result"]["results"])
        assert post("documents", {"project": "app"})[1]["result"][0]["name"] == "contrato.docx"
        status, data = post("ingest", {"project": "app", "file": str(tmp_path / "otro.txt")})
        assert status == 400
    finally:
        service.stop()


# ---- OCR en CPU ---------------------------------------------------------------------------------------

def make_scan(path, lines=("Factura numero 4821", "Total 1250 euros")):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1000, 400), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=56)
    for number, line in enumerate(lines):
        draw.text((40, 60 + number * 120), line, fill="black", font=font)
    image.save(path)
    return path


def make_scanned_pdf(path, scan):
    """Pagina 1 con texto y pagina 2 que es solo una imagen JPEG (como un escaneo)."""
    import io

    from PIL import Image

    jpeg = io.BytesIO()
    Image.open(scan).convert("RGB").save(jpeg, "JPEG", quality=95)
    data = jpeg.getvalue()
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 8 0 R >> >> >>",
        b"<< /Length 44 >>\nstream\nBT /F1 14 Tf 72 700 Td (Pagina con texto) Tj ET\nendstream",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R "
        b"/Resources << /XObject << /Im0 7 0 R >> >> >>",
        b"<< /Length 36 >>\nstream\nq 540 0 0 216 36 400 cm /Im0 Do Q\nendstream",
        b"<< /Type /XObject /Subtype /Image /Width 1000 /Height 400 /ColorSpace /DeviceRGB /BitsPerComponent 8 "
        b"/Filter /DCTDecode /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def test_pdf_escaneado_sin_ocr_avisa_y_con_ocr_se_lee(tmp_path):
    make_scanned_pdf(tmp_path / "e.pdf", make_scan(tmp_path / "scan.png"))
    plain = converter.convert_file(tmp_path / "e.pdf")
    assert plain["empty_pages"] == [2] and "--ocr" in " ".join(plain["warnings"])
    result = converter.convert_file(tmp_path / "e.pdf", ocr=True)
    text = result["markdown"].lower()
    assert result["ocr_pages"] == [2] and "pagina con texto" in text  # la pagina con texto no se toca
    assert "4821" in text and "1250" in text and "reconocido por ocr" in text
    assert any("tildes" in w for w in result["warnings"])


def test_imagen_solo_con_ocr(tmp_path):
    scan = make_scan(tmp_path / "factura.png")
    with pytest.raises(ValueError, match="OCR"):
        converter.convert_file(scan)
    text = converter.convert_file(scan, ocr=True)["markdown"]
    assert "4821" in text and "1250" in text


def test_ingesta_con_ocr_marca_el_texto_y_reconvierte(setup):
    store, data, root = setup
    make_scanned_pdf(root / "e.pdf", make_scan(root / "scan.png"))
    first = documents.ingest(store, data, "demo", str(root / "e.pdf"))
    assert first["ocr_pages"] == [] and not store.search("4821", "demo")
    again = documents.ingest(store, data, "demo", str(root / "e.pdf"), ocr=True)
    assert again["state"] == "reconvertido con OCR" and again["ocr_pages"] == [2]
    hit = store.search("4821", "demo")[0]
    assert hit["name"] == "Página 2" and "OCR" in hit["doc"]
    assert documents.ingest(store, data, "demo", str(root / "e.pdf"), ocr=True)["state"] == "ya ingerido"
    assert len(documents.list_documents(data, "demo")) == 1
    with pytest.raises(ValueError, match="OCR"):
        documents.ingest(store, data, "demo", str(root / "scan.png"))
    assert documents.ingest(store, data, "demo", str(root / "scan.png"), ocr=True)["sections"] >= 1


# ---- copia de seguridad y borrado ---------------------------------------------------------------------

def _copy_with_documents(tmp_path):
    from secondbrain import backup

    old = SqliteStore(tmp_path / "old.db")
    root = tmp_path / "app"
    root.mkdir()
    old.create_project("demo", root_path=str(root))
    data_old = tmp_path / "data_old"
    make_docx(root / "contrato.docx")
    documents.ingest(old, data_old, "demo", str(root / "contrato.docx"))
    return backup, old, data_old, root


def test_la_copia_incluye_los_originales_y_se_restauran(tmp_path):
    backup, old, data_old, root = _copy_with_documents(tmp_path)
    archive, summary = backup.create(old, data_old)
    assert summary["document_files"] == 3 and summary["documents_skipped"] == 0
    new, data_new = SqliteStore(tmp_path / "new.db"), tmp_path / "data_new"
    report = backup.restore(new, archive, data_dir=data_new)
    assert report["document_files"] == 3
    restored = documents.list_documents(data_new, "demo")
    assert [d["name"] for d in restored] == ["contrato.docx"]
    folder = next((data_new / "documents" / "demo").iterdir())
    assert (folder / "original.docx").read_bytes() == (root / "contrato.docx").read_bytes()
    assert new.search("fianza", "demo")  # el texto tambien esta en el grafo restaurado
    # sin repetir la conversion: el mismo archivo ya consta como ingerido
    assert documents.ingest(new, data_new, "demo", str(root / "contrato.docx"))["state"] == "ya ingerido"


def test_copia_sin_carpeta_de_datos_no_escribe_documentos(tmp_path):
    backup, old, data_old, _ = _copy_with_documents(tmp_path)
    archive, _ = backup.create(old, data_old)
    new = SqliteStore(tmp_path / "new.db")
    backup.restore(new, archive)  # la API siempre pasa data_dir; sin el, solo se restaura el grafo
    assert not (tmp_path / "documents").exists()


@pytest.mark.parametrize("evil", ["documents/0/../../x/meta.json", "documents/0/0123456789abcdef/evil.exe",
                                  "documents/9/0123456789abcdef/meta.json", "documents/0/ZZZ/meta.json",
                                  "documents/0/0123456789abcdef/original.exe"])
def test_rechaza_documentos_peligrosos_en_la_copia(tmp_path, evil):
    import io

    backup, old, data_old, _ = _copy_with_documents(tmp_path)
    archive, _ = backup.create(old, data_old)
    source = zipfile.ZipFile(io.BytesIO(archive))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        for name in source.namelist():
            out.writestr(name, source.read(name))
        out.writestr(evil, b"x")
    new, data_new = SqliteStore(tmp_path / "new.db"), tmp_path / "data_new"
    with pytest.raises(ValueError, match="no permitid"):
        backup.restore(new, buffer.getvalue(), data_dir=data_new)
    assert new.list_projects() == [] and not data_new.exists()


def test_borrar_documento(setup):
    store, data, root = setup
    (root / "uno.txt").write_text("# T\nalpha", encoding="utf-8")
    (root / "dos.txt").write_text("# T\nbeta", encoding="utf-8")
    first = documents.ingest(store, data, "demo", str(root / "uno.txt"))
    documents.ingest(store, data, "demo", str(root / "dos.txt"))
    result = documents.delete(store, data, "demo", first["document"])
    assert result["name"] == "uno.txt" and result["removed_nodes"] >= 1
    assert not store.search("alpha", "demo") and store.search("beta", "demo")
    assert [d["name"] for d in documents.list_documents(data, "demo")] == ["dos.txt"]
    assert (root / "uno.txt").exists()  # el archivo del usuario no se toca
    for bad in (first["document"], "../../etc", ""):
        with pytest.raises(ValueError):
            documents.delete(store, data, "demo", bad)


def make_pptx(path):
    from pptx import Presentation

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Plan de lanzamiento"
    slide.placeholders[1].text = "El hito final es el tres de marzo."
    deck.save(str(path))


def make_epub(path):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        archive.writestr("content.opf", '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Libro de prueba</dc:title><dc:identifier id="id">x</dc:identifier></metadata><manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c1"/></spine></package>')
        archive.writestr("c1.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Capitulo uno</h1><p>El faro se apago a medianoche.</p></body></html>')


def test_convierte_pptx_y_epub(tmp_path):
    make_pptx(tmp_path / "d.pptx")
    make_epub(tmp_path / "e.epub")
    deck = converter.convert_file(tmp_path / "d.pptx")["markdown"]
    assert "Plan de lanzamiento" in deck and "tres de marzo" in deck
    book = converter.convert_file(tmp_path / "e.epub")["markdown"]
    assert "Capitulo uno" in book and "faro" in book
