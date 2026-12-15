"""Paneles laterales: miniaturas, organizador de páginas, marcadores,
anotaciones y búsqueda."""
from __future__ import annotations

import json

import pymupdf
from PySide6.QtCore import (QAbstractListModel, QByteArray, QMimeData, QModelIndex, QRect, QSize, Qt, QTimer,
                            Signal)
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap, QPen, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
                               QListWidgetItem, QMenu, QStyle, QStyledItemDelegate, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget, QInputDialog)

from ..core import ops
from . import icons, theme

MIME = "application/x-pdfstudio-pages"


class ThumbModel(QAbstractListModel):
    """Modelo perezoso de páginas: la miniatura se pide al renderizador solo
    cuando la vista la necesita (páginas visibles)."""
    reorder = Signal(list)

    def __init__(self, document, rm, width, parent=None):
        super().__init__(parent)
        self.document, self.rm, self.width = document, rm, width
        self.count = len(document)
        document.add_listener(self._changed)
        rm.thumbReady.connect(self._thumb)

    def _changed(self, kind, pages):
        if kind == "structure":
            self.beginResetModel()
            self.count = len(self.document)
            self.endResetModel()
        else:
            for p in pages:
                if p < self.count:
                    i = self.index(p)
                    self.dataChanged.emit(i, i, [Qt.DecorationRole])

    def _thumb(self, p):
        if p < self.count:
            i = self.index(p)
            self.dataChanged.emit(i, i, [Qt.DecorationRole])

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.count

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = index.row()
        if role == Qt.DisplayRole:
            return str(r + 1)
        if role == Qt.DecorationRole:
            # HiDPI: miniatura con los píxeles físicos de la pantalla (nítida a 200 %)
            from PySide6.QtGui import QGuiApplication
            dpr = min(max(QGuiApplication.instance().devicePixelRatio(), 1.0), 3.0)
            return self.rm.thumbnail(r, int(self.width * dpr))
        if role == Qt.UserRole:
            return r
        return None

    def flags(self, index):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled
        return f if index.isValid() else Qt.ItemIsDropEnabled

    def supportedDropActions(self):
        return Qt.MoveAction

    def supportedDragActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, indexes):
        m = QMimeData()
        m.setData(MIME, QByteArray(json.dumps(sorted({i.row() for i in indexes})).encode()))
        return m

    def canDropMimeData(self, data, action, row, column, parent):
        return data.hasFormat(MIME)

    def dropMimeData(self, data, action, row, column, parent):
        if not data.hasFormat(MIME):
            return False
        rows = json.loads(bytes(data.data(MIME)).decode())
        if row < 0:
            row = parent.row() if parent.isValid() else self.count
        order = [i for i in range(self.count) if i not in rows]
        before = sum(1 for i in rows if i < row)
        pos = row - before
        new = order[:pos] + rows + order[pos:]
        if new != list(range(self.count)):
            QTimer.singleShot(0, lambda: self.reorder.emit(new))
        return False   # el modelo se reconstruye tras la edición

    def removeRows(self, row, count, parent=QModelIndex()):
        return False

    def detach(self):
        self.document.remove_listener(self._changed)


class ThumbDelegate(QStyledItemDelegate):
    def __init__(self, width, parent=None):
        super().__init__(parent)
        self.w = width

    def sizeHint(self, option, index):
        return QSize(self.w + 24, int(self.w * 1.414) + 34)

    def paint(self, q, option, index):
        c = theme.colors()
        r = option.rect
        sel = option.state & QStyle.State_Selected
        img = index.data(Qt.DecorationRole)
        box = QRect(r.x() + 12, r.y() + 6, self.w, int(self.w * 1.414))
        if isinstance(img, QImage) and not img.isNull():
            h = min(img.height() * self.w // max(img.width(), 1), box.height())
            w = img.width() * h // max(img.height(), 1)
            box = QRect(r.x() + (r.width() - w) // 2, r.y() + 6 + (box.height() - h) // 2, w, h)
            q.fillRect(box.adjusted(1, 1, 2, 2), QColor(0, 0, 0, 40))
            q.drawImage(box, img)
        else:
            q.fillRect(box, QColor("white"))
        if sel:
            q.setPen(QPen(QColor(c["accent"]), 2.5))
            q.setBrush(Qt.NoBrush)
            q.drawRoundedRect(box.adjusted(-3, -3, 3, 3), 4, 4)
        q.setPen(QColor(c["accent"] if sel else c["muted"]))
        f = QFont(option.font)
        f.setPointSizeF(f.pointSizeF() * .9)
        q.setFont(f)
        q.drawText(QRect(r.x(), box.bottom() + 4, r.width(), 20), Qt.AlignHCenter, index.data())


class ThumbnailPanel(QListView):
    pageActivated = Signal(int)

    def __init__(self, document, rm, organize_cb, parent=None):
        super().__init__(parent)
        self.setObjectName("Thumbs")
        self.model_ = ThumbModel(document, rm, 120, self)
        self.setModel(self.model_)
        self.setItemDelegate(ThumbDelegate(120, self))
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.model_.reorder.connect(organize_cb)
        self.clicked.connect(lambda i: self.pageActivated.emit(i.row()))
        self.activated.connect(lambda i: self.pageActivated.emit(i.row()))

    def set_current(self, pno):
        i = self.model_.index(pno)
        if not self.selectionModel().isSelected(i) or len(self.selectedIndexes()) <= 1:
            self.blockSignals(True)
            self.setCurrentIndex(i)
            self.blockSignals(False)
            self.scrollTo(i)

    def selected_pages(self):
        return sorted(i.row() for i in self.selectedIndexes())


class OrganizerView(QListView):
    """Cuadrícula de páginas con selección múltiple y arrastrar para reordenar."""
    pageActivated = Signal(int)

    def __init__(self, document, rm, organize_cb, parent=None):
        super().__init__(parent)
        self.setObjectName("Grid")
        self.model_ = ThumbModel(document, rm, 170, self)
        self.setModel(self.model_)
        self.setItemDelegate(ThumbDelegate(170, self))
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Snap)
        self.setUniformItemSizes(True)
        self.setSpacing(10)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.model_.reorder.connect(organize_cb)
        self.doubleClicked.connect(lambda i: self.pageActivated.emit(i.row()))

    def selected_pages(self):
        return sorted(i.row() for i in self.selectedIndexes())


# ================================================================ marcadores
class BookmarkPanel(QWidget):
    goTo = Signal(int, object)

    def __init__(self, dw, parent=None):
        super().__init__(parent)
        self.dw = dw
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        title = QLabel("Marcadores")
        title.setObjectName("Section")
        bar.addWidget(title)
        bar.addStretch()
        add = QToolButton()
        add.setIcon(icons.icon("plus"))
        add.setProperty("icon_name", "plus")
        add.setToolTip("Añadir marcador en la página actual")
        add.clicked.connect(self.add)
        bar.addWidget(add)
        lay.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(self._go)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree)
        self._dirty = True

    def refresh(self):
        self.tree.clear()
        toc = self.dw.document.doc.get_toc(simple=False)
        stack = [(0, self.tree.invisibleRootItem())]
        for i, e in enumerate(toc):
            lvl, title, page = e[0], e[1], e[2]
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            parent = stack[-1][1] if stack else self.tree.invisibleRootItem()
            it = QTreeWidgetItem(parent, [title])
            it.setData(0, Qt.UserRole, i)
            it.setData(0, Qt.UserRole + 1, page - 1)
            dest = e[3] if len(e) > 3 else {}
            it.setData(0, Qt.UserRole + 2, dest.get("to") if isinstance(dest, dict) else None)
            it.setToolTip(0, f"Página {page}")
            stack.append((lvl, it))
        self.tree.expandToDepth(0)
        if not toc:
            QTreeWidgetItem(self.tree, ["Sin marcadores"]).setDisabled(True)

    def _go(self, it):
        p = it.data(0, Qt.UserRole + 1)
        if p is not None and p >= 0:
            to = it.data(0, Qt.UserRole + 2)
            self.goTo.emit(p, to)

    def add(self):
        p = self.dw.view.current
        t, ok = QInputDialog.getText(self, "Marcador", "Título:", text=f"Página {p + 1}")
        if ok and t.strip():
            self.dw.run_edit("Añadir marcador", lambda d: ops.add_bookmark(d, t.strip(), p), structure=True)

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        m = QMenu(self)
        m.addAction(icons.icon("plus"), "Añadir aquí", self.add)
        if it is not None and it.data(0, Qt.UserRole) is not None:
            idx = it.data(0, Qt.UserRole)
            m.addAction(icons.icon("edit-text"), "Renombrar", lambda: self._rename(idx, it.text(0)))
            m.addAction(icons.icon("delete"), "Eliminar", lambda: self.dw.run_edit(
                "Eliminar marcador", lambda d: ops.delete_bookmark(d, idx), structure=True))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _rename(self, idx, old):
        t, ok = QInputDialog.getText(self, "Marcador", "Título:", text=old)
        if ok and t.strip():
            self.dw.run_edit("Renombrar marcador", lambda d: ops.rename_bookmark(d, idx, t.strip()), structure=True)


# ============================================================== anotaciones
class AnnotationPanel(QWidget):
    def __init__(self, dw, parent=None):
        super().__init__(parent)
        self.dw = dw
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        title = QLabel("Anotaciones")
        title.setObjectName("Section")
        bar.addWidget(title)
        bar.addStretch()
        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setIcon(icons.icon("eye"))
        self.toggle.setProperty("icon_name", "eye")
        self.toggle.setToolTip("Mostrar u ocultar todas las anotaciones")
        self.toggle.toggled.connect(self._toggle_all)
        bar.addWidget(self.toggle)
        lay.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(self._go)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree)

    NAMES = {"Highlight": "Resaltado", "Underline": "Subrayado", "StrikeOut": "Tachado", "Squiggly": "Ondulado",
             "Ink": "Dibujo", "Text": "Nota", "FreeText": "Texto", "Square": "Rectángulo", "Circle": "Óvalo",
             "Line": "Línea", "Stamp": "Sello / firma", "Redact": "Redacción", "Polygon": "Polígono",
             "PolyLine": "Polilínea", "FileAttachment": "Adjunto", "Caret": "Inserción", "Link": "Enlace"}

    def refresh(self):
        self.tree.clear()
        doc = self.dw.document.doc
        pages = {}
        n = 0
        for pno, p in ops.annotations(doc):
            if pno not in pages:
                pages[pno] = QTreeWidgetItem(self.tree, [f"Página {pno + 1}"])
                pages[pno].setFirstColumnSpanned(True)
            txt = self.NAMES.get(p["type"], p["type"])
            if p["content"]:
                txt += " — " + p["content"].replace("\n", " ")[:60]
            it = QTreeWidgetItem(pages[pno], [txt])
            it.setData(0, Qt.UserRole, (pno, p["xref"], tuple(p["rect"]), p["hidden"], p["type_id"]))
            if p["hidden"]:
                it.setForeground(0, QColor(theme.colors()["muted"]))
                it.setIcon(0, icons.icon("eye-off", theme.colors()["muted"]))
            n += 1
            if n > 5000:
                break
        self.tree.expandAll()
        if not n:
            QTreeWidgetItem(self.tree, ["Sin anotaciones"]).setDisabled(True)

    def _go(self, it):
        d = it.data(0, Qt.UserRole)
        if d:
            pno, xref, rect, hidden, t = d
            self.dw.view.go_to(pno, pymupdf.Rect(rect), center=True)
            if not hidden:
                self.dw.view.sel_obj = {"kind": "annot", "pno": pno, "xref": xref, "rect": pymupdf.Rect(rect),
                                        "type": t}
                self.dw.view.selectionChanged.emit()
                self.dw.view.viewport().update()

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        d = it.data(0, Qt.UserRole) if it else None
        if not d:
            return
        pno, xref, rect, hidden, t = d
        m = QMenu(self)
        m.addAction(icons.icon("eye" if hidden else "eye-off"), "Mostrar" if hidden else "Ocultar",
                    lambda: self.dw.run_edit("Ocultar anotación", lambda doc: ops.set_annot_hidden(doc[pno], xref,
                                                                                                 not hidden), [pno]))
        m.addAction(icons.icon("properties"), "Propiedades…", lambda: self.dw.annot_properties(pno, xref))
        m.addAction(icons.icon("delete"), "Eliminar",
                    lambda: self.dw.run_edit("Eliminar anotación", lambda doc: ops.delete_annot(doc[pno], xref), [pno]))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _toggle_all(self, hidden):
        self.toggle.setProperty("icon_name", "eye-off" if hidden else "eye")
        self.toggle.setIcon(icons.icon("eye-off" if hidden else "eye"))
        self.dw.rm.set_show_annots(not hidden)
        self.dw.view.viewport().update()


# ================================================================== búsqueda
class SearchPanel(QWidget):
    def __init__(self, dw, parent=None):
        super().__init__(parent)
        self.dw = dw
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Buscar en el documento")
        self.edit.setClearButtonEnabled(True)
        self.edit.returnPressed.connect(self.start)
        lay.addWidget(self.edit)
        row = QHBoxLayout()
        self.whole = QCheckBox("Palabra completa")
        row.addWidget(self.whole)
        row.addStretch()
        for name, step, tip in (("prev", -1, "Anterior (Mayús+F3)"), ("next", 1, "Siguiente (F3)")):
            b = QToolButton()
            b.setIcon(icons.icon(name))
            b.setProperty("icon_name", name)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, s=step: self.step(s))
            row.addWidget(b)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        lay.addWidget(self.status)
        self.list = QListWidget()
        self.list.itemClicked.connect(self._go)
        lay.addWidget(self.list)
        self.results = []
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._chunk)
        self._next = 0
        self._term = ""

    def start(self):
        term = self.edit.text().strip()
        self._timer.stop()
        self.list.clear()
        self.results = []
        self.dw.view.hits = {}
        self.dw.view.current_hit = None
        self._term = term
        self._next = 0
        if term:
            self._timer.start(0)
        self.dw.view.viewport().update()

    def _chunk(self):
        doc = self.dw.document
        n = len(doc)
        end = min(self._next + 15, n)
        for pno in range(self._next, end):
            page = doc.page(pno)
            rs = page.search_for(self._term)
            if self.whole.isChecked() and rs:
                words = {w[4].strip(".,;:()¿?¡!\"'").lower() for w in doc.words(pno)}
                if self._term.lower() not in words and " " not in self._term:
                    rs = []
            if rs:
                self.dw.view.hits[pno] = rs
                for r in rs:
                    ctx = page.get_textbox(pymupdf.Rect(0, r.y0 - 1, page.rect.width * 2, r.y1 + 1)).strip()
                    it = QListWidgetItem(f"Pág. {pno + 1}:  {ctx[:90]}")
                    it.setData(Qt.UserRole, (pno, tuple(r)))
                    self.list.addItem(it)
                    self.results.append((pno, tuple(r)))
                    if len(self.results) == 1:
                        self._show(0)
        self._next = end
        self.status.setText(f"{len(self.results)} resultados" + ("" if end >= n else f" — buscando… {end}/{n}"))
        if end >= n:
            self._timer.stop()
        self.dw.view.viewport().update()

    def _go(self, it):
        d = it.data(Qt.UserRole)
        if d in self.results:
            self._show(self.results.index(d))

    def _show(self, i):
        pno, r = self.results[i]
        self.dw.view.current_hit = (pno, r)
        self.dw.view.go_to(pno, pymupdf.Rect(r), center=True)
        self.list.setCurrentRow(i)
        self.dw.view.viewport().update()

    def step(self, s):
        if not self.results:
            if self.edit.text().strip():
                self.start()
            return
        cur = self.dw.view.current_hit
        i = self.results.index(cur) if cur in self.results else -1
        self._show((i + s) % len(self.results))

    def focus(self, text=None):
        if text:
            self.edit.setText(text)
        self.edit.setFocus()
        self.edit.selectAll()
