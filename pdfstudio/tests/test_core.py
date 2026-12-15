import os
import pymupdf
import pytest
from pdfstudio.core.document import Document, DocumentError
from pdfstudio.core import ops, textedit

R = pymupdf.Rect


def annots(d, n=0):
    p = d.page(n)
    return [a.type[1] for a in p.annots()]


def test_journal_undo_redo_annotations(sample):
    d = Document(sample)
    events = []
    d.add_listener(lambda k, p: events.append((k, p)))
    d.edit("hl", lambda doc: ops.add_text_markup(doc[0], "highlight", [R(72, 55, 200, 75)], (1, 1, 0)), pages=[0])
    assert annots(d) == ["Highlight"] and d.dirty and events[-1] == ("pages", {0})
    d.edit("ink", lambda doc: ops.add_ink(doc[0], [[(10, 10), (50, 60), (90, 20)]], (1, 0, 0)), pages=[0])
    assert annots(d) == ["Highlight", "Ink"]
    d.undo(); assert annots(d) == ["Highlight"]
    d.undo(); assert annots(d) == [] and not d.dirty
    d.redo(); d.redo(); assert annots(d) == ["Highlight", "Ink"]
    d.undo()
    d.edit("note", lambda doc: ops.add_note(doc[0], (300, 300), "hola"), pages=[0])
    assert not d.can_redo() and annots(d) == ["Highlight", "Text"]


def test_structural_epochs(sample, tmp_path):
    d = Document(sample)
    d.edit("rot", lambda doc: ops.rotate_pages(doc, [0], 90), pages=[0])
    other = tmp_path / "o.pdf"
    with pymupdf.open() as o:
        o.new_page().insert_text((50, 50), "OTRO")
        o.save(other)
    def ins(doc):
        with pymupdf.open(other) as src:
            doc.insert_pdf(src)
    d.structural("insertar", ins)
    assert len(d) == 6
    d.edit("del", lambda doc: ops.delete_pages(doc, [1]))
    assert len(d) == 5
    d.undo(); assert len(d) == 6
    d.undo(); assert len(d) == 5 and d.page(0).rotation == 90
    d.undo(); assert d.page(0).rotation == 0
    d.redo(); d.redo(); d.redo(); assert len(d) == 5 and "OTRO" in d.page(4).get_text()


def test_atomic_save_reopen(sample, tmp_path):
    d = Document(sample)
    d.edit("ft", lambda doc: ops.add_freetext(doc[1], R(100, 400, 300, 440), "Texto libre", 14, (0, 0, 1)), pages=[1])
    out = tmp_path / "out.pdf"
    d.save(str(out))
    assert not d.dirty and d.path == str(out)
    leftovers = [f for f in os.listdir(tmp_path) if f.endswith(".tmp")]
    assert leftovers == []
    with pymupdf.open(out) as r:
        pg = r[1]
        a = pg.first_annot
        assert a.type[1] == "FreeText" and a.info["content"] == "Texto libre"
    # guardar sobre sí mismo
    d.edit("n", lambda doc: ops.add_note(doc[0], (20, 20), "x"), pages=[0])
    d.save()
    with pymupdf.open(out) as r:
        pg = r[0]
        assert len(list(pg.annots())) == 1


def test_recovery(sample, tmp_path, monkeypatch):
    import pdfstudio.core.document as dm
    monkeypatch.setattr(dm, "RECOVERY_DIR", tmp_path / "rec")
    d = Document(sample)
    assert not d.autosave()
    d.edit("n", lambda doc: ops.add_note(doc[0], (20, 20), "recuperable"), pages=[0])
    assert d.autosave() and not d.autosave()
    rec = Document.pending_recoveries()
    assert len(rec) == 1 and rec[0]["source"] == d.path
    r = Document.from_recovery(rec[0])
    pg = r.page(0)
    assert r.dirty and pg.first_annot.info["content"] == "recuperable"
    d.save(str(tmp_path / "x.pdf"))
    assert Document.pending_recoveries() == [] or all(x["id"] != d.recovery_id for x in Document.pending_recoveries())


def test_move_resize_annots(sample):
    d = Document(sample)
    png = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 10), 1).tobytes("png")
    xs = d.edit("s", lambda doc: ops.add_stamp(doc[0], R(50, 500, 150, 540), png).xref, pages=[0])
    xi = d.edit("i", lambda doc: ops.add_ink(doc[0], [[(300, 300), (350, 340)]], (1, 0, 0)).xref, pages=[0])
    xr = d.edit("r", lambda doc: ops.add_shape(doc[0], "rect", (400, 600), (450, 650), (0, 0, 1)).xref, pages=[0])
    d.edit("m", lambda doc: ops.transform_annot(doc[0], xs, R(200, 600, 400, 680)), pages=[0])
    p = d.page(0)
    assert R(ops.find_annot(p, xs).rect) == R(200, 600, 400, 680)
    nx = d.edit("m2", lambda doc: ops.transform_annot(doc[0], xi, R(100, 100, 150, 140)), pages=[0])
    p = d.page(0)
    r = R(ops.find_annot(p, nx).rect)
    assert abs(r.x0 - 100) < 5 and abs(r.y0 - 100) < 5
    d.edit("m3", lambda doc: ops.transform_annot(doc[0], xr, R(10, 10, 110, 60)), pages=[0])
    p = d.page(0)
    assert abs(R(ops.find_annot(p, xr).rect).width - 100) < 3
    d.edit("h", lambda doc: ops.set_annot_hidden(doc[0], xs, True), pages=[0])
    p = d.page(0)
    assert ops.annot_props(ops.find_annot(p, xs))["hidden"]
    d.edit("del", lambda doc: ops.delete_annot(doc[0], xs), pages=[0])
    p = d.page(0)
    assert ops.find_annot(p, xs) is None
    d.undo()
    p = d.page(0)
    assert ops.find_annot(p, xs) is not None


def test_props(sample):
    d = Document(sample)
    x = d.edit("r", lambda doc: ops.add_shape(doc[0], "oval", (400, 600), (450, 650), (0, 0, 1)).xref, pages=[0])
    d.edit("p", lambda doc: ops.set_annot_props(doc[0], x, stroke=(1, 0, 0), width=4, opacity=.5), pages=[0])
    p = d.page(0); pr = ops.annot_props(ops.find_annot(p, x))
    assert pr["stroke"] == [1.0, 0.0, 0.0] or tuple(pr["stroke"]) == (1, 0, 0)
    assert pr["width"] == 4 and abs(pr["opacity"] - .5) < .01


def test_text_edit_preserves_style(sample, tmp_path):
    d = Document(sample)
    p = d.page(0)
    b = textedit.block_at(p, (80, 65))
    assert "título" in textedit.block_text(b)
    st = textedit.block_style(b)
    d.edit("e", lambda doc: textedit.replace_block(doc, doc[0], b, "Capítulo nuevo"), pages=[0])
    p = d.page(0)
    nb = textedit.block_at(p, (80, 65))
    s = textedit.dominant_span(nb)
    assert textedit.block_text(nb) == "Capítulo nuevo"
    assert abs(s["size"] - 18) < .1 and abs(s["origin"][1] - st["origin"].y) < .5 and abs(s["origin"][0] - 72) < .5
    assert ops.int_to_rgb(s["color"])[0] > .7
    assert "Bold" in s["font"] or s["flags"] & 16
    # Párrafo
    pb = textedit.block_at(p, (100, 110))
    txt = textedit.block_text(pb)
    assert "\n" not in txt
    d.edit("e2", lambda doc: textedit.replace_block(doc, doc[0], pb, txt.replace("prueba", "PRUEBA EDITADA")), pages=[0])
    p = d.page(0)
    assert "PRUEBA EDITADA" in p.get_text() and "Capítulo nuevo" in p.get_text()
    assert len(p.get_images()) == 1   # la imagen no se tocó
    d.undo(); d.undo()
    assert "Página 1 título" in d.page(0).get_text()


def test_page_ops(sample, tmp_path):
    d = Document(sample)
    d.edit("dup", lambda doc: ops.duplicate_pages(doc, [0, 2]))
    assert len(d) == 7 and "Página 1" in d.page(1).get_text() and "Página 3" in d.page(4).get_text()
    d.edit("ord", lambda doc: ops.reorder(doc, list(reversed(range(7)))))
    assert "Página 5" in d.page(0).get_text()
    d.edit("blank", lambda doc: ops.insert_blank(doc, 0))
    assert len(d) == 8 and not d.page(0).get_text().strip()
    d.edit("crop", lambda doc: ops.crop_pages(doc, [1], rect=R(50, 50, 400, 500)))
    assert abs(d.page(1).rect.width - 350) < 1
    out = tmp_path / "ext.pdf"
    ops.extract_pages(d.doc, [1, 2], str(out))
    with pymupdf.open(out) as e:
        assert len(e) == 2
    files = ops.split_document(d.doc, str(tmp_path / "parte{n}.pdf"), every=3)
    assert len(files) == 3
    for _ in range(4):
        d.undo()
    assert len(d) == 5 and "Página 1" in d.page(0).get_text()


def test_page_text_watermark(sample):
    d = Document(sample)
    d.edit("n", lambda doc: ops.add_page_text(doc, "number", "Página {n} de {total}", fontsize=9))
    d.edit("w", lambda doc: ops.add_page_text(doc, "watermark", "BORRADOR", fontsize=60, opacity=.2))
    d.edit("h", lambda doc: ops.add_page_text(doc, "header", "Encabezado", pages="2-3", position="left"))
    assert "Página 3 de 5" in d.page(2).get_text()
    assert "BORRADOR" in d.page(4).get_text()
    assert "Encabezado" in d.page(1).get_text() and "Encabezado" not in d.page(0).get_text()
    d.edit("rot", lambda doc: ops.rotate_pages(doc, [3], 90))
    d.edit("n2", lambda doc: ops.add_page_text(doc, "footer", "PIE", pages="4"))
    assert "PIE" in d.page(3).get_text()


def test_forms(sample):
    d = Document(sample)
    name = d.edit("f", lambda doc: ops.add_field(doc[0], "text", R(300, 700, 500, 720)), pages=[0])
    d.edit("c", lambda doc: ops.add_field(doc[0], "check", R(300, 730, 315, 745)), pages=[0])
    d.edit("l", lambda doc: ops.add_field(doc[0], "combo", R(300, 750, 450, 770), choices=["A", "B"]), pages=[0])
    fs = ops.form_fields(d.doc)
    assert len(fs) == 3 and fs[0]["name"] == name
    d.edit("v", lambda doc: ops.set_field_value(doc[0], fs[0]["xref"], "Juan"), pages=[0])
    d.edit("v2", lambda doc: ops.set_field_value(doc[0], fs[1]["xref"], True), pages=[0])
    d.edit("v3", lambda doc: ops.set_field_value(doc[0], fs[2]["xref"], "B"), pages=[0])
    fs = ops.form_fields(d.doc)
    assert fs[0]["value"] == "Juan" and fs[1]["value"] not in ("Off", False) and fs[2]["value"] == "B"
    d.undo()
    assert ops.form_fields(d.doc)[2]["value"] == "A"


def test_images_move(sample):
    d = Document(sample)
    p = d.page(0)
    hit = ops.image_at(p, (100, 420))
    assert hit
    r, xref = hit
    d.edit("mv", lambda doc: ops.move_image(doc[0], r, xref, R(300, 500, 420, 560)), pages=[0])
    p = d.page(0)
    assert ops.image_at(p, (100, 420)) is None and ops.image_at(p, (350, 530))
    assert "Página 1" in p.get_text()
    new = ops.image_at(p, (350, 530))[0]
    assert abs(new.x0 - 300) < .5 and abs(new.y1 - 560) < .5
    d.undo()
    assert ops.image_at(d.page(0), (100, 420))
    p = d.page(0)
    d.edit("del", lambda doc: ops.delete_image(doc[0], r, xref), pages=[0])
    assert ops.content_images(d.page(0)) == []


def test_redaction(sample):
    d = Document(sample)
    p = d.page(1)
    rs = p.search_for("párrafo")
    d.edit("mark", lambda doc: [ops.mark_redaction(doc[1], r) for r in rs], pages=[1])
    assert ops.has_redactions(d.doc)
    d.edit("apply", lambda doc: ops.apply_redactions(doc))
    assert "párrafo" not in d.page(1).get_text() and "Este es un" in d.page(1).get_text()


def test_bookmarks(sample):
    d = Document(sample)
    d.edit("b", lambda doc: ops.add_bookmark(doc, "Inicio", 0))
    d.edit("b", lambda doc: ops.add_bookmark(doc, "Tercera", 2))
    assert [t[1] for t in d.doc.get_toc()] == ["Inicio", "Tercera"]
    d.edit("r", lambda doc: ops.rename_bookmark(doc, 1, "3ª"))
    d.edit("d", lambda doc: ops.delete_bookmark(doc, 0))
    assert [t[1] for t in d.doc.get_toc()] == ["3ª"]
    d.undo(); assert len(d.doc.get_toc()) == 2
    d.undo(); d.undo(); d.undo(); assert d.doc.get_toc() == []
    d.redo(); d.redo(); d.redo(); d.redo(); assert [t[1] for t in d.doc.get_toc()] == ["3ª"]
    nested = [[1, "Cap 1", 1], [2, "Sec 1.1", 2], [2, "Sec 1.2", 3], [1, "Cap 2", 4]]
    d.edit("t", lambda doc: ops.write_toc(doc, nested))
    assert [t[:3] for t in d.doc.get_toc()] == nested


def test_invisible_text_layer(sample):
    d = Document(sample)
    d.edit("ocr", lambda doc: ops.add_invisible_text(doc[2], [(100, 600, 180, 615, "Buscable"), (190, 600, 260, 615, "Oculto")]), pages=[2])
    assert d.page(2).search_for("Buscable")


def test_encrypt(sample, tmp_path):
    d = Document(sample)
    out = tmp_path / "enc.pdf"
    d.write_to(str(out), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="clave", owner_pw="clave")
    with pymupdf.open(out) as e:
        assert e.needs_pass and e.authenticate("clave")
        assert "AES" in str(e.metadata.get("encryption")) and "256" in str(e.metadata.get("encryption"))
    with pytest.raises(DocumentError):
        Document(str(out))
    e = Document(str(out), password="clave")
    e.edit("n", lambda doc: ops.add_note(doc[0], (20, 20), "x"), pages=[0])
    e.save()
    with pymupdf.open(out) as r:
        assert r.needs_pass


def test_replace_text(sample):
    d = Document(sample)
    n = d.edit("r", lambda doc: sum(textedit.replace_text(doc, doc[i], "párrafo", "texto") for i in range(len(doc))))
    assert n == 10   # «párrafo» y «párrafos» en cada página
    assert "texto de prueba" in d.page(3).get_text() and "párrafo" not in d.page(3).get_text()
    d.undo()
    assert "párrafo" in d.page(3).get_text()


def test_paragraph_segmentation_and_justify_roundtrip(tmp_path):
    d0 = pymupdf.open()
    p = d0.new_page()
    p.insert_text((72, 80), "Título en negrita", fontname="hebo", fontsize=12)
    body = ("Párrafo justificado de prueba con bastante texto para ocupar varias líneas completas y comprobar que "
            "la edición conserva la justificación, el interlineado y la posición exacta de cada línea base. ") * 2
    p.insert_textbox(R(72, 86, 400, 300), body, fontname="helv", fontsize=10, align=3)
    f = tmp_path / "par.pdf"
    d0.save(f)
    d = Document(str(f))
    pg = d.page(0)
    head = textedit.block_at(pg, (80, 76))
    par = textedit.block_at(pg, (200, 110))
    assert textedit.block_text(head).strip() == "Título en negrita"
    assert len(par["lines"]) > 3 and textedit.block_style(par)["align"] == 3
    base = [ln["spans"][0]["origin"][1] for ln in par["lines"]]
    ends = [ln["bbox"][2] for ln in par["lines"][:-1]]
    d.edit("e", lambda doc: textedit.replace_block(doc, doc[0], par, textedit.block_text(par)), [0])
    pg = d.page(0)
    np_ = textedit.block_at(pg, (200, 110))
    assert [round(ln["spans"][0]["origin"][1], 1) for ln in np_["lines"]] == [round(b, 1) for b in base]
    assert all(abs(a - b) < 1.5 for a, b in zip(ends, [ln["bbox"][2] for ln in np_["lines"][:-1]]))
    assert "Título en negrita" in pg.get_text()


def _par_doc(tmp_path, rotate=0, text_rotate=0):
    d0 = pymupdf.open()
    p = d0.new_page()
    tw = pymupdf.TextWriter(p.rect)
    f_reg, f_bold = pymupdf.Font("helv"), pymupdf.Font("hebo")
    # línea con estilos mixtos: «Normal **negrita** normal» en rojo/azul
    x = tw.append((72, 100), "Texto normal ", font=f_reg, fontsize=11)[1].x
    tw.write_text(p, color=(0, 0, 0))
    tw2 = pymupdf.TextWriter(p.rect)
    x = tw2.append((x, 100), "muy importante", font=f_bold, fontsize=11)[1].x
    tw2.write_text(p, color=(0.8, 0, 0))
    tw3 = pymupdf.TextWriter(p.rect)
    tw3.append((x, 100), " y final.", font=f_reg, fontsize=11)
    tw3.write_text(p, color=(0, 0, 0))
    p.insert_text((72, 140), "Debajo hay otro párrafo que no debe solaparse.", fontsize=11)
    if text_rotate:
        p.insert_text((300, 700), "Texto girado de prueba", fontsize=12, rotate=text_rotate)
    if rotate:
        p.set_rotation(rotate)
    f = tmp_path / "mixto.pdf"
    d0.save(f)
    return Document(str(f))


def _spans(page, y):
    b = textedit.block_at(page, (100, y))
    return [(s["text"], s["font"], s["color"]) for ln in b["lines"] for s in ln["spans"] if s["text"].strip()]


def test_edit_mixed_styles_preserved(tmp_path):
    d = _par_doc(tmp_path)
    b = textedit.block_at(d.page(0), (100, 97))
    runs = [(r["text"], r["span"]) for r in textedit.block_runs(b)]
    assert len(runs) == 3 and "Bold" in runs[1][1]["font"]
    # el usuario cambia una palabra de cada recorrido
    new = [(runs[0][0].replace("normal", "común"), runs[0][1]), (runs[1][0].replace("muy ", ""), runs[1][1]),
           (runs[2][0], runs[2][1])]
    d.edit("e", lambda doc: textedit.replace_block(doc, doc[0], b, new), [0])
    sp = _spans(d.page(0), 97)
    joined = "".join(t for t, _, _ in sp)
    assert joined.strip() == "Texto común importante y final."
    bold = [s for s in sp if "importante" in s[0]][0]
    assert "Bold" in bold[1] and bold[2] == 0xCC0000
    assert all("Bold" not in f for t, f, _ in sp if "común" in t or "final" in t)
    # quitar la negrita de un recorrido con styled_span
    b = textedit.block_at(d.page(0), (100, 97))
    runs = [(r["text"], textedit.styled_span(r["span"], False, False)) for r in textedit.block_runs(b)]
    d.edit("e2", lambda doc: textedit.replace_block(doc, doc[0], b, runs), [0])
    assert all("Bold" not in f for _, f, _ in _spans(d.page(0), 97))
    d.undo()
    d.undo()
    assert "muy importante" in d.page(0).get_text()


def test_edit_rotated_text_and_rotated_page(tmp_path):
    for rot, trot in ((0, 90), (90, 0), (270, 0)):
        d = _par_doc(tmp_path, rotate=rot, text_rotate=trot)
        page = d.page(0)
        if trot:
            ln = [l for b in textedit.text_blocks(page) for l in b["lines"] if "girado" in l["spans"][0]["text"]][0]
            pt = pymupdf.Rect(ln["bbox"]).bl + (2, -2)
        else:
            pt = (100, 97)
        b = textedit.block_at(page, pt)
        st = textedit.block_style(b)
        old = textedit.block_text(b)
        d.edit("e", lambda doc: textedit.replace_block(doc, doc[0], b, old.replace("de prueba", "editado")
                                                       .replace("normal", "editado")), [0])
        nb = textedit.block_at(d.page(0), pt)
        assert "editado" in textedit.block_text(nb), (rot, trot)
        nst = textedit.block_style(nb)
        assert all(abs(a - c) < .02 for a, c in zip(st["dir"], nst["dir"])), (rot, trot, st["dir"], nst["dir"])
        assert abs(nst["origin"].x - st["origin"].x) < .6 and abs(nst["origin"].y - st["origin"].y) < .6


def test_edit_grow_avoids_overlap(tmp_path):
    d = _par_doc(tmp_path)
    b = textedit.block_at(d.page(0), (100, 97))
    long = "Este texto mucho más largo ocupa varias líneas " * 4
    # bloque de una línea: puede crecer a lo ancho; con salto de línea explícito crece hacia abajo
    res = d.edit("e", lambda doc: textedit.replace_block(doc, doc[0], b, long + "\nsegunda línea"), [0])
    page = d.page(0)
    other = [l for bl in textedit.text_blocks(page) for l in bl["lines"] if "Debajo" in l["spans"][0]["text"]][0]
    mine = [l for bl in textedit.text_blocks(page) for l in bl["lines"] if "segunda" in l["spans"][0]["text"]]
    assert res.scale < 1 or res.overflow
    if not res.overflow:
        assert mine and mine[0]["bbox"][3] <= other["bbox"][1] + .5


def test_insert_after_undo_no_stale_resources(tmp_path):
    """Regresión: MuPDF cachea fuentes/imágenes/espacios de color por huella y el
    journal no revierte esas cachés; tras deshacer, una inserción idéntica
    reutilizaba un objeto eliminado (texto ilegible, imagen en blanco)."""
    d0 = pymupdf.open()
    for i in range(3):
        d0.new_page().insert_text((72, 100), f"Texto pagina {i} editable", fontsize=12)
    f = tmp_path / "c.pdf"
    d0.save(f)
    d = Document(str(f))

    def ed(n, s):
        b = textedit.block_at(d.page(n), (80, 96))
        d.edit("e", lambda doc: textedit.replace_block(doc, doc[n], b, s), [n])
    ed(0, "Cambio cero")
    d.undo()
    ed(1, "Cambio uno")
    assert d.page(1).get_text().strip() == "Cambio uno"
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 30, 30), 0)
    pix.set_rect(pix.irect, (200, 0, 0))
    png = pix.tobytes("png")
    d.edit("i", lambda doc: ops.insert_image(doc[0], R(50, 150, 150, 250), stream=png), [0])
    d.undo()
    d.edit("i2", lambda doc: ops.insert_image(doc[2], R(50, 150, 150, 250), stream=png), [2])
    assert d.page(2).get_pixmap(clip=R(60, 160, 70, 170)).pixel(2, 2) == (200, 0, 0)
    d.edit("s", lambda doc: ops.add_stamp(doc[0], R(200, 300, 300, 360), png), [0])
    d.undo()
    d.edit("s2", lambda doc: ops.add_stamp(doc[1], R(200, 300, 300, 360), png), [1])
    assert d.page(1).get_pixmap(clip=R(240, 320, 250, 330)).pixel(2, 2) == (200, 0, 0)
    # el historial sigue siendo coherente a través de las copias
    d.undo()
    assert not list(d.page(1).annots())
    d.redo()
    assert len(list(d.page(1).annots())) == 1
    out = tmp_path / "c2.pdf"
    d.write_to(str(out))
    with pymupdf.open(out) as r:
        assert r[1].get_text().strip().startswith("Cambio uno") and len(r[2].get_images()) == 1
