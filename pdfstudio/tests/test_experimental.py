"""Pruebas de las funciones que figuraban como «experimentales» en el ROADMAP."""
import shutil
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from pdfstudio.core import convert, ops
from pdfstudio.tests.test_gui import drag, pump, qapp, vp, wait_until, win  # noqa: F401  (fixtures)


# ------------------------------------------------------------ voz alta
class FakeTTS:
    def __init__(self):
        self.said = []
        self.stopped = False

    def say(self, text):
        self.said.append(text)

    def stop(self):
        self.stopped = True


def test_read_aloud_pages_in_order(win, sample):
    from PySide6.QtTextToSpeech import QTextToSpeech
    dw = win.open_path(sample)
    pump(150)
    r = win.reader
    r.tts = FakeTTS()
    assert r.available()
    dw.view.go_to(3)
    win.do("speak")
    assert r.active and win.speak_btn.isChecked()
    assert "Página 4" in r.tts.said[-1]
    r._state(QTextToSpeech.Ready)          # fin de la página → siguiente
    pump(300)
    assert "Página 5" in r.tts.said[-1] and dw.view.current == 4
    r._state(QTextToSpeech.Ready)          # fin del documento → se detiene solo
    pump(300)
    assert not r.active
    win.do("speak")
    win.do("speak")                        # conmutador: iniciar y detener
    assert not r.active and r.tts.stopped and not win.speak_btn.isChecked()


# ------------------------------------------------------------ LibreOffice
@pytest.mark.skipif(not (shutil.which("libreoffice") or shutil.which("soffice")), reason="sin LibreOffice")
def test_office_to_pdf(win, tmp_path):
    import docx
    d = docx.Document()
    d.add_heading("Informe trimestral", 1)
    d.add_paragraph("Texto con acentos: canción, pingüino, ñandú.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(1, 1).text = "A1", "B2"
    src = tmp_path / "informe.docx"
    d.save(src)
    out = convert.to_pdf(str(src), str(tmp_path / "informe.pdf"))
    with pymupdf.open(out) as p:
        text = p[0].get_text()
    assert "Informe trimestral" in text and "pingüino" in text and "B2" in text
    # Desde la interfaz: abrir un .docx lo convierte en un proceso aparte y lo abre sin ruta
    n = win.docs.count()
    win.open_path(str(src))
    assert wait_until(lambda: win.docs.count() == n + 1, 120000)
    dw = win.dw
    assert dw.document.path is None and "Informe" in dw.document.page(0).get_text()


# ------------------------------------------------------------ seguridad y metadatos
def test_decrypt_scrub_flatten_properties(win, sample, tmp_path, monkeypatch):
    enc = tmp_path / "cifrado.pdf"
    with pymupdf.open(sample) as d:
        d.set_metadata({"title": "Secreto", "author": "Ana"})
        d.save(enc, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="clave", owner_pw="clave")
    # Abrir con contraseña (diálogo simulado)
    from pdfstudio.ui import dialogs
    monkeypatch.setattr(dialogs.PasswordDialog, "exec", lambda self: (self.pw.setText("clave"), QDialog.Accepted)[1])
    dw = win.open_path(str(enc))
    assert dw is not None and dw.document.encrypted
    # Quitar contraseña
    out = tmp_path / "libre.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    win.do("decrypt")
    with pymupdf.open(out) as d:
        assert not d.needs_pass and not d.is_encrypted and len(d) == 5
    # Propiedades: el diálogo muestra datos y guarda metadatos (deshacible)
    seen = {}

    def fake_exec(self):
        seen["info"] = True
        self.edits["title"].setText("Nuevo título")
        return QDialog.Accepted
    monkeypatch.setattr(dialogs.MetadataDialog, "exec", fake_exec)
    win.do("properties")
    assert seen and dw.document.doc.metadata["title"] == "Nuevo título"
    win.undo()
    assert dw.document.doc.metadata["title"] == "Secreto"
    # Borrar metadatos
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    win.do("scrub")
    md = dw.document.doc.metadata
    assert not md.get("title") and not md.get("author")
    # Aplanar: la anotación pasa al contenido
    dw.run_edit("nota", lambda d: d[0].add_freetext_annot(pymupdf.Rect(300, 600, 500, 640), "PLANO",
                                                          fontsize=14), [0])
    assert len(list(dw.document.page(0).annots())) == 1
    win.do("flatten")
    p = dw.document.page(0)
    assert not list(p.annots()) and "PLANO" in p.get_text()
    win.undo()
    assert len(list(dw.document.page(0).annots())) == 1


# ------------------------------------------------------------ firmas
def test_signature_dialog_draw_type_image(qapp, tmp_path, monkeypatch):
    from pdfstudio.ui import dialogs
    monkeypatch.setattr(dialogs, "SIG_DIR", tmp_path / "sig")
    monkeypatch.setattr(dialogs.SignatureStore.__init__, "__defaults__", (tmp_path / "sig",))
    # Dibujar
    dlg = dialogs.SignatureDialog()
    dlg.show()
    pad = dlg.pad
    QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, QPoint(40, 100))
    for x in range(40, 300, 20):
        pad.mouseMoveEvent(_move(pad, x, 100 + (x % 40)))
    QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, QPoint(300, 100))
    img = pad.image()
    assert img is not None and img.width() > 600 and img.hasAlphaChannel()
    dlg._save(img)
    assert dlg.result() == QDialog.Accepted and Path(dlg.selected).exists()
    assert oct(Path(dlg.selected).stat().st_mode & 0o777) == "0o600"
    # Escribir
    dlg2 = dialogs.SignatureDialog()
    assert dlg2.list.count() == 1                 # la firma guardada aparece
    dlg2.typed.setText("Ana Pérez")
    assert dlg2.preview.pixmap() is not None and not dlg2.preview.pixmap().isNull()
    dlg2._save(dlg2._typed_image())
    assert dlg2.selected and dlg2.selected != dlg.selected
    # Imagen con fondo blanco eliminado
    src = QImage(200, 80, QImage.Format_RGB32)
    src.fill(QColor("white"))
    for x in range(20, 180):
        src.setPixelColor(x, 40, QColor("#102060"))
    f = tmp_path / "firma.png"
    src.save(str(f))
    dlg3 = dialogs.SignatureDialog()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(f), ""))
    dlg3._image()
    out = QImage(dlg3.selected)
    assert out.pixelColor(5, 5).alpha() == 0 and out.pixelColor(100, 40).alpha() == 255
    # Eliminar
    dlg4 = dialogs.SignatureDialog()
    assert dlg4.list.count() == 3
    dlg4.list.setCurrentRow(0)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    dlg4._remove()
    assert dlg4.list.count() == 2
    for d in (dlg, dlg2, dlg3, dlg4):
        d.deleteLater()


def _move(w, x, y):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent
    p = QPointF(x, y)
    return QMouseEvent(QEvent.MouseMove, p, w.mapToGlobal(p), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)


# ------------------------------------------------------------ abrir y soltar
def test_drop_and_open_other_formats(win, sample, tmp_path):
    # Imagen
    img = QImage(300, 200, QImage.Format_RGB32)
    img.fill(QColor("#3070c0"))
    png = tmp_path / "foto.png"
    img.save(str(png))
    # EPUB y XPS generados con MuPDF a partir de HTML
    epub = _story_file(tmp_path / "libro.epub", "Capítulo uno del libro electrónico")
    files = [sample, str(png)] + ([epub] if epub else [])
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(f) for f in files])
    ev = QDropEvent(QPointF(100, 100), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    win.dropEvent(ev)
    pump(150)
    assert win.docs.count() == len(files)
    names = [win.docs.widget(i).document for i in range(win.docs.count())]
    pngdoc = names[1]
    assert len(pngdoc) == 1 and pngdoc.doc.is_pdf
    pix = pngdoc.page(0).get_pixmap(matrix=pymupdf.Matrix(.2, .2))
    assert pix.pixel(pix.width // 2, pix.height // 2)[:3] == (0x30, 0x70, 0xc0)
    if epub:
        assert "Capítulo uno" in names[2].page(0).get_text()
    # Soltar un archivo ya abierto no duplica la pestaña
    win.dropEvent(QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    pump(100)
    assert win.docs.count() == len(files)


def test_open_xps(win, tmp_path):
    xps = tmp_path / "doc.xps"
    xps.write_bytes(_minimal_xps("Hola XPS"))
    try:
        with pymupdf.open(str(xps)) as d:
            ok = len(d) == 1
    except Exception:
        ok = False
    if not ok:
        pytest.skip("MuPDF sin soporte XPS")
    dw = win.open_path(str(xps))
    assert dw is not None and dw.document.doc.is_pdf and "Hola XPS" in dw.document.page(0).get_text()


def _story_file(path, text):
    """EPUB mínimo válido (zip con mimetype, container, OPF y XHTML)."""
    import zipfile
    try:
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            z.writestr("META-INF/container.xml",
                       '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:'
                       'xmlns:container"><rootfiles><rootfile full-path="c.opf" media-type="application/'
                       'oebps-package+xml"/></rootfiles></container>')
            z.writestr("c.opf",
                       '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
                       'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                       '<dc:identifier id="id">x</dc:identifier><dc:title>T</dc:title><dc:language>es</dc:language>'
                       '</metadata><manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/>'
                       '</manifest><spine><itemref idref="c1"/></spine></package>')
            z.writestr("c1.xhtml", '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/'
                       f'xhtml"><head><title>c</title></head><body><h1>{text}</h1><p>Texto.</p></body></html>')
        with pymupdf.open(str(path)) as d:
            if len(d) and text in d[0].get_text():
                return str(path)
    except Exception:
        pass
    return None


def _minimal_xps(text):
    import io
    import zipfile
    b = io.BytesIO()
    glyphs = "".join(text)
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/'
                   '2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-'
                   'package.relationships+xml"/><Default Extension="fdseq" ContentType="application/vnd.ms-package.'
                   'xps-fixeddocumentsequence+xml"/><Default Extension="fdoc" ContentType="application/vnd.ms-'
                   'package.xps-fixeddocument+xml"/><Default Extension="fpage" ContentType="application/vnd.ms-'
                   'package.xps-fixedpage+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="utf-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"><Relationship Type="http://schemas.microsoft.com/xps/2005/06/'
                   'fixedrepresentation" Target="/FixedDocSeq.fdseq" Id="R0"/></Relationships>')
        z.writestr("FixedDocSeq.fdseq", '<FixedDocumentSequence xmlns="http://schemas.microsoft.com/xps/2005/06">'
                   '<DocumentReference Source="/Doc.fdoc"/></FixedDocumentSequence>')
        z.writestr("Doc.fdoc", '<FixedDocument xmlns="http://schemas.microsoft.com/xps/2005/06">'
                   '<PageContent Source="/P1.fpage"/></FixedDocument>')
        z.writestr("P1.fpage", '<FixedPage xmlns="http://schemas.microsoft.com/xps/2005/06" Width="816" '
                   'Height="1056" xml:lang="es"><Glyphs OriginX="96" OriginY="96" FontRenderingEmSize="24" '
                   f'FontUri="/Arial.ttf" UnicodeString="{glyphs}" Fill="#000000"/></FixedPage>')
        font = _system_ttf()
        if font:
            z.write(font, "Arial.ttf")
    return b.getvalue()


def _system_ttf():
    for p in ("/usr/share/fonts/liberation-sans-fonts/LiberationSans-Regular.ttf",
              "/usr/share/fonts/liberation-sans/LiberationSans-Regular.ttf",
              "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
              "/usr/share/fonts/google-noto/NotoSans-Regular.ttf"):
        if Path(p).exists():
            return p
    import glob
    fs = glob.glob("/usr/share/fonts/**/*.ttf", recursive=True)
    return fs[0] if fs else None


# ------------------------------------------------------------ campos y anotaciones
def test_edit_fields_move_delete_and_toggle_annots(win, sample, monkeypatch):
    dw = win.open_path(sample)
    pump(200)
    dw.run_edit("campo", lambda d: ops.add_field(d[0], "text", pymupdf.Rect(300, 700, 450, 720)), [0])
    assert len(ops.form_fields(dw.document.doc)) == 1
    v = dw.view
    vpw = v.viewport()
    v.set_zoom(1.0)
    v.go_to(0, pymupdf.Rect(300, 700, 310, 710), center=True)
    pump()
    # «Editar campos»: arrastrar el campo lo mueve (no abre el editor de relleno)
    win.set_tool("form-edit")
    drag(vpw, vp(dw, 0, 360, 710), vp(dw, 0, 360, 760))
    pump(100)
    r = next(iter(dw.document.page(0).widgets())).rect
    assert abs(r.y0 - 750) < 3 and abs(r.x0 - 300) < 3 and dw._editor is None
    # Suprimir borra el campo seleccionado (deshacible)
    QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 360, 760))
    pump(50)
    assert v.sel_obj and v.sel_obj["kind"] == "widget"
    QTest.keyClick(vpw, Qt.Key_Delete)
    pump(50)
    assert not ops.form_fields(dw.document.doc)
    win.undo()
    assert len(ops.form_fields(dw.document.doc)) == 1
    # Mostrar u ocultar campos
    before = v.show_fields
    win.do("toggle-fields")
    assert v.show_fields != before
    # Ocultar/mostrar todas las anotaciones: afecta al render, no al documento
    dw.run_edit("nota", lambda d: d[0].add_rect_annot(pymupdf.Rect(80, 500, 200, 560)), [0])
    win.do("toggle-annots")
    assert not dw.rm.show_annots
    assert dw.annots.toggle.isChecked()
    win.do("toggle-annots")
    assert dw.rm.show_annots and len(list(dw.document.page(0).annots())) == 1
