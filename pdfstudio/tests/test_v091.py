"""Pruebas de regresión de 0.9.1: auditoría de la interfaz, edición, documentos extremos, estabilidad."""
import os
import sys
import traceback
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton

from pdfstudio.tests.test_gui import pump, qapp, wait_until, win  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def no_modals(monkeypatch):
    """Todos los diálogos modales devuelven «cancelar» y se registran."""
    from PySide6.QtGui import QColor
    from PySide6.QtPrintSupport import QPrintDialog
    from PySide6.QtWidgets import QColorDialog, QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox
    seen = []
    monkeypatch.setattr(QDialog, "exec", lambda self: seen.append(type(self).__name__) or 0)
    monkeypatch.setattr(QPrintDialog, "exec", lambda self: seen.append("print") or 0)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: seen.append("msg") or QMessageBox.No)
    for n in ("question", "information", "warning", "critical", "about"):
        monkeypatch.setattr(QMessageBox, n, lambda *a, n=n, **k: seen.append(n) or QMessageBox.No)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: ([], ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: "")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("", False))
    monkeypatch.setattr(QInputDialog, "getInt", lambda *a, **k: (1, False))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("", False))
    monkeypatch.setattr(QColorDialog, "getColor", lambda *a, **k: QColor())
    monkeypatch.setattr(QMenu, "exec", lambda self, *a, **k: None)
    return seen


def test_every_ribbon_button_action_and_menu_entry(win, sample, no_modals, monkeypatch):
    """Auditoría: cada botón de la cinta, atajo y entrada de menú se ejecuta sin excepción
    (antes «Dividir» fallaba: el atributo del divisor de paneles tapaba el método)."""
    from PySide6.QtWidgets import QMenu
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda t, v, tb: errors.append("".join(traceback.format_exception(t, v, tb))))
    dw = win.open_path(sample)
    pump(300)
    buttons = win.findChildren(QToolButton, "RibbonButton")
    assert len(buttons) > 80
    for b in buttons:
        try:
            b.click()
        except Exception:
            errors.append(b.text() + traceback.format_exc())
        pump(20)
        win.escape()
        if win.dw and win.dw.organizer_visible():
            win.dw.show_organizer(False)
        if win.reader.active:
            win.reader.stop()
        if win.autoscroll_btn.isChecked():
            win.autoscroll_btn.click()
        if getattr(win, "_present", None) is not None:
            win._present.close()
            win._present = None
        assert win.dw is dw, b.text()
    for sid, a in win.actions_by_id.items():
        if sid not in ("quit", "close-doc", "next-tab"):
            a.trigger()
            pump(10)
            if win.isFullScreen():
                win.toggle_fullscreen()
            if getattr(win, "_present", None) is not None:
                win._present.close()
                win._present = None
    for m in win.findChildren(QMenu):
        for a in m.actions():
            if a.text() and a.menu() is None and a.text() not in ("Salir", "Cerrar documento"):
                a.trigger()
                pump(10)
    assert not errors, errors[0][-1500:]
    assert "print" in no_modals and "PreferencesDialog" in no_modals and "OcrDialog" in no_modals
    # el atajo aparece en la descripción emergente y sigue a la personalización
    find = next(b for b in buttons if b.property("ident") == "find")
    assert find.toolTip().endswith("(Ctrl+F)")
    win.settings.setValue("shortcuts/find", "Ctrl+Alt+F")
    win.apply_shortcuts()
    assert "Ctrl+Alt+F" in find.toolTip()
    win.settings.remove("shortcuts/find")
    dw.document._saved_id = dw.document._hist[dw.document._pos - 1].id if dw.document._pos else None


def test_split_button_opens_split_dialog(win, sample, no_modals):
    dw = win.open_path(sample)
    pump(100)
    win.do("split")
    assert "QDialog" in no_modals or any("Split" in n for n in no_modals)
    assert dw.splitter.count() >= 2


# ------------------------------------------------ edición / historial / guardado
def _state(doc):
    """Huella del documento: páginas, rotaciones, texto y anotaciones."""
    return [(p.rotation, " ".join(p.get_text().split()), sorted((a.type[1], tuple(round(v) for v in a.rect))
                                                               for a in p.annots()))
            for p in doc]


def test_random_edit_undo_redo_save_stress(sample, tmp_path, monkeypatch):
    """300 operaciones aleatorias (semilla fija) mezclando anotaciones, edición de párrafos, reemplazo,
    páginas, redacción, deshacer y rehacer; en cada paso el historial reproduce estados idénticos y el
    archivo guardado se reabre igual."""
    import random
    import pdfstudio.core.document as dm
    from pdfstudio.core import ops, textedit
    monkeypatch.setattr(dm, "RECOVERY_DIR", tmp_path / "rec")
    rnd = random.Random(91)
    d = dm.Document(sample)
    states = [_state(d.doc)]

    def op_annot(doc):
        p = doc[rnd.randrange(len(doc))]
        x, y = rnd.uniform(50, 400), rnd.uniform(50, 700)
        k = rnd.choice(["rect", "ellipse", "line", "highlight", "note"])
        if k == "highlight":
            ops.add_text_markup(p, "highlight", [pymupdf.Rect(x, y, x + 80, y + 12)], (1, 1, 0))
        elif k == "note":
            ops.add_note(p, (x, y), "nota")
        else:
            ops.add_shape(p, k, (x, y), (x + 60, y + 40), (1, 0, 0))

    def op_edit(doc):
        p = doc[rnd.randrange(len(doc))]
        blocks = [b for b in textedit.text_blocks(p) if textedit.block_text(b).strip()]
        if blocks:
            b = rnd.choice(blocks)
            textedit.replace_block(doc, p, b, textedit.block_text(b) + f" e{rnd.randrange(99)}")

    def op_replace(doc):
        textedit.replace_text(doc, doc[rnd.randrange(len(doc))], "párrafo", rnd.choice(["texto", "párrafo nuevo"]))

    def op_rotate(doc):
        ops.rotate_pages(doc, [rnd.randrange(len(doc))], rnd.choice([90, -90, 180]))

    def op_redact(doc):
        p = doc[rnd.randrange(len(doc))]
        ops.mark_redaction(p, pymupdf.Rect(300, 600, 400, 640))
        ops.apply_redactions(doc, [p.number])

    edits = [op_annot, op_annot, op_edit, op_replace, op_rotate, op_redact]
    empty_ops = []
    for step in range(300):
        r = rnd.random()
        if r < .2 and d.can_undo():
            d.undo()
            states.pop()
        elif r < .3 and d.can_redo():
            d.redo()
            states.append(None)          # estado tras rehacer: se comprueba abajo
        elif r < .35:
            n = len(d.doc)
            if rnd.random() < .5 and n > 2:
                d.structural("Eliminar", lambda doc: ops.delete_pages(doc, [rnd.randrange(n)]))
            else:
                d.structural("En blanco", lambda doc: ops.insert_blank(doc, rnd.randrange(n + 1)))
            states.append(None)
        else:
            fn = rnd.choice(edits)
            last = d._hist[d._pos - 1] if d._pos else None
            d.edit(fn.__name__, fn, None)
            if (d._hist[d._pos - 1] if d._pos else None) is not last:   # las vacías no entran en el historial
                states.append(None)
            else:
                empty_ops.append(fn.__name__)
        cur = _state(d.doc)
        assert _state(pymupdf.open("pdf", d.doc.tobytes())) == cur, f"paso {step}: memoria ≠ serializado"
        if states[-1] is None:
            states[-1] = cur
        assert cur == states[-1], f"paso {step}"
        if step % 50 == 49:              # guardar (compacta) no debe alterar el historial en memoria
            out = tmp_path / f"s{step}.pdf"
            d.save(str(out))
            with pymupdf.open(out) as r2:
                assert _state(r2) == cur
    assert empty_ops                     # el caso que antes rompía el historial se ha ejercitado
    while d.can_undo():
        d.undo()
        states.pop()
        assert _state(d.doc) == states[-1]


def _big_protected(path, n=1200, pw="clave"):
    """n páginas con texto, una página escaneada (solo imagen), anotaciones y esquema; AES-256."""
    d = pymupdf.open()
    for i in range(n):
        p = d.new_page()
        p.insert_text((72, 72), f"Página {i + 1} capítulo {i // 100}", fontsize=14)
        if i % 250 == 0:
            p.add_highlight_annot(pymupdf.Rect(70, 58, 200, 76))
    src = pymupdf.open()
    sp = src.new_page()
    sp.insert_text((72, 120), "Documento escaneado de prueba", fontsize=22)
    pix = sp.get_pixmap(dpi=120, colorspace=pymupdf.csGRAY)
    scan = d.new_page(pno=5)
    scan.insert_image(scan.rect, stream=pix.tobytes("png"))
    d.set_toc([[1, f"Capítulo {c}", c * 100 + 1] for c in range(n // 100)])
    d.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=pw, owner_pw=pw + "-dueño",
           permissions=pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY)
    return n + 1


def test_big_protected_scanned_document(win, tmp_path, monkeypatch):
    """Más de 1000 páginas, cifrado AES-256 con permisos, página escaneada: abrir con contraseña,
    navegar, editar, operaciones de página, deshacer, guardar conservando el cifrado y OCR."""
    import time
    from PySide6.QtWidgets import QDialog
    from pdfstudio.core import ops, tools
    from pdfstudio.ui import dialogs
    f = tmp_path / "grande-cifrado.pdf"
    n = _big_protected(f)
    asked = []
    monkeypatch.setattr(dialogs.PasswordDialog, "exec",
                        lambda self: (asked.append(1), self.pw.setText("clave"), QDialog.Accepted)[2])
    t = time.time()
    dw = win.open_path(str(f))
    pump(100)
    assert dw is not None and asked and dw.document.encrypted and len(dw.document) == n
    assert time.time() - t < 5
    assert len(dw.document.doc.get_toc()) == 12
    dw.view.go_to(1100)
    pump(300)
    assert abs(dw.view.current - 1100) <= 1
    t = time.time()
    dw.run_edit("Nota", lambda d: ops.add_note(d[1100], (50, 50), "x"), [1100])
    dw.run_edit("Girar", lambda d: ops.rotate_pages(d, [1100], 90), structure=True)
    dw.document.structural("Eliminar", lambda d: ops.delete_pages(d, [1000]))
    assert len(dw.document) == n - 1 and time.time() - t < 10
    dw.undo()
    assert len(dw.document) == n
    pump(50)
    out = tmp_path / "guardado.pdf"
    win._write(dw, str(out))
    with pymupdf.open(out) as r:
        assert r.needs_pass and not r.authenticate("mala") and r.authenticate("clave")
        assert len(r) == n and r[1100].rotation == 90 and len(list(r[1100].annots())) == 1
        assert len(r.get_toc()) == 12
    # deshacer tras guardar sigue siendo coherente (guardar no altera el documento en memoria)
    dw.undo()
    assert dw.document.doc[1100].rotation == 0
    # OCR de la página escaneada (sin capa de texto) en una copia descifrada
    plain = tmp_path / "plano.pdf"
    with pymupdf.open(f) as d:
        d.authenticate("clave")
        assert not ops.page_has_text(d[5])
        d.select([5])
        d.save(plain)
    words = " ".join(w[4] for w in tools.ocr_pages(str(plain), dpi=150)[0]).lower()
    assert "escaneado" in words and "prueba" in words


def test_long_session_many_documents(win, sample, tmp_path, monkeypatch):
    """Sesión prolongada: 40 ciclos abriendo y cerrando varias pestañas con ediciones, extracción de texto,
    deshacer y guardado; no crecen descriptores, documentos vivos ni memoria de render."""
    import gc
    import shutil
    from PySide6.QtWidgets import QMessageBox
    from pdfstudio.core import ops
    from pdfstudio.core.document import Document
    from pdfstudio.ui import render
    from pdfstudio.ui.docview import DocumentWidget
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.Discard)
    files = []
    for k in range(4):
        files.append(tmp_path / f"d{k}.pdf")
        shutil.copy(sample, files[-1])

    def fds():
        return len(os.listdir("/proc/self/fd"))

    def live(cls):
        gc.collect()
        return sum(1 for o in gc.get_objects() if type(o) is cls)

    def cycle(c):
        for f in files:
            dw = win.open_path(str(f))
            pump(20)
            dw.view.go_to(c % len(dw.document))
            dw.run_edit("Nota", lambda d: ops.add_note(d[0], (40 + c, 40), "n"), [0])
            dw.document.words(1)
            if c % 3 == 0:
                dw.undo()
            if c % 5 == 0:
                win._write(dw, str(f))
            pump(10)
        while win.docs.count():
            assert win.close_tab(0)
        pump(30)

    for c in range(5):              # calentamiento: cachés de Qt y MuPDF
        cycle(c)
    def rss():
        return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")

    base_fd, base_docs, base_dw = fds(), live(Document), live(DocumentWidget)
    mem = []
    for c in range(5, 40):
        cycle(c)
        mem.append(rss())
    # sin fuga apreciable: la segunda mitad de la sesión apenas crece respecto a la primera
    assert mem[-1] - mem[len(mem) // 2] < 40 * 1024 * 1024, [m >> 20 for m in mem]
    QtWidgets = __import__("PySide6.QtWidgets", fromlist=["QApplication"])
    QtWidgets.QApplication.sendPostedEvents(None, 0)   # deleteLater pendientes
    pump(50)
    assert fds() <= base_fd + 2
    assert live(Document) <= base_docs and live(DocumentWidget) <= base_dw
    assert render.PAGE_POOL.used == 0
    for f in files:
        with pymupdf.open(f) as r:
            assert len(r) == 5


def test_xlsx_docx_export_fast_on_image_pages(tmp_path):
    """Exportar a Excel/Word una página con una foto grande y muchas líneas no extrae la imagen
    por cada línea (antes: segundos por página en documentos escaneados o ilustrados)."""
    import time
    from pdfstudio.core import convert
    d = pymupdf.open()
    p = d.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, 1600, 900, os.urandom(1600 * 900 * 3), False)
    for k in range(3):              # imágenes Flate: «dict» con imágenes las recodifica a PNG
        p.insert_image(pymupdf.Rect(0, k * 280, 595, k * 280 + 280), pixmap=pix)
    for i in range(45):
        p.insert_text((60, 60 + i * 16), f"Concepto {i}    {i * 3},50 €    {i}%", fontsize=10)
    t = time.time()
    convert.to_xlsx(d, str(tmp_path / "a.xlsx"))
    convert.to_docx(d, str(tmp_path / "a.docx"))
    assert time.time() - t < 3         # antes de 0.9.1: más de 12 s


def test_fit_width_mixed_orientation_and_inspector_wrap(win, tmp_path):
    """«Ajustar ancho» con páginas verticales y apaisadas deja la página actual entera a la vista
    (antes quedaba cortada a la derecha) y el inspector no desborda su ancho."""
    from pdfstudio.ui.inspector import InspectorPanel
    d = pymupdf.open()
    d.new_page(width=595, height=842).insert_text((72, 72), "Vertical", fontsize=12)
    d.new_page(width=842, height=595).insert_text((72, 72), "Apaisada", fontsize=12)
    f = tmp_path / "mixto.pdf"
    d.save(f)
    dw = win.open_path(str(f))
    dw.toggle_inspector(True)
    pump(150)
    v = dw.view
    assert v.fit == "width"
    for pno in (0, 1):
        v.go_to(pno)
        v.relayout(keep=True)
        pump(30)
        s = v.slots[pno]
        x = s.x - v.horizontalScrollBar().value() + v._xoff()
        assert x >= 0 and x + s.w <= v.viewport().width() + 1, (pno, x, s.w, v.viewport().width())
    ins = dw.findChild(InspectorPanel)
    assert ins.widget().minimumSizeHint().width() <= ins.viewport().width()


def test_cli_batch_creates_output_folder(sample, tmp_path):
    """«pdfstudio --batch OP --out CARPETA» con una carpeta que aún no existe (antes: ENOENT)."""
    from pdfstudio.tests.test_v09 import _run
    out = tmp_path / "nueva" / "salida"
    r = _run("--batch", "export:TXT", sample, "--out", str(out), "--headless")
    assert r.returncode == 0, r.stderr
    assert (out / "sample.txt").exists()


def test_settings_and_recents_isolated():
    """Las pruebas nunca escriben en la configuración ni en los recientes reales del usuario."""
    from pdfstudio.tests.conftest import _ISO as ISO
    from PySide6.QtCore import QSettings
    from pdfstudio import desktop
    from pdfstudio.core import document
    from pathlib import Path
    real = [str(Path.home() / d) for d in (".config", ".local/share", ".cache")]
    assert os.environ["XDG_CONFIG_HOME"].startswith(ISO)
    for f in (QSettings("PDFStudio", "PDFStudio").fileName(), str(desktop._data_home()), str(document.RECOVERY_DIR)):
        assert not any(f.startswith(r) for r in real), f


def test_dark_menu_icons_and_tab_returns_from_home(win, sample):
    """Iconos del menú principal con el color del tema; pulsar la pestaña activa desde Inicio vuelve al
    editor conservando página, zoom, desplazamiento y cambios pendientes."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction
    from pdfstudio.core import ops
    from pdfstudio.ui import theme
    win.dark = True
    win.apply_theme()
    acts = [a for a in win.menu_btn.menu().actions() if a.property("icon_name")]
    assert len(acts) >= 8
    for a in acts:
        img = a.icon().pixmap(48, 48).toImage()
        px = [img.pixelColor(x, y) for x in range(0, 48, 2) for y in range(0, 48, 2)]
        ink = [c for c in px if c.alpha() > 200]
        assert ink and max(c.lightness() for c in ink) > 180, a.text()     # trazo claro, no negro
    dw = win.open_path(sample)
    pump(100)
    dw.run_edit("n", lambda d: ops.add_note(d[2], (50, 50), "x"), [2])
    dw.view.set_zoom(1.7) if hasattr(dw.view, "set_zoom") else None
    dw.view.go_to(2)
    pump(50)
    state = (dw.view.current, dw.view.zoom, dw.view.verticalScrollBar().value(), dw.document.dirty)
    win.show_home()
    pump(20)
    bar = win.doc_tabs.tabBar() if hasattr(win.doc_tabs, "tabBar") else win.doc_tabs
    QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(win.doc_tabs.currentIndex()).center())
    pump(50)
    assert win.stack.currentWidget() is win.docs and win.dw is dw
    assert (dw.view.current, dw.view.zoom, dw.view.verticalScrollBar().value(), dw.document.dirty) == state
    assert state[3]
