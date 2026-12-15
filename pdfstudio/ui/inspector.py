"""Inspector contextual de propiedades (panel lateral derecho, estilo PDFelement).

Muestra y edita las propiedades del objeto seleccionado: anotación, imagen del
contenido o campo de formulario; sin selección, datos de la página y del documento.
Toda modificación pasa por DocumentWidget.run_edit (deshacible). La reconstrucción
del panel se difiere con un temporizador: ningún botón se destruye dentro de su
propio manejador."""
from __future__ import annotations

import os

import pymupdf
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from ..core import ops
from .dialogs import ColorButton

Rect = pymupdf.Rect
SHORT = {"rotate-left": "Girar izq.", "rotate-right": "Girar der.", "flip-h": "Voltear ↔", "flip-v": "Voltear ↕",
         "gray": "Grises", "invert": "Invertir"}


def _spin(v, lo=-10000, hi=10000, step=1.0, dec=1):
    s = QDoubleSpinBox()
    s.setMinimumWidth(70)
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(v)
    s.setSuffix(" pt")
    return s


class InspectorPanel(QScrollArea):
    def __init__(self, dw):
        super().__init__()
        self.dw = dw
        self.setObjectName("Inspector")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(240)
        self.setMaximumWidth(380)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.refresh)
        self.kind = None
        self.w = {}            # controles del objeto actual (para pruebas y aplicar)
        self._body = None

    def schedule(self):
        if self.isVisible():
            self._timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        self.schedule()

    # --------------------------------------------------------------- construcción
    def refresh(self):
        old = self.takeWidget()
        if old is not None:
            old.deleteLater()
        self.w = {}
        body = QWidget()
        body.setObjectName("InspectorBody")
        self._building = body
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(12, 12, 12, 12)
        self.lay.setSpacing(8)
        sel = self.dw.view.sel_obj
        self.kind = sel["kind"] if sel else None
        try:
            if sel and sel["kind"] == "annot":
                self._annot(sel)
            elif sel and sel["kind"] == "image":
                self._image(sel)
            elif sel and sel["kind"] == "widget":
                self._widget(sel)
            else:
                self.kind = None
                self._page()
        except Exception as e:  # objeto desaparecido tras deshacer
            self.lay.addWidget(QLabel(f"Sin datos: {e}"))
        self.lay.addStretch(1)
        self.setWidget(body)
        self._body = body

    def _title(self, text, sub=""):
        t = QLabel(text)
        t.setStyleSheet("font-weight: 600; font-size: 14px;")
        self.lay.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setWordWrap(True)
            s.setProperty("muted", True)
            self.lay.addWidget(s)

    def _form(self):
        f = QFormLayout()
        f.setLabelAlignment(Qt.AlignRight)
        self.lay.addLayout(f)
        return f

    def _button(self, text, fn, row=None):
        b = QPushButton(text)
        b.clicked.connect(lambda: QTimer.singleShot(0, fn))
        (row or self.lay).addWidget(b)
        return b

    def _geometry(self, f, r):
        self.w["x"], self.w["y"] = _spin(r.x0), _spin(r.y0)
        self.w["width"], self.w["height"] = _spin(r.width, 1), _spin(r.height, 1)
        for k, lab in (("x", "X"), ("y", "Y"), ("width", "Ancho"), ("height", "Alto")):
            f.addRow(lab, self.w[k])
        self.w["keep"] = QCheckBox("Mantener proporción")
        self.w["keep"].setChecked(True)
        ratio = r.width / max(r.height, 1e-6)
        self.w["width"].valueChanged.connect(lambda v: self.w["keep"].isChecked() and not self.w["height"].hasFocus()
                                             and self._set_quiet("height", v / ratio))
        self.w["height"].valueChanged.connect(lambda v: self.w["keep"].isChecked() and self.w["height"].hasFocus()
                                              and self._set_quiet("width", v * ratio))
        f.addRow("", self.w["keep"])

    def _set_quiet(self, k, v):
        s = self.w[k]
        s.blockSignals(True)
        s.setValue(v)
        s.blockSignals(False)

    def geometry(self):
        x, y = self.w["x"].value(), self.w["y"].value()
        return Rect(x, y, x + self.w["width"].value(), y + self.w["height"].value())

    # ------------------------------------------------------------------- tipos
    def _page(self):
        dw = self.dw
        doc = dw.document
        pno = dw.view.current
        page = doc.page(pno)
        r = page.rect
        self._title(f"Página {pno + 1} de {len(doc)}", "Selecciona una anotación, imagen (herramienta Editar) "
                    "o campo (Editar campos) para ver sus propiedades.")
        f = self._form()
        f.addRow("Tamaño", QLabel(f"{r.width:.0f} × {r.height:.0f} pt ({r.width / 72 * 25.4:.0f} × "
                                  f"{r.height / 72 * 25.4:.0f} mm)"))
        f.addRow("Rotación", QLabel(f"{page.rotation}°"))
        n_annots = sum(1 for a in page.annots() if a.type[0] not in (pymupdf.PDF_ANNOT_POPUP,
                                                                     pymupdf.PDF_ANNOT_WIDGET))
        f.addRow("Anotaciones", QLabel(str(n_annots)))
        f.addRow("Imágenes", QLabel(str(len(page.get_images()))))
        f.addRow("Campos", QLabel(str(len(list(page.widgets() or [])))))
        self._title("Documento")
        f = self._form()
        m = doc.doc.metadata or {}
        f.addRow("Archivo", QLabel(os.path.basename(doc.path) if doc.path else doc.name))
        f.addRow("Título", QLabel(m.get("title") or "—"))
        f.addRow("Autor", QLabel(m.get("author") or "—"))
        f.addRow("Versión", QLabel(m.get("format") or "—"))
        f.addRow("Firmas", QLabel("Sí" if doc.doc.get_sigflags() > 0 else "No"))
        for lab in self._body_labels():
            lab.setWordWrap(True)

    def _body_labels(self):
        # El cuerpo en construcción aún no es hijo del panel (setWidget llega al final de refresh).
        return getattr(self, "_building", self).findChildren(QLabel)

    def _annot(self, sel):
        page = self.dw.document.page(sel["pno"])
        a = ops.find_annot(page, sel["xref"])
        if a is None:
            raise ValueError("anotación no encontrada")
        p = ops.annot_props(a)
        self._title(f"Anotación: {p['type']}", f"Página {sel['pno'] + 1}")
        f = self._form()
        self.w["author"] = QLineEdit(p["author"])
        f.addRow("Autor", self.w["author"])
        self.w["content"] = QPlainTextEdit(p["content"])
        self.w["content"].setMaximumHeight(80)
        f.addRow("Comentario", self.w["content"])
        self.w["color"] = ColorButton(p["stroke"] or p["fill"] or (0, 0, 0))
        f.addRow("Color", self.w["color"])
        self.w["opacity"] = QSlider(Qt.Horizontal)
        self.w["opacity"].setRange(5, 100)
        self.w["opacity"].setValue(int(p["opacity"] * 100))
        f.addRow("Opacidad", self.w["opacity"])
        self.w["line"] = QDoubleSpinBox()
        self.w["line"].setRange(0, 30)
        self.w["line"].setSingleStep(.5)
        self.w["line"].setValue(p["width"])
        f.addRow("Grosor", self.w["line"])
        self.w["hidden"] = QCheckBox("Oculta")
        self.w["hidden"].setChecked(p["hidden"])
        f.addRow("", self.w["hidden"])
        self._geometry(f, p["rect"])
        row = QHBoxLayout()
        self.lay.addLayout(row)
        self._button("Aplicar", self.apply_annot, row)
        self._button("Eliminar", self.dw.delete_selection, row)

    def apply_annot(self):
        sel = self.dw.view.sel_obj
        if not sel or sel["kind"] != "annot":
            return
        pno, xref = sel["pno"], sel["xref"]
        page = self.dw.document.page(pno)
        a = ops.find_annot(page, xref)
        if a is None:
            return
        p = ops.annot_props(a)
        col = self.w["color"].color
        is_fill_only = p["stroke"] is None and p["fill"] is not None
        author, content = self.w["author"].text(), self.w["content"].toPlainText()
        op, width, hidden = self.w["opacity"].value() / 100, self.w["line"].value(), self.w["hidden"].isChecked()
        new = self.geometry()

        def fn(d):
            pg = d[pno]
            ops.set_annot_props(pg, xref, stroke=None if is_fill_only else col, fill=col if is_fill_only else None,
                                width=width, opacity=op, content=content)
            an = ops.find_annot(pg, xref)
            if an is not None and author != p["author"]:
                an.set_info(title=author)
            if hidden != p["hidden"]:
                ops.set_annot_hidden(pg, xref, hidden)
            if max(abs(a1 - b1) for a1, b1 in zip(new, p["rect"])) > .05:
                return ops.transform_annot(pg, xref, new)
            return xref
        res = self.dw.run_edit("Propiedades de anotación", fn, [pno])
        if res and self.dw.view.sel_obj:
            self.dw.view.sel_obj.update(xref=res, rect=Rect(new))
        self.dw.view.viewport().update()
        self.schedule()

    def _image(self, sel):
        page = self.dw.document.page(sel["pno"])
        info = ops.image_info(page, sel["rect"], sel["xref"])
        self._title("Imagen", f"Página {sel['pno'] + 1}")
        f = self._form()
        f.addRow("Píxeles", QLabel(f"{info['width']} × {info['height']}"))
        f.addRow("Resolución", QLabel(f"{info['dpi'][0]} × {info['dpi'][1]} ppp"))
        csn = info["colorspace"]
        if csn.startswith("ICCBased("):
            csn = csn[9:].split(",")[0] + " (ICC)"
        cs = QLabel(f"{csn}, {info['bpc']} bits{' + máscara' if info['mask'] else ''}")
        cs.setWordWrap(True)
        f.addRow("Color", cs)
        f.addRow("Formato", QLabel(f"{info['ext'].upper()}, {info['bytes'] / 1024:.0f} KB"))
        self._geometry(f, info["rect"])
        self._button("Aplicar posición y tamaño", self.apply_image_geometry)
        g = QGridLayout()
        self.lay.addLayout(g)
        acts = [("Sustituir…", lambda: self.dw.replace_selected_image()),
                ("Extraer…", lambda: self.dw.extract_selected_image())] + \
               [(SHORT.get(o, lab), (lambda o=o: self.dw.edit_selected_image(o)))
                for o, lab in ops.IMAGE_EDITS.items() if o not in ("brightness", "contrast")]
        for i, (lab, fn) in enumerate(acts):
            b = QPushButton(lab)
            b.setToolTip(ops.IMAGE_EDITS.get(next((o for o, v in SHORT.items() if v == lab), ""), lab))
            b.setMinimumWidth(60)
            b.clicked.connect(lambda _=False, fn=fn: QTimer.singleShot(0, fn))
            g.addWidget(b, i // 2, i % 2)
            self.w["btn:" + lab] = b
        f = self._form()
        for k, lab in (("brightness", "Brillo"), ("contrast", "Contraste")):
            s = QSpinBox()
            s.setMinimumWidth(60)
            s.setRange(10, 300)
            s.setValue(100)
            s.setSuffix(" %")
            row = QHBoxLayout()
            row.addWidget(s, 1)
            b = QPushButton("Aplicar")
            b.clicked.connect(lambda _=False, k=k, s=s: QTimer.singleShot(
                0, lambda: self.dw.edit_selected_image(k, s.value() / 100)))
            row.addWidget(b)
            self.w[k] = s
            f.addRow(lab, row)
        self._button("Eliminar imagen", self.dw.delete_selection)

    def apply_image_geometry(self):
        sel = self.dw.view.sel_obj
        if sel and sel["kind"] == "image":
            self.dw.on_transform(sel, self.geometry())
            self.schedule()

    def _widget(self, sel):
        page = self.dw.document.page(sel["pno"])
        p = ops.field_props(page, sel["xref"])
        if p is None:
            raise ValueError("campo no encontrado")
        self._title(f"Campo: {p['type']}", f"Página {sel['pno'] + 1}")
        f = self._form()
        self.w["name"] = QLineEdit(p["name"])
        f.addRow("Nombre", self.w["name"])
        self.w["tooltip"] = QLineEdit(p["tooltip"])
        f.addRow("Descripción", self.w["tooltip"])
        f.addRow("Valor", QLabel(str(p["value"]) if p["value"] not in (None, "") else "—"))
        self.w["required"] = QCheckBox("Obligatorio")
        self.w["required"].setChecked(p["required"])
        self.w["readonly"] = QCheckBox("Solo lectura")
        self.w["readonly"].setChecked(p["readonly"])
        f.addRow("", self.w["required"])
        f.addRow("", self.w["readonly"])
        if p["type_id"] in (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX):
            self.w["choices"] = QPlainTextEdit("\n".join(p["choices"]))
            self.w["choices"].setMaximumHeight(90)
            self.w["choices"].setToolTip("Una opción por línea")
            f.addRow("Opciones", self.w["choices"])
        self._geometry(f, p["rect"])
        self.w["keep"].setChecked(False)
        row = QHBoxLayout()
        self.lay.addLayout(row)
        self._button("Aplicar", self.apply_widget, row)
        self._button("Eliminar", self.dw.delete_selection, row)

    def apply_widget(self):
        sel = self.dw.view.sel_obj
        if not sel or sel["kind"] != "widget":
            return
        pno, xref = sel["pno"], sel["xref"]
        ch = None
        if "choices" in self.w:
            ch = [c.strip() for c in self.w["choices"].toPlainText().splitlines() if c.strip()]
        vals = dict(name=self.w["name"].text(), tooltip=self.w["tooltip"].text(),
                    required=self.w["required"].isChecked(), readonly=self.w["readonly"].isChecked(),
                    choices=ch, rect=self.geometry())
        self.dw.run_edit("Propiedades del campo", lambda d: ops.set_field_props(d[pno], xref, **vals), [pno])
        if self.dw.view.sel_obj:
            self.dw.view.sel_obj["rect"] = Rect(vals["rect"])
        self.dw.view.viewport().update()
        self.schedule()
