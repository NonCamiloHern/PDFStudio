"""Pantalla inicial: herramientas, conversiones y archivos recientes con miniaturas reales."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pymupdf
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QStackedWidget, QTabBar, QVBoxLayout, QWidget, QAbstractItemView)

from .. import __version__
from . import icons, theme

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "pdfstudio" / "thumbs"

GROUPS = {
    "Populares": [("PDF a Word", "word"), ("PDF a Markdown", "md"), ("Comprimir PDF", "compress"), ("Unir PDF", "merge"),
                  ("Dividir PDF", "split"), ("OCR", "ocr"), ("Proteger PDF", "lock"), ("PDF a imagen", "img-file"),
                  ("Imagen a PDF", "to-pdf")],
    "Convertir desde PDF": [("PDF a Word", "word"), ("PDF a Excel", "excel"), ("PDF a PPT", "ppt"),
                            ("PDF a PNG", "img-file"), ("PDF a JPEG", "img-file"), ("PDF a TXT", "txt"),
                            ("PDF a RTF", "txt"), ("PDF a HTML", "html"), ("PDF a XML", "xml"),
                            ("PDF a Markdown", "md")],
    "Convertir a PDF": [("Word a PDF", "word"), ("Excel a PDF", "excel"), ("PPT a PDF", "ppt"),
                        ("Imagen a PDF", "img-file"), ("TXT a PDF", "txt"), ("HTML a PDF", "html")],
    "Organizar": [("Unir PDF", "merge"), ("Dividir PDF", "split"), ("Comprimir PDF", "compress"),
                  ("Procesamiento por lotes", "batch")],
    "Seguridad": [("Proteger PDF", "lock"), ("Quitar contraseña", "unlock"), ("OCR", "ocr")],
}


def recent_thumb(path: str):
    """Miniatura de la primera página, cacheada en disco por ruta+fecha."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    key = hashlib.sha1(f"{p}:{st.st_mtime_ns}:{st.st_size}".encode()).hexdigest()
    f = CACHE / f"{key}.png"
    if f.exists():
        return QImage(str(f))
    try:
        with pymupdf.open(str(p)) as d:
            if d.needs_pass or not len(d):
                return None
            page = d[0]
            pix = page.get_pixmap(matrix=pymupdf.Matrix(110 / page.rect.width, 110 / page.rect.width), alpha=False)
            CACHE.mkdir(parents=True, exist_ok=True)
            pix.save(str(f))
        return QImage(str(f))
    except Exception:
        return None


class HomePage(QWidget):
    openRequested = Signal()
    openPath = Signal(str)
    newRequested = Signal()
    toolRequested = Signal(str)
    clearRecent = Signal()
    removeRecent = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Home")
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        side = QFrame()
        side.setObjectName("HomeSide")
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(20, 28, 20, 20)
        sl.setSpacing(10)
        self.logo = QLabel()
        self.logo.setAlignment(Qt.AlignCenter)
        sl.addWidget(self.logo)
        name = QLabel("PDF Studio")
        name.setObjectName("Title")
        name.setAlignment(Qt.AlignCenter)
        sl.addWidget(name)
        sl.addSpacing(16)
        self.open_btn = QPushButton("  Abrir archivo")
        self.open_btn.setObjectName("Primary")
        self.open_btn.setMinimumHeight(40)
        self.open_btn.clicked.connect(self.openRequested.emit)
        sl.addWidget(self.open_btn)
        self.new_btn = QPushButton("  PDF en blanco")
        self.new_btn.setMinimumHeight(36)
        self.new_btn.clicked.connect(self.newRequested.emit)
        sl.addWidget(self.new_btn)
        sl.addStretch()
        ver = QLabel(f"Versión {__version__}\nNativa · PySide6 · PyMuPDF")
        ver.setObjectName("Muted")
        ver.setAlignment(Qt.AlignCenter)
        sl.addWidget(ver)
        root.addWidget(side)

        main = QVBoxLayout()
        main.setContentsMargins(28, 22, 28, 18)
        main.setSpacing(12)
        root.addLayout(main, 1)
        seg_row = QHBoxLayout()
        seg_row.addStretch()
        self.tabs = QTabBar()
        self.tabs.setObjectName("Segments")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        seg_row.addWidget(self.tabs)
        seg_row.addStretch()
        main.addLayout(seg_row)
        self.pages = QStackedWidget()
        self.pages.setMaximumHeight(250)
        self._tiles = []
        for title, tools in GROUPS.items():
            self.tabs.addTab(title)
            w = QWidget()
            g = QGridLayout(w)
            g.setSpacing(12)
            g.setContentsMargins(0, 6, 0, 6)
            for i, (name, ic) in enumerate(tools):
                b = QPushButton(name)
                b.setObjectName("Tile")
                b.setMinimumHeight(60)
                b.setIconSize(QSize(26, 26))
                b.setProperty("icon_name", ic)
                b.clicked.connect(lambda _=False, n=name: self.toolRequested.emit(n))
                g.addWidget(b, i // 4, i % 4)
                self._tiles.append(b)
            g.setRowStretch(3, 1)
            self.pages.addWidget(w)
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        main.addWidget(self.pages)
        rr = QHBoxLayout()
        lab = QLabel("Recientes")
        lab.setObjectName("Section")
        rr.addWidget(lab)
        rr.addStretch()
        clear = QPushButton("Limpiar lista")
        clear.setObjectName("Flat")
        clear.clicked.connect(self.clearRecent.emit)
        rr.addWidget(clear)
        main.addLayout(rr)
        self.recent = QListWidget()
        self.recent.setViewMode(QListWidget.IconMode)
        self.recent.setIconSize(QSize(110, 140))
        self.recent.setGridSize(QSize(150, 200))
        self.recent.setResizeMode(QListWidget.Adjust)
        self.recent.setMovement(QListWidget.Static)
        self.recent.setWordWrap(True)
        self.recent.setSelectionMode(QAbstractItemView.SingleSelection)
        self.recent.itemActivated.connect(lambda it: self.openPath.emit(it.data(Qt.UserRole)))
        self.recent.itemDoubleClicked.connect(lambda it: self.openPath.emit(it.data(Qt.UserRole)))
        self.recent.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._menu)
        main.addWidget(self.recent, 1)
        self._pending = []
        self._thumb_timer = QTimer(self)
        self._thumb_timer.timeout.connect(self._next_thumb)
        self.apply_theme()

    def apply_theme(self):
        c = theme.colors()
        self.logo.setPixmap(icons.icon("app", c["accent"], 160).pixmap(84, 84))
        self.open_btn.setIcon(icons.icon("open", "#ffffff"))
        self.new_btn.setIcon(icons.icon("new"))
        for b in self._tiles:
            b.setIcon(icons.icon(b.property("icon_name"), c["accent"]))

    def set_recent(self, paths):
        self.recent.clear()
        self._pending = []
        placeholder = icons.icon("pdf", theme.colors()["muted"], 110)
        for p in paths:
            f = Path(p)
            if not f.is_file():
                continue
            it = QListWidgetItem(placeholder, f.name)
            it.setData(Qt.UserRole, str(f))
            it.setToolTip(f"{f}\n{f.stat().st_size / 1024 / 1024:.1f} MB")
            self.recent.addItem(it)
            self._pending.append(it)
        if self._pending:
            self._thumb_timer.start(0)

    def _next_thumb(self):
        if not self._pending:
            self._thumb_timer.stop()
            return
        it = self._pending.pop(0)
        try:
            img = recent_thumb(it.data(Qt.UserRole))
            if img is not None and not img.isNull():
                it.setIcon(QIcon(QPixmap.fromImage(img)))
        except RuntimeError:
            pass   # el elemento fue eliminado

    def _menu(self, pos):
        it = self.recent.itemAt(pos)
        if not it:
            return
        m = QMenu(self)
        path = it.data(Qt.UserRole)
        m.addAction("Abrir", lambda: self.openPath.emit(path))
        m.addAction("Abrir carpeta contenedora", lambda: __import__("subprocess").Popen(
            ["xdg-open", str(Path(path).parent)]))
        m.addAction("Quitar de recientes", lambda: self.removeRecent.emit(path))
        m.exec(self.recent.viewport().mapToGlobal(pos))
