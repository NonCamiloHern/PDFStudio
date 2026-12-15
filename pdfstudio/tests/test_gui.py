"""Pruebas de interfaz con eventos reales de ratón/teclado (plataforma offscreen)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import QItemSelectionModel, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QToolButton

from pdfstudio.core import ops


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    import pdfstudio.core.document as dm
    import pdfstudio.ui.dialogs as dlg
    monkeypatch.setattr(dm, "RECOVERY_DIR", tmp_path / "rec")
    monkeypatch.setattr(dlg, "SIG_DIR", tmp_path / "sig")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))   # recientes del escritorio
    from PySide6.QtCore import QSettings
    QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, str(tmp_path / "cfg"))
    from pdfstudio.ui.mainwindow import MainWindow
    w = MainWindow()
    w.resize(1300, 900)
    w.show()
    QTest.qWait(50)
    yield w
    for i in range(w.docs.count()):
        w.docs.widget(i).document._saved_id = w.docs.widget(i).document._hist[-1].id if w.docs.widget(i).document._hist else None
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    w.close()
    w.deleteLater()
    QTest.qWait(20)


def pump(ms=60):
    QTest.qWait(ms)


def wait_until(cond, ms):
    import time
    end = time.time() + ms / 1000
    while not cond() and time.time() < end:
        QTest.qWait(20)
    return cond()


def vp(dw, pno, x, y):
    return dw.view.to_view(pno, pymupdf.Point(x, y)).toPoint()


def drag(widget, a, b, steps=6):
    QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, a)
    for i in range(1, steps + 1):
        QTest.mouseMove(widget, QPoint(a.x() + (b.x() - a.x()) * i // steps, a.y() + (b.y() - a.y()) * i // steps))
    QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, b)
    pump()


def types(dw, pno=0):
    p = dw.document.page(pno)
    return [a.type[1] for a in p.annots()]


def test_full_workflow(win, sample, tmp_path, monkeypatch):
    dw = win.open_path(sample)
    pump(200)
    v = dw.view
    vp_ = v.viewport()
    v.go_to(0)
    pump()
    # 1. Selección de texto y copia
    drag(vp_, vp(dw, 0, 75, 108), vp(dw, 0, 300, 108))
    assert v.sel_text and "Este" in v.selected_text()
    assert dw.copy_text() and "Este" in QApplication.clipboard().text()
    # 2. Resaltado arrastrando
    win.set_tool("highlight")
    drag(vp_, vp(dw, 0, 75, 108), vp(dw, 0, 250, 108))
    assert types(dw) == ["Highlight"]
    # 3. Dibujo libre
    win.set_tool("ink")
    drag(vp_, vp(dw, 0, 100, 600), vp(dw, 0, 200, 650))
    assert "Ink" in types(dw)
    # 4. Nota
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a, **k: ("Comentario de prueba", True))
    win.set_tool("note")
    QTest.mouseClick(vp_, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 400, 500))
    pump(100)
    assert "Text" in types(dw)
    assert v.tool == "select"   # herramienta de un uso vuelve a seleccionar
    # 5. Texto libre con editor integrado
    win.set_tool("text")
    QTest.mouseClick(vp_, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 100, 700))
    pump(100)
    ed = dw._editor
    assert ed is not None and ed.isVisible()
    QTest.keyClicks(ed, "Hola desde el editor")
    QTest.keyClick(ed, Qt.Key_Return, Qt.ControlModifier)
    pump(100)
    assert dw._editor is None
    p = dw.document.page(0)
    ft = [a for a in p.annots() if a.type[1] == "FreeText"]
    assert ft and ft[0].info["content"] == "Hola desde el editor"
    # 6. Mover una anotación (la nota) arrastrando
    win.set_tool("select")
    pg = dw.document.page(0)
    note = [a for a in pg.annots() if a.type[1] == "Text"][0]
    r0 = pymupdf.Rect(note.rect)
    c = r0.tl + (r0.br - r0.tl) * .5
    drag(vp_, vp(dw, 0, c.x, c.y), vp(dw, 0, c.x + 50, c.y + 30))
    pump(50)
    pg = dw.document.page(0)
    note = [a for a in pg.annots() if a.type[1] == "Text"][0]
    assert abs(pymupdf.Rect(note.rect).x0 - (r0.x0 + 50)) < 3
    # 7. Eliminar la selección con Supr
    assert v.sel_obj is not None
    QTest.keyClick(v, Qt.Key_Delete)
    pump()
    assert "Text" not in types(dw)
    # 8. Deshacer/rehacer
    win.undo()
    assert "Text" in types(dw)
    win.redo()
    assert "Text" not in types(dw)
    # 9. Guardar y reabrir
    out = tmp_path / "guardado.pdf"
    assert win._write(dw, str(out))
    assert not dw.document.dirty
    with pymupdf.open(out) as r:
        pg = r[0]
        assert sorted(a.type[1] for a in pg.annots()) == ["FreeText", "Highlight", "Ink"]


def test_inline_text_edit_and_undo_while_editing(win, sample):
    dw = win.open_path(sample)
    pump(200)
    v = dw.view
    win.set_tool("edit")
    QTest.mouseDClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 90, 66))
    pump(100)
    ed = dw._editor
    assert ed is not None and "título" in ed.toPlainText()
    # Ctrl+Z dentro del editor no debe deshacer el documento ni romper nada
    QTest.keyClick(ed, Qt.Key_Z, Qt.ControlModifier)
    win.undo()
    pump()
    ed.selectAll()
    ed.insertPlainText("Nuevo título")  # QTest.keyClicks solo admite ASCII
    QTest.keyClick(ed, Qt.Key_Return, Qt.ControlModifier)
    pump(150)
    assert dw._editor is None
    txt = dw.document.page(0).get_text()
    assert "Nuevo título" in txt and "Página 1 título" not in txt
    b = [b for b in dw.document.page(0).get_text("dict")["blocks"] if b.get("type") == 0
         and "Nuevo" in b["lines"][0]["spans"][0]["text"]][0]
    s = b["lines"][0]["spans"][0]
    assert abs(s["size"] - 18) < .1 and s["color"] > 0
    win.undo()
    assert "Página 1 título" in dw.document.page(0).get_text()
    # Clic fuera confirma el editor; cerrar la pestaña con un editor abierto no falla
    QTest.mouseDClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 90, 66))
    pump(100)
    assert dw._editor is not None
    QTest.mouseClick(v.viewport(), Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 300, 500))
    pump(100)
    assert dw._editor is None


def test_signature_place_move_resize(win, sample, tmp_path):
    from PySide6.QtGui import QImage, QColor
    img = QImage(300, 100, QImage.Format_ARGB32)
    img.fill(QColor(10, 30, 120, 255))
    path = tmp_path / "firma.png"
    img.save(str(path))
    dw = win.open_path(sample)
    pump(200)
    dw.signature_path = str(path)
    dw.view.set_zoom(1.0)
    dw.view.go_to(0, pymupdf.Rect(300, 600, 310, 610), center=True)
    pump()
    win.set_tool("signature")
    vpw = dw.view.viewport()
    QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 300, 600))
    pump(150)
    p = dw.document.page(0)
    st = [a for a in p.annots() if a.type[1] == "Stamp"]
    assert len(st) == 1
    r = pymupdf.Rect(st[0].rect)
    assert abs(r.width - 150) < 1 and abs(r.height - 50) < 1
    # mover
    drag(vpw, vp(dw, 0, r.x0 + 20, r.y0 + 20), vp(dw, 0, r.x0 + 120, r.y0 + 70))
    p = dw.document.page(0)
    r2 = pymupdf.Rect([a for a in p.annots() if a.type[1] == "Stamp"][0].rect)
    assert abs(r2.x0 - (r.x0 + 100)) < 2 and abs(r2.y0 - (r.y0 + 50)) < 2
    # redimensionar desde la esquina inferior derecha
    drag(vpw, vp(dw, 0, r2.x1, r2.y1), vp(dw, 0, r2.x1 + 30, r2.y1 + 10))
    p = dw.document.page(0)
    r3 = pymupdf.Rect([a for a in p.annots() if a.type[1] == "Stamp"][0].rect)
    assert abs(r3.width - (r2.width + 30)) < 2
    # la imagen sigue en el aspecto tras mover/redimensionar
    pix = dw.document.page(0).get_pixmap()
    cx, cy = int((r3.x0 + r3.x1) / 2), int((r3.y0 + r3.y1) / 2)
    px = pix.pixel(cx, cy)
    assert px[2] > px[0] + 50


def test_forms_fill(win, sample, monkeypatch):
    dw = win.open_path(sample)
    pump(200)
    vpw = dw.view.viewport()
    dw.view.set_zoom(1.0)
    dw.view.go_to(0, pymupdf.Rect(300, 700, 310, 710), center=True)
    pump()
    win.set_tool("field-text")
    drag(vpw, vp(dw, 0, 300, 700), vp(dw, 0, 480, 720))
    win.set_tool("field-check")
    QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 300, 740))
    pump(100)
    fields = ops.form_fields(dw.document.doc)
    assert len(fields) == 2
    win.set_tool("select")
    QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 350, 710))
    pump(100)
    ed = dw._editor
    assert ed is not None
    QTest.keyClicks(ed.w, "Ana")
    QTest.keyClick(ed.w, Qt.Key_Return)
    pump(100)
    QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 305, 745))
    pump(100)
    f = {x["type"]: x["value"] for x in ops.form_fields(dw.document.doc)}
    assert f["Text"] == "Ana" and f["CheckBox"] not in ("Off", False)


def test_organizer_reorder_and_page_ops(win, sample, monkeypatch):
    dw = win.open_path(sample)
    pump(200)
    win.do("organize")
    pump(100)
    assert dw.organizer_visible()
    m = dw.organizer.model_
    data = m.mimeData([m.index(4)])
    m.dropMimeData(data, Qt.MoveAction, 0, 0, m.index(-1))
    pump(50)
    assert "Página 5" in dw.document.page(0).get_text()
    dw.organizer.selectionModel().select(m.index(0), QItemSelectionModel.SelectionFlag.Select)
    dw.organizer.selectionModel().select(m.index(1), QItemSelectionModel.SelectionFlag.Select)
    win.do("rotate-right")
    assert dw.document.page(0).rotation == 90 and dw.document.page(1).rotation == 90
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    win.do("delete-pages")
    assert len(dw.document) == 3
    win.do("blank")
    assert len(dw.document) == 4
    for _ in range(4):
        win.undo()
    assert len(dw.document) == 5 and "Página 1" in dw.document.page(0).get_text()


def test_dirty_close_and_recovery(win, sample, tmp_path, monkeypatch):
    dw = win.open_path(sample)
    pump(200)
    dw.run_edit("n", lambda d: ops.add_note(d[0], (50, 50), "x"), [0])
    win.autosave()
    import pdfstudio.core.document as dm
    assert list((tmp_path / "rec").glob("*.pdf"))
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(1) or QMessageBox.Cancel)
    assert not win.close_tab(0)
    assert asked and win.docs.count() == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    assert win.close_tab(0)
    assert not list((tmp_path / "rec").glob("*.pdf"))


def test_large_document_fast(win, tmp_path):
    import time
    d = pymupdf.open()
    for i in range(1500):
        d.new_page().insert_text((72, 72), f"Página {i + 1}", fontsize=20)
    f = tmp_path / "grande.pdf"
    d.save(f)
    t = time.time()
    dw = win.open_path(str(f))
    pump(100)
    assert time.time() - t < 3
    dw.view.go_to(1200)
    pump(300)
    assert dw.view.current in (1199, 1200, 1201)
    assert dw.rm.cache.used < 400 * 1024 * 1024
    t = time.time()
    dw.run_edit("n", lambda dd: ops.add_note(dd[1200], (50, 50), "x"), [1200])
    dw.undo()
    assert time.time() - t < 1


def test_viewer_tools_misc(win, sample, tmp_path, monkeypatch):
    dw = win.open_path(sample)
    pump(200)
    v = dw.view
    vpw = v.viewport()
    v.set_zoom(1.0)
    v.go_to(0)
    pump()
    # Subrayar / tachar / flecha / rectángulo / área
    for tool in ("underline", "strike"):
        win.set_tool(tool)
        drag(vpw, vp(dw, 0, 75, 108), vp(dw, 0, 200, 108))
    win.set_tool("arrow")
    drag(vpw, vp(dw, 0, 100, 350), vp(dw, 0, 200, 380))
    win.set_tool("rect")
    drag(vpw, vp(dw, 0, 300, 350), vp(dw, 0, 380, 390))
    win.set_tool("area")
    drag(vpw, vp(dw, 0, 300, 320), vp(dw, 0, 380, 340))
    t = types(dw)
    assert {"Underline", "StrikeOut", "Line", "Square"} <= set(t) and t.count("Square") == 2
    # Sello predefinido
    dw.stamp_index = 4
    win.set_tool("stamp")
    QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 100, 420))
    pump(100)
    assert "Stamp" in types(dw)
    # Enlace interno a la página 3 y seguirlo
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("3", True))
    win.set_tool("link")
    drag(vpw, vp(dw, 0, 72, 55), vp(dw, 0, 200, 75))
    pump(100)
    links = dw.document.page(0).get_links()
    assert links and links[0]["page"] == 2
    win.set_tool("select")
    QTest.mouseClick(vpw, Qt.LeftButton, Qt.NoModifier, vp(dw, 0, 100, 65))
    pump(150)
    assert v.current == 2
    # Captura al portapapeles
    v.go_to(0)
    pump()
    win.set_tool("snapshot")
    drag(vpw, vp(dw, 0, 60, 50), vp(dw, 0, 300, 150))
    pump(100)
    img = QApplication.clipboard().image()
    assert not img.isNull() and img.width() > 300
    # Búsqueda
    dw.show_side(3)
    dw.search.focus("párrafo")
    dw.search.start()
    wait_until(lambda: not dw.search._timer.isActive(), 3000)
    assert len(dw.search.results) == 10
    dw.search.step(1)
    assert v.current_hit is not None
    # Presentación
    win.do("present")
    pump(200)
    pw = win._present
    assert pw.isVisible() and pw._img is not None
    QTest.keyClick(pw, Qt.Key_Right)
    assert pw.page == 1
    QTest.keyClick(pw, Qt.Key_Escape)
    pump()
    assert not pw.isVisible() and v.current == 1
    # Desplazamiento automático
    v.go_to(0)
    pump()
    y0 = v.verticalScrollBar().value()
    v.toggle_autoscroll(True)
    pump(300)
    v.toggle_autoscroll(False)
    assert v.verticalScrollBar().value() > y0
    # Doble página y modo no continuo
    v.set_spread(True)
    pump()
    assert v.slots[0].y == v.slots[1].y
    v.set_continuous(False)
    v.go_to(3)
    pump()
    assert v.current == 3 and v.slots[0] is None


def test_print_to_pdf(win, sample, tmp_path):
    from PySide6.QtPrintSupport import QPrinter
    dw = win.open_path(sample)
    pump(100)
    out = tmp_path / "impreso.pdf"
    pr = QPrinter(QPrinter.HighResolution)
    pr.setOutputFormat(QPrinter.PdfFormat)
    pr.setOutputFileName(str(out))
    pr.setResolution(150)
    assert win.render_to_printer(pr, dw, [0, 1, 2])
    with pymupdf.open(out) as d:
        assert len(d) == 3


def test_multiple_docs_and_async_export(win, sample, tmp_path):
    d2 = tmp_path / "otro.pdf"
    with pymupdf.open() as o:
        o.new_page().insert_text((50, 50), "Segundo")
        o.save(d2)
    a = win.open_path(sample)
    b = win.open_path(str(d2))
    pump(100)
    assert win.doc_tabs.count() == 2 and win.dw is b
    win.doc_tabs.setCurrentIndex(0)
    pump()
    assert win.dw is a
    assert win.open_path(sample) is a and win.doc_tabs.count() == 2   # no duplica
    done = []
    out = str(tmp_path / "exportado.docx")
    win._run_task({"kind": "op", "op": "export:DOCX", "src": sample, "out": out, "options": {}}, "Exportar",
                  lambda r: done.append(r))
    wait_until(lambda: bool(done), 20000)
    assert done and os.path.exists(out)
    win.close_tab(1)
    assert win.doc_tabs.count() == 1


def test_cross_page_selection(win, sample):
    dw = win.open_path(sample)
    pump(200)
    v = dw.view
    vpw = v.viewport()
    v.set_zoom(0.35)
    v.go_to(1)
    pump(150)
    # de «párrafo» (página 2) a «título» (página 3), y en sentido inverso
    a, b = vp(dw, 1, 160, 108), vp(dw, 2, 168, 66)
    assert vpw.rect().contains(a) and vpw.rect().contains(b)
    win.set_tool("select")
    drag(vpw, a, b, steps=10)
    assert sorted(v.sel_text) == [1, 2]
    t = v.selected_text()
    assert "original." in t and "Página 3" in t and "Página 2" not in t
    drag(vpw, b, a, steps=10)
    assert sorted(v.sel_text) == [1, 2] and v.selected_text() == t
    # desde la página 1 hasta la 3: la página intermedia entera
    v.set_zoom(0.25)
    v.go_to(0)
    pump(150)
    a0 = vp(dw, 0, 80, 66)
    b2 = vp(dw, 2, 300, 66)
    if vpw.rect().contains(b2):
        drag(vpw, a0, b2, steps=12)
        assert sorted(v.sel_text) == [0, 1, 2]
        assert len(v.sel_text[1]) == len(dw.document.words(1))
    # resaltar la selección multipágina: una sola operación deshacible
    v.sel_text = v._range_selection(1, 5, 2, 2)
    assert dw.markup_selection("highlight")
    assert "Highlight" in types(dw, 1) and "Highlight" in types(dw, 2)
    win.undo()
    pump()
    assert "Highlight" not in types(dw, 1) and "Highlight" not in types(dw, 2)
    # con la herramienta Resaltar arrastrando entre páginas
    v.set_zoom(0.35)
    v.go_to(1)
    pump(150)
    win.set_tool("highlight")
    drag(vpw, vp(dw, 1, 160, 108), vp(dw, 2, 168, 66), steps=10)
    pump(100)
    assert "Highlight" in types(dw, 1) and "Highlight" in types(dw, 2)
    win.undo()
    pump()
    assert not types(dw, 1) and not types(dw, 2)


def test_inline_editor_mixed_styles_and_rotation(win, tmp_path):
    from PySide6.QtGui import QTextCursor
    from pdfstudio.core import textedit
    src = tmp_path / "mixto.pdf"
    d = pymupdf.open()
    p = d.new_page()
    x = p.insert_text((72, 100), "Inicio ", fontsize=12) and 72 + pymupdf.get_text_length("Inicio ", "helv", 12)
    p.insert_text((x, 100), "clave", fontsize=12, fontname="hebo", color=(0, 0, .8))
    p.insert_text((x + pymupdf.get_text_length("clave", "hebo", 12), 100), " del texto.", fontsize=12)
    q = d.new_page()
    q.insert_text((72, 100), "Página girada editable", fontsize=12)
    q.set_rotation(90)
    d.save(src)
    dw = win.open_path(str(src))
    pump(200)
    v = dw.view
    v.set_zoom(1.0)
    v.go_to(0)
    pump()
    dw.edit_text_at(0, pymupdf.Point(80, 96))
    pump()
    ed = dw._editor
    assert ed is not None and len(ed.runs()) == 3
    # «Inicio» en negrita con Ctrl+B y texto nuevo al final
    c = ed.textCursor()
    c.setPosition(0)
    c.setPosition(6, QTextCursor.KeepAnchor)
    ed.setTextCursor(c)
    QTest.keyClick(ed, Qt.Key_B, Qt.ControlModifier)
    c.movePosition(QTextCursor.End)
    ed.setTextCursor(c)
    ed.insertPlainText(" Añadido")
    ed.finish(True)
    pump(150)
    page = dw.document.page(0)
    b = textedit.block_at(page, (80, 96))
    spans = [s for ln in b["lines"] for s in ln["spans"] if s["text"].strip()]
    text = "".join(s["text"] for ln in b["lines"] for s in ln["spans"])
    assert "Inicio clave del texto. Añadido" in text
    bold = {s["text"].strip(): textedit.font_style(s["font"], s["flags"])[0] for s in spans}
    assert any(k.startswith("Inicio") and v_ for k, v_ in bold.items())
    assert any("clave" in s["text"] and s["color"] == 0x0000CC for s in spans)
    win.undo()
    pump()
    assert "Añadido" not in dw.document.page(0).get_text()
    # página girada 90°: ya no se rechaza
    v.go_to(1)
    pump()
    page = dw.document.page(1)
    ln = textedit.text_blocks(page)[0]["lines"][0]
    dw.edit_text_at(1, pymupdf.Rect(ln["bbox"]).tl + (3, 3))
    pump()
    ed = dw._editor
    assert ed is not None
    ed.selectAll()
    ed.insertPlainText("Página girada editada")
    ed.finish(True)
    pump(150)
    assert "Página girada editada" in dw.document.page(1).get_text()
    assert dw.document.page(1).rotation == 90


def test_redesigned_home_and_bars(win, sample, monkeypatch):
    """Inicio rediseñado (tarjetas, lista/cuadrícula, todas las herramientas) y barras compactas."""
    from pdfstudio.ui.home import QUICK
    h = win.home
    win.settings.setValue("recent", [sample])
    win.show_home()
    assert h.table.topLevelItemCount() == 1 and h.recent.count() == 1
    assert h.recent_stack.currentIndex() == 0
    h.view_grid.click()
    assert h.recent_stack.currentIndex() == 1 and h.view_grid.isChecked() and not h.view_list.isChecked()
    h.view_list.click()
    assert h.recent_stack.currentIndex() == 0
    h.nav.setCurrentRow(1)
    assert h.views.currentIndex() == 1
    h.nav.setCurrentRow(0)
    assert len(h.cards) == len(QUICK)
    got = []
    h.toolRequested.disconnect()
    h.toolRequested.connect(got.append)
    QTest.mouseClick(h.cards[2], Qt.LeftButton)
    pump(50)
    assert got == [QUICK[2][0]]
    # Toda tarjeta rápida tiene acción en home_tool (ningún botón sin acción)
    from PySide6.QtWidgets import QFileDialog
    calls = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (calls.append(1), ("", ""))[1])
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: (calls.append(1), ([], ""))[1])
    for name in ("Editar PDF", "Firmar PDF"):
        win.home_tool(name)
    assert len(calls) == 2
    # Editor: deslizador de zoom y compactación de la cinta
    dw = win.open_path(sample)
    pump(200)
    win.zoom_slider.setValue(150)
    assert abs(dw.view.zoom - 1.5) < .01
    win._update_state()
    assert win.zoom_slider.value() == 150 and "cm" in win.page_size.text()
    win.categories.setCurrentIndex(1)
    win.resize(700, 600)
    pump(100)
    win._compact_ribbon()
    styles = {b.toolButtonStyle() for b in win.tool_stack.currentWidget().findChildren(QToolButton)}
    assert styles == {Qt.ToolButtonIconOnly}
    win.resize(1900, 900)
    pump(100)
    win._compact_ribbon()
    win.categories.setCurrentIndex(0)
    pump(50)
    win._compact_ribbon()
    styles = {b.toolButtonStyle() for b in win.tool_stack.currentWidget().findChildren(QToolButton)}
    assert styles == {Qt.ToolButtonTextBesideIcon}
