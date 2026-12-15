"""Pruebas de regresión de 0.9.1: auditoría de la interfaz, edición, documentos extremos, estabilidad."""
import os
import sys
import traceback
from pathlib import Path

import pymupdf
import pytest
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
