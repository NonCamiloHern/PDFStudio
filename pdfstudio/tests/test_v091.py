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
