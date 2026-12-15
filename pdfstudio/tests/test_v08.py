"""Pruebas de las funciones de la versión 0.8."""
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from pdfstudio.core import sign
from pdfstudio.tests.test_gui import drag, pump, qapp, vp, wait_until, win  # noqa: F401  (fixtures)


# ------------------------------------------------------- firma digital
@pytest.fixture
def p12(tmp_path):
    return sign.create_self_signed(str(tmp_path / "c.p12"), "Ana Prueba", "clave", "ana@example.org")


def test_sign_and_validate_core(sample, p12, tmp_path):
    info = sign.certificate_info(p12, "clave")
    assert info["name"] == "Ana Prueba" and info["self_signed"]
    with pytest.raises(ValueError):
        sign.certificate_info(p12, "mala")
    out = str(tmp_path / "f.pdf")
    sign.sign_file(sample, out, p12, "clave", page=0, rect=(300, 700, 550, 760), reason="Aprobado")
    res = sign.verify_file(out)
    assert len(res) == 1 and res[0]["ok"] and res[0]["intact"] and res[0]["valid"]
    assert res[0]["signer"] == "Ana Prueba" and res[0]["reason"] == "Aprobado"
    assert not res[0]["trusted"] and res[0]["modification"] == "NONE"
    # apariencia visible en la posición pedida
    with pymupdf.open(out) as d:
        w = next(d[0].widgets())
        assert w.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE
        assert abs(w.rect.x0 - 300) < 1 and abs(w.rect.y1 - 760) < 1
        assert not d[0].get_pixmap(clip=w.rect).is_unicolor
    # confianza al importar el certificado público
    pem = sign.export_certificate(p12, "clave", str(tmp_path / "c.pem"))
    assert sign.verify_file(out, [pem])[0]["trusted"]
    # alteración de bytes => no válida
    data = bytearray(Path(out).read_bytes())
    i = data.find(b"/Producer")
    data[i + 1] = ord("Q")
    bad = sign.verify_bytes(bytes(data))
    assert not bad[0]["ok"]
    # segunda firma: la primera sigue íntegra
    two = sign.sign_bytes(Path(out).read_bytes(), p12, "clave")
    r2 = sign.verify_bytes(two)
    assert [r["field"] for r in r2] == ["Firma1", "Firma2"] and all(r["ok"] for r in r2)
    # campo existente ya firmado
    with pytest.raises(ValueError):
        sign.sign_bytes(two, p12, "clave", field="Firma1")


def test_sign_rotated_page_and_existing_field(tmp_path, p12):
    d = pymupdf.open()
    p = d.new_page()
    p.set_rotation(90)
    w = pymupdf.Widget()
    w.field_type = pymupdf.PDF_WIDGET_TYPE_SIGNATURE
    w.field_name = "Cliente"
    w.rect = pymupdf.Rect(50, 50, 250, 110)
    p.add_widget(w)
    src = tmp_path / "rot.pdf"
    d.save(src)
    assert sign.signature_fields(src.read_bytes()) == [{"name": "Cliente", "signed": False}]
    signed = sign.sign_bytes(src.read_bytes(), p12, "clave", field="Cliente")
    assert sign.signature_fields(signed) == [{"name": "Cliente", "signed": True}]
    assert sign.verify_bytes(signed)[0]["ok"]


def test_sign_gui_draw_area_and_validate(win, sample, p12, tmp_path, monkeypatch):
    import pdfstudio.ui.dialogs as dlg
    out = tmp_path / "gui-firmado.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))

    def fake_exec(self):
        self.cert.setText(p12)
        self.pw.setText("clave")
        self.reason.setText("Conforme")
        self.mode.setCurrentIndex(0)   # dibujar área
        self.accept()
        return self.result()
    monkeypatch.setattr(dlg.DigitalSignDialog, "exec", fake_exec)
    reports = []
    monkeypatch.setattr(dlg.SignatureReportDialog, "exec", lambda self: reports.append(self) or 0)
    dw = win.open_path(sample)
    pump(200)
    dw.view.set_zoom(1.0)
    dw.view.go_to(0, pymupdf.Rect(300, 600, 310, 610), center=True)
    pump()
    win.do("digital-sign")
    assert dw.view.tool == "digisign"
    drag(dw.view.viewport(), vp(dw, 0, 300, 600), vp(dw, 0, 500, 660))
    assert wait_until(lambda: out.exists() and win.docs.count() == 2, 3000)
    res = sign.verify_file(str(out))
    assert res[0]["ok"] and res[0]["reason"] == "Conforme"
    with pymupdf.open(out) as d:
        r = next(d[0].widgets()).rect
        assert abs(r.x0 - 300) < 3 and abs(r.y0 - 600) < 3 and abs(r.x1 - 500) < 3
    sdw = win.dw
    assert Path(sdw.document.path) == out.resolve()
    got = sdw.verify_signatures()
    assert got and got[0]["ok"] and reports
    # «Guardar como» sin cambios conserva las firmas (copia exacta)
    copy = tmp_path / "copia.pdf"
    sdw.document.save(str(copy))
    assert sign.verify_file(str(copy))[0]["ok"]


# ------------------------------------------------------------- Markdown
def _borderless_page(d, rotate=False):
    rows = [["Glucosa (mg/dL)", "Insulina", "Vigilancia"], ["< 150", "Ninguna", "Cada 4 h"],
            ["150 a 200", "5 unidades", "Cada 2 h"], ["201 a 250", "10 unidades", "Cada hora"],
            ["> 250", "15 unidades", "Continua"]]
    p = d.new_page()
    p.insert_text((72, 80), "Ajuste de insulina", fontname="hebo", fontsize=16)
    p.insert_textbox(pymupdf.Rect(72, 100, 520, 160), "El esquema siguiente se aplica a pacientes "
                     "hospitalizados con hiperglucemia persistente durante el ingreso.", fontsize=10)
    for i, r in enumerate(rows):
        for j, c in enumerate(r):
            p.insert_text((72 + j * 150, 200 + i * 16), c, fontsize=10, fontname="hebo" if i == 0 else "helv")
    if rotate:
        p.set_rotation(90)
    return p


def test_markdown_borderless_and_rotated_tables(tmp_path):
    from pdfstudio.core.markdown import to_markdown, find_borderless_tables
    d = pymupdf.open()
    _borderless_page(d)
    md = to_markdown(d, None, {"images": False, "ocr": "never"})["markdown"]
    assert "| Glucosa (mg/dL) | Insulina | Vigilancia |" in md
    assert "| 201 a 250 | 10 unidades | Cada hora |" in md
    # texto corrido a dos columnas no es una tabla
    d2 = pymupdf.open()
    p = d2.new_page()
    txt = ("el paciente presenta una evolución favorable con el tratamiento y continúa en observación "
           "durante varios días ") * 6
    p.insert_textbox(pymupdf.Rect(50, 60, 290, 600), txt, fontsize=10)
    p.insert_textbox(pymupdf.Rect(310, 60, 550, 600), txt, fontsize=10)
    assert find_borderless_tables(p.get_text("words")) == []
    # lista numerada tampoco
    p2 = d2.new_page()
    for i in range(5):
        p2.insert_text((72, 100 + i * 16), f"{i + 1}.", fontsize=10)
        p2.insert_text((110, 100 + i * 16), f"Paso número {i + 1}", fontsize=10)
    assert find_borderless_tables(p2.get_text("words")) == []
    # página girada (tabla apaisada): texto vertical → se endereza y se detecta
    d3 = pymupdf.open()
    src = pymupdf.open()
    _borderless_page(src)
    pg = d3.new_page(width=842, height=595)
    pg.show_pdf_page(pymupdf.Rect(123, -123, 719, 719), src, 0, rotate=90)
    md3 = to_markdown(d3, None, {"images": False, "ocr": "never"})["markdown"]
    assert "| 150 a 200 | 5 unidades | Cada 2 h |" in md3


def test_markdown_heading_hierarchy_and_profiles(tmp_path):
    from pdfstudio.core.markdown import to_markdown
    d = pymupdf.open()
    p = d.new_page()
    y = 70
    body = "Texto del cuerpo con suficiente longitud para fijar el tamaño habitual del documento"
    for text, size, font in [("Guía clínica", 20, "hebo"), ("1 Introducción", 10, "helv"), (body + ".", 10, "helv"),
                             ("1.1 Antecedentes", 10, "helv"), (body + " y su contexto.", 10, "helv"),
                             ("MÉTODOS", 10, "helv"), (body + " en la sección final.", 10, "helv"),
                             ("1. J. Pérez, A. López, Revista, 2020", 10, "helv")]:
        p.insert_text((72, y), text, fontsize=size, fontname=font)
        y += 40
    p.insert_htmlbox(pymupdf.Rect(72, y, 520, y + 60), "<p style='font-size:10pt'>Resultado importante<sup>12</sup>"
                     " del estudio <b>en negrita</b> dentro del párrafo final.</p>")
    md = to_markdown(d, None, {"images": False, "ocr": "never"})["markdown"]
    heads = [l for l in md.splitlines() if l.startswith("#")]
    assert heads[:4] == ["# Guía clínica", "## 1 Introducción", "### 1.1 Antecedentes", "## MÉTODOS"]
    assert not any("Pérez" in h for h in heads)      # referencia, no encabezado
    assert "<!-- página 1 -->" in md and "<sup>12</sup>" in md and "**en negrita**" in md
    llm = to_markdown(d, None, {"profile": "llm", "ocr": "never"})["markdown"]
    assert "<!--" not in llm and "<sup>" not in llm and "**" not in llm
    assert "Resultado importante del estudio en negrita dentro" in llm and "## 1 Introducción" in llm
    # salto de niveles: ### sin ## previo se compacta
    from pdfstudio.core.markdown import normalize_headings
    bl = [{"kind": "heading", "md": "# A"}, {"kind": "heading", "md": "### B"}, {"kind": "heading", "md": "#### C"}]
    normalize_headings(bl)
    assert [b["md"] for b in bl] == ["# A", "## B", "### C"]


# ------------------------------------------------------------------ OCR
def _scan(tmp_path, pages=2):
    scan = pymupdf.open()
    for n in range(pages):
        src = pymupdf.open()
        p = src.new_page()
        p.insert_text((72, 100), f"Informe clínico {n + 1}", fontname="hebo", fontsize=20)
        p.insert_text((72, 500), "Conclusión diagnóstica final", fontsize=16)
        pix = p.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
        sp = scan.new_page()
        sp.insert_image(sp.rect, stream=pix.tobytes("png"))
    f = tmp_path / "scan.pdf"
    scan.save(f)
    return str(f)


def test_ocr_regions_languages_pages(tmp_path):
    from pdfstudio.core import ops, tools
    langs = ops.ocr_languages()
    assert "spa" in langs and "osd" not in langs
    src = _scan(tmp_path, 3)
    # solo la página 2 (índice 1)
    res = tools.ocr_pages(src, pages=[1], language="spa", dpi=200)
    assert list(res) == [1] and "Informe" in ops.words_text(res[1])
    # región: solo la conclusión, con coordenadas de página
    res = tools.ocr_pages(src, language="spa", dpi=300, regions={"0": [[60, 470, 400, 520]]})
    text = ops.words_text(res[0])
    assert "Conclusión" in text and "Informe" not in text
    assert all(470 <= (w[1] + w[3]) / 2 <= 520 and w[0] >= 60 for w in res[0])
    # página girada: las coordenadas siguen siendo las de la página sin rotar
    d = pymupdf.open(src)
    d[0].set_rotation(90)
    rot = tmp_path / "rot.pdf"
    d.save(rot)
    res = tools.ocr_pages(str(rot), language="spa+eng", dpi=300, regions={0: [[60, 470, 400, 520]]})
    assert "Conclusión" in ops.words_text(res[0])


def test_ocr_gui_dialog_and_region(win, tmp_path, monkeypatch):
    import pdfstudio.ui.dialogs as dlg
    from PySide6.QtWidgets import QApplication
    src = _scan(tmp_path, 3)
    dw = win.open_path(src)
    pump(200)

    def fake_exec(self):
        for i in range(self.langs.count()):
            it = self.langs.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) == "spa" else Qt.Unchecked)
        self.scope.setCurrentIndex(self.scope.findData("range"))
        self.range.setText("2-3")
        self.dpi.setCurrentIndex(0)
        self.accept()
        return self.result()
    monkeypatch.setattr(dlg.OcrDialog, "exec", fake_exec)
    win.do("ocr")
    assert wait_until(lambda: "Informe" in dw.document.page(2).get_text(), 30000)
    assert "Informe" in dw.document.page(1).get_text() and not dw.document.page(0).get_text().strip()
    assert win.settings.value("ocr/lang") == "spa"
    assert dw.document.undo_name() == "OCR"
    # OCR de área con la herramienta: arrastre sobre la conclusión de la página 1
    shown = []
    monkeypatch.setattr(dlg.TextResultDialog, "show", lambda self: shown.append(self.edit.toPlainText()))
    dw.view.set_zoom(1.0)
    dw.view.go_to(0, pymupdf.Rect(60, 470, 400, 520), center=True)
    pump()
    win.set_tool("ocr-region")
    drag(dw.view.viewport(), vp(dw, 0, 60, 470), vp(dw, 0, 400, 525))
    assert wait_until(lambda: shown, 30000)
    assert "Conclusión" in shown[0] and "Informe" not in shown[0]
    assert "Conclusión" in QApplication.clipboard().text()
    assert "Conclusión" in dw.document.page(0).get_text()


# ------------------------------------------------- inspector e imágenes
def test_inspector_annot_widget_and_page(win, sample):
    from pdfstudio.core import ops
    dw = win.open_path(sample)
    pump(200)
    win.do("inspector")
    assert dw.inspector.isVisible()
    pump()
    assert dw.inspector.kind is None          # sin selección: página
    dw.run_edit("Figura", lambda d: ops.add_shape(d[0], "rect", pymupdf.Point(100, 500), pymupdf.Point(200, 560),
                                                   (1, 0, 0)), [0])
    dw.run_edit("Campo", lambda d: ops.add_field(d[0], "combo", pymupdf.Rect(300, 600, 450, 620),
                                                  choices=["A", "B"]), [0])
    page = dw.document.page(0)
    a = next(x for x in page.annots() if x.type[1] == "Square")
    dw.view.sel_obj = {"kind": "annot", "pno": 0, "xref": a.xref, "rect": pymupdf.Rect(a.rect),
                       "type": a.type[0]}
    dw.view.selectionChanged.emit()
    pump()
    ins = dw.inspector
    assert ins.kind == "annot"
    ins.w["author"].setText("Revisora")
    ins.w["content"].setPlainText("Revisar cifra")
    ins.w["opacity"].setValue(50)
    ins.w["keep"].setChecked(False)
    ins.w["x"].setValue(120)
    ins.w["width"].setValue(150)
    ins.apply_annot()
    pump()
    pg = dw.document.page(0)
    a = next(x for x in pg.annots() if x.type[1] == "Square")
    assert a.info["title"] == "Revisora" and a.info["content"] == "Revisar cifra"
    assert abs(a.opacity - .5) < .01 and abs(a.rect.x0 - 120) < 2 and abs(a.rect.width - 150) < 3
    dw.undo()
    pg = dw.document.page(0)
    a = next(x for x in pg.annots() if x.type[1] == "Square")
    assert abs(a.rect.x0 - 100) < 1.5 and a.info["title"] != "Revisora"
    # campo: nombre, obligatorio, opciones
    pg = dw.document.page(0)
    w = next(pg.widgets())
    dw.view.sel_obj = {"kind": "widget", "pno": 0, "xref": w.xref, "rect": pymupdf.Rect(w.rect)}
    dw.view.selectionChanged.emit()
    pump()
    assert ins.kind == "widget"
    ins.w["name"].setText("pais")
    ins.w["required"].setChecked(True)
    ins.w["choices"].setPlainText("España\nMéxico\nChile")
    ins.apply_widget()
    p = ops.field_props(dw.document.page(0), w.xref)
    assert p["name"] == "pais" and p["required"] and p["choices"] == ["España", "México", "Chile"]
    # preferencia persistente
    assert win.settings.value("inspector/visible", False, bool)
    win.do("inspector")
    assert not dw.inspector.isVisible()


def test_image_edit_replace_extract(win, sample, tmp_path):
    from PySide6.QtGui import QImage, QColor
    from pdfstudio.core import ops
    dw = win.open_path(sample)
    pump(200)
    dw.toggle_inspector(True)
    dw.view.set_zoom(1.0)
    dw.view.go_to(0, pymupdf.Rect(72, 400, 192, 460), center=True)
    pump()
    win.set_tool("edit")
    QTest.mouseClick(dw.view.viewport(), Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 130, 430))
    pump(100)
    assert dw.view.sel_obj and dw.view.sel_obj["kind"] == "image"
    assert wait_until(lambda: dw.inspector.kind == "image", 1000)
    # posición y tamaño numéricos desde el inspector
    ins = dw.inspector
    ins.w["keep"].setChecked(False)
    ins.w["x"].setValue(80)
    ins.w["width"].setValue(60)
    ins.apply_image_geometry()
    (r, x), = ops.content_images(dw.document.page(0))
    assert abs(r.x0 - 80) < 1 and abs(r.width - 60) < 1
    # girar: intercambia ancho/alto alrededor del centro
    dw.edit_selected_image("rotate-right")
    (r2, x2), = ops.content_images(dw.document.page(0))
    assert abs(r2.width - r.height) < 1 and abs(r2.height - r.width) < 1
    assert dw.view.sel_obj["xref"] == x2
    dw.edit_selected_image("gray")
    (r3, x3), = ops.content_images(dw.document.page(0))
    px = dw.document.page(0).get_pixmap().pixel(int(r3.x0 + r3.width / 2), int(r3.y0 + r3.height / 2))
    assert abs(px[0] - px[2]) < 3
    dw.edit_selected_image("brightness", 1.5)
    # sustituir por otra imagen (proporción conservada dentro del recuadro)
    img = QImage(200, 100, QImage.Format_RGB32)
    img.fill(QColor(0, 200, 0))
    f = tmp_path / "nueva.bmp"
    img.save(str(f))
    dw.replace_selected_image(str(f))
    (r4, x4), = ops.content_images(dw.document.page(0))
    assert abs(r4.width / r4.height - 2) < .05
    c = dw.document.page(0).get_pixmap().pixel(int(r4.x0 + r4.width / 2), int(r4.y0 + r4.height / 2))
    assert c[1] > 150 and c[0] < 60
    out = dw.extract_selected_image(str(tmp_path / "x.png"))
    assert QImage(out).width() == 200
    # deshacer todo vuelve a la imagen original
    for _ in range(5):
        dw.undo()
    (r5, x5), = ops.content_images(dw.document.page(0))
    assert abs(r5.x0 - 72) < 1 and abs(r5.width - 120) < 1
    # guardar: la imagen eliminada no queda en el archivo
    dw.document.edit("Eliminar", lambda d: ops.delete_image(d[0], r5, x5), [0])
    dw.document.save(str(tmp_path / "sin.pdf"))
    with pymupdf.open(tmp_path / "sin.pdf") as d:
        assert d[0].get_images() == []


# ------------------------------------------------- PowerPoint sin solapamientos
@pytest.mark.skipif(not __import__("shutil").which("soffice"), reason="requiere LibreOffice")
def test_pptx_no_overlaps_rendered(tmp_path):
    """PDF → PPTX → (LibreOffice) PDF: las líneas no se solapan y quedan en su sitio aunque la
    fuente original (Trebuchet) no esté instalada, con encabezado centrado e interlineado
    distinto del predeterminado."""
    from pdfstudio.core import convert
    d = pymupdf.open()
    p = d.new_page()
    font = pymupdf.Font("tiro")
    for i, t in enumerate(["Sociedad de Medicina Interna", "Capítulo de Urgencias", "Protocolos clínicos"]):
        w = font.text_length(t, 12)
        p.insert_text(((595 - w) / 2, 50 + i * 14), t, fontsize=12, fontname="tiro")
    body = ("La cetoacidosis diabética es una complicación aguda que requiere tratamiento inmediato con "
            "líquidos, insulina y reposición de potasio según los controles seriados. ") * 4
    p.insert_textbox(pymupdf.Rect(60, 110, 300, 400), body, fontsize=10, lineheight=1.05)
    p.insert_textbox(pymupdf.Rect(310, 110, 550, 400), body, fontsize=10, lineheight=1.6)
    for i in range(4):
        p.insert_text((60, 450 + i * 14), f"Glucosa {150 + 50 * i} mg/dL", fontsize=10)
        p.insert_text((300, 450 + i * 14), f"{5 * (i + 1)} unidades", fontsize=10)
    src = tmp_path / "s.pdf"
    d.save(src)
    out = str(tmp_path / "s.pptx")
    convert.to_pptx(pymupdf.open(src), out, pages=[0])
    pdf = str(tmp_path / "r.pdf")
    convert.to_pdf(out, pdf)
    rp = pymupdf.open(pdf)[0]
    sc = rp.rect.width / 595
    lines = [(pymupdf.Rect(l["bbox"]), "".join(s["text"] for s in l["spans"]).strip())
             for b in rp.get_text("dict")["blocks"] for l in b.get("lines", [])]
    lines = [(r, t) for r, t in lines if t]
    for k, (a, ta) in enumerate(lines):
        core_a = pymupdf.Rect(a.x0, a.y0 + a.height * .3, a.x1, a.y1 - a.height * .3)
        for b, tb in lines[k + 1:]:
            core_b = pymupdf.Rect(b.x0, b.y0 + b.height * .3, b.x1, b.y1 - b.height * .3)
            assert not core_a.intersects(core_b), (ta, tb)
    orig = {}
    for b in d[0].get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            orig.setdefault("".join(s["text"] for s in l["spans"]).strip(), []).append(pymupdf.Rect(l["bbox"]) * sc)
    for r, t in lines:
        if t in orig:          # cada línea cerca de su posición original (≤ 4 pt en vertical)
            o = min(orig[t], key=lambda o: abs(o.x0 - r.x0) + abs(o.y0 - r.y0))
            assert abs((r.y0 + r.y1) / 2 - (o.y0 + o.y1) / 2) < 4 * sc + 1, t
            assert r.x1 <= o.x1 + 6, t     # no desborda hacia la derecha
    # el encabezado centrado sigue centrado
    head = [r for r, t in lines if t.startswith("Capítulo")][0]
    assert abs((head.x0 + head.x1) / 2 - rp.rect.width / 2) < 4


# ------------------------------------------------------------ comparación
def _versions(tmp_path):
    def make(text2, img_color, extra_page=False):
        d = pymupdf.open()
        p = d.new_page()
        p.insert_text((72, 80), "Informe trimestral de resultados", fontsize=16)
        p.insert_textbox(pymupdf.Rect(72, 100, 520, 200), "Las ventas crecieron un " + text2 +
                         " respecto al trimestre anterior en todas las regiones.", fontsize=11)
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), 0)
        pix.set_rect(pix.irect, img_color)
        p.insert_image(pymupdf.Rect(72, 300, 192, 420), pixmap=pix)
        q = d.new_page()
        q.insert_text((72, 80), "Conclusiones generales del periodo", fontsize=12)
        if extra_page:
            d.new_page().insert_text((72, 80), "Anexo con datos adicionales", fontsize=12)
        return d
    a, b = tmp_path / "v1.pdf", tmp_path / "v2.pdf"
    make("12 %", (200, 30, 30)).save(a)
    make("15 %", (30, 30, 200), extra_page=True).save(b)
    return str(a), str(b)


def test_compare_core(tmp_path):
    from pdfstudio.core import compare
    a, b = _versions(tmp_path)
    res = compare.compare(a, b)
    ops_ = {(c["op"], c["old"], c["new"]) for c in res["text"]}
    assert ("replace", "12", "15") in ops_
    assert any(c["op"] == "insert" and "Anexo" in c["new"] for c in res["text"])
    assert 0.7 < res["similarity"] < 1
    vis = res["visual"].get(0, [])
    assert any(r.intersects(pymupdf.Rect(72, 300, 192, 420)) for r in vis)   # imagen cambiada
    assert not any(r.intersects(pymupdf.Rect(72, 60, 400, 85)) for r in vis)  # título igual
    same = compare.compare(a, a)
    assert same["text"] == [] and same["visual"] == {} and same["similarity"] == 1
    out = str(tmp_path / "informe.pdf")
    r = compare.report(a, b, out, res=res)
    with pymupdf.open(out) as d:
        assert len(d) == 4 and "Similitud" in d[0].get_text() and "Anexo" in d[3].get_text()
        assert d[1].rect.width > 1100 and d[0].rect == d[1].rect


def test_compare_gui(win, tmp_path):
    a, b = _versions(tmp_path)
    dw = win.open_path(a)
    pump(200)
    win.compare(dw, b)
    assert wait_until(lambda: win.docs.count() == 2, 20000)
    ndw = win.dw
    assert ndw.compare_result["changes"] >= 2 and ndw.document.name.startswith("Comparación")
    assert "Similitud" in ndw.document.page(0).get_text()


# ------------------------------------------------------------------ lotes
def _many(tmp_path, n=6, pages=3, scanned=False):
    files = []
    for k in range(n):
        d = pymupdf.open()
        for i in range(pages):
            pg = d.new_page()
            pg.insert_text((72, 72), f"Documento {k} página {i}", fontsize=14)
            if scanned:
                png = pg.get_pixmap(dpi=100).tobytes("png")
                d.delete_page(-1)
                d.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=png)
        f = tmp_path / f"doc{k}.pdf"
        d.save(f)
        files.append(str(f))
    return files


def test_worker_batch_cancel_sigterm(tmp_path):
    import json, signal, subprocess, sys, time
    files = _many(tmp_path, 8, scanned=True)
    out = tmp_path / "out"
    out.mkdir()
    job = {"kind": "batch", "files": files, "op": "ocr", "folder": str(out), "options": {"dpi": 300}}
    root = Path(__file__).resolve().parents[2]
    p = subprocess.Popen([sys.executable, "-m", "pdfstudio.worker", json.dumps(job)], stdout=subprocess.PIPE,
                         text=True, cwd=root)
    lines = []
    for line in p.stdout:
        lines.append(line.strip())
        if line.startswith("ITEM"):
            time.sleep(.3)           # ya está con el siguiente archivo
            p.send_signal(signal.SIGTERM)
            break
    rest = p.communicate(timeout=30)[0].strip().splitlines()
    lines += rest
    assert p.returncode == 0
    canceled = [l for l in lines if l.startswith("CANCELED ")]
    assert canceled, lines[-3:]
    done = json.loads(canceled[0][9:])
    assert 1 <= len(done) < len(files) and all(r["ok"] for r in done)
    produced = sorted(x.name for x in out.iterdir())
    assert produced == sorted(Path(r["out"]).name for r in done)      # sin archivos a medias ni .part
    assert any(l.startswith("SUB ") for l in lines)


def test_batch_dialog_progress_and_cancel(win, tmp_path):
    files = _many(tmp_path, 3)
    out = tmp_path / "o"
    out.mkdir()
    dlg = win.run_batch(files, "compress", str(out), {}, "Lote", modal=False)
    assert wait_until(lambda: dlg.state != "running", 30000)
    assert dlg.state == "done" and len(dlg.results) == 3 and dlg.close_btn.isEnabled()
    assert all(dlg.list.item(i).text().startswith("✔") for i in range(3))
    dlg.accept()
    # cancelación en mitad del lote
    (tmp_path / "x").mkdir()
    many = _many(tmp_path / "x", 10, scanned=True)
    out2 = tmp_path / "o2"
    out2.mkdir()
    dlg = win.run_batch(many, "ocr", str(out2), {"dpi": 300}, "Lote OCR", modal=False)
    assert wait_until(lambda: len(dlg.results) >= 1, 30000)
    dlg.cancel()
    assert wait_until(lambda: dlg.state != "running", 10000)
    assert dlg.state == "canceled" and 1 <= len(dlg.results) < 10
    assert "Cancelado" in dlg.label.text()
    assert sorted(x.name for x in out2.iterdir()) == sorted(Path(r["out"]).name for r in dlg.results)
    assert any("(cancelado)" in dlg.list.item(i).text() for i in range(10))
    dlg.accept()


# ------------------------------------------------------ voz alta (motor real)
def _speechd():
    try:
        from PySide6.QtTextToSpeech import QTextToSpeech
        return "speechd" in QTextToSpeech.availableEngines()
    except Exception:
        return False


@pytest.mark.skipif(not _speechd(), reason="sin speech-dispatcher")
def test_read_aloud_real_engine(win, tmp_path):
    """Lectura con speech-dispatcher real: cada página pasa por Hablando → Listo, avanza sola,
    usa voz en español y se detiene al final del documento."""
    import time
    from PySide6.QtCore import QLocale
    from PySide6.QtTextToSpeech import QTextToSpeech
    d = pymupdf.open()
    for t in ("Primera página de prueba.", "Segunda y última página."):
        d.new_page().insert_text((72, 72), t, fontsize=14)
    f = tmp_path / "voz.pdf"
    d.save(f)
    dw = win.open_path(str(f))
    pump(150)
    r = win.reader
    assert r.tts is not None and r.tts.engine() == "speechd"
    assert r.tts.locale().language() == QLocale.Spanish
    states, said = [], []
    r.tts.stateChanged.connect(lambda s: states.append(s))
    orig = r.tts.say
    r.tts.say = lambda text: (said.append(text), orig(text))
    dw.view.go_to(0)
    t0 = time.time()
    win.do("speak")
    assert wait_until(lambda: not r.active, 30000)
    assert said == ["Primera página de prueba.", "Segunda y última página."]
    assert states.count(QTextToSpeech.Speaking) >= 2 and states[-1] == QTextToSpeech.Ready
    assert time.time() - t0 > .8          # se sintetizó audio (no fue instantáneo)
    assert not win.speak_btn.isChecked()


@pytest.mark.skipif(not __import__("shutil").which("espeak-ng"), reason="sin espeak-ng")
def test_espeak_fallback_produces_audio(tmp_path):
    """Motor alternativo: espeak-ng genera audio real en español para el texto de la página."""
    import subprocess, wave
    from pdfstudio.ui.mainwindow import Reader
    d = pymupdf.open()
    p = d.new_page()
    p.insert_textbox(pymupdf.Rect(50, 60, 290, 400), "Columna izquierda con texto.", fontsize=11)
    p.insert_textbox(pymupdf.Rect(310, 60, 550, 400), "Columna derecha después.", fontsize=11)
    text = Reader.page_text(p)
    assert text.index("izquierda") < text.index("derecha")
    out = tmp_path / "v.wav"
    subprocess.run(["espeak-ng", "-v", "es", "-w", str(out), text], check=True, timeout=30)
    with wave.open(str(out)) as w:
        assert w.getnframes() / w.getframerate() > 1.0


# ---------------------------------------------------------- rendimiento
def test_memory_budget_shared_and_far_pages(win, tmp_path):
    from pdfstudio.ui import render
    from pdfstudio.core import document as dm
    d = pymupdf.open()
    for i in range(120):
        d.new_page().insert_text((72, 72), f"Página {i} con texto", fontsize=12)
    f1, f2 = tmp_path / "a.pdf", tmp_path / "b.pdf"
    d.save(f1)
    d.save(f2)
    dw1 = win.open_path(str(f1))
    dw2 = win.open_path(str(f2))
    pump(200)
    for dw in (dw1, dw2):
        win.doc_tabs.setCurrentIndex(win.docs.indexOf(dw))
        for p in range(0, 120, 6):
            dw.view.go_to(p)
            pump(15)
    # un único presupuesto para todas las pestañas
    assert render.PAGE_POOL.used <= render.PAGE_POOL.budget
    assert dw1.rm.cache.used + dw2.rm.cache.used <= render.PAGE_POOL.used
    # solo quedan imágenes de vista cerca de la página actual
    cur = dw2.view.current
    assert all(abs(k[0] - cur) <= render.FAR_PAGES for k in dw2.rm.cache.d)
    # la caché de palabras está acotada
    for p in range(120):
        dw1.document.words(p)
    assert len(dw1.document._text_cache) <= dm.TEXT_CACHE_PAGES
    # cerrar una pestaña libera su parte
    used2 = dw2.rm.cache.used
    win.close_tab(win.docs.indexOf(dw2))
    pump(50)
    assert render.PAGE_POOL.used <= render.PAGE_POOL.budget and dw2.rm.cache.used == 0 and used2 >= 0
    import pymupdf as m
    assert m.TOOLS.store_maxsize == 128 * 1024 * 1024
