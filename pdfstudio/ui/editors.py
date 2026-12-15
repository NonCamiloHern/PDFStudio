"""Editores integrados sobre la página (tipo Word) y editores de campos.

Regla de estabilidad: un editor nunca se destruye dentro de sus propios
manejadores de eventos. Al confirmar/cancelar emite una señal diferida y la
vista lo retira con deleteLater()."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QKeySequence, QTextCharFormat, QTextCursor, QTextFormat,
                           QTextOption)
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QLineEdit, QListWidget, QTextEdit

_app_fonts = {}


def qt_font_for(choice, pixel_size):
    """QFont que reproduce la fuente elegida (incrustada si es posible)."""
    fam = None
    if choice is not None and choice.buffer:
        key = id(choice.buffer) if len(choice.buffer) > 2_000_000 else hash(choice.buffer)
        fam = _app_fonts.get(key)
        if fam is None:
            fid = QFontDatabase.addApplicationFontFromData(choice.buffer)
            fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            fam = fams[0] if fams else ""
            _app_fonts[key] = fam
    if not fam and choice is not None and choice.path:
        fid = QFontDatabase.addApplicationFont(choice.path)
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        fam = fams[0] if fams else None
    f = QFont(fam or (choice.qt_family if choice else "Liberation Sans"))
    f.setPixelSize(max(4, round(pixel_size)))
    if choice is not None:
        f.setBold(choice.bold)
        f.setItalic(choice.italic)
    return f


STYLE_IDX = QTextFormat.UserProperty + 1     # índice del estilo original (span del PDF)
STYLE_PT = QTextFormat.UserProperty + 2      # tamaño en puntos del recorrido


class InlineTextEditor(QTextEdit):
    """Recuadro de edición integrado. Enter = nueva línea; Ctrl+Enter o clic
    fuera = confirmar; Esc = cancelar; Ctrl+B / Ctrl+I = negrita / cursiva.

    Con runs=[(texto, QFont, color, idx, pt)] conserva estilos mixtos y al
    confirmar emite [(texto, idx, negrita, cursiva)]; sin runs emite el texto."""
    committed = Signal(object)
    cancelled = Signal()

    def __init__(self, text, font: QFont, color=(0, 0, 0), wrap=True, align=0, pt_size=12.0, parent=None,
                 runs=None):
        super().__init__(parent)
        self.setObjectName("InlineEditor")
        self._done = False
        self._wrap = wrap
        self._pt_size = pt_size
        self._base_font = QFont(font)
        self.setAcceptRichText(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(1)
        self.setFont(font)
        c = QColor.fromRgbF(*color)
        self.setStyleSheet(f"QTextEdit#InlineEditor {{ background: rgba(255,255,255,250); color: {c.name()};"
                           f" border: 1.5px solid #0a84ff; border-radius: 2px; selection-background-color: #b3d7ff;"
                           f" selection-color: {c.name()}; }}")
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere if wrap else QTextOption.NoWrap)
        self.setLineWrapMode(QTextEdit.WidgetWidth if wrap else QTextEdit.NoWrap)
        self._rich = bool(runs)
        self._zoom = None
        if runs:
            self._set_runs(runs)
        else:
            self.setPlainText(text)
        self.setAlignment({1: Qt.AlignHCenter, 2: Qt.AlignRight, 3: Qt.AlignJustify}.get(align, Qt.AlignLeft))
        self.document().contentsChanged.connect(self._fit)
        self._geom = None

    def _set_runs(self, runs):
        cur = QTextCursor(self.document())
        for text, qfont, color, idx, pt in runs:
            fmt = QTextCharFormat()
            fmt.setFont(qfont)
            fmt.setForeground(QColor.fromRgbF(*color))
            fmt.setProperty(STYLE_IDX, idx)
            fmt.setProperty(STYLE_PT, float(pt))
            cur.insertText(text, fmt)
        self.moveCursor(QTextCursor.Start)

    def _fragments(self):
        blk = self.document().begin()
        while blk.isValid():
            it = blk.begin()
            while not it.atEnd():
                yield blk, it.fragment()
                it += 1
            blk = blk.next()

    def runs(self):
        """[(texto, idx, negrita, cursiva)] fusionando tramos iguales."""
        out, last_blk = [], None
        for blk, fr in self._fragments():
            fmt = fr.charFormat()
            idx = fmt.property(STYLE_IDX)
            key = (idx, fmt.fontWeight() >= QFont.DemiBold, fmt.fontItalic())
            if last_blk is not None and blk != last_blk and out:
                out.append(["\n", *out[-1][1:]])
            last_blk = blk
            if out and tuple(out[-1][1:]) == key:
                out[-1][0] += fr.text()
            else:
                out.append([fr.text(), *key])
        return [tuple(r) for r in out]

    def _rescale(self, zoom):
        for _blk, fr in list(self._fragments()):
            fmt = fr.charFormat()
            pt = fmt.property(STYLE_PT)
            if pt is None:
                continue
            c = QTextCursor(self.document())
            c.setPosition(fr.position())
            c.setPosition(fr.position() + fr.length(), QTextCursor.KeepAnchor)
            f = QTextCharFormat()
            qf = fmt.font()
            qf.setPixelSize(max(4, round(pt * zoom)))
            f.setFont(qf)
            c.mergeCharFormat(f)

    def place(self, rect: QRect, zoom: float):
        f = QFont(self._base_font)
        f.setPixelSize(max(4, round(self._pt_size * zoom)))
        if f.pixelSize() != self.font().pixelSize():
            self.setFont(f)
        if self._rich and self._zoom is not None and abs(zoom - self._zoom) > 1e-6:
            self._rescale(zoom)
        self._zoom = zoom
        self._geom = QRect(rect.x() - 3, rect.y() - 3, max(rect.width() + 8, 40), max(rect.height() + 6, 18))
        self.setGeometry(self._geom)
        self._fit()

    def _fit(self):
        if self._geom is None:
            return
        doc = self.document()
        if not self._wrap:
            doc.adjustSize()
            w = max(self._geom.width(), int(doc.idealWidth()) + 12)
        else:
            w = self._geom.width()
            doc.setTextWidth(w - 4)
        h = max(self._geom.height(), int(doc.size().height()) + 6)
        self.resize(w, h)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._finish(False)
            return
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and (e.modifiers() & Qt.ControlModifier or not self._wrap):
            self._finish(True)
            return
        if e.matches(QKeySequence.Bold) or e.matches(QKeySequence.Italic):
            self.toggle_style("bold" if e.matches(QKeySequence.Bold) else "italic")
            return
        super().keyPressEvent(e)

    def toggle_style(self, which):
        cur = self.currentCharFormat()
        f = QTextCharFormat()
        if which == "bold":
            f.setFontWeight(QFont.Normal if cur.fontWeight() >= QFont.DemiBold else QFont.Bold)
        else:
            f.setFontItalic(not cur.fontItalic())
        self.mergeCurrentCharFormat(f)

    def event(self, e):
        # Que Ctrl+Z/Y/C/V/X/A actúen en el editor, no en el documento.
        if e.type() == QEvent.ShortcutOverride and (e.matches(QKeySequence.Undo) or e.matches(QKeySequence.Redo)
                                                    or e.matches(QKeySequence.Copy) or e.matches(QKeySequence.Paste)
                                                    or e.matches(QKeySequence.Cut) or e.matches(QKeySequence.Bold)
                                                    or e.matches(QKeySequence.Italic)
                                                    or e.matches(QKeySequence.SelectAll)):
            e.accept()
            return True
        return super().event(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() not in (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason):
            self._finish(True)

    def _finish(self, ok):
        if self._done:
            return
        self._done = True
        text = self.runs() if self._rich else self.toPlainText()
        # Diferido: el receptor retirará este widget fuera de su manejador.
        QTimer.singleShot(0, (lambda: self.committed.emit(text)) if ok else self.cancelled.emit)

    def finish(self, ok=True):
        self._finish(ok)


class FieldEditor(QFrame):
    """Editor de un campo de formulario sobre la página."""
    committed = Signal(object)
    cancelled = Signal()

    def __init__(self, kind, value, choices=(), parent=None):
        super().__init__(parent)
        self._done = False
        self.kind = kind
        self.setStyleSheet("QFrame { background: white; border: 1.5px solid #0a84ff; border-radius: 3px; }"
                           "QLineEdit, QComboBox, QListWidget { border: 0; background: white; color: black; }")
        if kind == "combo":
            self.w = QComboBox(self)
            self.w.setEditable(True)
            self.w.addItems([str(c) if not isinstance(c, (list, tuple)) else str(c[-1]) for c in choices])
            self.w.setCurrentText(str(value or ""))
            self.w.activated.connect(lambda *_: self._finish(True))
        elif kind == "list":
            self.w = QListWidget(self)
            self.w.addItems([str(c) if not isinstance(c, (list, tuple)) else str(c[-1]) for c in choices])
            items = self.w.findItems(str(value or ""), Qt.MatchExactly)
            if items:
                self.w.setCurrentItem(items[0])
            self.w.itemActivated.connect(lambda *_: self._finish(True))
            self.w.itemClicked.connect(lambda *_: self._finish(True))
        else:
            self.w = QLineEdit(str(value or ""), self)
            self.w.returnPressed.connect(lambda: self._finish(True))
            self.w.selectAll()
        self.w.installEventFilter(self)

    def place(self, rect, zoom):
        self.setGeometry(rect.adjusted(-2, -2, 2, 2) if self.kind != "list" else
                         QRect(rect.x() - 2, rect.y() - 2, max(rect.width(), 120), max(rect.height(), 90)))
        self.w.setGeometry(2, 2, self.width() - 4, self.height() - 4)
        f = self.w.font()
        f.setPixelSize(max(9, min(int(rect.height() * .62), 28)))
        self.w.setFont(f)

    def value(self):
        if self.kind == "combo":
            return self.w.currentText()
        if self.kind == "list":
            it = self.w.currentItem()
            return it.text() if it else ""
        return self.w.text()

    def start(self):
        self.w.setFocus()
        if self.kind == "combo":
            QTimer.singleShot(0, self.w.showPopup)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.KeyPress and e.key() == Qt.Key_Escape:
            self._finish(False)
            return True
        if e.type() == QEvent.FocusOut and e.reason() not in (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason):
            if self.kind != "combo" or not self.w.view().isVisible():
                self._finish(True)
        return False

    def _finish(self, ok):
        if self._done:
            return
        self._done = True
        v = self.value()
        QTimer.singleShot(0, (lambda: self.committed.emit(v)) if ok else self.cancelled.emit)
