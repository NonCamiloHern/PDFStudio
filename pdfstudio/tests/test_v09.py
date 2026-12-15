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


# ------------------------------------------------- sellado de tiempo
def _ca_and_tsa(folder: Path):
    """CA raíz + certificado de TSA (EKU timeStamping crítico), en formatos cryptography y asn1crypto."""
    import datetime as dt
    from asn1crypto import keys as akeys, x509 as ax509
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    now = dt.datetime.now(dt.timezone.utc)

    def name(cn):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca = (x509.CertificateBuilder().subject_name(name("CA de prueba")).issuer_name(name("CA de prueba"))
          .public_key(ca_key.public_key()).serial_number(1).not_valid_before(now - dt.timedelta(days=1))
          .not_valid_after(now + dt.timedelta(days=30))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .sign(ca_key, hashes.SHA256()))
    tsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    tsa = (x509.CertificateBuilder().subject_name(name("TSA de prueba")).issuer_name(ca.subject)
           .public_key(tsa_key.public_key()).serial_number(2).not_valid_before(now - dt.timedelta(days=1))
           .not_valid_after(now + dt.timedelta(days=30))
           .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.TIME_STAMPING]), critical=True)
           .sign(ca_key, hashes.SHA256()))
    root_pem = folder / "ca.pem"
    root_pem.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    a_tsa = ax509.Certificate.load(tsa.public_bytes(serialization.Encoding.DER))
    a_ca = ax509.Certificate.load(ca.public_bytes(serialization.Encoding.DER))
    a_key = akeys.PrivateKeyInfo.load(tsa_key.private_bytes(serialization.Encoding.DER,
                                                            serialization.PrivateFormat.PKCS8,
                                                            serialization.NoEncryption()))
    return a_tsa, a_key, a_ca, str(root_pem)


@pytest.fixture
def tsa_server(tmp_path):
    """Servidor TSA RFC 3161 real por HTTP en 127.0.0.1 (respuestas firmadas por DummyTimeStamper)."""
    import asyncio
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from asn1crypto import tsp
    from pyhanko.sign.timestamps import DummyTimeStamper
    from pyhanko_certvalidator.registry import SimpleCertificateStore
    cert, key, ca, root_pem = _ca_and_tsa(tmp_path)
    stamper = DummyTimeStamper(tsa_cert=cert, tsa_key=key, certs_to_embed=SimpleCertificateStore.from_certs([ca]))
    hits = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            hits.append(self.headers.get("Content-Type"))
            req = tsp.TimeStampReq.load(body)
            resp = asyncio.run(stamper.async_request_tsa_response(req)).dump()
            self.send_response(200)
            self.send_header("Content-Type", "application/timestamp-reply")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"url": f"http://127.0.0.1:{srv.server_address[1]}/tsa", "root": root_pem, "hits": hits}
    srv.shutdown()


def _signed_sample(tmp_path, sample, **kw):
    from pdfstudio.core import sign
    p12 = str(tmp_path / "yo.p12")
    sign.create_self_signed(p12, "Ana Prueba", "pw")
    return p12, sign.sign_bytes(Path(sample).read_bytes(), p12, "pw", reason="Aprobado", **kw)


def test_sign_with_rfc3161_timestamp(tmp_path, sample, tsa_server):
    from pdfstudio.core import sign
    p12, data = _signed_sample(tmp_path, sample, tsa_url=tsa_server["url"])
    assert tsa_server["hits"] and set(tsa_server["hits"]) == {"application/timestamp-query"}
    res = sign.verify_bytes(data)
    assert len(res) == 1 and res[0]["ok"], res
    ts = res[0]["timestamp"]
    assert ts["intact"] and ts["valid"] and not ts["trusted"] and ts["tsa"] == "TSA de prueba"
    assert "sello de tiempo válido" in res[0]["summary"] and "TSA no verificada" in res[0]["summary"]
    res = sign.verify_bytes(data, trust=[tsa_server["root"]])      # CA de la TSA importada como de confianza
    assert res[0]["timestamp"]["trusted"] and "TSA de confianza" in res[0]["summary"]
    # sin sello: se indica que la fecha la declara el firmante
    _p, plain = _signed_sample(tmp_path, sample)
    r = sign.verify_bytes(plain)[0]
    assert "timestamp" not in r and "declara el firmante" in r["summary"] and r["cert_not_after"]
    # TSA inaccesible: error claro, sin archivo a medias
    with pytest.raises(Exception):
        sign.sign_bytes(Path(sample).read_bytes(), p12, "pw", tsa_url="http://127.0.0.1:9/tsa")
    with pytest.raises(ValueError):
        sign.make_timestamper("ftp://x")


def test_expired_or_unusable_certificate_rejected(tmp_path, sample):
    import datetime as dt
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import NoEncryption, pkcs12
    from cryptography.x509.oid import NameOID
    from pdfstudio.core import sign
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nm = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Caducado")])
    old = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)

    def p12(path, before, after, ku):
        b = (x509.CertificateBuilder().subject_name(nm).issuer_name(nm).public_key(key.public_key())
             .serial_number(7).not_valid_before(before).not_valid_after(after))
        if ku:
            b = b.add_extension(x509.KeyUsage(False, False, True, False, False, False, False, False, False), True)
        path.write_bytes(pkcs12.serialize_key_and_certificates(b"x", key, b.sign(key, hashes.SHA256()), None,
                                                               NoEncryption()))
        return str(path)
    exp = p12(tmp_path / "exp.p12", old, old + dt.timedelta(days=365), False)
    with pytest.raises(ValueError, match="caducó"):
        sign.sign_bytes(Path(sample).read_bytes(), exp, "")
    now = dt.datetime.now(dt.timezone.utc)
    enc = p12(tmp_path / "enc.p12", now - dt.timedelta(days=1), now + dt.timedelta(days=9), True)
    with pytest.raises(ValueError, match="no permite firmar"):
        sign.check_signing_certificate(enc, "")


def test_gui_sign_timestamp_in_worker_and_online_verify(win, sample, tmp_path, tsa_server, monkeypatch):
    import pdfstudio.ui.dialogs as dlgs
    from pdfstudio.core import sign
    from PySide6.QtWidgets import QDialog, QFileDialog
    p12 = str(tmp_path / "gui.p12")
    sign.create_self_signed(p12, "Luis GUI", "pw")
    dw = win.open_path(sample)
    pump(200)
    out = str(tmp_path / "firmado-ts.pdf")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (out, ""))
    d = dlgs.DigitalSignDialog(win.settings, [], dw)
    d.cert.setText(p12)
    d.pw.setText("pw")
    d.ts.setChecked(True)
    d.tsa.setText(tsa_server["url"])
    d.mode.setCurrentIndex(0)
    vals = d.values()
    d.accept()
    assert d.result() == QDialog.Accepted and win.settings.value("sign/tsa") == tsa_server["url"]
    opened = []
    dw.openRequested.connect(opened.append)
    task = dw.do_digital_sign(vals)
    assert "pw" not in " ".join(task.proc.arguments())
    wait_until(lambda: opened, 30000)
    r = sign.verify_file(out)[0]
    assert r["ok"] and r["timestamp"]["valid"]
    # validación en línea (proceso auxiliar); el informe escapa HTML del PDF
    win.settings.setValue("sign/online", True)
    reports = []
    monkeypatch.setattr(dlgs.SignatureReportDialog, "exec", lambda self: reports.append(self) or 0)
    w2 = win.open_path(out)
    pump(200)
    res = w2.verify_signatures()
    assert res and res[0]["online"] and res[0]["ok"]
    rep = dlgs.SignatureReportDialog([dict(res[0], signer="<img src=x>", reason="<b>x</b>")])
    from PySide6.QtWidgets import QLabel
    txt = " ".join(l.text() for l in rep.findChildren(QLabel))
    assert "&lt;img src=x&gt;" in txt and "<b>x</b>" not in txt


# ------------------------------------------- fidelidad Word / Excel
from pdfstudio.tests import fidelity as F  # noqa: E402

needs_lo = pytest.mark.skipif(not F.LO, reason="requiere LibreOffice")


@needs_lo
def test_word_roundtrip_fidelity(tmp_path):
    """Word → PDF (LibreOffice) → Word (PDF Studio) → PDF (LibreOffice): mismo texto, misma maqueta."""
    from pdfstudio.core import convert
    src = F.lo_convert(F.sample_docx(tmp_path / "orig.docx"), tmp_path)
    with pymupdf.open(src) as d:
        convert.export(d, "DOCX", str(tmp_path / "rt.docx"))
    m = F.metrics(src, F.lo_convert(tmp_path / "rt.docx", tmp_path))
    assert m["text"] == 1.0 and m["pages"][0] == m["pages"][1], m
    assert m["dx"] <= 1.5 and m["dy"] <= 1.5 and m["dy90"] <= 3, m      # posiciones (pt)
    assert m["fonts_b"] == m["fonts_a"], m                                # sin fuentes inventadas
    assert m["images"][0] == m["images"][1] and m["pixel"] < .02, m
    from docx import Document
    w = Document(tmp_path / "rt.docx")
    texts = {p.text: p for p in w.paragraphs}
    title = next(p for t, p in texts.items() if t.startswith("Informe anual"))
    assert title.alignment == 1 and title.runs[0].bold                   # centrado y negrita
    assert any(p.alignment == 2 for p in w.paragraphs if p.text.startswith("Madrid"))    # derecha
    assert any(p.alignment == 3 for p in w.paragraphs if "ingresos crecieron" in p.text)  # justificado
    assert any(r.font.superscript for p in w.paragraphs for r in p.runs if r.text == "2")
    assert any(r.font.color.rgb is not None and str(r.font.color.rgb) == "C00000"
               for p in w.paragraphs for r in p.runs)
    t = w.tables[0]
    assert [c.text for c in t.rows[0].cells] == ["Concepto", "2025", "2026"] and t.rows[0].cells[0].paragraphs[0].runs[0].bold
    assert sum(p.paragraph_format.page_break_before is True for p in w.paragraphs) == 1


@needs_lo
def test_excel_roundtrip_fidelity(tmp_path):
    """Excel → PDF (LibreOffice) → Excel (PDF Studio): mismas columnas, números reales con formato."""
    from openpyxl import load_workbook
    from pdfstudio.core import convert
    src = F.lo_convert(F.sample_xlsx(tmp_path / "hoja.xlsx"), tmp_path)
    with pymupdf.open(src) as d:
        convert.export(d, "XLSX", str(tmp_path / "rt.xlsx"))
    ws = load_workbook(tmp_path / "rt.xlsx").active
    rows = [r for r in ws.iter_rows(values_only=True)]
    assert rows[0] == ("Producto", "Unidades", "Precio", "Descuento", "Total")
    assert rows[1] == ("Lápices", 120, 0.5, 0.1, 54) and rows[4][4] == pytest.approx(271.32)
    assert all(c.font.b for c in ws[1])
    assert ws["C2"].number_format == '#,##0.00 "€"' and ws["D2"].number_format == "0%"
    assert all(ws.column_dimensions[c].width >= 8 for c in "ABCDE")
    # vuelta a PDF: el texto visible coincide con el original
    m = F.metrics(src, F.lo_convert(tmp_path / "rt.xlsx", tmp_path))
    assert m["text"] >= .97, m


def test_cell_value_parsing():
    from pdfstudio.core.convert import cell_value
    assert cell_value("1.234,56 €") == (1234.56, '#,##0.00 "€"')
    assert cell_value("$1,234.50") == (1234.5, '"$"#,##0.00')
    assert cell_value("12,5 %") == (0.125, "0.0%")
    assert cell_value("-3") == (-3, None)
    assert cell_value("1.200") == (1200, "#,##0")
    assert cell_value("2.75") == (2.75, None)
    assert cell_value("=SUMA(A1)") == ("'=SUMA(A1)", None)          # nunca fórmulas
    assert cell_value("@cmd") == ("@cmd", None)
    assert cell_value("Total 2026") == ("Total 2026", None)
    assert cell_value("") == (None, None)


def test_docx_layout_robust_on_varied_pdfs(tmp_path):
    """Maquetación Word sin errores con columnas, texto girado, página apaisada y listas numeradas."""
    from docx import Document
    from pdfstudio.core import convert
    d = pymupdf.open()
    p = d.new_page(width=842, height=595)
    p.insert_htmlbox(pymupdf.Rect(40, 40, 400, 560), "<h2>Columna 1</h2>" + "<p>texto de la primera columna. </p>" * 12)
    p.insert_htmlbox(pymupdf.Rect(440, 40, 800, 560), "<h2>Columna 2</h2><ol>" + "<li>elemento numerado</li>" * 5 + "</ol>")
    p.insert_text((820, 500), "Vertical", rotate=90)
    p2 = d.new_page()
    p2.insert_text((72, 72), "1.")
    p2.insert_text((90, 72), "Primer punto")
    p2.insert_text((72, 90), "2.")
    p2.insert_text((90, 90), "Segundo punto")
    out = tmp_path / "v.docx"
    convert.to_docx(d, str(out))
    w = Document(out)
    txt = "\n".join(p.text for p in w.paragraphs)
    assert "Columna 1" in txt and "Columna 2" in txt and "Vertical" in txt
    assert "1.\tPrimer punto" in txt and "2.\tSegundo punto" in txt
    assert abs(w.sections[0].page_width.pt - 842) < 1
    convert.to_docx(d, str(tmp_path / "f.docx"), mode="flow")         # modo flujo conservado
    assert "Columna 1" in "\n".join(p.text for p in Document(tmp_path / "f.docx").paragraphs)


# ------------------------------------------------------------ paquetes
@pytest.mark.skipif(not (__import__("shutil").which("rpmbuild") and __import__("shutil").which("unshare")),
                    reason="requiere rpmbuild y unshare")
def test_rpm_build_install_update_uninstall():
    """Construye dos versiones del RPM y las instala, actualiza y desinstala de verdad con rpm en una
    raíz privada; ejecuta el lanzador instalado con Python/PySide6 del sistema (packaging/rpm/verify.sh)."""
    b = subprocess.run([str(ROOT / "packaging/rpm/build.sh"), "1"], capture_output=True, text=True, timeout=300)
    assert b.returncode == 0, b.stdout + b.stderr
    b2 = subprocess.run([str(ROOT / "packaging/rpm/build.sh"), "2"], capture_output=True, text=True, timeout=300)
    assert b2.returncode == 0, b2.stdout + b2.stderr
    rpm1 = next(l for l in b.stdout.split() if l.endswith(".noarch.rpm"))
    rpm2 = next(l for l in b2.stdout.split() if l.endswith(".noarch.rpm"))
    r = subprocess.run([str(ROOT / "packaging/rpm/verify.sh"), rpm1, rpm2], capture_output=True, text=True, timeout=300)
    assert "VERIFICACION_RPM_COMPLETA" in r.stdout, (r.stdout + r.stderr)[-3000:]
    for line in ("preferencias y sesión conservadas tras actualizar", "desinstalado sin restos",
                 "interfaz con PySide6 del sistema", "firma y validación"):
        assert line in r.stdout


def test_flatpak_manifest_and_sandbox():
    """Manifiesto coherente (ruedas fijadas a las versiones probadas, sha256, permisos mínimos) y,
    si existe un directorio construido por packaging/flatpak/build-bundle.sh, la aplicación se
    ejecuta dentro del sandbox real del runtime KDE 6.10."""
    import importlib.metadata as md
    import shutil
    fp = ROOT / "packaging/flatpak"
    man = (fp / "io.github.noncamilohern.PDFStudio.yml").read_text()
    for key in ("id: io.github.noncamilohern.PDFStudio", "runtime: org.kde.Platform", "runtime-version: '6.10'",
                "base: io.qt.PySide.BaseApp", "command: pdfstudio", "--socket=wayland", "--socket=fallback-x11",
                "TESSDATA_PREFIX=/app/share/tessdata", "python3-deps.json"):
        assert key in man, key
    for bad in ("--filesystem=home", "--filesystem=host", "--talk-name=org.freedesktop.Flatpak", "--device=all"):
        assert bad not in man, bad                     # sin acceso global ni escape del sandbox
    deps = json.loads((fp / "python3-deps.json").read_text())
    assert deps["sources"] and all(len(s["sha256"]) == 64 and s["url"].startswith("https://files.pythonhosted.org/")
                                   for s in deps["sources"])
    files = {s["url"].rsplit("/", 1)[1] for s in deps["sources"]}
    for dist in ("pymupdf", "pyhanko", "python_docx", "openpyxl", "python_pptx"):
        v = md.version(dist.replace("_", "-"))
        assert any(f.lower().startswith(f"{dist}-{v}-") for f in files), (dist, v)
    last = ROOT / "build/flatpak/last-app"
    if shutil.which("flatpak") and last.exists() and Path(last.read_text().strip()).exists():
        r = subprocess.run(["flatpak", "build", last.read_text().strip(), "pdfstudio", "--version"],
                           capture_output=True, text=True, timeout=120)
        from pdfstudio import __version__
        assert r.stdout.strip().startswith("PDF Studio "), r.stderr[-500:]
        if r.stdout.strip() != f"PDF Studio {__version__}":
            pytest.skip(f"bundle Flatpak construido para otra versión: {r.stdout.strip()}")
