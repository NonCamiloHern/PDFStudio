"""1.0.0: tema Tahoe Blue (contraste, cambio de tema, persistencia y compatibilidad)."""
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from pdfstudio.tests.test_gui import pump, qapp, win  # noqa: F401  (fixtures)
from pdfstudio.ui import dialogs, theme


def _lum(h):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    c = QColor(h)
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_tahoe_palette_and_contrast():
    t = theme.TAHOE
    assert (t["bg"], t["window"], t["surface"], t["accent"], t["text"]) == \
        ("#101C30", "#203753", "#1B304B", "#80B6FA", "#DBE8F9")
    for bg in ("bg", "window", "surface", "surface2"):
        assert _ratio(t["text"], t[bg]) >= 7, bg                       # WCAG AAA para el texto
    for bg in ("hover", "press", "selection"):
        assert _ratio(t["text"], t[bg]) >= 4.5, bg                     # estados de interacción (AA)
    for bg in ("bg", "window", "surface"):
        assert _ratio(t["muted"], t[bg]) >= 4.5, bg                    # AA para el texto secundario
        assert _ratio(t["accent"], t[bg]) >= 4.5, bg                   # enlaces y acentos
    assert _ratio(t["accent_text"], t["accent"]) >= 7                  # texto sobre botón principal
    assert set(theme.LIGHT) <= set(t) and set(theme.DARK) <= set(t)    # misma estructura


def test_theme_switch_and_stylesheet(qapp):  # noqa: F811
    theme.apply(qapp, "tahoe")
    qss = qapp.styleSheet()
    assert theme.current() == "tahoe" and theme.is_dark()
    assert "#203753" in qss and "qlineargradient" in qss and "blur" not in qss.lower()
    assert qapp.palette().window().color().name() == "#101c30"
    theme.apply(qapp, "light")
    assert theme.current() == "light" and "qlineargradient" not in qapp.styleSheet()
    theme.apply(qapp, True)                                            # API booleana anterior
    assert theme.current() == "dark"
    theme.apply(qapp, False)


def test_tahoe_persistence_and_legacy(win, monkeypatch):  # noqa: F811
    monkeypatch.setattr(dialogs.QDialog, "exec", lambda self: 1)
    dlg = dialogs.PreferencesDialog(win)
    assert [dlg.theme.itemData(i) for i in range(dlg.theme.count())] == ["system", "light", "dark", "tahoe"]
    dlg.theme.setCurrentIndex(dlg.theme.findData("tahoe"))
    dlg.save()
    win.apply_prefs()
    pump()
    assert win.settings.value("prefs/theme") == "tahoe" and theme.current() == "tahoe"
    assert QApplication.instance().palette().base().color().name() == "#1b304b"
    # al reabrir el diálogo se conserva la elección
    assert dialogs.PreferencesDialog(win).theme.currentData() == "tahoe"
    # el conmutador claro/oscuro sigue funcionando desde Tahoe
    win.toggle_theme()
    assert theme.current() == "light" and win.settings.value("prefs/theme") == "light"
    # preferencia de 0.8 (solo la clave «dark»)
    win.settings.remove("prefs/theme")
    win.settings.setValue("dark", True)
    win.apply_prefs()
    assert theme.current() == "dark"
    win.settings.setValue("prefs/theme", "light")
    win.apply_prefs()
