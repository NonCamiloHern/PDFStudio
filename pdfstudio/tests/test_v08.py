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
