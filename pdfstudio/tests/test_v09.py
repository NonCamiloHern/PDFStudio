"""Pruebas de la versión 0.9: escritorio, CLI, preferencias, sesión, seguridad, paquetes."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from pdfstudio.tests.test_gui import pump, qapp, wait_until, win  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parents[2]


def _run(*args, env=None, **kw):
    e = dict(os.environ, PYTHONPATH=str(ROOT), QT_QPA_PLATFORM="offscreen", **(env or {}))
    return subprocess.run([sys.executable, "-m", "pdfstudio", *args], capture_output=True, text=True, env=e,
                          cwd=str(ROOT), timeout=120, **kw)


# ------------------------------------------------------------- escritorio
def test_recent_files_xbel_and_kde(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET
    from pdfstudio import desktop
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    # archivo existente de otra aplicación (formato GTK) que no debe perderse
    (tmp_path / "recently-used.xbel").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<xbel version="1.0" '
        'xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks" '
        'xmlns:mime="http://www.freedesktop.org/standards/shared-mime-info">'
        '<bookmark href="file:///otro/foto.png" added="2026-01-01T00:00:00Z" modified="2026-01-01T00:00:00Z" '
        'visited="2026-01-01T00:00:00Z"><info><metadata owner="http://freedesktop.org">'
        '<mime:mime-type type="image/png"/><bookmark:applications><bookmark:application name="Gwenview" '
        'exec="&apos;gwenview %u&apos;" modified="2026-01-01T00:00:00Z" count="1"/></bookmark:applications>'
        '</metadata></info></bookmark></xbel>')
    pdf = tmp_path / "informe con espacios ñ.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    desktop.add_recent(str(pdf))
    desktop.add_recent(str(pdf))
    root = ET.parse(tmp_path / "recently-used.xbel").getroot()
    hrefs = [b.get("href") for b in root.findall("bookmark")]
    assert "file:///otro/foto.png" in hrefs
    mine = [b for b in root.findall("bookmark") if "informe%20con%20espacios%20%C3%B1.pdf" in b.get("href")]
    assert len(mine) == 1
    ns = "{http://www.freedesktop.org/standards/desktop-bookmarks}"
    app = mine[0].find(f"info/metadata/{ns}applications/{ns}application")
    assert app.get("name") == "PDF Studio" and app.get("count") == "2" and app.get("exec") == "'pdfstudio %u'"
    assert oct((tmp_path / "recently-used.xbel").stat().st_mode & 0o777) == "0o600"
    kde = (tmp_path / "RecentDocuments" / (pdf.name + ".desktop")).read_text()
    assert "URL[$e]=file://" in kde and "Type=Link" in kde
    # archivo dañado: se reconstruye sin excepción
    (tmp_path / "recently-used.xbel").write_text("<xbel><bookmark")
    desktop.add_recent(str(pdf))
    assert len(ET.parse(tmp_path / "recently-used.xbel").getroot().findall("bookmark")) == 1


def test_packaging_metadata_valid():
    import shutil
    pk = ROOT / "packaging"
    app_id = "io.github.noncamilohern.PDFStudio"
    if shutil.which("desktop-file-validate"):
        r = subprocess.run(["desktop-file-validate", str(pk / f"{app_id}.desktop")], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
    if shutil.which("appstreamcli"):
        r = subprocess.run(["appstreamcli", "validate", "--no-net", "--format=yaml", str(pk / f"{app_id}.metainfo.xml")],
                           capture_output=True, text=True)
        assert " E:" not in r.stdout and "severity: error" not in r.stdout
    svg = (ROOT / "pdfstudio" / "data" / f"{app_id}.svg").read_text()
    assert svg.startswith("<svg") and 'viewBox="0 0 128 128"' in svg and "<script" not in svg
    menu = (pk / "servicemenus" / "pdfstudio-actions.desktop").read_text()
    from pdfstudio.core import tools
    for line in menu.splitlines():
        if line.startswith("Exec=pdfstudio --batch "):
            assert line.split()[2] in tools.BATCH_OPS


def test_cli_version_ops_and_headless_batch(sample, tmp_path):
    from pdfstudio import __version__
    r = _run("--version")
    assert r.returncode == 0 and __version__ in r.stdout
    r = _run("--list-ops")
    assert "compress" in r.stdout and "export:DOCX" in r.stdout
    r = _run("--batch", "nada", sample, "--headless")
    assert r.returncode == 2
    out = tmp_path / "salida"
    out.mkdir()
    r = _run("--batch", "export:TXT", sample, "--out", str(out), "--headless")
    assert r.returncode == 0, r.stderr
    assert (out / "sample.txt").exists() and "Página 1" in (out / "sample.txt").read_text()


def test_cli_batch_dialog_from_dolphin(sample, tmp_path):
    """El menú de Dolphin lanza «pdfstudio --batch OP archivos»: diálogo de progreso y salida."""
    env = {"XDG_CONFIG_HOME": str(tmp_path / "cfg"), "XDG_DATA_HOME": str(tmp_path / "data")}
    code = ("import sys;from PySide6.QtCore import QTimer;"
            "from pdfstudio.ui import dialogs;"
            "orig=dialogs.BatchRunDialog.exec;"
            "dialogs.BatchRunDialog.exec=lambda self:(QTimer.singleShot(100,lambda:None),"
            "[__import__('PySide6.QtTest',fromlist=['QTest']).QTest.qWait(50) for _ in range(200) "
            "if self.state=='running'],self.accept())[-1];"
            "from pdfstudio.app import main;sys.exit(main(['pdfstudio','--batch','compress',sys.argv[1]]))")
    e = dict(os.environ, PYTHONPATH=str(ROOT), QT_QPA_PLATFORM="offscreen", **env)
    r = subprocess.run([sys.executable, "-c", code, sample], capture_output=True, text=True, env=e, timeout=120)
    assert r.returncode == 0, r.stderr[-500:]
    assert (Path(sample).parent / "sample-comprimido.pdf").exists()


# ------------------------------------------- preferencias, atajos y sesión
def test_preferences_and_custom_shortcuts(win, monkeypatch):
    from PySide6.QtGui import QKeySequence
    import pdfstudio.ui.dialogs as dlg
    assert win.actions_by_id["save"].shortcut() == QKeySequence("Ctrl+S")

    def fake_exec(self):
        self.theme.setCurrentIndex(self.theme.findData("dark"))
        self.autosave.setValue(120)
        self.restore.setChecked(False)
        ed, _ = self.editors["save"]
        ed.setKeySequence(QKeySequence("Ctrl+Alt+G"))
        return 1
    monkeypatch.setattr(dlg.PreferencesDialog, "exec", fake_exec)
    win.preferences()
    assert win.dark and win._autosave.interval() == 120_000
    assert win.actions_by_id["save"].shortcut() == QKeySequence("Ctrl+Alt+G")
    assert win.settings.value("shortcuts/save") == "Ctrl+Alt+G"
    assert win.settings.value("shortcuts/open") is None          # sin cambios: no se guarda
    # los atajos funcionan con eventos de teclado reales
    called = []
    monkeypatch.setattr(win, "save", lambda *a: called.append(1))
    win.actions_by_id["save"].triggered.disconnect()
    win.actions_by_id["save"].triggered.connect(lambda: win.save())
    QTest.keyClick(win, Qt.Key_G, Qt.ControlModifier | Qt.AltModifier)
    assert called
    # conflicto detectado en el diálogo
    d = dlg.PreferencesDialog(win, win)
    d.editors["open"][0].setKeySequence(QKeySequence("Ctrl+Alt+G"))
    assert "Ctrl+Alt+G" in d.conflicts()
    d.reset_shortcuts()
    assert not d.conflicts()
    d.save()
    win.apply_prefs()
    assert win.actions_by_id["save"].shortcut() == QKeySequence("Ctrl+S")
    d.deleteLater()


def test_session_restore_and_geometry(qapp, sample, tmp_path, monkeypatch):
    import pdfstudio.core.document as dm
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(dm, "RECOVERY_DIR", tmp_path / "rec")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, str(tmp_path / "cfg"))
    from pdfstudio.ui.mainwindow import MainWindow
    other = tmp_path / "otro.pdf"
    d = pymupdf.open()
    for i in range(8):
        d.new_page()
    d.save(other)
    w = MainWindow()
    w.resize(900, 600)
    w.show()
    pump(50)
    a = w.open_path(sample)
    b = w.open_path(str(other))
    pump(200)
    b.view.set_zoom(1.5)
    b.view.go_to(5)
    pump(100)
    w.doc_tabs.setCurrentIndex(0)
    size = w.size()
    w.close()
    pump(50)
    docs = json.loads(w.settings.value("session/docs"))
    assert [Path(x["path"]).name for x in docs] == ["sample.pdf", "otro.pdf"] and docs[1]["page"] == 5
    w.deleteLater()
    # nueva ventana: restaura pestañas, página, zoom y pestaña activa
    w2 = MainWindow()
    w2.show()
    opened = w2.restore_session()
    pump(300)
    assert len(opened) == 2 and w2.dw is opened[0]
    assert opened[1].view.current == 5 and abs(opened[1].view.zoom - 1.5) < .01
    assert w2.size() == size                       # geometría restaurada (dentro de la pantalla)
    # preferencia desactivada o archivo borrado: no se restaura
    w2.settings.setValue("prefs/restore_session", False)
    assert w2.restore_session() == []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Discard)
    w2.close()
    w2.deleteLater()


# ------------------------------------------------------------- HiDPI
def test_hidpi_scale_2_renders_physical_pixels(sample, tmp_path):
    """Con escala 200 % (QT_SCALE_FACTOR=2) el visor pide páginas a zoom×2, las miniaturas tienen el
    doble de píxeles y los iconos incluyen versión 2×."""
    code = r'''
import sys, pymupdf
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
app = QApplication([])
from pdfstudio.ui.mainwindow import MainWindow
from pdfstudio.ui import icons
w = MainWindow(); w.resize(1000, 700); w.show(); QTest.qWait(50)
dw = w.open_path(sys.argv[1]); QTest.qWait(300)
dw.view.set_zoom(1.0); QTest.qWait(400)
keys = list(dw.rm.cache.d)
assert dw.view.devicePixelRatioF() == 2.0, dw.view.devicePixelRatioF()
assert any(abs(k[1] - 2.0) < 1e-3 for k in keys), keys
img = dw.rm.cache.get(next(k for k in keys if abs(k[1] - 2.0) < 1e-3))
assert img.width() > 1100
QTest.qWait(500)
th = [v for k, v in dw.rm.thumbs.d.items()]
assert th and max(t.width() for t in th) >= 2 * dw.thumbs.model_.width - 2, [t.width() for t in th]
sizes = icons.icon("save").availableSizes()
assert any(s.width() >= 96 for s in sizes), sizes
for i in range(w.docs.count()):
    d = w.docs.widget(i).document
    d._saved_id = d._hist[-1].id if d._hist else None
print("OK")
'''
    env = dict(os.environ, PYTHONPATH=str(ROOT), QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="2",
               XDG_CONFIG_HOME=str(tmp_path / "cfg"), XDG_DATA_HOME=str(tmp_path / "data"),
               XDG_CACHE_HOME=str(tmp_path / "cache"))
    r = subprocess.run([sys.executable, "-c", code, sample], capture_output=True, text=True, env=env, timeout=120)
    assert "OK" in r.stdout, r.stderr[-800:]


def test_geometry_offscreen_and_system_theme(win, monkeypatch):
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication
    from pdfstudio.ui import theme
    # geometría de un monitor que ya no existe (p. ej. externo desconectado)
    win.setGeometry(QRect(9000, 9000, 800, 600))
    win.settings.setValue("session/geometry", win.saveGeometry())
    win.move(0, 0)
    assert win.restore_geometry()
    scr = QApplication.primaryScreen().availableGeometry()
    assert scr.intersects(win.frameGeometry())
    # tema «según el sistema»
    win.settings.setValue("prefs/theme", "system")
    monkeypatch.setattr(theme, "system_is_dark", lambda: True)
    win.apply_prefs()
    assert win.dark and theme.is_dark()
    monkeypatch.setattr(theme, "system_is_dark", lambda: False)
    win.apply_prefs()
    assert not win.dark and not theme.is_dark()


# ------------------------------------------------------ rendimiento
def test_startup_lazy_tts_and_idle_cpu(win, sample):
    import time
    assert win.reader._tts is None and not win.reader._tts_ready     # TTS no se crea al arrancar
    win.open_path(sample)
    pump(1500)                                                        # render inicial y miniaturas
    c0 = time.process_time()
    pump(2000)
    assert time.process_time() - c0 < 0.1                             # sin temporizadores activos en reposo


# ------------------------------------------------------- seguridad
def _raw_pdf(objs, trailer_extra=""):
    """PDF mínimo a partir de objetos en texto (MuPDF repara la tabla xref si hace falta)."""
    out = b"%PDF-1.7\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + (o if isinstance(o, bytes) else o.encode()) + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R {trailer_extra}>>\nstartxref\n{x}\n%%EOF\n".encode()
    return out


def _malicious_corpus(folder: Path):
    import zlib
    page = "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] {extra} >>"
    files = {}
    files["truncado.pdf"] = _raw_pdf(["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                                      page.format(extra="")])[:150]
    files["basura.pdf"] = b"%PDF-1.4\n" + os.urandom(20000)
    files["vacio.pdf"] = b""
    # JavaScript al abrir, acción Launch y enlaces file:/javascript:
    files["acciones.pdf"] = _raw_pdf([
        "<< /Type /Catalog /Pages 2 0 R /OpenAction 4 0 R /Names << /JavaScript << /Names [(a) 4 0 R] >> >> >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        page.format(extra="/Annots [5 0 R 6 0 R 7 0 R] /AA << /O 4 0 R >>"),
        "<< /S /JavaScript /JS (app.launchURL('http://ejemplo.invalid'); this.exportDataObject({cName:'x'});) >>",
        "<< /Type /Annot /Subtype /Link /Rect [0 0 100 100] /A << /S /Launch /F (/usr/bin/xterm) >> >>",
        "<< /Type /Annot /Subtype /Link /Rect [100 0 200 100] /A << /S /URI /URI (file:///etc/passwd) >> >>",
        "<< /Type /Annot /Subtype /Link /Rect [200 0 300 100] /A << /S /URI /URI (javascript:alert(1)) >> >>"])
    # bomba de descompresión: imagen declarada de 60000×60000 (10,8 GB) en pocos KB
    z = zlib.compress(b"\0" * 3_000_000, 9)
    files["bomba-imagen.pdf"] = _raw_pdf([
        "<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        page.format(extra="/Resources << /XObject << /Im 5 0 R >> >> /Contents 4 0 R"),
        "<< /Length 30 >>\nstream\nq 612 0 0 792 0 0 cm /Im Do Q\nendstream",
        (f"<< /Type /XObject /Subtype /Image /Width 60000 /Height 60000 /ColorSpace /DeviceRGB "
         f"/BitsPerComponent 8 /Filter /FlateDecode /Length {len(z)} >>\nstream\n").encode() + z + b"\nendstream"])
    # árbol de páginas circular y /Count falso
    files["circular.pdf"] = _raw_pdf(["<< /Type /Catalog /Pages 2 0 R >>",
                                      "<< /Type /Pages /Kids [2 0 R 3 0 R] /Count 1000000000 >>", page.format(extra="")])
    # página gigantesca y anidamiento profundo de q/Q
    deep = ("q " * 5000 + "0 0 1 rg 0 0 10 10 re f " + "Q " * 5000)
    files["gigante.pdf"] = _raw_pdf([
        "<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 2000000 2000000] /UserUnit 75000 /Contents 4 0 R >>",
        f"<< /Length {len(deep)} >>\nstream\n{deep}\nendstream"])
    # objeto que se contiene a sí mismo y referencias a objetos inexistentes
    files["referencias.pdf"] = _raw_pdf(["<< /Type /Catalog /Pages 2 0 R /Outlines 4 0 R >>",
                                         "<< /Type /Pages /Kids [3 0 R 99 0 R] /Count 2 >>", page.format(extra=""),
                                         "<< /First 4 0 R /Last 4 0 R /Next 4 0 R /Title (bucle) >>"])
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return sorted(files)


PROBE = r'''
import json, resource, sys, time
resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))      # 3 GB: una bomba no puede agotar la RAM
from pdfstudio.core.document import Document
from pdfstudio.core import markdown, ops
res = {}
for path in sys.argv[1:]:
    t = time.time(); r = {"open": False}
    try:
        d = Document(path)
        r["open"] = True
        r["pages"] = len(d.doc)
        for p in range(min(len(d.doc), 3)):
            pg = d.doc[p]
            s = min(1.0, (24_000_000 / max(pg.rect.width * pg.rect.height, 1)) ** .5)
            pg.get_pixmap(matrix=__import__("pymupdf").Matrix(s, s))
            pg.get_text("words"); pg.get_links()
        markdown.to_markdown(d.doc) if len(d.doc) else None
        ops.read_toc(d.doc) if hasattr(ops, "read_toc") else d.doc.get_toc()
    except Exception as e:
        r["error"] = type(e).__name__
    r["secs"] = round(time.time() - t, 2)
    res[path.rsplit("/", 1)[-1]] = r
print("RES" + json.dumps(res))
'''


def test_malicious_pdfs_core(tmp_path):
    names = _malicious_corpus(tmp_path)
    r = subprocess.run([sys.executable, "-c", PROBE, *[str(tmp_path / n) for n in names]], capture_output=True,
                       text=True, timeout=180, env=dict(os.environ, PYTHONPATH=str(ROOT)))
    assert r.returncode == 0, r.stderr[-1500:]          # sin caída del intérprete (segfault, MemoryError)
    res = json.loads(r.stdout.split("RES", 1)[1])
    assert set(res) == set(names)
    assert all(v["secs"] < 30 for v in res.values()), res
    assert res["acciones.pdf"]["open"] and res["bomba-imagen.pdf"]["open"]
    assert not res["vacio.pdf"]["open"]


def test_malicious_links_and_open_in_gui(win, tmp_path, monkeypatch):
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QMessageBox
    from pdfstudio.ui.docview import safe_uri
    assert safe_uri("https://ejemplo.org/x") and safe_uri("mailto:a@b.c")
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "smb://srv/x", "/usr/bin/xterm", "https://", "data:text/html,x"):
        assert not safe_uri(bad), bad
    opened, shown = [], []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda u: opened.append(u))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: shown.append((self.text(), self.textFormat())) or QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    for n in _malicious_corpus(tmp_path):
        win.open_path(str(tmp_path / n))
        pump(150)
    dw = next(win.docs.widget(i) for i in range(win.docs.count())
              if win.docs.widget(i).document.name == "acciones.pdf")
    links = dw.document.page(0).get_links()
    for l in links:
        dw.follow_link(l)
    assert not opened                                    # ni Launch, ni file:, ni javascript:
    assert all(fmt == Qt.PlainText for _t, fmt in [s for s in shown if isinstance(s, tuple)])
    dw.follow_link({"kind": pymupdf.LINK_URI, "uri": "https://ejemplo.org/<b>x</b>"})
    assert len(opened) == 1
    assert win.isVisible()


def test_worker_job_not_in_argv_and_recovery_private(sample, tmp_path, monkeypatch):
    from pdfstudio.ui.tasks import Task
    seen = {}
    t = Task({"kind": "batch", "files": [sample], "op": "encrypt", "folder": str(tmp_path),
              "options": {"password": "secreto-123"}})
    t.finished.connect(lambda r: seen.setdefault("r", r))
    t.start()
    assert "secreto-123" not in " ".join(t.proc.arguments())
    wait_until(lambda: "r" in seen, 30000)
    out = next(tmp_path.glob("*.pdf"))
    assert pymupdf.open(out).needs_pass
    import pdfstudio.core.document as dm
    monkeypatch.setattr(dm, "RECOVERY_DIR", tmp_path / "rec")
    d = dm.Document(sample)
    d.edit("x", lambda doc: doc[0].insert_text((50, 50), "x"), [0])
    assert d.autosave()
    assert oct((tmp_path / "rec").stat().st_mode & 0o777) == "0o700"
    assert all(f.stat().st_mode & 0o077 == 0 for f in (tmp_path / "rec").iterdir())


def test_dependency_licenses_compatible():
    """Todas las dependencias (cierre transitivo) tienen licencias compatibles con AGPL-3.0."""
    import importlib.metadata as md
    import re
    ok = ("MIT", "BSD", "Apache", "PSF", "Python Software", "MPL-2.0", "LGPL", "GPL", "HPND", "CMU", "ISC",
          "AGPL", "Dual Licensed - GNU AFFERO")
    seen = {}

    def walk(n):
        k = n.lower().replace("_", "-")
        if k in seen:
            return
        try:
            d = md.distribution(n)
        except md.PackageNotFoundError:
            seen[k] = None
            return
        m = d.metadata
        lic = " ".join(filter(None, [m.get("License-Expression"), (m.get("License") or "")[:200]] +
                              [c for c in (m.get_all("Classifier") or []) if c.startswith("License")]))
        seen[k] = lic
        for r in d.requires or []:
            if "extra ==" not in r:
                walk(re.split(r"[ <>=!;\[(~]", r, maxsplit=1)[0])
    for r in ("PySide6", "PyMuPDF", "python-docx", "openpyxl", "python-pptx", "Pillow", "pyHanko"):
        walk(r)
    bad = {k: v for k, v in seen.items() if v is not None and not any(o in v for o in ok)}
    assert not bad, bad
    assert "AGPL" in (ROOT / "LICENSE").read_text()[:3000] or "AFFERO" in (ROOT / "LICENSE").read_text()[:3000]
