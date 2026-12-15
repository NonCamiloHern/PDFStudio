"""Diálogos: firmas, texto de página, contraseñas, propiedades, lotes..."""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QSlider, QSpinBox, QTabWidget, QToolButton, QVBoxLayout,
                               QWidget, QMessageBox, QAbstractItemView, QPlainTextEdit)

from . import icons, theme

DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "pdfstudio"
SIG_DIR = DATA_DIR / "signatures"

PALETTE = ["#000000", "#5f6368", "#ffffff", "#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#00c7be", "#007aff",
           "#5856d6", "#af52de", "#ff2d55", "#a2845e", "#ffe066", "#b6f0a8", "#a8d8ff"]


def rgbf(c: QColor):
    return (round(c.redF(), 4), round(c.greenF(), 4), round(c.blueF(), 4))


def buttons(dialog, ok_text="Aceptar"):
    b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    b.button(QDialogButtonBox.Ok).setText(ok_text)
    b.button(QDialogButtonBox.Cancel).setText("Cancelar")
    b.accepted.connect(dialog.accept)
    b.rejected.connect(dialog.reject)
    return b


class ColorButton(QToolButton):
    changed = Signal(tuple)

    def __init__(self, color=(0, 0, 0), parent=None):
        super().__init__(parent)
        self.setFixedSize(28, 24)
        self.setToolTip("Color")
        self.set_color(color)
        self.clicked.connect(self._pick)

    def set_color(self, color):
        self.color = tuple(color) if color else (0, 0, 0)
        c = QColor.fromRgbF(*self.color)
        self.setStyleSheet(f"QToolButton {{ background: {c.name()}; border: 1px solid {theme.colors()['line']};"
                           f" border-radius: 6px; }}")

    def _pick(self):
        from PySide6.QtWidgets import QMenu, QWidgetAction
        m = QMenu(self)
        w = QWidget()
        g = QGridLayout(w)
        g.setSpacing(4)
        g.setContentsMargins(6, 6, 6, 6)
        for i, hexc in enumerate(PALETTE):
            b = QToolButton()
            b.setFixedSize(22, 22)
            b.setStyleSheet(f"QToolButton {{ background: {hexc}; border: 1px solid #8884; border-radius: 11px; }}")
            b.clicked.connect(lambda _=False, h=hexc: (self._set(QColor(h)), m.close()))
            g.addWidget(b, i // 8, i % 8)
        more = QPushButton("Más colores…")
        more.setObjectName("Flat")
        more.clicked.connect(lambda: (m.close(), self._custom()))
        g.addWidget(more, 2, 0, 1, 8)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(w)
        m.addAction(wa)
        m.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _custom(self):
        c = QColorDialog.getColor(QColor.fromRgbF(*self.color), self, "Color")
        if c.isValid():
            self._set(c)

    def _set(self, c):
        self.set_color(rgbf(c))
        self.changed.emit(self.color)


# ===================================================================== firmas
class SignaturePad(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(460, 190)
        self.strokes = []
        self.color = QColor("#0b1f66")
        self.pen_width = 2.6
        self.setCursor(Qt.CrossCursor)

    def clear(self):
        self.strokes = []
        self.update()

    def paintEvent(self, e):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.fillRect(self.rect(), Qt.white)
        q.setPen(QPen(QColor("#c7c7cc"), 1, Qt.DashLine))
        y = self.height() * .72
        q.drawLine(20, int(y), self.rect().width() - 20, int(y))
        self._draw(q, 1, QPointF(0, 0))

    def _draw(self, q, scale, offset):
        pen = QPen(self.color, self.pen_width * scale)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        q.setPen(pen)
        for s in self.strokes:
            if len(s) == 1:
                q.drawPoint((s[0] - offset) * scale)
                continue
            path = QPainterPath((s[0] - offset) * scale)
            for a, b in zip(s, s[1:]):
                mid = (a + b) / 2
                path.quadTo((a - offset) * scale, (mid - offset) * scale)
            path.lineTo((s[-1] - offset) * scale)
            q.drawPath(path)

    def mousePressEvent(self, e):
        self.strokes.append([e.position()])
        self.update()

    def mouseMoveEvent(self, e):
        if self.strokes and e.buttons() & Qt.LeftButton:
            self.strokes[-1].append(e.position())
            self.update()

    def image(self):
        pts = [p for s in self.strokes for p in s]
        if not pts:
            return None
        pad = self.pen_width * 2 + 4
        x0, y0 = min(p.x() for p in pts) - pad, min(p.y() for p in pts) - pad
        x1, y1 = max(p.x() for p in pts) + pad, max(p.y() for p in pts) + pad
        scale = 3
        img = QImage(int((x1 - x0) * scale), int((y1 - y0) * scale), QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        q = QPainter(img)
        q.setRenderHint(QPainter.Antialiasing)
        self._draw(q, scale, QPointF(x0, y0))
        q.end()
        return img


def text_signature_image(text, family, color):
    f = QFont(family)
    f.setPixelSize(120)
    from PySide6.QtGui import QFontMetrics
    fm = QFontMetrics(f)
    w, h = fm.horizontalAdvance(text) + 40, fm.height() + 20
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    q = QPainter(img)
    q.setRenderHint(QPainter.Antialiasing)
    q.setFont(f)
    q.setPen(color)
    q.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, text)
    q.end()
    return img


def remove_white_background(img: QImage, threshold=235):
    img = img.convertToFormat(QImage.Format_ARGB32)
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.red() > threshold and c.green() > threshold and c.blue() > threshold:
                img.setPixelColor(x, y, QColor(0, 0, 0, 0))
    return img


def png_bytes(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


class SignatureStore:
    def __init__(self, folder=SIG_DIR):
        self.folder = Path(folder)

    def list(self):
        if not self.folder.is_dir():
            return []
        return sorted(self.folder.glob("*.png"), key=lambda p: -p.stat().st_mtime)

    def add(self, img: QImage):
        self.folder.mkdir(parents=True, exist_ok=True)
        os.chmod(self.folder, 0o700)
        path = self.folder / f"firma-{time.strftime('%Y%m%d-%H%M%S')}-{int(time.time() * 1000) % 1000:03d}.png"
        img.save(str(path), "PNG")
        os.chmod(path, 0o600)
        return path

    def remove(self, path):
        Path(path).unlink(missing_ok=True)


class SignatureDialog(QDialog):
    """Crear y elegir firmas guardadas localmente (~/.local/share/pdfstudio/signatures)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Firmas")
        self.store = SignatureStore()
        self.selected = None
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)
        # Guardadas
        saved = QWidget()
        sl = QVBoxLayout(saved)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(180, 70))
        self.list.setGridSize(QSize(200, 90))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.itemDoubleClicked.connect(lambda it: self._choose(it.data(Qt.UserRole)))
        sl.addWidget(self.list)
        row = QHBoxLayout()
        use = QPushButton("Usar firma")
        use.setObjectName("Primary")
        use.clicked.connect(lambda: self.list.currentItem() and self._choose(self.list.currentItem().data(Qt.UserRole)))
        rm = QPushButton("Eliminar")
        rm.clicked.connect(self._remove)
        row.addWidget(rm)
        row.addStretch()
        row.addWidget(use)
        sl.addLayout(row)
        tabs.addTab(saved, "Guardadas")
        # Dibujar
        draw = QWidget()
        dl = QVBoxLayout(draw)
        self.pad = SignaturePad()
        dl.addWidget(self.pad)
        r = QHBoxLayout()
        self.pen_color = ColorButton((.04, .12, .4))
        self.pen_color.changed.connect(lambda c: (setattr(self.pad, "color", QColor.fromRgbF(*c)), self.pad.update()))
        width = QSlider(Qt.Horizontal)
        width.setRange(10, 80)
        width.setValue(26)
        width.setFixedWidth(120)
        width.valueChanged.connect(lambda v: (setattr(self.pad, "pen_width", v / 10), self.pad.update()))
        clear = QPushButton("Borrar")
        clear.clicked.connect(self.pad.clear)
        ok = QPushButton("Guardar y usar")
        ok.setObjectName("Primary")
        ok.clicked.connect(lambda: self._save(self.pad.image()))
        for w in (QLabel("Color"), self.pen_color, QLabel("Grosor"), width, clear):
            r.addWidget(w)
        r.addStretch()
        r.addWidget(ok)
        dl.addLayout(r)
        tabs.addTab(draw, "Dibujar")
        # Escribir
        typed = QWidget()
        tl = QFormLayout(typed)
        self.typed = QLineEdit()
        self.typed.setPlaceholderText("Nombre y apellidos")
        self.font_combo = QComboBox()
        fams = QFontDatabase.families()
        prefer = [f for f in ("Z003", "URW Chancery L", "Dancing Script", "Great Vibes", "Allura", "DejaVu Serif",
                              "Liberation Serif", "Noto Serif") if f in fams]
        self.font_combo.addItems(prefer + [f for f in fams if f not in prefer][:200])
        self.preview = QLabel()
        self.preview.setMinimumHeight(90)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background: white; border-radius: 8px;")
        self.typed_color = ColorButton((.04, .12, .4))
        for sig in (self.typed.textChanged, self.font_combo.currentTextChanged):
            sig.connect(self._preview)
        self.typed_color.changed.connect(lambda *_: self._preview())
        tl.addRow("Texto", self.typed)
        tl.addRow("Fuente", self.font_combo)
        tl.addRow("Color", self.typed_color)
        tl.addRow(self.preview)
        ok2 = QPushButton("Guardar y usar")
        ok2.setObjectName("Primary")
        ok2.clicked.connect(lambda: self.typed.text().strip() and self._save(self._typed_image()))
        tl.addRow(ok2)
        tabs.addTab(typed, "Escribir")
        # Imagen
        imgw = QWidget()
        il = QVBoxLayout(imgw)
        self.bg = QCheckBox("Quitar fondo blanco")
        self.bg.setChecked(True)
        pick = QPushButton("Elegir imagen…")
        pick.setObjectName("Primary")
        pick.clicked.connect(self._image)
        il.addWidget(QLabel("PNG o JPEG con la firma escaneada o fotografiada."))
        il.addWidget(self.bg)
        il.addWidget(pick)
        il.addStretch()
        tabs.addTab(imgw, "Imagen")
        self._reload()
        tabs.setCurrentIndex(0 if self.list.count() else 1)
        self.resize(560, 380)

    def _reload(self):
        self.list.clear()
        for p in self.store.list():
            it = QListWidgetItem(QIcon(QPixmap(str(p))), "")
            it.setData(Qt.UserRole, str(p))
            it.setToolTip(p.name)
            self.list.addItem(it)

    def _remove(self):
        it = self.list.currentItem()
        if it and QMessageBox.question(self, "Firmas", "¿Eliminar la firma guardada?") == QMessageBox.Yes:
            self.store.remove(it.data(Qt.UserRole))
            self._reload()

    def _typed_image(self):
        return text_signature_image(self.typed.text().strip(), self.font_combo.currentText(),
                                    QColor.fromRgbF(*self.typed_color.color))

    def _preview(self):
        if self.typed.text().strip():
            img = self._typed_image()
            self.preview.setPixmap(QPixmap.fromImage(img).scaled(400, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.preview.clear()

    def _image(self):
        f, _ = QFileDialog.getOpenFileName(self, "Imagen de firma", str(Path.home()), "Imágenes (*.png *.jpg *.jpeg)")
        if f:
            img = QImage(f)
            if img.isNull():
                return
            if img.width() > 1600:
                img = img.scaledToWidth(1600, Qt.SmoothTransformation)
            if self.bg.isChecked():
                img = remove_white_background(img)
            self._save(img)

    def _save(self, img):
        if img is None or img.isNull():
            return
        self._choose(str(self.store.add(img)))

    def _choose(self, path):
        self.selected = path
        self.accept()


# ============================================================ texto de página
class PageTextDialog(QDialog):
    TITLES = {"header": "Encabezado", "footer": "Pie de página", "number": "Numeración de páginas",
              "watermark": "Marca de agua"}

    def __init__(self, kind, page_count, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setWindowTitle(self.TITLES[kind])
        f = QFormLayout(self)
        self.text = QLineEdit({"number": "Página {n} de {total}", "watermark": "CONFIDENCIAL"}.get(kind, ""))
        self.text.setPlaceholderText("Usa {n} para el número de página y {total} para el total")
        self.size = QSpinBox()
        self.size.setRange(4, 200)
        self.size.setValue(60 if kind == "watermark" else 10)
        self.color = ColorButton((.75, .1, .1) if kind == "watermark" else (.3, .3, .3))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(25 if kind == "watermark" else 100)
        self.pos = QComboBox()
        self.pos.addItems(["Centro", "Izquierda", "Derecha"])
        self.where = QComboBox()
        self.where.addItems(["Pie", "Encabezado"])
        self.angle = QSpinBox()
        self.angle.setRange(-90, 90)
        self.angle.setValue(45)
        self.pages = QLineEdit()
        self.pages.setPlaceholderText(f"Todas (1-{page_count}) — p. ej. 1-3,5")
        self.start = QSpinBox()
        self.start.setRange(0, 100000)
        self.start.setValue(1)
        self.image_path = None
        f.addRow("Texto", self.text)
        if kind == "watermark":
            img = QPushButton("Usar imagen en lugar de texto…")
            img.clicked.connect(self._img)
            f.addRow("", img)
        f.addRow("Tamaño", self.size)
        f.addRow("Color", self.color)
        f.addRow("Opacidad", self.opacity)
        if kind == "watermark":
            f.addRow("Ángulo", self.angle)
        else:
            f.addRow("Alineación", self.pos)
        if kind == "number":
            f.addRow("Ubicación", self.where)
            f.addRow("Empezar en", self.start)
        f.addRow("Páginas", self.pages)
        f.addRow(buttons(self, "Aplicar"))

    def _img(self):
        p, _ = QFileDialog.getOpenFileName(self, "Imagen", str(Path.home()), "Imágenes (*.png *.jpg *.jpeg)")
        if p:
            self.image_path = p
            self.text.setText(Path(p).name)
            self.text.setEnabled(False)

    def values(self):
        kind = self.kind
        if kind == "number" and self.where.currentIndex() == 1:
            kind = "number-header"
        return dict(kind=kind, text=self.text.text(), fontsize=self.size.value(), color=self.color.color,
                    opacity=self.opacity.value() / 100, position={0: "center", 1: "left", 2: "right"}[
                        self.pos.currentIndex()], rotate=self.angle.value(), pages=self.pages.text().strip() or None,
                    start=self.start.value(), image=self.image_path)


class PasswordDialog(QDialog):
    def __init__(self, title, confirm=True, label="Contraseña", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        f = QFormLayout(self)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        f.addRow(label, self.pw)
        self.pw2 = None
        if confirm:
            self.pw2 = QLineEdit()
            self.pw2.setEchoMode(QLineEdit.Password)
            f.addRow("Repetir", self.pw2)
            f.addRow(QLabel("Cifrado AES-256. Sin la contraseña no podrá recuperarse el contenido."))
        f.addRow(buttons(self))

    def accept(self):
        if self.pw2 is not None and (self.pw.text() != self.pw2.text() or not self.pw.text()):
            QMessageBox.warning(self, self.windowTitle(), "Las contraseñas no coinciden o están vacías")
            return
        super().accept()


class AnnotPropsDialog(QDialog):
    def __init__(self, props, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Propiedades — {props['type']}")
        f = QFormLayout(self)
        self.stroke = ColorButton(props.get("stroke") or (0, 0, 0))
        self.fill = ColorButton(props.get("fill") or (1, 1, 1))
        self.use_fill = QCheckBox("Relleno")
        self.use_fill.setChecked(bool(props.get("fill")))
        self.stroke_w = QDoubleSpinBox()
        self.stroke_w.setRange(0, 30)
        self.stroke_w.setSingleStep(.5)
        self.stroke_w.setValue(props.get("width") or 1)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(int((props.get("opacity") or 1) * 100))
        self.content = QPlainTextEdit(props.get("content", ""))
        self.content.setMaximumHeight(90)
        f.addRow("Color", self.stroke)
        row = QHBoxLayout()
        row.addWidget(self.use_fill)
        row.addWidget(self.fill)
        row.addStretch()
        f.addRow("", row)
        f.addRow("Grosor", self.stroke_w)
        f.addRow("Opacidad", self.opacity)
        f.addRow("Comentario", self.content)
        f.addRow(buttons(self))

    def values(self):
        return dict(stroke=self.stroke.color, fill=self.fill.color if self.use_fill.isChecked() else None,
                    width=self.stroke_w.value(), opacity=self.opacity.value() / 100,
                    content=self.content.toPlainText())


class MetadataDialog(QDialog):
    FIELDS = [("title", "Título"), ("author", "Autor"), ("subject", "Asunto"), ("keywords", "Palabras clave"),
              ("creator", "Aplicación"), ("producer", "Productor")]

    def __init__(self, meta, info, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Propiedades del documento")
        f = QFormLayout(self)
        self.edits = {}
        for k, label in self.FIELDS:
            e = QLineEdit(meta.get(k) or "")
            self.edits[k] = e
            f.addRow(label, e)
        for k, v in info:
            lab = QLabel(str(v))
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lab.setObjectName("Muted")
            f.addRow(k, lab)
        f.addRow(buttons(self, "Guardar"))

    def values(self):
        return {k: e.text() for k, e in self.edits.items()}


class BatchDialog(QDialog):
    def __init__(self, ops_map, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Procesamiento por lotes")
        lay = QVBoxLayout(self)
        self.files = QListWidget()
        self.files.setSelectionMode(QAbstractItemView.ExtendedSelection)
        row = QHBoxLayout()
        add = QPushButton("Añadir archivos…")
        add.clicked.connect(self._add)
        rm = QPushButton("Quitar")
        rm.clicked.connect(lambda: [self.files.takeItem(self.files.row(i)) for i in self.files.selectedItems()])
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(self.files)
        f = QFormLayout()
        self.op = QComboBox()
        for k, v in ops_map.items():
            self.op.addItem(v, k)
        self.text = QLineEdit()
        self.text.setPlaceholderText("Contraseña / texto de marca de agua / formato de numeración")
        self.level = QComboBox()
        self.level.addItems(["baja", "media", "alta"])
        self.level.setCurrentIndex(1)
        self.folder = QLineEdit(str(Path.home()))
        pick = QPushButton("…")
        pick.clicked.connect(lambda: self.folder.setText(
            QFileDialog.getExistingDirectory(self, "Carpeta de salida", self.folder.text()) or self.folder.text()))
        fr = QHBoxLayout()
        fr.addWidget(self.folder)
        fr.addWidget(pick)
        f.addRow("Operación", self.op)
        f.addRow("Compresión", self.level)
        f.addRow("Texto / contraseña", self.text)
        f.addRow("Carpeta de salida", fr)
        lay.addLayout(f)
        self.md = MarkdownOptionsWidget(self)
        lay.addWidget(self.md)
        self.op.currentIndexChanged.connect(self._sync)
        self._sync()
        lay.addWidget(buttons(self, "Procesar"))
        self.resize(560, 460)

    def _add(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Archivos", str(Path.home()),
                                             "Documentos (*.pdf *.png *.jpg *.jpeg *.txt *.docx *.doc *.odt *.xlsx "
                                             "*.pptx *.rtf *.html);;Todos (*)")
        for f in fs:
            if not self.files.findItems(f, Qt.MatchExactly):
                self.files.addItem(f)

    def _sync(self):
        op = self.op.currentData()
        self.md.setVisible(op == "export:MD")
        self.level.setEnabled(op == "compress")
        self.text.setEnabled(op in ("encrypt", "watermark", "number"))

    def values(self):
        op = self.op.currentData()
        opts = {"level": self.level.currentText()}
        if op == "export:MD":
            opts["markdown"] = self.md.values()
        t = self.text.text()
        if op == "encrypt":
            opts["password"] = t
        elif t:
            opts["text"] = t
        return [self.files.item(i).text() for i in range(self.files.count())], op, self.folder.text(), opts

    def accept(self):
        files, op, folder, opts = self.values()
        if not files:
            QMessageBox.warning(self, "Lotes", "Añade al menos un archivo")
            return
        if op == "encrypt" and not opts.get("password"):
            QMessageBox.warning(self, "Lotes", "Indica la contraseña")
            return
        if not Path(folder).is_dir():
            QMessageBox.warning(self, "Lotes", "La carpeta de salida no existe")
            return
        super().accept()


class MarkdownOptionsWidget(QWidget):
    """Opciones de PDF → Markdown (también se usan en el diálogo de lotes)."""

    def __init__(self, parent=None, folder_option=True):
        super().__init__(parent)
        f = QFormLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        from ..core.markdown import PROFILE_NAMES
        self.profile = QComboBox()
        for k, v in PROFILE_NAMES.items():
            self.profile.addItem(v, k)
        self.profile.setToolTip("Fiel: conserva formato, imágenes y referencias de página.\n"
                                "LLM: texto compacto sin énfasis, llamadas de cita, imágenes ni comentarios.")
        f.addRow("Perfil", self.profile)
        self.images = QCheckBox("Exportar imágenes y figuras a una carpeta asociada")
        self.images.setChecked(True)
        self.page_refs = QCheckBox("Incluir referencias de página (<!-- página N -->)")
        self.page_refs.setChecked(True)
        self.strip = QCheckBox("Quitar cabeceras, pies y números de página repetidos")
        self.strip.setChecked(True)
        self.tables = QCheckBox("Detectar tablas")
        self.tables.setChecked(True)
        self.ocr = QComboBox()
        for k, v in (("auto", "Automático (páginas escaneadas o ilegibles)"), ("always", "Todas las páginas"),
                     ("never", "Nunca")):
            self.ocr.addItem(v, k)
        self.lang = QComboBox()
        for k, v in (("spa+eng", "Español + inglés"), ("spa", "Español"), ("eng", "Inglés")):
            self.lang.addItem(v, k)
        self.split = QComboBox()
        for k, v in (("none", "Un solo archivo"), ("chapters", "Un archivo por capítulo"),
                     ("pages", "Un archivo por rango de páginas")):
            self.split.addItem(v, k)
        self.split_pages = QSpinBox()
        self.split_pages.setRange(1, 5000)
        self.split_pages.setValue(50)
        self.split_pages.setSuffix(" páginas")
        self.split_pages.setEnabled(False)
        self.split.currentIndexChanged.connect(lambda: self.split_pages.setEnabled(self.split.currentData() == "pages"))
        for w in (self.images, self.page_refs, self.strip, self.tables):
            f.addRow(w)
        self.profile.currentIndexChanged.connect(self._profile_changed)
        f.addRow("OCR", self.ocr)
        f.addRow("Idioma OCR", self.lang)
        f.addRow("Dividir", self.split)
        f.addRow("Tamaño del rango", self.split_pages)

    def _profile_changed(self):
        llm = self.profile.currentData() == "llm"
        self.images.setChecked(not llm)
        self.page_refs.setChecked(not llm)

    def values(self) -> dict:
        return {"profile": self.profile.currentData(), "images": self.images.isChecked(), "page_refs": self.page_refs.isChecked(),
                "strip_headers": self.strip.isChecked(), "tables": self.tables.isChecked(),
                "ocr": self.ocr.currentData(), "language": self.lang.currentData(),
                "split": self.split.currentData(), "split_pages": self.split_pages.value()}


class MarkdownDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PDF a Markdown")
        lay = QVBoxLayout(self)
        info = QLabel("Markdown fiel al documento para lectura y procesamiento por IA: encabezados, párrafos, "
                      "listas, tablas, enlaces, negritas y cursivas, en orden de lectura (también multicolumna). "
                      "No se resume ni se añade contenido.")
        info.setWordWrap(True)
        info.setProperty("muted", True)
        lay.addWidget(info)
        self.opts = MarkdownOptionsWidget(self)
        lay.addWidget(self.opts)
        lay.addWidget(buttons(self, "Convertir"))
        self.resize(500, 0)

    def values(self):
        return self.opts.values()


CERT_DIR = DATA_DIR / "certificates"


class CreateCertDialog(QDialog):
    """Crea un certificado autofirmado PKCS#12 (para pruebas o uso interno)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crear certificado autofirmado")
        f = QFormLayout(self)
        self.name = QLineEdit(os.environ.get("USER", ""))
        self.email = QLineEdit()
        self.org = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.Password)
        for lab, w in (("Nombre", self.name), ("Correo", self.email), ("Organización", self.org),
                       ("Contraseña", self.pw), ("Repetir", self.pw2)):
            f.addRow(lab, w)
        note = QLabel("Un certificado autofirmado garantiza la integridad, pero los lectores no lo reconocen "
                      "como de confianza salvo que importen su certificado público.")
        note.setWordWrap(True)
        note.setProperty("muted", True)
        f.addRow(note)
        f.addRow(buttons(self, "Crear"))
        self.path = None

    def accept(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, self.windowTitle(), "Indica un nombre")
            return
        if self.pw.text() != self.pw2.text() or len(self.pw.text()) < 4:
            QMessageBox.warning(self, self.windowTitle(), "Las contraseñas no coinciden o tienen menos de 4 caracteres")
            return
        from ..core import sign
        CERT_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(CERT_DIR, 0o700)
        safe = "".join(c if c.isalnum() else "_" for c in self.name.text().strip())[:40]
        self.path = str(CERT_DIR / f"{safe}-{int(time.time())}.p12")
        sign.create_self_signed(self.path, self.name.text().strip(), self.pw.text(), self.email.text().strip(),
                                self.org.text().strip())
        super().accept()


class DigitalSignDialog(QDialog):
    """Firma digital PAdES: certificado PKCS#12, contraseña, motivo y tipo de firma."""

    def __init__(self, settings, fields=(), parent=None):
        super().__init__(parent)
        self.setWindowTitle("Firma digital")
        self.settings = settings
        f = QFormLayout(self)
        row = QHBoxLayout()
        self.cert = QLineEdit(settings.value("sign/cert", "") if settings else "")
        self.cert.setPlaceholderText("Archivo .p12 / .pfx")
        browse = QPushButton("Examinar…")
        browse.clicked.connect(self._browse)
        create = QPushButton("Crear…")
        create.setToolTip("Crear un certificado autofirmado")
        create.clicked.connect(self._create)
        row.addWidget(self.cert, 1)
        row.addWidget(browse)
        row.addWidget(create)
        f.addRow("Certificado", row)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        f.addRow("Contraseña", self.pw)
        self.reason = QLineEdit(settings.value("sign/reason", "") if settings else "")
        self.location = QLineEdit(settings.value("sign/location", "") if settings else "")
        self.contact = QLineEdit()
        f.addRow("Motivo", self.reason)
        f.addRow("Ubicación", self.location)
        f.addRow("Contacto", self.contact)
        self.mode = QComboBox()
        self.mode.addItem("Visible: dibujar el área en la página", ("draw", None))
        self.mode.addItem("Invisible", ("invisible", None))
        for name in fields:
            self.mode.addItem(f"Campo de firma «{name}»", ("field", name))
        if fields:
            self.mode.setCurrentIndex(2)
        f.addRow("Tipo", self.mode)
        self.certify = QCheckBox("Certificar (solo se permitirá rellenar formularios después)")
        f.addRow(self.certify)
        tsa = settings.value("sign/tsa", "") if settings else ""
        self.ts = QCheckBox("Añadir sello de tiempo (RFC 3161, PAdES B-T)")
        self.ts.setToolTip("Una autoridad de sellado certifica la hora de la firma. Solo se envía el resumen "
                           "criptográfico, nunca el documento.")
        self.tsa = QLineEdit(tsa or "http://timestamp.digicert.com")
        self.ts.setChecked(bool(tsa))
        self.tsa.setEnabled(bool(tsa))
        self.ts.toggled.connect(self.tsa.setEnabled)
        f.addRow(self.ts)
        f.addRow("Servidor TSA", self.tsa)
        f.addRow(buttons(self, "Firmar"))
        self.resize(520, 0)

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "Certificado", str(CERT_DIR if CERT_DIR.exists() else Path.home()),
                                           "PKCS#12 (*.p12 *.pfx)")
        if p:
            self.cert.setText(p)

    def _create(self):
        dlg = CreateCertDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.cert.setText(dlg.path)
            self.pw.setText(dlg.pw.text())

    def accept(self):
        from ..core import sign
        try:
            sign.check_signing_certificate(self.cert.text(), self.pw.text())
            if self.ts.isChecked() and not self.tsa.text().strip().lower().startswith(("http://", "https://")):
                raise ValueError("La dirección del servidor de sellado debe empezar por http:// o https://")
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, self.windowTitle(), str(e))
            return
        if self.settings:
            self.settings.setValue("sign/cert", self.cert.text())
            self.settings.setValue("sign/reason", self.reason.text())
            self.settings.setValue("sign/location", self.location.text())
            self.settings.setValue("sign/tsa", self.tsa.text().strip() if self.ts.isChecked() else "")
        super().accept()

    def values(self):
        mode, field = self.mode.currentData()
        return {"p12": self.cert.text(), "password": self.pw.text(), "reason": self.reason.text(),
                "location": self.location.text(), "contact": self.contact.text(), "mode": mode, "field": field,
                "certify": self.certify.isChecked(),
                "tsa_url": self.tsa.text().strip() if self.ts.isChecked() else ""}


class SignatureReportDialog(QDialog):
    """Resultado de la validación de firmas."""

    def __init__(self, results, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Validación de firmas")
        lay = QVBoxLayout(self)
        if not results:
            lay.addWidget(QLabel("El documento no contiene firmas digitales."))
        for r in results:
            ok = r.get("ok")
            box = QLabel()
            box.setWordWrap(True)
            box.setTextFormat(Qt.RichText)
            col = "#34c759" if ok and r.get("trusted") else ("#ff9500" if ok else "#ff3b30")
            when = (r.get("time") or "—").replace("T", " ")[:19]
            from html import escape as e   # nombres y motivo proceden del PDF: no interpretar su HTML
            ts = r.get("timestamp")
            box.setText(f"<b style='color:{col}'>{'✔' if ok else '✖'} {e(str(r['field']))}</b> — "
                        f"{e(r.get('signer') or '?')}"
                        + (f" <span style='color:gray'>(emisor: {e(r['issuer'])})</span>" if r.get("issuer") else "")
                        + f"<br>Fecha: {when}" + (" (sello de tiempo)" if ts else " (declarada por el firmante)")
                        + (f"<br>Motivo: {e(r['reason'])}" if r.get("reason") else "")
                        + (f"<br>Certificado válido hasta {r['cert_not_after'][:10]}" if r.get("cert_not_after") else "")
                        + f"<br>{e(r['summary'])}")
            lay.addWidget(box)
        self.trust_file = None
        row = QHBoxLayout()
        trust = QPushButton("Confiar en un certificado…")
        trust.setToolTip("Importar el certificado público (PEM/DER) del firmante como de confianza")
        trust.clicked.connect(self._trust)
        row.addWidget(trust)
        row.addStretch(1)
        row.addWidget(buttons(self))
        lay.addLayout(row)
        self.resize(520, 0)

    def _trust(self):
        p, _ = QFileDialog.getOpenFileName(self, "Certificado de confianza", str(Path.home()),
                                           "Certificados (*.pem *.crt *.cer *.der)")
        if p:
            self.trust_file = p
            self.done(2)


class OcrDialog(QDialog):
    """OCR: idiomas instalados, páginas (todas, actual, selección o rango) y resolución."""

    def __init__(self, langs, page_count, current, selected=None, settings=None, parent=None):
        super().__init__(parent)
        from ..core.ops import OCR_LANG_NAMES
        self.setWindowTitle("Reconocer texto (OCR)")
        self.page_count = page_count
        self.current, self.selected = current, selected or []
        f = QFormLayout(self)
        self.langs = QListWidget()
        chosen = (settings.value("ocr/lang", "spa+eng") if settings else "spa+eng").split("+")
        for code in langs:
            it = QListWidgetItem(f"{OCR_LANG_NAMES.get(code, code)} ({code})")
            it.setData(Qt.UserRole, code)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if code in chosen else Qt.Unchecked)
            self.langs.addItem(it)
        self.langs.setMaximumHeight(130)
        f.addRow("Idiomas", self.langs)
        self.scope = QComboBox()
        self.scope.addItem("Todas las páginas", "all")
        self.scope.addItem(f"Página actual ({current + 1})", "current")
        if self.selected:
            self.scope.addItem(f"Páginas seleccionadas ({len(self.selected)})", "selected")
        self.scope.addItem("Rango…", "range")
        self.range = QLineEdit()
        self.range.setPlaceholderText(f"p. ej. 1-3,5 (de 1-{page_count})")
        self.range.setEnabled(False)
        self.scope.currentIndexChanged.connect(lambda: self.range.setEnabled(self.scope.currentData() == "range"))
        f.addRow("Páginas", self.scope)
        f.addRow("Rango", self.range)
        self.dpi = QComboBox()
        for v in (200, 300, 400):
            self.dpi.addItem(f"{v} ppp", v)
        self.dpi.setCurrentIndex(1)
        f.addRow("Resolución", self.dpi)
        self.skip = QCheckBox("Omitir páginas que ya tienen texto")
        self.skip.setChecked(True)
        f.addRow(self.skip)
        f.addRow(buttons(self, "Reconocer"))
        self.settings = settings

    def language(self):
        return "+".join(self.langs.item(i).data(Qt.UserRole) for i in range(self.langs.count())
                        if self.langs.item(i).checkState() == Qt.Checked)

    def pages(self):
        sc = self.scope.currentData()
        if sc == "current":
            return [self.current]
        if sc == "selected":
            return list(self.selected)
        if sc == "range":
            from ..core.ops import parse_ranges
            return parse_ranges(range(self.page_count), self.range.text().strip() or None)
        return None

    def accept(self):
        if not self.language():
            QMessageBox.warning(self, self.windowTitle(), "Elige al menos un idioma")
            return
        try:
            pages = self.pages()
        except Exception:
            pages = []
        if pages == []:
            QMessageBox.warning(self, self.windowTitle(), "Rango de páginas no válido")
            return
        if self.settings:
            self.settings.setValue("ocr/lang", self.language())
        super().accept()


class TextResultDialog(QDialog):
    """Texto reconocido (OCR de área) con botón de copiar."""

    def __init__(self, title, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        self.edit = QPlainTextEdit(text)
        lay.addWidget(self.edit)
        row = QHBoxLayout()
        copy = QPushButton("Copiar")
        copy.clicked.connect(lambda: __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication
                             .clipboard().setText(self.edit.toPlainText()))
        row.addWidget(copy)
        row.addStretch(1)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.button(QDialogButtonBox.Close).setText("Cerrar")
        b.rejected.connect(self.reject)
        row.addWidget(b)
        lay.addLayout(row)
        self.resize(520, 320)


class BatchRunDialog(QDialog):
    """Progreso de un lote: barra global, barra del archivo en curso, estado por archivo,
    cancelación (conserva lo terminado y borra lo que quedó a medias) y resumen final."""

    def __init__(self, title, files, folder, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QProgressBar
        self.setWindowTitle(title)
        self.files, self.folder = list(files), folder
        self.task = None
        self.results = []
        self.state = "running"
        lay = QVBoxLayout(self)
        self.label = QLabel(f"0 de {len(files)} archivos")
        self.label.setWordWrap(True)
        lay.addWidget(self.label)
        self.total = QProgressBar()
        self.total.setRange(0, len(files))
        self.total.setValue(0)
        lay.addWidget(self.total)
        self.current = QProgressBar()
        self.current.setRange(0, 0)
        self.current.setFormat("%p % del archivo en curso")
        lay.addWidget(self.current)
        self.list = QListWidget()
        self.items = {}
        for f in self.files:
            it = QListWidgetItem("•  " + Path(f).name)
            it.setToolTip(f)
            self.list.addItem(it)
            self.items.setdefault(f, []).append(it)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.open_btn = QPushButton("Abrir carpeta")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_folder)
        row.addWidget(self.open_btn)
        row.addStretch(1)
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.clicked.connect(self.cancel)
        row.addWidget(self.cancel_btn)
        self.close_btn = QPushButton("Cerrar")
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        self.resize(520, 420)

    def attach(self, task):
        self.task = task
        task.progress.connect(self._progress)
        task.sub.connect(self._sub)
        task.item.connect(self._item)
        task.finished.connect(lambda res: self._end(res, "done"))
        task.failed.connect(lambda msg: self._end(None, "canceled" if msg == "Cancelado" else "error", msg))

    def _mark(self, f, text):
        lst = self.items.get(f) or []
        for it in lst:
            if it.text().startswith(("•", "▶")):
                it.setText(text + "  " + Path(f).name)
                return it

    def _progress(self, done, total, label):
        self.total.setValue(done)
        if label and done < total:
            self.label.setText(f"Archivo {done + 1} de {total}: {Path(label).name}")
            self._mark(label, "▶")
            self.current.setRange(0, 0)

    def _sub(self, done, total):
        self.current.setRange(0, max(total, 1))
        self.current.setValue(done)

    def _item(self, it):
        self.results.append(it)
        for li in self.items.get(it["src"], []):
            if li.text().startswith("▶"):
                li.setText(("✔  " if it.get("ok") else "✖  ") + Path(it["src"]).name +
                           ("" if it.get("ok") else f" — {it.get('error', '')}"))
                break
        self.total.setValue(len(self.results))

    def cancel(self):
        if self.task is not None and self.state == "running":
            self.cancel_btn.setEnabled(False)
            self.label.setText("Cancelando…")
            self.task.cancel()
        elif self.state != "running":
            self.reject()

    def _end(self, res, state, msg=""):
        self.state = state
        if res is not None and isinstance(res, list):
            self.results = res
        elif self.task is not None and self.task.partial:
            self.results = list(self.task.partial)
        ok = sum(1 for r in self.results if r.get("ok"))
        bad = sum(1 for r in self.results if not r.get("ok"))
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.text().startswith(("•", "▶")):
                it.setText("–  " + it.text()[3:] + (" (cancelado)" if state == "canceled" else ""))
        head = {"done": "Terminado", "canceled": "Cancelado", "error": f"Error: {msg}"}[state]
        self.label.setText(f"{head}: {ok} correctos, {bad} con errores, "
                           f"{len(self.files) - ok - bad} sin procesar · {self.folder}")
        self.current.setRange(0, 1)
        self.current.setValue(1 if state == "done" else 0)
        self.cancel_btn.setEnabled(False)
        self.close_btn.setEnabled(True)
        self.open_btn.setEnabled(bool(ok))

    def _open_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder))

    def reject(self):
        if self.state == "running":
            self.cancel()
            return
        super().reject()


class PreferencesDialog(QDialog):
    """Preferencias persistentes (QSettings) y atajos de teclado personalizables."""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QKeySequenceEdit, QTableWidget, QTableWidgetItem, QHeaderView
        self.setWindowTitle("Preferencias")
        self.win, self.s = win, win.settings
        s = self.s
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)
        # General
        g = QWidget()
        f = QFormLayout(g)
        self.theme = QComboBox()
        for k, v in (("system", "Según el sistema"), ("light", "Claro"), ("dark", "Oscuro")):
            self.theme.addItem(v, k)
        cur = s.value("prefs/theme", None) or (("dark" if s.value("dark", False, bool) else "light")
                                                if s.contains("dark") else "system")
        self.theme.setCurrentIndex(max(0, self.theme.findData(cur)))
        f.addRow("Tema", self.theme)
        self.restore = QCheckBox("Reabrir los documentos de la última sesión")
        self.restore.setChecked(s.value("prefs/restore_session", True, bool))
        f.addRow(self.restore)
        self.recent = QCheckBox("Registrar los archivos en «Recientes» del escritorio (Dolphin, KDE)")
        self.recent.setChecked(s.value("prefs/desktop_recent", True, bool))
        f.addRow(self.recent)
        self.autosave = QSpinBox()
        self.autosave.setRange(10, 3600)
        self.autosave.setSuffix(" s")
        self.autosave.setValue(int(s.value("prefs/autosave", 45, int)))
        f.addRow("Copia de recuperación cada", self.autosave)
        self.ocr_lang = QLineEdit(s.value("ocr/lang", "spa+eng"))
        f.addRow("Idiomas OCR predeterminados", self.ocr_lang)
        tabs.addTab(g, "General")
        # Firmas
        fs = QWidget()
        f = QFormLayout(fs)
        self.tsa = QLineEdit(s.value("sign/tsa", ""))
        self.tsa.setPlaceholderText("https://… (vacío = sin sello de tiempo)")
        f.addRow("Servidor de sellado de tiempo", self.tsa)
        self.online = QCheckBox("Comprobar revocación en línea (OCSP/CRL) al validar")
        self.online.setChecked(s.value("sign/online", False, bool))
        f.addRow(self.online)
        note = QLabel("El sello de tiempo y la comprobación en línea envían a esos servidores el resumen "
                      "criptográfico del documento o el certificado; el contenido no sale del equipo.")
        note.setWordWrap(True)
        note.setProperty("muted", True)
        f.addRow(note)
        tabs.addTab(fs, "Firmas")
        # Atajos
        sw = QWidget()
        sl = QVBoxLayout(sw)
        spec = win.shortcut_spec()
        self.table = QTableWidget(len(spec), 2)
        self.table.setHorizontalHeaderLabels(["Acción", "Atajo"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.editors = {}
        for r, (sid, text, _ic, default, _fn) in enumerate(spec):
            it = QTableWidgetItem(text)
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            it.setToolTip(f"Predeterminado: {default}")
            self.table.setItem(r, 0, it)
            ed = QKeySequenceEdit()
            from PySide6.QtGui import QKeySequence
            ed.setKeySequence(QKeySequence(win.shortcut_keys(sid).split(";")[0].strip()))
            ed.setProperty("extra", ";".join(win.shortcut_keys(sid).split(";")[1:]))
            if hasattr(ed, "setClearButtonEnabled"):
                ed.setClearButtonEnabled(True)
            self.table.setCellWidget(r, 1, ed)
            self.editors[sid] = (ed, default)
        sl.addWidget(self.table)
        reset = QPushButton("Restablecer atajos predeterminados")
        reset.clicked.connect(self.reset_shortcuts)
        sl.addWidget(reset)
        tabs.addTab(sw, "Atajos")
        lay.addWidget(buttons(self, "Guardar"))
        self.resize(560, 520)

    def reset_shortcuts(self):
        from PySide6.QtGui import QKeySequence
        for sid, (ed, default) in self.editors.items():
            ed.setKeySequence(QKeySequence(default.split(";")[0].strip()))
            ed.setProperty("extra", ";".join(default.split(";")[1:]))

    def shortcut_value(self, sid):
        ed, _d = self.editors[sid]
        first = ed.keySequence().toString()
        extra = [k.strip() for k in (ed.property("extra") or "").split(";") if k.strip()]
        return "; ".join([first] + extra if first else extra)

    def conflicts(self):
        seen = {}
        for sid in self.editors:
            for k in self.shortcut_value(sid).split(";"):
                k = k.strip()
                if k:
                    seen.setdefault(k, []).append(sid)
        return {k: v for k, v in seen.items() if len(v) > 1}

    def accept(self):
        c = self.conflicts()
        if c:
            QMessageBox.warning(self, self.windowTitle(), "Atajos repetidos:\n" +
                                "\n".join(f"{k}: {', '.join(v)}" for k, v in c.items()))
            return
        super().accept()

    def save(self):
        s = self.s
        s.setValue("prefs/theme", self.theme.currentData())
        s.setValue("prefs/restore_session", self.restore.isChecked())
        s.setValue("prefs/desktop_recent", self.recent.isChecked())
        s.setValue("prefs/autosave", self.autosave.value())
        s.setValue("ocr/lang", self.ocr_lang.text().strip() or "spa+eng")
        s.setValue("sign/tsa", self.tsa.text().strip())
        s.setValue("sign/online", self.online.isChecked())
        for sid, (_ed, default) in self.editors.items():
            v = self.shortcut_value(sid)
            if v.replace(" ", "") == default.replace(" ", ""):
                s.remove(f"shortcuts/{sid}")
            else:
                s.setValue(f"shortcuts/{sid}", v)
        s.sync()
