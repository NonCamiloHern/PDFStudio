"""Ventana principal: barra superior (pestañas de documentos), cinta de
herramientas centrada por categorías, área de documento y barra inferior."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pymupdf
from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QProcess, QLocale
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence, QPainter, QImage, QIntValidator
from PySide6.QtWidgets import (QSizePolicy, QApplication, QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QSlider, QStackedWidget, QTabBar, QToolButton, QVBoxLayout, QWidget, QFrame)

from .. import APP_NAME, __version__
from ..core import convert, ops, tools, tts
from ..core.document import Document, DocumentError
from . import dialogs, icons, speech, theme
from .docview import DocumentWidget
from .home import HomePage
from .render import pix_to_qimage
from .tasks import Task

STYLE_TOOLS = {"highlight", "underline", "strike", "squiggly", "area", "ink", "line", "arrow", "rect", "oval",
               "text", "note"}


def ribbon_spec():
    """(categoría, [(id, etiqueta, icono, tipo)]) — tipo: 'tool' (modo), 'act' (acción), '|' separador."""
    T, A = "tool", "act"
    return [
        ("Inicio", [("hand", "Mano", "hand", T), ("select", "Seleccionar", "select", T),
                    ("snapshot", "Captura", "snapshot", T), "|",
                    ("highlight", "Resaltar", "highlight", T), ("note", "Nota", "note", T),
                    ("text", "Texto", "text", T), ("edit", "Editar", "edit-text", T), "|",
                    ("signature", "Firmar", "signature", T), ("image", "Imagen", "image", T), "|",
                    ("organize", "Páginas", "pages", A), ("rotate-right", "Girar", "rotate-right", A), "|",
                    ("find", "Buscar", "search", A), ("print", "Imprimir", "print", A), "|",
                    ("inspector", "Propiedades", "inspector", A)]),
        ("Comentar", [("highlight", "Resaltar", "highlight", T), ("underline", "Subrayar", "underline", T),
                      ("strike", "Tachar", "strike", T), ("squiggly", "Ondulado", "squiggly", T),
                      ("area", "Área", "area", T), "|",
                      ("ink", "Dibujar", "ink", T), ("line", "Línea", "line", T), ("arrow", "Flecha", "arrow", T),
                      ("rect", "Rectángulo", "rect", T), ("oval", "Óvalo", "oval", T), "|",
                      ("note", "Nota", "note", T), ("text", "Texto", "textbox", T), ("stamp", "Sello", "stamp", T),
                      "|", ("annots-panel", "Lista", "annots", A), ("toggle-annots", "Ocultar", "eye-off", A)]),
        ("Editar", [("edit", "Editar texto/imagen", "edit-text", T), ("text", "Añadir texto", "text", T),
                    ("image", "Imagen", "image", T), ("link", "Enlace", "link", T), "|",
                    ("watermark", "Marca de agua", "watermark", A), ("header", "Encabezado", "header", A),
                    ("footer", "Pie", "footer", A), ("number", "Numerar", "number", A), "|",
                    ("replace", "Reemplazar", "edit-text", A), ("crop", "Recortar", "crop", T),
                    ("bookmark-add", "Marcador", "bookmark", A), "|", ("inspector", "Propiedades", "inspector", A)]),
        ("Formularios", [("select", "Rellenar", "select", T), ("form-edit", "Editar campos", "form", T), "|",
                         ("field-text", "Texto", "field-text", T), ("field-check", "Casilla", "checkbox", T),
                         ("field-radio", "Opción", "radio", T), ("field-combo", "Desplegable", "combo", T),
                         ("field-list", "Lista", "listbox", T), ("field-sign", "Campo firma", "signature", T), "|",
                         ("check", "Visto", "check", T), ("cross", "Cruz", "cross", T), ("dot", "Punto", "dot", T),
                         ("square", "Cuadro", "rect", T),
                         ("signature", "Firmar", "signature", T), ("signatures", "Mis firmas", "properties", A), "|",
                         ("toggle-fields", "Resaltar campos", "eye", A)]),
        ("Páginas", [("organize", "Organizar", "pages", A), ("blank", "En blanco", "blank-page", A),
                     ("insert-file", "Insertar", "insert", A), ("duplicate", "Duplicar", "duplicate", A),
                     ("extract", "Extraer", "extract", A), ("delete-pages", "Eliminar", "delete", A), "|",
                     ("rotate-left", "Girar izq.", "rotate-left", A), ("rotate-right", "Girar der.", "rotate-right", A),
                     ("crop-margins", "Márgenes", "crop", A), ("crop", "Recortar área", "crop", T), "|",
                     ("split", "Dividir", "split", A), ("merge", "Unir", "merge", A)]),
        ("Convertir", [("export:DOCX", "Word", "word", A), ("export:XLSX", "Excel", "excel", A),
                       ("export:PPTX", "PowerPoint", "ppt", A), ("export:PNG", "PNG", "img-file", A),
                       ("export:JPEG", "JPEG", "img-file", A), ("export:TXT", "Texto", "txt", A),
                       ("export:RTF", "RTF", "txt", A), ("export:HTML", "HTML", "html", A),
                       ("export:XML", "XML", "xml", A), ("export:MD", "Markdown", "md", A), "|",
                       ("to-pdf", "Archivo a PDF", "to-pdf", A)]),
        ("Proteger", [("encrypt", "Contraseña", "lock", A), ("decrypt", "Quitar contraseña", "unlock", A), "|",
                      ("redact", "Redactar área", "redact", T), ("redact-text", "Redactar texto", "text-select", T),
                      ("apply-redact", "Aplicar redacción", "shield", A), "|",
                      ("digital-sign", "Firma digital", "certificate", A), ("verify-sign", "Validar firmas", "verified", A),
                      "|",
                      ("scrub", "Borrar metadatos", "metadata", A), ("flatten", "Aplanar", "flatten", A)]),
        ("Herramientas", [("ocr", "OCR", "ocr", A), ("ocr-region", "OCR de área", "ocr-area", T),
                          ("compress", "Comprimir", "compress", A),
                          ("batch", "Lotes", "batch", A), ("compare", "Comparar", "compare", A), "|", ("speak", "Leer en voz alta", "speak", A),
                          ("autoscroll", "Desplazamiento", "autoscroll", A),
                          ("present", "Presentación", "present", A), "|",
                          ("properties", "Propiedades", "info", A)]),
    ]


class PresentationWindow(QWidget):
    def __init__(self, dw, start):
        super().__init__(None, Qt.Window)
        self.dw, self.page = dw, start
        self.setWindowTitle("Presentación")
        self.setStyleSheet("background: black;")
        self.setCursor(Qt.BlankCursor)
        self._img = None
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.timeout.connect(lambda: self.setCursor(Qt.BlankCursor))
        self.setMouseTracking(True)

    def _render(self):
        doc = self.dw.document
        page = doc.page(self.page)
        dpr = self.devicePixelRatioF()
        s = min(self.width() / page.rect.width, self.height() / page.rect.height) * dpr
        self._img = pix_to_qimage(page.get_pixmap(matrix=pymupdf.Matrix(s, s), alpha=False))
        self._img.setDevicePixelRatio(dpr)
        self.update()

    def showEvent(self, e):
        QTimer.singleShot(50, self._render)

    def resizeEvent(self, e):
        self._render()

    def paintEvent(self, e):
        q = QPainter(self)
        q.fillRect(self.rect(), Qt.black)
        if self._img is not None:
            w, h = self._img.width() / self._img.devicePixelRatio(), self._img.height() / self._img.devicePixelRatio()
            q.drawImage(int((self.width() - w) / 2), int((self.height() - h) / 2), self._img)

    def go(self, d):
        n = max(0, min(self.page + d, len(self.dw.document) - 1))
        if n != self.page:
            self.page = n
            self._render()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Escape, Qt.Key_F5):
            self.close()
        elif k in (Qt.Key_Right, Qt.Key_Down, Qt.Key_Space, Qt.Key_PageDown, Qt.Key_Return):
            self.go(1)
        elif k in (Qt.Key_Left, Qt.Key_Up, Qt.Key_PageUp, Qt.Key_Backspace):
            self.go(-1)
        elif k == Qt.Key_Home:
            self.go(-10 ** 9)
        elif k == Qt.Key_End:
            self.go(10 ** 9)

    def mousePressEvent(self, e):
        self.go(-1 if e.button() == Qt.RightButton else 1)

    def mouseMoveEvent(self, e):
        self.setCursor(Qt.ArrowCursor)
        self._hide.start(1500)

    def wheelEvent(self, e):
        self.go(-1 if e.angleDelta().y() > 0 else 1)

    def closeEvent(self, e):
        self.dw.view.go_to(self.page)
        super().closeEvent(e)


class Reader:
    """Lectura en voz alta: voz neuronal local (ui.speech, Kokoro/Piper) si está instalada; si no,
    alternativa de emergencia QTextToSpeech (speech-dispatcher) o spd-say/espeak-ng."""

    def __init__(self, win):
        self.win = win
        self._tts = None
        self._tts_ready = False      # el motor se crea al usarlo por primera vez (arranque más rápido)
        self.proc = None
        self.active = False
        self.page = 0
        self.neural = None
        self.selection = None
        self.paused = False

    @property
    def tts(self):
        if not self._tts_ready:
            self._tts_ready = True
            try:
                from PySide6.QtTextToSpeech import QTextToSpeech
                engines = QTextToSpeech.availableEngines()
                eng = "speechd" if "speechd" in engines else (engines[0] if engines and engines[0] != "mock" else None)
                if eng:
                    self._tts = QTextToSpeech(eng, self.win)
                    es = [loc for loc in self._tts.availableLocales() if loc.language() == QLocale.Spanish]
                    if es:
                        es.sort(key=lambda loc: loc.territory() != QLocale.Spain)   # es_ES primero
                        self._tts.setLocale(es[0])
                    self._tts.stateChanged.connect(self._state)
            except Exception:
                self._tts = None
        return self._tts

    @tts.setter
    def tts(self, value):
        self._tts, self._tts_ready = value, True

    @staticmethod
    def page_text(page):
        """Texto en orden de lectura (columnas y texto vertical sin mezclar), un párrafo por bloque."""
        from ..core.convert import _block_lines, _ordered_blocks
        paras = [" ".join(l.strip() for l in _block_lines(b) if l.strip())
                 for b in _ordered_blocks(page) if b.get("type") == 0]
        return "\n".join(p for p in paras if p).strip()

    def _voice(self):
        return self.win.settings.value("tts/voice", tts.DEFAULT_VOICE)

    def _speed(self):
        return float(self.win.settings.value("tts/speed", 1.0))

    def neural_ready(self):
        v = self._voice()
        return v != speech.SYSTEM_VOICE and tts.voice_ready(v)

    def available(self):
        return self.neural_ready() or self.tts is not None or any(
            Path(p, b).exists() for p in os.environ.get("PATH", "").split(":") for b in ("spd-say", "espeak-ng"))

    def start(self, dw):
        """Lee el texto seleccionado o, si no hay selección, desde la página actual."""
        self.dw = dw
        self.page = dw.view.current
        self.active = True
        self.paused = False
        sel = {p: w for p, w in (dw.view.sel_text or {}).items() if w}
        self.selection = sel or None
        bar = getattr(self.win, "reader_bar", None)
        if self.neural_ready():
            self.neural = speech.NeuralReader(self.win, dw, self._voice(), self._speed())
            self.neural.finished.connect(lambda: self.active and QTimer.singleShot(0, self.stop))
            self.neural.failed.connect(self._neural_failed)
            if sel:
                self.neural.start_selection(sel)
            else:
                self.neural.start_page(self.page)
            label = f"Voz natural: {tts.voice(self._voice())['name']}"
        else:
            self._speak()
            label = "Voz del sistema" + ("" if self._voice() == speech.SYSTEM_VOICE
                                         else " · elige una voz natural para descargarla")
        if bar is not None and self.active:
            bar.shown(("Selección · " if sel else "") + label)

    def _neural_failed(self, err):
        self.win.flash(f"Lectura en voz alta: {err}", 8000)
        self.stop()

    def pause(self, on):
        self.paused = on
        if self.neural is not None:
            self.neural.pause(on)
        elif self._tts is not None:
            self._tts.pause() if on else self._tts.resume()
        elif self.proc is not None and self.proc.state() != QProcess.NotRunning:
            import signal
            os.kill(self.proc.processId(), signal.SIGSTOP if on else signal.SIGCONT)

    def voice_changed(self):
        if not self.active:
            return
        if self.neural is not None and self.neural_ready():
            self.neural.restart(voice=self._voice())
        else:                                     # cambio de motor: reanudar en la página en curso
            dw = self.dw
            page = self.neural.items[self.neural.i]["pno"] if self.neural and self.neural.items[self.neural.i:] \
                else self.page
            self.stop(quiet=True)
            dw.view.go_to(page)
            dw.view.sel_text = {}
            self.start(dw)

    def speed_changed(self):
        if self.active and self.neural is not None:
            self.neural.restart(speed=self._speed())
        elif self._tts is not None:
            self._set_rate()

    def _set_rate(self):
        if abs(self._speed() - 1) > 1e-3 and hasattr(self._tts, "setRate"):
            self._tts.setRate(max(-1.0, min(1.0, self._speed() - 1)))

    def say_system(self, text):
        """Vista previa de la voz de emergencia."""
        if self.tts is not None:
            self.tts.say(text)
        else:
            self._spawn(text, None)

    def _speak(self):
        if not self.active:
            return
        doc = self.dw.document
        if self.selection is not None:            # selección: una sola lectura
            if self.selection is False:
                self.stop()
                return
            text = self.dw.view.selected_text()
            self.selection = False
        else:
            while self.page < len(doc):
                text = self.page_text(doc.page(self.page))
                if text:
                    break
                self.page += 1
            if self.page >= len(doc):
                self.stop()
                return
            self.dw.view.go_to(self.page)
            self.win.flash(f"Leyendo página {self.page + 1}…")
        if self.tts is not None:
            self._set_rate()
            self.tts.say(text)
        else:
            self._spawn(text, self._proc_done)

    def _spawn(self, text, done):
        import shutil
        exe = shutil.which("spd-say")
        # El texto viene del PDF: con un espacio delante nunca se interpreta como opción («-…»).
        say = " " + text[:20000]
        sp = self._speed()
        args = ["-w", "-l", "es", "-r", str(int(max(-100, min(100, (sp - 1) * 100)))), say] if exe \
            else ["-v", "es", "-s", str(int(175 * sp)), say]
        exe = exe or shutil.which("espeak-ng")
        self.proc = QProcess(self.win)
        if done:
            self.proc.finished.connect(done)
        self.proc.start(exe, args)

    def _state(self, st):
        from PySide6.QtTextToSpeech import QTextToSpeech
        if st == QTextToSpeech.Ready and self.active:
            self.page += 1
            QTimer.singleShot(200, self._speak)

    def _proc_done(self, *a):
        if self.active:
            self.page += 1
            QTimer.singleShot(200, self._speak)

    def stop(self, quiet=False):
        self.active = False
        self.selection = None
        if self.neural is not None:
            self.neural.stop()
            self.neural.deleteLater()
            self.neural = None
        if self._tts is not None:
            self._tts.stop()
        if self.proc is not None and self.proc.state() != QProcess.NotRunning:
            if self.paused:
                import signal
                os.kill(self.proc.processId(), signal.SIGCONT)
            self.proc.kill()
        self.paused = False
        if quiet:
            return
        if getattr(self.win, "reader_bar", None) is not None:
            self.win.reader_bar.hide()
            self.win.reader_bar.cleanup()
        if getattr(self.win, "speak_btn", None) is not None:
            self.win.speak_btn.setChecked(False)
        self.win.flash("Lectura detenida")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1320, 860)
        self.settings = QSettings("PDFStudio", "PDFStudio")
        self.dark = self.settings.value("dark", False, type=bool)
        self.tahoe = False      # tema Tahoe Blue (variante oscura)
        self.tool_buttons = {}
        self.action_buttons = []
        self.reader = Reader(self)
        self.setAcceptDrops(True)
        self._autosave = QTimer(self)
        self._autosave.timeout.connect(self.autosave)
        self._shortcuts()
        self._build()
        self.apply_prefs()
        self._shortcut_tooltips()
        self.restore_geometry()
        hints = QApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda *_: self.settings.value("prefs/theme", "system") == "system"
                                             and self.apply_prefs())
        self.show_home()
        QTimer.singleShot(400, self.check_recovery)

    # ================================================================ build
    def _build(self):
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.setCentralWidget(central)
        # Barra superior
        top = QWidget()
        top.setObjectName("TopBar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(8, 4, 8, 0)
        tl.setSpacing(4)
        self.home_btn = self._tbtn("home", "Inicio", self.show_home, checkable=True)
        tl.addWidget(self.home_btn)
        self.doc_tabs = QTabBar()
        self.doc_tabs.setObjectName("DocTabs")
        self.doc_tabs.setTabsClosable(True)
        self.doc_tabs.setMovable(True)
        self.doc_tabs.setExpanding(False)
        self.doc_tabs.setDrawBase(False)
        self.doc_tabs.setElideMode(Qt.ElideMiddle)
        self.doc_tabs.currentChanged.connect(self._tab_changed)
        # pulsar la pestaña ya activa desde Inicio no emite currentChanged: volver al editor igualmente
        self.doc_tabs.tabBarClicked.connect(lambda i: i >= 0 and QTimer.singleShot(0, self.show_docs))
        self.doc_tabs.tabCloseRequested.connect(self.close_tab)
        self.doc_tabs.tabMoved.connect(self._tab_moved)
        tl.addWidget(self.doc_tabs, 1)
        self.open_btn = self._tbtn("open", "Abrir (Ctrl+O)", self.open_dialog)
        self.undo_btn = self._tbtn("undo", "Deshacer (Ctrl+Z)", self.undo)
        self.redo_btn = self._tbtn("redo", "Rehacer (Ctrl+Y)", self.redo)
        self.save_btn = self._tbtn("save", "Guardar (Ctrl+S)", self.save)
        self.theme_btn = self._tbtn("moon", "Modo oscuro (Ctrl+Mayús+D)", self.toggle_theme)
        self.menu_btn = self._tbtn("menu", "Menú", None)
        self.menu_btn.setPopupMode(QToolButton.InstantPopup)
        self.menu_btn.setMenu(self._main_menu())
        for b in (self.open_btn, self.undo_btn, self.redo_btn, self.save_btn, self.theme_btn, self.menu_btn):
            tl.addWidget(b)
        lay.addWidget(top)
        # Cinta
        self.ribbon = QWidget()
        self.ribbon.setObjectName("Ribbon")
        rl = QVBoxLayout(self.ribbon)
        rl.setContentsMargins(6, 0, 6, 3)
        rl.setSpacing(0)
        seg = QHBoxLayout()
        seg.addStretch()
        self.categories = QTabBar()
        self.categories.setObjectName("Categories")
        self.categories.setDrawBase(False)
        self.categories.setExpanding(False)
        self.categories.setUsesScrollButtons(False)
        seg.addWidget(self.categories)
        seg.addStretch()
        rl.addLayout(seg)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.tool_stack = QStackedWidget()
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(False)
        for title, items in ribbon_spec():
            self.categories.addTab(title)
            w = QWidget()
            wl = QHBoxLayout(w)
            wl.setContentsMargins(0, 2, 0, 0)
            wl.setSpacing(2)
            wl.addStretch()
            for it in items:
                if it == "|":
                    sep = QFrame()
                    sep.setFrameShape(QFrame.VLine)
                    sep.setFixedHeight(20)
                    sep.setStyleSheet(f"color: {theme.colors()['line']};")
                    sep.setObjectName("RibbonSep")
                    wl.addWidget(sep)
                    continue
                ident, label, ic, kind = it
                b = QToolButton()
                b.setObjectName("RibbonButton")
                b.setText(label)
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                b.setIconSize(QSize(18, 18))
                b.setProperty("icon_name", ic)
                b.setProperty("ident", ident)
                b.setToolTip(label)
                if kind == "tool":
                    b.setCheckable(True)
                    b.clicked.connect(lambda _=False, t=ident: self.set_tool(t))
                    self.tool_buttons.setdefault(ident, []).append(b)
                    if ident == "stamp":
                        b.setPopupMode(QToolButton.MenuButtonPopup)
                        b.setMenu(self._stamp_menu())
                    if ident == "signature":
                        b.setPopupMode(QToolButton.MenuButtonPopup)
                        m = QMenu(b)
                        m.addAction("Elegir o crear firma…", lambda: self.dw and self.dw.choose_signature()
                                    and self.set_tool("signature"))
                        b.setMenu(m)
                else:
                    b.clicked.connect(lambda _=False, a=ident: self.do(a))
                    if ident == "autoscroll":
                        b.setCheckable(True)
                        self.autoscroll_btn = b
                    if ident == "speak":
                        b.setCheckable(True)
                        self.speak_btn = b
                    if ident == "organize":
                        b.setCheckable(True)
                        self.tool_buttons.setdefault("@organize", []).append(b)
                self.action_buttons.append(b)
                wl.addWidget(b)
            wl.addStretch()
            self.tool_stack.addWidget(w)
        self.categories.currentChanged.connect(self.tool_stack.setCurrentIndex)
        self.categories.currentChanged.connect(lambda _i: QTimer.singleShot(0, self._compact_ribbon))
        # Ninguna categoría impone ancho mínimo a la ventana: si no cabe, se compacta.
        self.tool_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.tool_stack, 1)
        rl.addLayout(row)
        # Barra de propiedades (color, opacidad, grosor)
        self.props = QWidget()
        pl = QHBoxLayout(self.props)
        pl.setContentsMargins(0, 2, 0, 0)
        pl.addStretch()
        self.prop_label = QLabel("")
        self.prop_label.setObjectName("Muted")
        self.color_btn = dialogs.ColorButton((1, .85, 0))
        self.color_btn.changed.connect(lambda c: self._style_changed(color=c))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(10, 100)
        self.opacity.setFixedWidth(110)
        self.opacity.sliderReleased.connect(lambda: self._style_changed(opacity=self.opacity.value() / 100))
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(.5, 72)
        self.width_spin.setSingleStep(.5)
        self.width_spin.setFixedWidth(72)
        self.width_spin.editingFinished.connect(lambda: self._style_changed(width=self.width_spin.value()))
        self.width_label = QLabel("Grosor")
        for w in (self.prop_label, QLabel("Color"), self.color_btn, QLabel("Opacidad"), self.opacity,
                  self.width_label, self.width_spin):
            pl.addWidget(w)
        pl.addStretch()
        rl.addWidget(self.props)
        self.props.hide()
        lay.addWidget(self.ribbon)
        # Centro
        self.stack = QStackedWidget()
        self.home = HomePage()
        self.home.openRequested.connect(self.open_dialog)
        self.home.openPath.connect(self.open_path)
        self.home.newRequested.connect(self.new_blank)
        self.home.toolRequested.connect(self.home_tool)
        self.home.clearRecent.connect(lambda: (self.settings.setValue("recent", []), self._refresh_recent()))
        self.home.removeRecent.connect(self._remove_recent)
        self.docs = QStackedWidget()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.docs)
        lay.addWidget(self.stack, 1)
        # Barra inferior
        self.bottom = QWidget()
        self.bottom.setObjectName("BottomBar")
        bl = QHBoxLayout(self.bottom)
        bl.setContentsMargins(8, 3, 8, 3)
        bl.setSpacing(2)
        self.b_side = self._tbtn("sidebar", "Panel lateral (F4)", lambda: self.dw and self.dw.toggle_sidebar())
        bl.addWidget(self.b_side)
        bl.addSpacing(6)
        self.page_size = QLabel("")
        self.page_size.setObjectName("Muted")
        bl.addWidget(self.page_size)
        bl.addSpacing(12)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setMinimumWidth(40)
        bl.addWidget(self.status, 1)
        nav = QWidget()
        nav.setObjectName("NavPill")
        nl = QHBoxLayout(nav)
        nl.setContentsMargins(4, 0, 4, 0)
        nl.setSpacing(0)
        for ic, tip, fn in (("first", "Primera página", lambda: self.dw and self.dw.view.go_to(0)),
                            ("prev", "Página anterior", lambda: self.dw and self.dw.view.next_page(-1))):
            nl.addWidget(self._tbtn(ic, tip, fn))
        self.page_edit = QLineEdit()
        self.page_edit.setFixedWidth(52)
        self.page_edit.setAlignment(Qt.AlignCenter)
        self.page_edit.setValidator(QIntValidator(1, 10 ** 7))
        self.page_edit.returnPressed.connect(self._goto_page)
        nl.addWidget(self.page_edit)
        self.page_total = QLabel("/ 0")
        self.page_total.setObjectName("Muted")
        nl.addWidget(self.page_total)
        for ic, tip, fn in (("next", "Página siguiente", lambda: self.dw and self.dw.view.next_page(1)),
                            ("last", "Última página", lambda: self.dw and self.dw.view.go_to(len(self.dw.document) - 1))):
            nl.addWidget(self._tbtn(ic, tip, fn))
        bl.addWidget(nav)
        bl.addStretch(1)
        self.b_single = self._tbtn("single", "Página simple", lambda: self._spread(False), checkable=True)
        self.b_double = self._tbtn("double", "Doble página", lambda: self._spread(True), checkable=True)
        self.b_cont = self._tbtn("continuous", "Desplazamiento continuo", self._continuous, checkable=True)
        for b in (self.b_single, self.b_double, self.b_cont):
            bl.addWidget(b)
        bl.addSpacing(10)
        bl.addWidget(self._tbtn("minus", "Alejar (Ctrl+−)", lambda: self.zoom_by(1 / 1.2)))
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setObjectName("ZoomSlider")
        self.zoom_slider.setRange(10, 400)
        self.zoom_slider.setFixedWidth(110)
        self.zoom_slider.setToolTip("Zoom")
        self.zoom_slider.valueChanged.connect(self._zoom_slider)
        bl.addWidget(self.zoom_slider)
        bl.addWidget(self._tbtn("plus", "Acercar (Ctrl++)", lambda: self.zoom_by(1.2)))
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setFixedWidth(132)
        self.zoom_box.addItems(["Ajustar ancho", "Ajustar página", "50%", "75%", "100%", "125%", "150%", "200%",
                                "300%", "400%"])
        self.zoom_box.activated.connect(self._zoom_box)
        self.zoom_box.lineEdit().returnPressed.connect(lambda: self._zoom_text(self.zoom_box.currentText()))
        bl.addWidget(self.zoom_box)
        bl.addWidget(self._tbtn("fit-width", "Ajustar al ancho", lambda: self.dw and self.dw.view.set_fit("width")))
        bl.addWidget(self._tbtn("fit-page", "Ajustar página", lambda: self.dw and self.dw.view.set_fit("page")))
        bl.addSpacing(10)
        bl.addWidget(self._tbtn("present", "Presentación (F5)", lambda: self.do("present")))
        bl.addWidget(self._tbtn("fullscreen", "Pantalla completa (F11)", self.toggle_fullscreen))
        self.reader_bar = speech.ReaderBar(self)
        lay.addWidget(self.reader_bar)
        lay.addWidget(self.bottom)
        self._flash = QTimer(self)
        self._flash.setSingleShot(True)
        self._flash.timeout.connect(lambda: self.status.setText(""))

    def _tbtn(self, ic, tip, fn, checkable=False):
        b = QToolButton()
        b.setProperty("icon_name", ic)
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.setAutoRaise(True)
        b.setCheckable(checkable)
        if fn:
            b.clicked.connect(lambda _=False: fn())
        self.action_buttons.append(b)
        return b

    def _stamp_menu(self):
        m = QMenu(self)
        for i, name in enumerate(ops.STAMPS):
            m.addAction(name, lambda i=i: (self.dw and setattr(self.dw, "stamp_index", i), self.set_tool("stamp")))
        return m

    def _main_menu(self):
        m = QMenu(self)
        A = lambda sid: self.actions_by_id[sid]  # noqa: E731
        m.addAction(A("open"))
        m.addAction(icons.icon("new"), "PDF en blanco", self.new_blank).setProperty("icon_name", "new")
        self.recent_menu = m.addMenu(icons.icon("recent"), "Recientes")
        self.recent_menu.menuAction().setProperty("icon_name", "recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        m.addSeparator()
        for sid in ("save", "save-as", "print", "close-doc"):
            m.addAction(A(sid))
        m.addSeparator()
        m.addAction(icons.icon("info"), "Propiedades del documento…",
                    lambda: self.do("properties")).setProperty("icon_name", "info")
        m.addAction(icons.icon("batch"), "Procesamiento por lotes…", lambda: self.do("batch")).setProperty("icon_name", "batch")
        m.addAction(A("prefs"))
        m.addSeparator()
        m.addAction(icons.icon("info"), "Acerca de y licencias", self.about).setProperty("icon_name", "info")
        m.addAction(A("quit"))
        return m

    def _fill_recent_menu(self):
        self.recent_menu.clear()
        for p in self.settings.value("recent", [], type=list)[:15]:
            self.recent_menu.addAction(Path(p).name, lambda p=p: self.open_path(p))

    def shortcut_spec(self):
        """(id, texto, icono, atajo predeterminado, función). Personalizables en Preferencias."""
        z = self.zoom_by
        return [
            ("open", "Abrir…", "open", "Ctrl+O", self.open_dialog),
            ("save", "Guardar", "save", "Ctrl+S", self.save),
            ("save-as", "Guardar como…", "save-as", "Ctrl+Shift+S", self.save_as),
            ("print", "Imprimir…", "print", "Ctrl+P", lambda: self.do("print")),
            ("close-doc", "Cerrar documento", "close", "Ctrl+W", lambda: self.close_tab(self.doc_tabs.currentIndex())),
            ("quit", "Salir", "close", "Ctrl+Q", self.close),
            ("prefs", "Preferencias…", "settings", "Ctrl+,", self.preferences),
            ("undo", "Deshacer", "undo", "Ctrl+Z", self.undo),
            ("redo", "Rehacer", "redo", "Ctrl+Y; Ctrl+Shift+Z", self.redo),
            ("copy", "Copiar", "copy", "Ctrl+C", lambda: self.dw and self.dw.copy_text()),
            ("select-all", "Seleccionar todo", "select", "Ctrl+A", lambda: self.dw and self.dw.view.select_all_page()),
            ("find", "Buscar", "search", "Ctrl+F", lambda: self.dw and (self.dw.show_side(3), self.dw.search.focus())),
            ("find-next", "Buscar siguiente", "next", "F3", lambda: self.dw and self.dw.search.step(1)),
            ("find-prev", "Buscar anterior", "prev", "Shift+F3", lambda: self.dw and self.dw.search.step(-1)),
            ("replace", "Reemplazar", "edit-text", "Ctrl+R", lambda: self.do("replace")),
            ("delete", "Eliminar selección", "delete", "Del", lambda: self.dw and self.dw.delete_selection()),
            ("fullscreen", "Pantalla completa", "fullscreen", "F11", self.toggle_fullscreen),
            ("present", "Presentación", "present", "F5", lambda: self.do("present")),
            ("sidebar", "Panel lateral", "sidebar", "F4", lambda: self.dw and self.dw.toggle_sidebar()),
            ("inspector", "Inspector de propiedades", "inspector", "Ctrl+Shift+I", lambda: self.do("inspector")),
            ("zoom-in", "Acercar", "plus", "Ctrl++; Ctrl+=", lambda: z(1.2)),
            ("zoom-out", "Alejar", "minus", "Ctrl+-", lambda: z(1 / 1.2)),
            ("fit-width", "Ajustar al ancho", "fit-width", "Ctrl+0", lambda: self.dw and self.dw.view.set_fit("width")),
            ("theme", "Cambiar tema claro/oscuro", "moon", "Ctrl+Shift+D", self.toggle_theme),
            ("next-tab", "Pestaña siguiente", "next", "Ctrl+Tab", lambda: self.doc_tabs.count() and
             self.doc_tabs.setCurrentIndex((self.doc_tabs.currentIndex() + 1) % self.doc_tabs.count())),
            ("escape", "Salir de la herramienta", "close", "Esc", self.escape),
            ("tool-hand", "Herramienta mano", "hand", "Ctrl+H", lambda: self.set_tool("hand")),
            ("tool-edit", "Herramienta editar", "edit-text", "Ctrl+E", lambda: self.set_tool("edit")),
        ]

    def _shortcuts(self):
        self.actions_by_id = {}
        for sid, text, ic, _default, fn in self.shortcut_spec():
            a = QAction(icons.icon(ic), text, self)
            a.setProperty("icon_name", ic)
            a.setShortcutContext(Qt.WindowShortcut)
            a.triggered.connect(lambda _=False, fn=fn: fn())
            a.setProperty("sid", sid)
            self.addAction(a)
            self.actions_by_id[sid] = a
        self.apply_shortcuts()

    def shortcut_keys(self, sid):
        """Atajo efectivo (texto «A; B»): el personalizado o el predeterminado."""
        default = next(d for i, _t, _ic, d, _f in self.shortcut_spec() if i == sid)
        v = self.settings.value(f"shortcuts/{sid}", None)
        return default if v is None else str(v)

    def apply_shortcuts(self):
        used = {}
        for sid, a in self.actions_by_id.items():
            keys = [QKeySequence(k.strip()) for k in self.shortcut_keys(sid).split(";") if k.strip()]
            keys = [k for k in keys if not k.isEmpty()]
            a.setShortcuts(keys)
            for k in keys:
                used.setdefault(k.toString(), []).append(sid)
        self._shortcut_tooltips()
        return {k: v for k, v in used.items() if len(v) > 1}     # conflictos

    RIBBON_SHORTCUTS = {"find": "find", "print": "print", "present": "present", "replace": "replace",
                        "inspector": "inspector", "hand": "tool-hand", "edit": "tool-edit"}

    def _shortcut_tooltips(self):
        """Descripción emergente de la cinta con el atajo vigente (también los personalizados)."""
        from PySide6.QtWidgets import QToolButton as TB
        for b in self.findChildren(TB, "RibbonButton"):
            sid = self.RIBBON_SHORTCUTS.get(b.property("ident"))
            a = self.actions_by_id.get(sid) if sid else None
            keys = a.shortcut().toString(QKeySequence.NativeText) if a is not None else ""
            b.setToolTip(f"{b.text()} ({keys})" if keys else b.text())

    def preferences(self):
        dlg = dialogs.PreferencesDialog(self, self)
        if dlg.exec() == QDialog.Accepted:
            dlg.save()
            self.apply_prefs()
        return dlg

    def apply_prefs(self):
        """Aplica las preferencias guardadas (tema, autoguardado, atajos)."""
        mode = self.settings.value("prefs/theme", None)
        if mode is None:      # preferencia de 0.8 («dark») o seguir al sistema
            mode = ("dark" if self.settings.value("dark", False, bool) else "light") \
                if self.settings.contains("dark") else "system"
        self.tahoe = mode == "tahoe"
        if mode == "system":
            self.dark = theme.system_is_dark()
        else:
            self.dark = mode in ("dark", "tahoe")
        self.apply_theme()
        self._autosave.start(int(self.settings.value("prefs/autosave", 45, int)) * 1000)
        conflicts = self.apply_shortcuts()
        if conflicts:
            self.flash("Atajos repetidos: " + ", ".join(f"{k} ({'/'.join(v)})" for k, v in conflicts.items()), 8000)

    # ------------------------------------------------------------- sesión
    def save_session(self):
        import json
        docs = []
        for i in range(self.docs.count()):
            dw = self.docs.widget(i)
            if dw.document.path and not getattr(dw, "compare_result", None):
                docs.append({"path": dw.document.path, "page": dw.view.current, "zoom": round(dw.view.zoom, 4),
                             "fit": dw.view.fit or ""})
        cur = self.docs.currentIndex() if self.stack.currentWidget() is self.docs else -1
        self.settings.setValue("session/docs", json.dumps(docs))
        self.settings.setValue("session/current", cur)
        self.settings.setValue("session/geometry", self.saveGeometry())
        self.settings.setValue("session/state", self.saveState())

    def restore_geometry(self):
        """Tamaño y posición guardados, solo si caben en alguna pantalla actual (multimonitor)."""
        g = self.settings.value("session/geometry")
        if g is None:
            return False
        ok = self.restoreGeometry(g)
        screens = [s.availableGeometry() for s in QApplication.screens()]
        if ok and screens and not any(s.intersects(self.frameGeometry()) for s in screens):
            self.resize(1320, 860)
            self.move(screens[0].center() - self.rect().center())
        return ok

    def restore_session(self):
        """Reabre los documentos de la última sesión (página y zoom), si la preferencia lo permite."""
        import json
        if not self.settings.value("prefs/restore_session", True, bool):
            return []
        try:
            docs = json.loads(self.settings.value("session/docs", "[]") or "[]")
        except ValueError:
            return []
        opened = []
        for d in docs:
            if not os.path.isfile(d.get("path", "")):
                continue
            dw = self.open_path(d["path"])
            if dw is None:
                continue
            opened.append(dw)
            page, zoom, fit = int(d.get("page", 0)), float(d.get("zoom", 1)), d.get("fit") or None

            def place(dw=dw, page=page, zoom=zoom, fit=fit):
                if fit:
                    dw.view.set_fit(fit)
                else:
                    dw.view.set_zoom(zoom)
                dw.view.go_to(min(page, len(dw.document) - 1))
            QTimer.singleShot(50, place)
        cur = int(self.settings.value("session/current", -1))
        if opened and 0 <= cur < len(opened):
            self.doc_tabs.setCurrentIndex(self.docs.indexOf(opened[cur]))
        elif not opened:
            self.show_home()
        return opened

    # ================================================================= tema
    def apply_theme(self):
        app = QApplication.instance()
        theme.apply(app, "tahoe" if self.dark and self.tahoe else "dark" if self.dark else "light")
        icons.clear_cache()
        c = theme.colors()
        for b in self.findChildren(QToolButton):
            name = b.property("icon_name")
            if name:
                b.setIcon(icons.icon(name, b.property("icon_color")))
        self.theme_btn.setIcon(icons.icon("sun" if self.dark else "moon"))
        # acciones de menús (hamburguesa, atajos): su icono se dibuja con el color del texto del tema
        for a in self.findChildren(QAction):
            if a.property("icon_name"):
                a.setIcon(icons.icon(a.property("icon_name")))
        for sep in self.findChildren(QFrame, "RibbonSep"):
            sep.setStyleSheet(f"color: {c['line']};")
        self.home.apply_theme()
        for i in range(self.docs.count()):
            self.docs.widget(i).view.viewport().update()
        self.setWindowIcon(icons.icon("app", c["accent"], 128))
        self.color_btn.set_color(self.color_btn.color)

    def toggle_theme(self):
        self.dark = not self.dark
        self.tahoe = False
        self.settings.setValue("dark", self.dark)
        self.settings.setValue("prefs/theme", "dark" if self.dark else "light")
        self.apply_theme()

    # ============================================================ documentos
    @property
    def dw(self) -> DocumentWidget | None:
        if self.stack.currentWidget() is not self.docs:
            return None
        return self.docs.currentWidget()

    def show_home(self):
        self.stack.setCurrentWidget(self.home)
        self.ribbon.hide()
        self.bottom.hide()
        self.home_btn.setChecked(True)
        self._refresh_recent()
        self.setWindowTitle(APP_NAME)
        self._update_state()

    def show_docs(self):
        if not self.docs.count():
            return self.show_home()
        self.stack.setCurrentWidget(self.docs)
        self.ribbon.show()
        self.bottom.show()
        self.home_btn.setChecked(False)
        self._update_state()

    def _refresh_recent(self):
        self.home.set_recent(self.settings.value("recent", [], type=list))

    def _remove_recent(self, path):
        self.settings.setValue("recent", [p for p in self.settings.value("recent", [], type=list) if p != path])
        self._refresh_recent()

    def _add_recent(self, path):
        old = self.settings.value("recent", [], type=list)
        self.settings.setValue("recent", [path] + [p for p in old if p != path][:29])
        if self.settings.value("prefs/desktop_recent", True, bool):
            from .. import desktop
            desktop.add_recent(path)

    def open_dialog(self):
        last = self.settings.value("last_dir", str(Path.home()))
        files, _ = QFileDialog.getOpenFileNames(self, "Abrir", last,
                                                "PDF (*.pdf);;Documentos e imágenes (*.pdf *.xps *.epub *.png *.jpg "
                                                "*.jpeg *.tif *.tiff);;Todos (*)")
        for f in files:
            self.open_path(f)

    def open_path(self, path, password=None):
        path = str(Path(path).resolve())
        for i in range(self.docs.count()):
            d = self.docs.widget(i).document
            if path in (d.path, d.source):
                self.doc_tabs.setCurrentIndex(i)
                self.show_docs()
                return self.docs.widget(i)
        if not Path(path).is_file():
            QMessageBox.warning(self, APP_NAME, f"No existe el archivo:\n{path}")
            self._remove_recent(path)
            return None
        ext = Path(path).suffix.lower()
        if ext in convert.OFFICE_EXT or ext == ".txt":
            return self._convert_and_open(path)
        try:
            doc = Document(path, password=password)
        except DocumentError:
            dlg = dialogs.PasswordDialog(f"Abrir «{Path(path).name}»", confirm=False, label="Contraseña", parent=self)
            if dlg.exec() != QDialog.Accepted:
                return None
            return self.open_path(path, dlg.pw.text())
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"No se pudo abrir el documento:\n{e}")
            return None
        self.settings.setValue("last_dir", str(Path(path).parent))
        if doc.path:
            self._add_recent(doc.path)
        return self._add_doc(doc)

    def new_blank(self):
        return self._add_doc(Document())

    def _add_doc(self, doc):
        dw = DocumentWidget(doc, self.settings)
        dw.stateChanged.connect(self._update_state)
        dw.message.connect(self.flash)
        dw.openRequested.connect(lambda p: QTimer.singleShot(0, lambda: self.open_path(p)))
        dw.toolReset.connect(lambda: self.set_tool("select", finish=False))
        dw.selectionChanged.connect(self._selection_changed)
        self.docs.addWidget(dw)
        i = self.doc_tabs.addTab(dw.title)
        self.doc_tabs.setTabToolTip(i, doc.path or "Nuevo documento")
        close = QToolButton()
        close.setProperty("icon_name", "close")
        close.setProperty("icon_color", "#8e8e93")
        close.setIcon(icons.icon("close", "#8e8e93"))
        close.setIconSize(QSize(12, 12))
        close.setFixedSize(18, 18)
        close.setAutoRaise(True)
        close.setToolTip("Cerrar (Ctrl+W)")
        close.clicked.connect(lambda _=False, w=dw: self.close_tab(self.docs.indexOf(w)))
        self.doc_tabs.setTabButton(i, QTabBar.RightSide, close)
        self.doc_tabs.setCurrentIndex(i)
        self.docs.setCurrentWidget(dw)
        self.show_docs()
        self.set_tool("select")
        QTimer.singleShot(0, lambda: dw.view.set_fit("width"))
        return dw

    def _tab_changed(self, i):
        if 0 <= i < self.docs.count():
            self.docs.setCurrentIndex(i)
            if self.stack.currentWidget() is not self.docs:
                self.show_docs()
            self.set_tool(self.dw.view.tool if self.dw else "select")
        self._update_state()

    def _tab_moved(self, a, b):
        w = self.docs.widget(a)
        self.docs.removeWidget(w)
        self.docs.insertWidget(b, w)
        self.docs.setCurrentIndex(self.doc_tabs.currentIndex())

    def _confirm_close(self, dw):
        if not dw.document.dirty:
            return True
        r = QMessageBox.question(self, "Cambios sin guardar",
                                 f"«{dw.document.name}» tiene cambios sin guardar. ¿Guardarlos?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Save:
            return self.save(dw)
        return r == QMessageBox.Discard

    def close_tab(self, i):
        if not 0 <= i < self.docs.count():
            return False
        dw = self.docs.widget(i)
        dw.finish_editor()
        if not self._confirm_close(dw):
            return False
        if self.reader.active and getattr(self.reader, "dw", None) is dw:
            self.reader.stop()
        self.doc_tabs.removeTab(i)
        self.docs.removeWidget(dw)
        dw.detach()
        dw.document.discard_recovery()
        dw.document.close()
        dw.deleteLater()
        if not self.docs.count():
            self.show_home()
        return True

    # ============================================================== guardar
    def save(self, dw=None):
        dw = dw or self.dw
        if dw is None:
            return False
        dw.finish_editor()
        if not dw.document.path:
            return self.save_as(dw)
        return self._write(dw, dw.document.path)

    def save_as(self, dw=None):
        dw = dw or self.dw
        if dw is None:
            return False
        dw.finish_editor()
        base = dw.document.path or str(Path(self.settings.value("last_dir", str(Path.home()))) / dw.document.name)
        f, _ = QFileDialog.getSaveFileName(self, "Guardar como", base, "PDF (*.pdf)")
        if not f:
            return False
        if not f.lower().endswith(".pdf"):
            f += ".pdf"
        return self._write(dw, f)

    def _write(self, dw, path):
        if dw.document.dirty and dw.document.doc.get_sigflags() > 0 and not getattr(dw, "_sig_warned", False):
            if QMessageBox.question(self, APP_NAME, "Este documento contiene firmas digitales. Guardar los cambios "
                                    "las invalidará (la validación indicará que fue modificado). ¿Guardar?") \
                    != QMessageBox.Yes:
                return False
            dw._sig_warned = True
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            dw.document.save(path)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, APP_NAME, f"No se pudo guardar:\n{e}")
            return False
        QApplication.restoreOverrideCursor()
        self._add_recent(dw.document.path)
        self.flash(f"Guardado: {dw.document.path}")
        self._update_state()
        return True

    def autosave(self):
        for i in range(self.docs.count()):
            dw = self.docs.widget(i)
            try:
                if not dw.document.in_op and dw.document.autosave():
                    self.flash("Copia de recuperación guardada")
            except Exception:
                pass

    def check_recovery(self):
        items = Document.pending_recoveries()
        if not items:
            return
        names = "\n".join(f"• {i.get('name')} ({i.get('pages')} págs.)" for i in items[:10])
        r = QMessageBox.question(self, "Recuperación",
                                 f"Se encontraron documentos con cambios no guardados de una sesión anterior:\n\n"
                                 f"{names}\n\n¿Recuperarlos?", QMessageBox.Yes | QMessageBox.No | QMessageBox.Discard)
        if r == QMessageBox.Yes:
            for info in items:
                try:
                    dw = self._add_doc(Document.from_recovery(info))
                    dw.message.emit("Documento recuperado: guarda para conservar los cambios")
                except Exception as e:
                    QMessageBox.warning(self, APP_NAME, f"No se pudo recuperar {info.get('name')}: {e}")
        elif r == QMessageBox.Discard:
            for info in items:
                for ext in (".pdf", ".json"):
                    Path(info["recovery"]).with_suffix(ext).unlink(missing_ok=True)

    def closeEvent(self, e):
        for i in range(self.docs.count()):
            dw = self.docs.widget(i)
            dw.finish_editor()
            if dw.document.dirty:
                self.doc_tabs.setCurrentIndex(i)
                self.show_docs()
                if not self._confirm_close(dw):
                    e.ignore()
                    return
        self.reader.stop() if self.reader.active else None
        self.save_session()
        for i in range(self.docs.count()):
            dw = self.docs.widget(i)
            dw.document.discard_recovery()
            dw.rm.detach()          # libera su parte de la caché compartida de imágenes
        e.accept()

    # ============================================================== estado
    def _update_state(self):
        dw = self.dw
        has = dw is not None
        for i in range(self.docs.count()):
            w = self.docs.widget(i)
            self.doc_tabs.setTabText(i, w.title)
        self.undo_btn.setEnabled(has and dw.document.can_undo())
        self.redo_btn.setEnabled(has and dw.document.can_redo())
        self.save_btn.setEnabled(has)
        if has:
            self.undo_btn.setToolTip(f"Deshacer {dw.document.undo_name()} (Ctrl+Z)")
            self.redo_btn.setToolTip(f"Rehacer {dw.document.redo_name()} (Ctrl+Y)")
            v = dw.view
            if not self.page_edit.hasFocus():
                self.page_edit.setText(str(v.current + 1))
            self.page_total.setText(f"/ {len(dw.document)}")
            if not self.zoom_box.lineEdit().hasFocus():
                self.zoom_box.setEditText({"width": "Ajustar ancho", "page": "Ajustar página"}.get(
                    v.fit, f"{v.zoom * 100:.0f}%"))
            if not self.zoom_slider.isSliderDown():
                self.zoom_slider.blockSignals(True)
                self.zoom_slider.setValue(int(round(v.zoom * 100)))
                self.zoom_slider.blockSignals(False)
            r = dw.document.page(v.current).rect if len(dw.document) else None
            if r is not None:
                self.page_size.setText(f"{r.width * 2.54 / 72:.1f} × {r.height * 2.54 / 72:.1f} cm".replace(".", ","))
            self.b_single.setChecked(not v.spread)
            self.b_double.setChecked(v.spread)
            self.b_cont.setChecked(v.continuous)
            for b in self.tool_buttons.get("@organize", []):
                b.setChecked(dw.organizer_visible())
            self.setWindowTitle(f"{dw.title} — {APP_NAME}")

    def flash(self, msg, ms=4000):
        self.status.setText(msg)
        self._flash.start(ms)

    def set_tool(self, tool, finish=True):
        for ident, bs in self.tool_buttons.items():
            for b in bs:
                if not ident.startswith("@"):
                    b.setChecked(ident == tool)
        dw = self.dw
        if dw is not None:
            if dw.organizer_visible() and tool not in ("select",):
                dw.show_organizer(False)
            dw.set_tool(tool, finish)
        self._sync_props(tool)

    def _sync_props(self, tool=None):
        dw = self.dw
        tool = tool or (dw.view.tool if dw else None)
        st = dw.style_for(tool) if dw and tool in STYLE_TOOLS else None
        sel = dw.view.sel_obj if dw else None
        if st is None and sel and sel.get("kind") == "annot":
            page = dw.document.page(sel["pno"])
            a = ops.find_annot(page, sel["xref"])
            if a is not None:
                p = ops.annot_props(a)
                st = {"color": p["stroke"] or p["fill"] or (0, 0, 0), "opacity": p["opacity"], "width": p["width"]}
                self.prop_label.setText(f"Selección: {p['type']}")
        elif st is not None:
            self.prop_label.setText({"text": "Texto", "note": "Nota"}.get(tool, "Estilo"))
        if st is None:
            self.props.hide()
            return
        self.color_btn.set_color(st["color"] or (0, 0, 0))
        self.opacity.setValue(int(st["opacity"] * 100))
        self.width_spin.setValue(st["width"])
        self.width_label.setText("Tamaño" if tool == "text" else "Grosor")
        self.props.show()

    def _selection_changed(self):
        self._sync_props()

    def _style_changed(self, color=None, opacity=None, width=None):
        dw = self.dw
        if dw is None:
            return
        if dw.view.sel_obj and dw.view.sel_obj.get("kind") == "annot" and dw.view.tool in ("select", "edit"):
            dw.apply_style_to_selection(color, opacity, width)
            return
        st = dw.style_for(dw.view.tool)
        if st is not None:
            if color is not None:
                st["color"] = color
            if opacity is not None:
                st["opacity"] = opacity
            if width is not None:
                st["width"] = width
            dw.view.tool_style = st

    # ============================================================ navegación
    def _goto_page(self):
        if self.dw and self.page_edit.text():
            self.dw.view.go_to(int(self.page_edit.text()) - 1)
            self.dw.view.setFocus()

    def _zoom_slider(self, v):
        if self.dw:
            self.dw.view.set_zoom(v / 100)

    def _compact_ribbon(self):
        """Barras compactas: icono+texto; si la categoría no cabe, solo iconos."""
        w = self.tool_stack.currentWidget()
        if w is None:
            return
        bs = w.findChildren(QToolButton)
        for b in bs:
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        need = w.layout().sizeHint().width()
        if need > self.tool_stack.width() - 8:
            for b in bs:
                b.setToolButtonStyle(Qt.ToolButtonIconOnly)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._compact_ribbon)

    def zoom_by(self, f):
        if self.dw:
            self.dw.view.set_zoom(self.dw.view.zoom * f)

    def _zoom_box(self, i):
        t = self.zoom_box.itemText(i)
        self._zoom_text(t)

    def _zoom_text(self, t):
        if not self.dw:
            return
        if t.startswith("Ajustar ancho"):
            self.dw.view.set_fit("width")
        elif t.startswith("Ajustar p"):
            self.dw.view.set_fit("page")
        else:
            try:
                self.dw.view.set_zoom(float(t.strip().rstrip("%").replace(",", ".")) / 100)
            except ValueError:
                pass
        self.dw.view.setFocus()

    def _spread(self, on):
        if self.dw:
            self.dw.view.set_spread(on)
        self._update_state()

    def _continuous(self):
        if self.dw:
            self.dw.view.set_continuous(not self.dw.view.continuous)
        self._update_state()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.ribbon.setVisible(self.dw is not None)
        else:
            self.showFullScreen()

    def escape(self):
        if self.dw and self.dw.view._autoscroll.isActive():
            self.dw.view.toggle_autoscroll(False)
            self.autoscroll_btn.setChecked(False)
            return
        if self.isFullScreen():
            self.showNormal()
            return
        if self.dw:
            self.set_tool("select")

    def undo(self):
        if self.dw:
            self.dw.undo()
            self._update_state()

    def redo(self):
        if self.dw:
            self.dw.redo()
            self._update_state()

    # ============================================================ acciones
    def do(self, a):
        dw = self.dw
        if dw is None:
            return
        v = dw.view
        if a == "organize":
            if not dw.organizer_visible():
                self.set_tool("select")
            dw.show_organizer(not dw.organizer_visible())
        elif a == "rotate-right":
            dw.rotate(90)
        elif a == "rotate-left":
            dw.rotate(-90)
        elif a == "find":
            dw.show_side(3)
            dw.search.focus(v.selected_text() or None)
        elif a == "print":
            self.print_doc(dw)
        elif a == "annots-panel":
            dw.show_side(2)
        elif a == "toggle-annots":
            dw.annots.toggle.toggle()
            self.flash("Anotaciones ocultas" if not dw.rm.show_annots else "Anotaciones visibles")
        elif a == "replace":
            dw.replace_dialog()
        elif a in ("watermark", "header", "footer", "number"):
            dw.page_text(a)
        elif a == "bookmark-add":
            dw.show_side(1)
            dw.bookmarks.add()
        elif a == "signatures":
            if dw.choose_signature():
                self.set_tool("signature")
        elif a == "toggle-fields":
            v.show_fields = not v.show_fields
            v.viewport().update()
        elif a == "blank":
            dw.insert_blank()
        elif a == "insert-file":
            dw.insert_file()
        elif a == "merge":
            dw.insert_file(at=len(dw.document))
        elif a == "duplicate":
            dw.duplicate_pages()
        elif a == "extract":
            dw.extract_pages()
        elif a == "delete-pages":
            dw.delete_pages()
        elif a == "crop-margins":
            dw.crop_dialog()
        elif a == "split":
            dw.split()
        elif a.startswith("export:"):
            self.export(dw, a.split(":")[1])
        elif a == "to-pdf":
            self.home_tool("Archivo a PDF")
        elif a == "encrypt":
            self.encrypt(dw)
        elif a == "decrypt":
            self.decrypt(dw)
        elif a == "compare":
            self.compare(dw)
        elif a == "inspector":
            on = dw.toggle_inspector()
            self.flash("Inspector de propiedades visible (Ctrl+Mayús+I)" if on else "Inspector oculto")
        elif a == "digital-sign":
            dw.digital_sign()
        elif a == "verify-sign":
            dw.verify_signatures()
        elif a == "apply-redact":
            dw.apply_redactions()
        elif a == "scrub":
            dw.scrub_metadata()
        elif a == "flatten":
            dw.flatten()
        elif a == "ocr":
            dw.ocr()
        elif a == "compress":
            self.compress_current(dw)
        elif a == "batch":
            self.batch()
        elif a == "speak":
            if self.reader.active:
                self.reader.stop()
                self.speak_btn.setChecked(False)
            elif self.reader.available():
                self.reader.start(dw)
                self.speak_btn.setChecked(True)
            else:
                self.speak_btn.setChecked(False)
                QMessageBox.information(self, APP_NAME, "Instala speech-dispatcher o espeak-ng para la lectura en voz alta.")
        elif a == "autoscroll":
            on = v.toggle_autoscroll()
            self.autoscroll_btn.setChecked(on)
            if on:
                sp, ok = QInputDialog.getInt(self, "Desplazamiento automático", "Velocidad (1-20):",
                                             v.autoscroll_speed, 1, 20)
                if ok:
                    v.autoscroll_speed = sp
                self.flash("Desplazamiento automático: Esc para detener")
        elif a == "present":
            self._present = PresentationWindow(dw, v.current)
            self._present.setScreen(self.screen())     # pantalla completa en el monitor de la ventana
            self._present.showFullScreen()
        elif a == "properties":
            self.properties(dw)

    def _need_doc(self):
        if self.dw is None:
            QMessageBox.information(self, APP_NAME, "Abre un documento primero.")
            return False
        return True

    def export(self, dw, fmt):
        name = Path(dw.document.name).stem
        if fmt in ("PNG", "JPEG"):
            folder = QFileDialog.getExistingDirectory(self, "Carpeta para las imágenes",
                                                      str(Path(dw.document.path or Path.home()).parent))
            if not folder:
                return
            dpi, ok = QInputDialog.getInt(self, "Resolución", "PPP (DPI):", 150, 36, 600)
            if not ok:
                return
            out = str(Path(folder) / f"{name}.{'png' if fmt == 'PNG' else 'jpg'}")
            opts = {"dpi": dpi, "overwrite": True}
        else:
            opts = {"overwrite": True}
            if fmt == "MD":
                dlg = dialogs.MarkdownDialog(self)
                if dlg.exec() != QDialog.Accepted:
                    return
                opts["markdown"] = {**dlg.values(), "source": Path(dw.document.path or name).name}
            ext = convert.EXPORT_EXT[fmt]
            out = dw.ask_save_path(f"Exportar a {convert.EXPORT_FORMATS[fmt]}", f"{name}.{ext}",
                                   f"{fmt} (*.{ext})")
            if not out:
                return
        src, tmp = dw.temp_copy()
        self._run_task({"kind": "op", "op": f"export:{fmt}", "src": src, "out": out, "options": opts},
                       f"Exportar a {fmt}", lambda r: self.flash(f"Exportado: {out}"), cleanup=tmp)

    def _run_task(self, job, title, on_done, cleanup=None):
        task = Task(job, self, title, f"{title}…", dialog_parent=self)

        def fin(res):
            if cleanup and os.path.exists(cleanup):
                os.unlink(cleanup)
            on_done(res)

        def fail(msg):
            if cleanup and os.path.exists(cleanup):
                os.unlink(cleanup)
            if msg != "Cancelado":
                QMessageBox.warning(self, title, msg)
        task.finished.connect(fin)
        task.failed.connect(fail)
        task.start()
        return task

    def compress_current(self, dw):
        level, ok = QInputDialog.getItem(self, "Comprimir", "Nivel de compresión:", ["baja", "media", "alta"], 1,
                                         False)
        if not ok:
            return
        out = dw.ask_save_path("Guardar comprimido", f"{Path(dw.document.name).stem}-comprimido.pdf")
        if not out:
            return
        src, tmp = dw.temp_copy()

        def done(r):
            b, a = r["before"], r["after"]
            QMessageBox.information(self, "Comprimir", f"Tamaño: {b / 1e6:.2f} MB → {a / 1e6:.2f} MB "
                                                       f"({(1 - a / max(b, 1)) * 100:.0f}% menos)\n{out}")
        self._run_task({"kind": "op", "op": "compress", "src": src, "out": out,
                        "options": {"level": level, "overwrite": True}}, "Comprimir", done, cleanup=tmp)

    def encrypt(self, dw):
        dlg = dialogs.PasswordDialog("Proteger con contraseña", parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        out = dw.ask_save_path("Guardar protegido", f"{Path(dw.document.name).stem}-protegido.pdf")
        if not out:
            return
        perm = (pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM
                | pymupdf.PDF_PERM_ACCESSIBILITY | pymupdf.PDF_PERM_PRINT_HQ)
        try:
            dw.document.write_to(out, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=dlg.pw.text(),
                                 owner_pw=dlg.pw.text(), permissions=perm)
            self.flash(f"Guardado con cifrado AES-256: {out}")
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, str(e))

    def decrypt(self, dw):
        if not dw.document.encrypted:
            QMessageBox.information(self, APP_NAME, "Este documento no tiene contraseña.")
            return
        out = dw.ask_save_path("Guardar sin contraseña", f"{Path(dw.document.name).stem}-sin-clave.pdf")
        if out:
            try:
                dw.document.write_to(out, encryption=pymupdf.PDF_ENCRYPT_NONE)
                self.flash(f"Guardado sin contraseña: {out}")
            except Exception as e:
                QMessageBox.warning(self, APP_NAME, str(e))

    def batch(self, preset=None):
        dlg = dialogs.BatchDialog(tools.BATCH_OPS, self)
        if preset:
            i = dlg.op.findData(preset)
            if i >= 0:
                dlg.op.setCurrentIndex(i)
        if dlg.exec() != QDialog.Accepted:
            return
        files, op, folder, opts = dlg.values()
        self.run_batch(files, op, folder, opts, "Procesamiento por lotes")

    def run_batch(self, files, op, folder, opts, title, modal=True):
        """Lote en el proceso de trabajo con diálogo de progreso por archivo y cancelación."""
        dlg = dialogs.BatchRunDialog(title, files, folder, self)
        task = Task({"kind": "batch", "files": files, "op": op, "folder": folder, "options": opts}, self)
        dlg.attach(task)
        self._batch_dialog = dlg
        task.start()
        if modal:
            dlg.exec()
        else:
            dlg.show()
        return dlg

    def compare(self, dw, other=None):
        """Compara el documento actual (original) con otra versión y abre el informe."""
        if other is None:
            other, _ = QFileDialog.getOpenFileName(self, "Comparar con la versión revisada",
                                                   str(Path(dw.document.path or Path.home()).parent), "PDF (*.pdf)")
            if not other:
                return None
        src, tmp = dw.temp_copy()
        fd, out = tempfile.mkstemp(prefix="pdfstudio-cmp-", suffix=".pdf")
        os.close(fd)

        def done(r):
            try:
                doc = Document(data=Path(out).read_bytes())
            finally:
                os.unlink(out)
            doc.untitled = f"Comparación — {Path(dw.document.name).stem} vs {Path(other).stem}.pdf"
            ndw = self._add_doc(doc)
            ndw.compare_result = r
            self.doc_tabs.setTabText(self.doc_tabs.currentIndex(), ndw.title)
            self.flash(f"Similitud del texto {r['similarity'] * 100:.1f} % · {r['changes']} cambios de texto · "
                       f"{r['visual']} diferencias visuales", 8000)

        def fail_cleanup():
            if os.path.exists(out):
                os.unlink(out)
        task = self._run_task({"kind": "compare", "a": src, "b": other, "out": out}, "Comparar documentos", done,
                              cleanup=tmp)
        task.failed.connect(lambda *_: fail_cleanup())
        return task

    def properties(self, dw):
        d = dw.document.doc
        info = [("Archivo", dw.document.path or "—"), ("Páginas", len(d)), ("Versión PDF", d.metadata.get("format")),
                ("Cifrado", d.metadata.get("encryption") or "No"),
                ("Tamaño de página", f"{d[0].rect.width:.0f} × {d[0].rect.height:.0f} pt"),
                ("Formularios", "Sí" if d.is_form_pdf else "No")]
        if dw.document.path and Path(dw.document.path).exists():
            info.insert(1, ("Tamaño", f"{Path(dw.document.path).stat().st_size / 1e6:.2f} MB"))
        dlg = dialogs.MetadataDialog(d.metadata, info, self)
        if dlg.exec() == QDialog.Accepted:
            vals = dlg.values()
            dw.run_edit("Propiedades", lambda doc: doc.set_metadata({**doc.metadata, **vals}), structure=True)

    def print_doc(self, dw):
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        printer = QPrinter(QPrinter.HighResolution)
        printer.setDocName(dw.document.name)
        printer.setFromTo(1, len(dw.document))
        dlg = QPrintDialog(printer, self)
        dlg.setOption(QPrintDialog.PrintPageRange, True)
        dlg.setOption(QPrintDialog.PrintCurrentPage, True)
        dlg.setMinMax(1, len(dw.document))
        if dlg.exec() != QDialog.Accepted:
            return
        n = len(dw.document)
        if printer.printRange() == QPrinter.PageRange:
            pages = list(range(printer.fromPage() - 1, min(printer.toPage(), n)))
        elif printer.printRange() == QPrinter.CurrentPage:
            pages = [dw.view.current]
        else:
            pages = list(range(n))
        if self.render_to_printer(printer, dw, pages):
            self.flash("Documento enviado a la impresora")

    def render_to_printer(self, printer, dw, pages):
        from PySide6.QtCore import QRect as _R
        from PySide6.QtWidgets import QProgressDialog
        prog = QProgressDialog("Imprimiendo…", "Cancelar", 0, len(pages), self)
        prog.setMinimumDuration(300)
        q = QPainter()
        if not q.begin(printer):
            prog.close()
            QMessageBox.warning(self, APP_NAME, "No se pudo iniciar la impresión")
            return False
        dpi = min(printer.resolution(), 300)
        try:
            for k, pno in enumerate(pages):
                if prog.wasCanceled():
                    break
                if k:
                    printer.newPage()
                page = dw.document.page(pno)
                img = pix_to_qimage(page.get_pixmap(dpi=dpi, alpha=False, annots=dw.rm.show_annots))
                r = q.viewport()
                sc = min(r.width() / img.width(), r.height() / img.height())
                w, h = int(img.width() * sc), int(img.height() * sc)
                q.drawImage(_R((r.width() - w) // 2, (r.height() - h) // 2, w, h), img)
                prog.setValue(k + 1)
                QApplication.processEvents()
        finally:
            q.end()
            prog.close()
        return True

    # ======================================================== inicio: tools
    def home_tool(self, name):
        last = self.settings.value("last_dir", str(Path.home()))
        fmt = {"PDF a Word": "DOCX", "PDF a Excel": "XLSX", "PDF a PPT": "PPTX", "PDF a PNG": "PNG",
               "PDF a JPEG": "JPEG", "PDF a imagen": "PNG", "PDF a TXT": "TXT", "PDF a RTF": "RTF",
               "PDF a HTML": "HTML", "PDF a XML": "XML", "PDF a Markdown": "MD"}
        if name in fmt:
            fs, _ = QFileDialog.getOpenFileNames(self, name, last, "PDF (*.pdf)")
            if not fs:
                return
            opts = {}
            if fmt[name] == "MD":
                dlg = dialogs.MarkdownDialog(self)
                if dlg.exec() != QDialog.Accepted:
                    return
                opts["markdown"] = dlg.values()
            folder = QFileDialog.getExistingDirectory(self, "Carpeta de salida", str(Path(fs[0]).parent))
            if not folder:
                return
            self.run_batch(fs, f"export:{fmt[name]}", folder, opts, name)
        elif name in ("Word a PDF", "Excel a PDF", "PPT a PDF", "Imagen a PDF", "TXT a PDF", "HTML a PDF",
                      "Archivo a PDF"):
            filt = {"Word a PDF": "Word (*.doc *.docx *.odt *.rtf)", "Excel a PDF": "Excel (*.xls *.xlsx *.ods *.csv)",
                    "PPT a PDF": "PowerPoint (*.ppt *.pptx *.odp)",
                    "Imagen a PDF": "Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)",
                    "TXT a PDF": "Texto (*.txt)", "HTML a PDF": "HTML (*.html *.htm)"}.get(name, "Todos (*)")
            fs, _ = QFileDialog.getOpenFileNames(self, name, last, filt)
            if not fs:
                return
            if name == "Imagen a PDF" and len(fs) > 1:
                out, _ = QFileDialog.getSaveFileName(self, "Guardar PDF", str(Path(fs[0]).with_suffix(".pdf")),
                                                     "PDF (*.pdf)")
                if out:
                    try:
                        convert.images_to_pdf(fs, out if out.lower().endswith(".pdf") else out + ".pdf")
                        self.open_path(out)
                    except Exception as e:
                        QMessageBox.warning(self, name, str(e))
                return
            for f in fs:
                self._convert_and_open(f)
        elif name == "Unir PDF":
            fs, _ = QFileDialog.getOpenFileNames(self, "Unir: elige los archivos en orden", last,
                                                 "PDF e imágenes (*.pdf *.png *.jpg *.jpeg)")
            if len(fs) < 2:
                return
            out, _ = QFileDialog.getSaveFileName(self, "Guardar unión", str(Path(fs[0]).parent / "unido.pdf"),
                                                 "PDF (*.pdf)")
            if out:
                try:
                    ops.merge_files(fs, out if out.lower().endswith(".pdf") else out + ".pdf")
                    self.open_path(out)
                except Exception as e:
                    QMessageBox.warning(self, name, str(e))
        elif name in ("Dividir PDF",):
            f, _ = QFileDialog.getOpenFileName(self, name, last, "PDF (*.pdf)")
            if f and (dw := self.open_path(f)):
                dw.split()
        elif name in ("Comprimir PDF", "Proteger PDF", "OCR"):
            self.batch({"Comprimir PDF": "compress", "Proteger PDF": "encrypt", "OCR": "ocr"}[name])
        elif name == "Procesamiento por lotes":
            self.batch()
        elif name in ("Editar PDF", "Firmar PDF", "Organizar páginas"):
            f, _ = QFileDialog.getOpenFileName(self, name, last, "PDF (*.pdf)")
            if f and (dw := self.open_path(f)):
                if name == "Editar PDF":
                    self.categories.setCurrentIndex(2)
                    self.set_tool("edit")
                elif name == "Firmar PDF":
                    dw.choose_signature()
                else:
                    self.do("organize")
        elif name == "Quitar contraseña":
            f, _ = QFileDialog.getOpenFileName(self, name, last, "PDF (*.pdf)")
            if f and (dw := self.open_path(f)):
                self.decrypt(dw)

    def _batch_report(self, title, res, folder):
        ok = sum(1 for r in res if r.get("ok"))
        bad = [r for r in res if not r.get("ok")]
        msg = f"{ok} de {len(res)} archivos convertidos en:\n{folder}"
        if bad:
            msg += "\n\n" + "\n".join(f"• {Path(r['src']).name}: {r['error']}" for r in bad[:10])
        QMessageBox.information(self, title, msg)

    def _convert_and_open(self, src):
        import tempfile
        out = str(Path(tempfile.mkdtemp(prefix="pdfstudio-")) / (Path(src).stem + ".pdf"))

        def done(r):
            dw = self.open_path(r["out"]) if r else None
            if dw:
                dw.document.path = None   # forzar «Guardar como»
                dw.document._saved_id = "converted"
                self._update_state()
                self.flash("Convertido. Usa Guardar para elegir dónde conservar el PDF.")
        self._run_task({"kind": "op", "op": "to_pdf", "src": src, "out": out, "options": {}}, "Convertir a PDF",
                       done)

    def about(self):
        QMessageBox.about(self, "Acerca de PDF Studio",
                          f"<b>PDF Studio {__version__}</b><br>Editor PDF nativo para Linux (PySide6 + PyMuPDF).<br><br>"
                          "Licencia: AGPL-3.0-or-later (requerida por PyMuPDF/MuPDF).<br>"
                          "Componentes: Qt/PySide6 (LGPL-3.0), PyMuPDF/MuPDF (AGPL-3.0), python-docx, openpyxl, "
                          "python-pptx (MIT), Tesseract (Apache-2.0, externo), LibreOffice (MPL-2.0, externo).<br>"
                          "Iconos propios del proyecto.")

    # ============================================================ arrastrar
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.open_path(u.toLocalFile())
