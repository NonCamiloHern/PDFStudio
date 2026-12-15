"""Pantalla inicial (estilo macOS/Acrobat): barra lateral con Abrir/Crear y
navegación, herramientas rápidas en tarjetas, recientes en lista o cuadrícula
con miniaturas reales y la lista completa de herramientas por categorías."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pymupdf
import time

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea, QStackedWidget,
                               QTabBar, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import __version__
from . import icons, theme

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "pdfstudio" / "thumbs"

# Herramientas rápidas: (nombre, icono, color de la insignia, descripción)
QUICK = [
    ("Editar PDF", "edit-text", "#ff9f0a", "Edita texto e imágenes directamente en la página"),
    ("PDF a Word", "word", "#0a84ff", "Convierte a Word, Excel, PowerPoint e imágenes"),
    ("PDF a Markdown", "md", "#5e5ce6", "Texto estructurado para IA y documentación"),
    ("OCR", "ocr", "#30b0c7", "Reconoce texto en escaneados (varios idiomas)"),
    ("Firmar PDF", "signature", "#bf5af2", "Firma manuscrita, de imagen o de texto"),
    ("Unir PDF", "merge", "#34c759", "Combina varios archivos en un único PDF"),
]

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


def _badge(name, color, size=40):
    """Icono sobre insignia redondeada con el color tenue (estilo macOS)."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    q = QPainter(pm)
    q.setRenderHint(QPainter.Antialiasing)
    bg = QColor(color)
    bg.setAlpha(46 if theme.is_dark() else 30)
    q.setPen(Qt.NoPen)
    q.setBrush(bg)
    q.drawRoundedRect(0, 0, size, size, size * .28, size * .28)
    ic = icons.icon(name, color, size)
    m = size * .22
    ic.paint(q, int(m), int(m), int(size - 2 * m), int(size - 2 * m))
    q.end()
    return pm


class QuickCard(QFrame):
    clicked = Signal(str)

    def __init__(self, name, icon_name, color, desc, parent=None):
        super().__init__(parent)
        self.setObjectName("QuickCard")
        self.setCursor(Qt.PointingHandCursor)
        self.name, self.icon_name, self.color = name, icon_name, color
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(6)
        self.badge = QLabel()
        lay.addWidget(self.badge)
        t = QLabel(name)
        t.setObjectName("CardTitle")
        lay.addWidget(t)
        d = QLabel(desc)
        d.setObjectName("Muted")
        d.setWordWrap(True)
        lay.addWidget(d)
        lay.addStretch()
        self.setMinimumSize(108, 128)
        self.setToolTip(desc)

    def refresh(self):
        self.badge.setPixmap(_badge(self.icon_name, self.color))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            n = self.name
            QTimer.singleShot(0, lambda: self.clicked.emit(n))   # diferido (regla de estabilidad)
        super().mouseReleaseEvent(e)


def _age(ts):
    d = time.time() - ts
    if d < 60:
        return "Ahora"
    if d < 3600:
        return f"Hace {int(d // 60)} min"
    if d < 86400:
        return f"Hace {int(d // 3600)} h"
    if d < 86400 * 7:
        return f"Hace {int(d // 86400)} d"
    return time.strftime("%d/%m/%Y", time.localtime(ts))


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
        # ------------------------------------------------------------ lateral
        side = QFrame()
        side.setObjectName("HomeSide")
        side.setFixedWidth(232)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 18, 16, 16)
        sl.setSpacing(8)
        brand = QHBoxLayout()
        brand.setSpacing(8)
        self.logo = QLabel()
        brand.addWidget(self.logo)
        name = QLabel("PDF Studio")
        name.setObjectName("Brand")
        brand.addWidget(name)
        brand.addStretch()
        sl.addLayout(brand)
        sl.addSpacing(10)
        self.open_btn = QPushButton("  Abrir PDF")
        self.open_btn.setObjectName("Primary")
        self.open_btn.setMinimumHeight(38)
        self.open_btn.clicked.connect(self.openRequested.emit)
        sl.addWidget(self.open_btn)
        self.new_btn = QPushButton("  Crear PDF")
        self.new_btn.setMinimumHeight(34)
        cm = QMenu(self.new_btn)
        cm.addAction("PDF en blanco", self.newRequested.emit)
        cm.addAction("Desde imágenes…", lambda: self.toolRequested.emit("Imagen a PDF"))
        cm.addAction("Desde Word, Excel, PowerPoint, TXT…", lambda: self.toolRequested.emit("Archivo a PDF"))
        cm.addAction("Unir varios PDF…", lambda: self.toolRequested.emit("Unir PDF"))
        self.new_btn.setMenu(cm)
        sl.addWidget(self.new_btn)
        sl.addSpacing(14)
        self.nav = QListWidget()
        self.nav.setObjectName("Nav")
        self.nav.setIconSize(QSize(18, 18))
        for label, ic in (("Inicio", "home"), ("Todas las herramientas", "grid"), ("Recientes", "recent")):
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, ic)
            self.nav.addItem(it)
        self.nav.setFixedHeight(3 * 36 + 6)
        self.nav.setCurrentRow(0)
        sl.addWidget(self.nav)
        sl.addStretch()
        ver = QLabel(f"Versión {__version__}\nNativa · PySide6 · PyMuPDF")
        ver.setObjectName("Muted")
        sl.addWidget(ver)
        root.addWidget(side)

        # ------------------------------------------------------------ principal
        self.views = QStackedWidget()
        root.addWidget(self.views, 1)
        # Inicio
        home = QWidget()
        hl = QVBoxLayout(home)
        hl.setContentsMargins(32, 24, 32, 18)
        hl.setSpacing(12)
        hr = QHBoxLayout()
        t = QLabel("Herramientas rápidas")
        t.setObjectName("H2")
        hr.addWidget(t)
        hr.addStretch()
        allb = QPushButton("Ver todas")
        allb.setObjectName("Flat")
        allb.clicked.connect(lambda: self.nav.setCurrentRow(1))
        hr.addWidget(allb)
        hl.addLayout(hr)
        cards = QGridLayout()
        cards.setSpacing(12)
        self.cards = []
        for i, (n, ic, col, desc) in enumerate(QUICK):
            c = QuickCard(n, ic, col, desc)
            c.clicked.connect(self.toolRequested.emit)
            cards.addWidget(c, 0, i)
            cards.setColumnStretch(i, 1)
            self.cards.append(c)
        hl.addLayout(cards)
        hl.addSpacing(8)
        rr = QHBoxLayout()
        lab = QLabel("Recientes")
        lab.setObjectName("H2")
        rr.addWidget(lab)
        rr.addStretch()
        self.view_list = QToolButton()
        self.view_grid = QToolButton()
        for b, tip, ic in ((self.view_list, "Lista", "list"), (self.view_grid, "Cuadrícula", "grid")):
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setProperty("icon_name", ic)
            b.setIconSize(QSize(16, 16))
            rr.addWidget(b)
        self.view_list.setChecked(True)
        self.view_list.clicked.connect(lambda: self._set_recent_mode(0))
        self.view_grid.clicked.connect(lambda: self._set_recent_mode(1))
        clear = QPushButton("Limpiar")
        clear.setObjectName("Flat")
        clear.clicked.connect(self.clearRecent.emit)
        rr.addWidget(clear)
        hl.addLayout(rr)
        self.recent_stack = QStackedWidget()
        self.table = QTreeWidget()
        self.table.setObjectName("RecentTable")
        self.table.setColumnCount(4)
        self.table.setHeaderLabels(["Nombre", "Carpeta", "Modificado", "Tamaño"])
        self.table.setRootIsDecorated(False)
        self.table.setIconSize(QSize(30, 38))
        self.table.setUniformRowHeights(True)
        self.table.setAlternatingRowColors(False)
        hh = self.table.header()
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.itemActivated.connect(lambda it, _c: self.openPath.emit(it.data(0, Qt.UserRole)))
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(
            lambda pos: self._menu_for((it := self.table.itemAt(pos)) and it.data(0, Qt.UserRole), self.table, pos))
        self.recent_stack.addWidget(self.table)
        self.recent = QListWidget()
        self.recent.setObjectName("RecentGrid")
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
        self.recent.customContextMenuRequested.connect(
            lambda pos: self._menu_for((it := self.recent.itemAt(pos)) and it.data(Qt.UserRole), self.recent, pos))
        self.recent_stack.addWidget(self.recent)
        self.empty = QLabel("Aún no hay documentos recientes.\nAbre un PDF o arrástralo a esta ventana.")
        self.empty.setObjectName("Muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.recent_stack.addWidget(self.empty)
        hl.addWidget(self.recent_stack, 1)
        self.views.addWidget(home)

        # Todas las herramientas
        allw = QWidget()
        al = QVBoxLayout(allw)
        al.setContentsMargins(32, 24, 32, 18)
        al.setSpacing(12)
        t2 = QLabel("Todas las herramientas")
        t2.setObjectName("H2")
        al.addWidget(t2)
        seg_row = QHBoxLayout()
        self.tabs = QTabBar()
        self.tabs.setObjectName("Segments")
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setElideMode(Qt.ElideNone)
        seg_row.addWidget(self.tabs)
        seg_row.addStretch()
        al.addLayout(seg_row)
        self.pages = QStackedWidget()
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
                b.setMinimumHeight(58)
                b.setIconSize(QSize(30, 30))
                b.setProperty("icon_name", ic)
                b.clicked.connect(lambda _=False, n=name: self.toolRequested.emit(n))
                g.addWidget(b, i // 4, i % 4)
                self._tiles.append(b)
            g.setRowStretch(4, 1)
            self.pages.addWidget(w)
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        al.addWidget(self.pages, 1)
        self.views.addWidget(allw)
        self.nav.currentRowChanged.connect(self._nav)
        self._paths = []
        self._mode = 0
        self._pending = []
        self._thumb_timer = QTimer(self)
        self._thumb_timer.timeout.connect(self._next_thumb)
        self.apply_theme()

    # ------------------------------------------------------------------ vista
    def _nav(self, row):
        if row == 1:
            self.views.setCurrentIndex(1)
        else:
            self.views.setCurrentIndex(0)
            if row == 2:
                self._set_recent_mode(self._mode)
                self.recent_stack.setFocus()

    def _set_recent_mode(self, mode):
        self._mode = mode
        self.recent_stack.setCurrentIndex(mode if self._paths else 2)
        self.view_list.setChecked(mode == 0)
        self.view_grid.setChecked(mode == 1)

    def apply_theme(self):
        c = theme.colors()
        self.logo.setPixmap(icons.icon("app", c["accent"], 64).pixmap(30, 30))
        self.open_btn.setIcon(icons.icon("open", c["accent_text"]))
        self.new_btn.setIcon(icons.icon("new"))
        for b in self._tiles:
            b.setIcon(QIcon(_badge(b.property("icon_name"), c["accent"], 30)))
        for card in self.cards:
            card.refresh()
        for b in (self.view_list, self.view_grid):
            b.setIcon(icons.icon(b.property("icon_name"), c["muted"]))
        for i in range(self.nav.count()):
            it = self.nav.item(i)
            it.setIcon(icons.icon(it.data(Qt.UserRole), c["muted"]))

    def set_recent(self, paths):
        self.recent.clear()
        self.table.clear()
        self._pending = []
        self._paths = []
        c = theme.colors()
        placeholder = icons.icon("pdf", c["muted"], 110)
        for p in paths:
            f = Path(p)
            if not f.is_file():
                continue
            st = f.stat()
            self._paths.append(str(f))
            it = QListWidgetItem(placeholder, f.name)
            it.setData(Qt.UserRole, str(f))
            it.setToolTip(f"{f}\n{st.st_size / 1024 / 1024:.1f} MB")
            self.recent.addItem(it)
            row = QTreeWidgetItem([f.name, str(f.parent).replace(str(Path.home()), "~"), _age(st.st_mtime),
                                   _size(st.st_size)])
            row.setData(0, Qt.UserRole, str(f))
            row.setIcon(0, placeholder)
            row.setToolTip(0, str(f))
            row.setForeground(1, QColor(c["muted"]))
            row.setForeground(2, QColor(c["muted"]))
            row.setForeground(3, QColor(c["muted"]))
            self.table.addTopLevelItem(row)
            self._pending.append((it, row))
        self._set_recent_mode(self._mode)
        if self._pending:
            self._thumb_timer.start(0)

    def _next_thumb(self):
        if not self._pending:
            self._thumb_timer.stop()
            return
        it, row = self._pending.pop(0)
        try:
            img = recent_thumb(it.data(Qt.UserRole))
            if img is not None and not img.isNull():
                ic = QIcon(QPixmap.fromImage(img))
                it.setIcon(ic)
                row.setIcon(0, ic)
        except RuntimeError:
            pass   # el elemento fue eliminado

    def _menu_for(self, path, widget, pos):
        if not path:
            return
        m = QMenu(self)
        m.addAction("Abrir", lambda: self.openPath.emit(path))
        m.addAction("Abrir carpeta contenedora", lambda: __import__("subprocess").Popen(
            ["xdg-open", str(Path(path).parent)]))
        m.addAction("Quitar de recientes", lambda: self.removeRecent.emit(path))
        m.exec(widget.viewport().mapToGlobal(pos))


def _size(n):
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / 1024 / 1024:.1f} MB"
