"""Vista y controlador de un documento abierto (una pestaña)."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pymupdf
from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPainter, QColor, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QMessageBox, QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
                               QDialog, QFormLayout, QSpinBox, QComboBox, QLineEdit, QDialogButtonBox)

from ..core import ops, textedit
from ..core.document import Document
from . import dialogs, icons, theme
from .editors import FieldEditor, InlineTextEditor, qt_font_for
from .panels import AnnotationPanel, BookmarkPanel, OrganizerView, SearchPanel, ThumbnailPanel
from .render import RenderManager, pix_to_qimage
from .tasks import Task
from .viewer import PageView

Rect, Point = pymupdf.Rect, pymupdf.Point



def safe_uri(uri: str) -> bool:
    """Enlaces de un PDF que se pueden abrir: solo web y correo (no file:, smb:, programas…)."""
    u = QUrl(uri.strip())
    return u.isValid() and u.scheme().lower() in ("http", "https", "mailto") and \
        (u.scheme().lower() == "mailto" or bool(u.host()))

class DocumentWidget(QWidget):
    stateChanged = Signal()
    message = Signal(str)
    toolReset = Signal()
    openRequested = Signal(str)
    selectionChanged = Signal()

    def __init__(self, document: Document, settings, parent=None):
        super().__init__(parent)
        self.document = document
        self.settings = settings
        self.rm = RenderManager(document, self)
        self.view = PageView(document, self.rm)
        self.signature_path = None
        self.stamp_index = 0
        self.styles = {
            "markup": {"color": (1, .85, 0), "opacity": 1.0, "width": 1.0},
            "underline": {"color": (0, .45, 1), "opacity": 1.0, "width": 1.0},
            "strike": {"color": (1, .23, .19), "opacity": 1.0, "width": 1.0},
            "shape": {"color": (1, .23, .19), "opacity": 1.0, "width": 1.5},
            "ink": {"color": (.04, .2, .8), "opacity": 1.0, "width": 2.0},
            "text": {"color": (0, 0, 0), "opacity": 1.0, "width": 12},
            "note": {"color": (1, .8, 0), "opacity": 1.0, "width": 1},
        }
        self._editor = None
        self._pending_sign = None
        self._build()
        document.add_listener(self._doc_changed)
        self._panel_timer = QTimer(self)
        self._panel_timer.setSingleShot(True)
        self._panel_timer.setInterval(250)
        self._panel_timer.timeout.connect(self._refresh_panel)

    # ================================================================ interfaz
    def _build(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        rail = QWidget()
        rail.setObjectName("SideRail")
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(4, 8, 4, 8)
        rl.setSpacing(4)
        self.side_stack = QStackedWidget()
        self.side_stack.setObjectName("Sidebar")
        self.thumbs = ThumbnailPanel(self.document, self.rm, self.reorder)
        self.thumbs.pageActivated.connect(lambda p: self.view.go_to(p))
        self.bookmarks = BookmarkPanel(self)
        self.bookmarks.goTo.connect(self._goto_dest)
        self.annots = AnnotationPanel(self)
        self.search = SearchPanel(self)
        self.side_group = QButtonGroup(self)
        self.side_group.setExclusive(False)
        for i, (ic, tip, w) in enumerate([("thumbs", "Miniaturas", self.thumbs), ("bookmark", "Marcadores", self.bookmarks),
                                          ("annots", "Anotaciones", self.annots), ("search", "Buscar", self.search)]):
            b = QToolButton()
            b.setIcon(icons.icon(ic))
            b.setProperty("icon_name", ic)
            b.setIconSize(QSize(20, 20))
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setFixedSize(36, 36)
            self.side_group.addButton(b, i)
            rl.addWidget(b)
            self.side_stack.addWidget(w)
        rl.addStretch()
        self.side_group.idClicked.connect(self._side_clicked)
        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.side_stack)
        self.center = QStackedWidget()
        self.center.addWidget(self.view)
        self.organizer = None
        self.splitter.addWidget(self.center)
        from .inspector import InspectorPanel
        self.inspector = InspectorPanel(self)
        self.splitter.addWidget(self.inspector)
        self.inspector.setVisible(bool(self.settings.value("inspector/visible", False, bool))
                                  if self.settings is not None else False)
        self.splitter.setStretchFactor(1, 1)
        self.side_stack.setMinimumWidth(170)
        self.splitter.setSizes([190, 1000])
        lay.addWidget(rail)
        lay.addWidget(self.splitter, 1)
        self.side_group.button(0).setChecked(True)
        v = self.view
        v.pageChanged.connect(self._page_changed)
        v.placed.connect(self.on_placed)
        v.objectTransformed.connect(self.on_transform)
        v.objectActivated.connect(self.on_activate)
        v.textActivated.connect(self.edit_text_at)
        v.linkActivated.connect(self.follow_link)
        v.contextRequested.connect(self.context_menu)
        v.toolFinished.connect(self.toolReset.emit)
        v.selectionChanged.connect(self.selectionChanged.emit)
        v.selectionChanged.connect(self.inspector.schedule)
        v.pageChanged.connect(lambda *_: self.inspector.schedule() if self.view.sel_obj is None else None)
        v.zoomChanged.connect(lambda *_: self.stateChanged.emit())

    def _side_clicked(self, i):
        b = self.side_group.button(i)
        for other in self.side_group.buttons():
            if other is not b:
                other.setChecked(False)
        if b.isChecked():
            self.side_stack.setCurrentIndex(i)
            self.side_stack.show()
            self._refresh_panel()
        else:
            self.side_stack.hide()

    def show_side(self, i):
        b = self.side_group.button(i)
        b.setChecked(True)
        self._side_clicked(i)

    def toggle_sidebar(self):
        if self.side_stack.isVisible():
            for b in self.side_group.buttons():
                b.setChecked(False)
            self.side_stack.hide()
        else:
            self.show_side(max(self.side_stack.currentIndex(), 0))

    def _refresh_panel(self):
        w = self.side_stack.currentWidget()
        if self.side_stack.isVisible() and hasattr(w, "refresh"):
            w.refresh()

    def toggle_inspector(self, on=None):
        on = not self.inspector.isVisible() if on is None else on
        self.inspector.setVisible(on)
        if self.settings is not None:
            self.settings.setValue("inspector/visible", on)
        return on

    # ------------------------------------------------- imágenes seleccionadas
    def _sel_image(self):
        sel = self.view.sel_obj
        return sel if sel and sel["kind"] == "image" else None

    def _image_result(self, res):
        if res and self.view.sel_obj:
            r, x = res
            self.view.sel_obj.update(rect=Rect(r), xref=x)
            self.view.viewport().update()
            self.inspector.schedule()

    def edit_selected_image(self, op, amount=1.0):
        sel = self._sel_image()
        if not sel:
            return None
        pno, xref, r = sel["pno"], sel["xref"], Rect(sel["rect"])
        res = self.run_edit(ops.IMAGE_EDITS.get(op, "Editar imagen"),
                            lambda d: ops.edit_image(d[pno], r, xref, op, amount), [pno])
        self._image_result(res)
        return res

    def replace_selected_image(self, filename=None, keep_proportion=True):
        sel = self._sel_image()
        if not sel:
            return None
        if filename is None:
            filename, _ = QFileDialog.getOpenFileName(self, "Sustituir imagen", str(Path.home()),
                                                      "Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)")
            if not filename:
                return None
        img = QImage(filename)
        if img.isNull():
            self.error("No se pudo leer la imagen")
            return None
        data = Path(filename).read_bytes()
        if Path(filename).suffix.lower() not in (".png", ".jpg", ".jpeg"):
            from PySide6.QtCore import QBuffer, QByteArray, QIODevice
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            img.save(buf, "PNG")
            data = bytes(ba)
        pno, xref, r = sel["pno"], sel["xref"], Rect(sel["rect"])
        res = self.run_edit("Sustituir imagen", lambda d: ops.replace_image(d[pno], r, xref, stream=data,
                                                                         keep_proportion=keep_proportion), [pno])
        self._image_result(res)
        return res

    def extract_selected_image(self, out=None):
        sel = self._sel_image()
        if not sel:
            return None
        data = ops._image_bytes(self.document.doc, sel["xref"])
        ext = "jpg" if data[:2] == b"\xff\xd8" else "png"
        out = out or self.ask_save_path("Guardar imagen", f"imagen-p{sel['pno'] + 1}.{ext}",
                                        f"Imagen (*.{ext})")
        if out:
            Path(out).write_bytes(data)
            self.message.emit(f"Imagen guardada: {out}")
        return out

    def _page_changed(self, p):
        self.rm.focus(p)
        self.thumbs.set_current(p)
        self.stateChanged.emit()

    def _doc_changed(self, kind, pages):
        self.inspector.schedule()
        self._panel_timer.start()
        self.stateChanged.emit()

    def _goto_dest(self, pno, to):
        self.view.go_to(pno, Rect(to.x, to.y, to.x + 1, to.y + 1) if to else None)

    @property
    def title(self):
        return ("● " if self.document.dirty else "") + self.document.name

    # ============================================================== ediciones
    def run_edit(self, name, fn, pages=None, structure=False):
        """Ejecuta una edición deshacible. pages=None y structure=False => página actual."""
        if pages is None and not structure:
            pages = [self.view.current]
        keep = self.organizer.selected_pages() if self.organizer_visible() else None
        n = len(self.document)
        try:
            res = self.document.edit(name, fn, None if structure else pages)
            self.message.emit(name)
            if keep and len(self.document) == n:
                self._reselect(keep)
            return res
        except Exception as e:
            self.error(f"{name}: {e}")
            return None

    def error(self, msg):
        QMessageBox.warning(self, "PDF Studio", str(msg))

    def undo(self):
        if self._editor is not None:
            return
        if self.document.undo():
            self.view.clear_selection()
            self.message.emit("Deshacer")

    def redo(self):
        if self._editor is not None:
            return
        if self.document.redo():
            self.view.clear_selection()
            self.message.emit("Rehacer")

    def style_for(self, tool):
        key = {"highlight": "markup", "squiggly": "markup", "area": "markup", "underline": "underline",
               "strike": "strike", "ink": "ink", "line": "shape", "arrow": "shape", "rect": "shape",
               "oval": "shape", "text": "text", "note": "note"}.get(tool)
        return self.styles.get(key) if key else None

    def set_tool(self, tool, finish=True):
        if finish:
            self.finish_editor()
        self.view.set_tool(tool)
        st = self.style_for(tool)
        if st:
            self.view.tool_style = st

    # ---------------------------------------------------------- colocación
    def on_placed(self, tool, pno, data):
        st = self.style_for(tool) or {}
        col, op, w = st.get("color"), st.get("opacity", 1), st.get("width", 1)
        if tool in ("highlight", "underline", "strike", "squiggly"):
            per = data.get("by_page") or {pno: data["rects"]}
            self.run_edit({"highlight": "Resaltar", "underline": "Subrayar", "strike": "Tachar",
                           "squiggly": "Ondulado"}[tool],
                          lambda d: [ops.add_text_markup(d[p], tool, rs, col, op) for p, rs in per.items()],
                          list(per))
        elif tool == "area":
            r = data.get("rect") or (data.get("rects") or [None])[0]
            if r is None:
                return
            self.run_edit("Resaltar área", lambda d: ops.add_shape(d[pno], "area", r.tl, r.br, col, opacity=.35), [pno])
        elif tool in ("redact", "redact-text"):
            per = data.get("by_page") or {pno: data.get("rects") or ([data["rect"]] if data.get("rect") else [])}
            per = {p: rs for p, rs in per.items() if rs}
            if per:
                self.run_edit("Marcar redacción",
                              lambda d: [ops.mark_redaction(d[p], r) for p, rs in per.items() for r in rs], list(per))
                self.message.emit("Área marcada. Usa «Aplicar redacción» para eliminar el contenido definitivamente.")
        elif tool == "ink":
            self.run_edit("Dibujo", lambda d: ops.add_ink(d[pno], data["paths"], col, w, op), [pno])
        elif tool in ("line", "arrow"):
            self.run_edit("Línea", lambda d: ops.add_shape(d[pno], tool, data["a"], data["b"], col, None, w, op), [pno])
        elif tool in ("rect", "oval"):
            r = data["rect"]
            self.run_edit("Figura", lambda d: ops.add_shape(d[pno], tool, r.tl, r.br, col, None, w, op), [pno])
        elif tool == "note":
            t, ok = QInputDialog.getMultiLineText(self, "Nota", "Comentario:")
            if ok and t.strip():
                self.run_edit("Nota", lambda d: ops.add_note(d[pno], data["point"], t, col), [pno])
        elif tool == "text":
            self.new_text_at(pno, data["point"], data.get("rect"))
        elif tool == "image":
            self.insert_image(pno, data["point"], data.get("rect"))
        elif tool == "signature":
            self.place_signature(pno, data["point"], data.get("rect"))
        elif tool == "stamp":
            pt = data["point"]
            r = data.get("rect") or Rect(pt.x, pt.y, pt.x + 170, pt.y + 50)
            idx = self.stamp_index
            self.run_edit("Sello", lambda d: ops.add_stamp(d[pno], r, idx), [pno])
        elif tool == "link":
            r = data.get("rect")
            if r is None:
                pt = data["point"]
                r = Rect(pt.x, pt.y, pt.x + 120, pt.y + 18)
            self.add_link(pno, r)
        elif tool == "snapshot":
            if data.get("rect"):
                self.snapshot(pno, data["rect"])
        elif tool == "crop":
            if data.get("rect"):
                self.crop_to(pno, data["rect"])
        elif tool.startswith("field-"):
            kind = {"field-text": "text", "field-check": "check", "field-radio": "radio", "field-combo": "combo",
                    "field-list": "list", "field-sign": "sign"}[tool]
            pt = data["point"]
            default = {"check": (14, 14), "radio": (14, 14), "list": (140, 60), "sign": (180, 50)}.get(kind, (160, 20))
            r = data.get("rect") or Rect(pt.x, pt.y, pt.x + default[0], pt.y + default[1])
            choices = None
            if kind in ("combo", "list"):
                t, ok = QInputDialog.getText(self, "Opciones", "Opciones separadas por comas:",
                                             text="Opción 1, Opción 2, Opción 3")
                if not ok:
                    return
                choices = [c.strip() for c in t.split(",") if c.strip()] or ["Opción 1"]
            self.run_edit("Crear campo", lambda d: ops.add_field(d[pno], kind, r, choices=choices), [pno])
        elif tool in ("check", "cross", "dot", "square"):
            pt = data["point"]
            col = (0, 0, 0)

            def mark(d):
                p = d[pno]
                if tool == "dot":
                    p.draw_circle(pt, 3, color=col, fill=col)
                elif tool == "square":
                    p.draw_rect(Rect(pt.x - 4, pt.y - 4, pt.x + 4, pt.y + 4), color=col, fill=col)
                elif tool == "check":
                    p.draw_polyline([pt + (-5, 0), pt + (-1, 5), pt + (7, -6)], color=col, width=1.6)
                else:
                    p.draw_line(pt + (-5, -5), pt + (5, 5), color=col, width=1.6)
                    p.draw_line(pt + (-5, 5), pt + (5, -5), color=col, width=1.6)
            self.run_edit("Marca", mark, [pno])
        elif tool == "ocr-region":
            if data.get("rect"):
                r = Rect(data["rect"])
                QTimer.singleShot(0, lambda: self.ocr(regions={pno: [r]}, ask=False))
        elif tool == "digisign":
            if self._pending_sign:
                pt = data.get("point")
                r = data.get("rect") or Rect(pt.x, pt.y, pt.x + 200, pt.y + 60)
                vals, self._pending_sign = self._pending_sign, None
                self.toolReset.emit()
                QTimer.singleShot(0, lambda: self.do_digital_sign(vals, pno, r))
        elif tool == "fill-field":
            self.fill_field(pno, data["xref"], data["rect"])

    # ----------------------------------------------------- editor integrado
    def finish_editor(self):
        if self._editor is not None:
            self._editor.finish(True) if hasattr(self._editor, "finish") else None

    def _open_editor(self, editor, pno, rect, on_commit):
        self.finish_editor()
        self._editor = editor

        def done(value=None, ok=True):
            if self._editor is editor:
                self._editor = None
            self.view.remove_overlay(editor)
            self.view.setFocus()
            if ok:
                on_commit(value)
        editor.committed.connect(lambda v: done(v, True))
        editor.cancelled.connect(lambda: done(None, False))
        self.view.add_overlay(editor, pno, rect)
        editor.setFocus()

    def edit_text_at(self, pno, pt):
        page = self.document.page(pno)
        block = textedit.block_at(page, pt)
        if not block:
            return
        st = textedit.block_style(block)
        doc = self.document.doc
        runs = textedit.block_runs(block)
        styles, run_specs = [], []
        for r in runs:
            sp = r["span"]
            idx = next((k for k, s2 in enumerate(styles) if textedit.same_style(s2, sp)), None)
            if idx is None:
                styles.append(sp)
                idx = len(styles) - 1
            ch = textedit.resolve_font(doc, page, sp, r["text"])
            run_specs.append((r["text"], qt_font_for(ch, sp["size"] * self.view.zoom),
                              textedit.int_to_rgb(sp["color"]), idx, sp["size"]))
        dom = textedit.dominant_span(block)
        dom_idx = next((k for k, s2 in enumerate(styles) if textedit.same_style(s2, dom)), 0)
        text = textedit.block_text(block)
        choice = textedit.resolve_font(doc, page, dom, text)
        font = qt_font_for(choice, st["size"] * self.view.zoom)
        multi = len(block["lines"]) > 1
        # dirección del texto tal como se ve (la página puede estar girada)
        m = page.rotation_matrix
        vx, vy = st["dir"][0] * m.a + st["dir"][1] * m.c, st["dir"][0] * m.b + st["dir"][1] * m.d
        upright = abs(vx) > .99
        ed = InlineTextEditor(text, font, st["color"], wrap=multi and upright, align=st["align"],
                              pt_size=st["size"], runs=run_specs)
        original = ed.runs()
        rect = Rect(block["bbox"])
        self.view.clear_selection()
        self.message.emit(f"Editando · fuente: {textedit.clean_font_name(st['font'])} "
                          f"({'incrustada' if choice.source == 'embedded' else 'sistema' if choice.source == 'system' else 'estándar'})"
                          f" {st['size']:.1f} pt" + ("" if upright else " · texto girado: se edita en horizontal")
                          + " · Ctrl+B/I estilo · Ctrl+Intro confirma, Esc cancela")

        def commit(new):
            if new is None or new == original:
                return
            new_runs = [(t, textedit.styled_span(styles[idx if idx is not None else dom_idx], bold, italic))
                        for t, idx, bold, italic in new]
            b = block
            res = self.run_edit("Editar texto", lambda d: textedit.replace_block(d, d[pno], b, new_runs), [pno])
            if res is not None and res.overflow:
                self.message.emit("Aviso: el texto no cabe en el espacio disponible y se solapa con el contenido "
                                  "inferior. Acórtalo o deshaz (Ctrl+Z).")
            elif res is not None and res.scale < 1:
                self.message.emit(f"Texto ajustado al {res.scale:.0%} para no solapar el contenido inferior")
        self._open_editor(ed, pno, rect, commit)
        ed.selectAll()

    def new_text_at(self, pno, pt, rect=None, xref=None, initial=""):
        st = self.styles["text"]
        size = st["width"]
        choice = textedit.FontChoice(pymupdf.Font("helv"), "base14", qt_family="Liberation Sans")
        font = qt_font_for(choice, size * self.view.zoom)
        r = rect or Rect(pt.x, pt.y - size * .2, pt.x + max(size * 10, 120), pt.y + size * 1.4)
        ed = InlineTextEditor(initial, font, st["color"], wrap=rect is not None, pt_size=size)

        def commit(t):
            if xref is not None:
                if t != initial:
                    self.run_edit("Editar texto", lambda d: self._set_freetext(d[pno], xref, t), [pno])
                return
            if not t.strip():
                return
            box = Rect(rect) if rect is not None and rect.width > 20 else ops.freetext_fit_rect(t, Point(r.x0, r.y0),
                                                                                                 size)
            if rect is not None:
                need = ops.freetext_fit_rect(t, Point(box.x0, box.y0), size, max_width=box.width)
                box.y1 = max(box.y1, need.y1)
            self.run_edit("Añadir texto", lambda d: ops.add_freetext(d[pno], box, t, size, st["color"]), [pno])
        self._open_editor(ed, pno, r, commit)

    @staticmethod
    def _set_freetext(page, xref, text):
        a = ops.find_annot(page, xref)
        if a is None:
            return
        a.set_info(content=text)
        r = Rect(a.rect)
        da = page.parent.xref_get_key(xref, "DA")[1]
        import re
        size = float((re.findall(r"([\d.]+)\s+Tf", da) or [12])[0])
        need = ops.freetext_fit_rect(text, r.tl, size, max_width=max(r.width, 60))
        if need.y1 > r.y1:
            a.set_rect(Rect(r.x0, r.y0, r.x1, need.y1))
        a.update()

    def fill_field(self, pno, xref, rect):
        page = self.document.page(pno)
        w = next((w for w in page.widgets() or [] if w.xref == xref), None)
        if w is None:
            return
        t = w.field_type
        if t in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
            on = w.field_value not in (False, "Off", "", None)
            self.run_edit("Rellenar campo", lambda d: ops.set_field_value(d[pno], xref, not on), [pno])
            return
        if t == pymupdf.PDF_WIDGET_TYPE_SIGNATURE:
            self.place_signature(pno, Rect(rect).tl, Rect(rect))
            return
        if t == pymupdf.PDF_WIDGET_TYPE_BUTTON:
            return
        kind = {pymupdf.PDF_WIDGET_TYPE_COMBOBOX: "combo", pymupdf.PDF_WIDGET_TYPE_LISTBOX: "list"}.get(t, "text")
        ed = FieldEditor(kind, w.field_value, w.choice_values or [])
        old = w.field_value

        def commit(v):
            if v != old:
                self.run_edit("Rellenar campo", lambda d: ops.set_field_value(d[pno], xref, v), [pno])
        self._open_editor(ed, pno, rect, commit)
        ed.start()

    # ------------------------------------------------------------- objetos
    def on_transform(self, sel, new):
        pno, xref = sel["pno"], sel["xref"]
        if sel["kind"] == "annot":
            res = self.run_edit("Mover anotación", lambda d: ops.transform_annot(d[pno], xref, new), [pno])
            if res and self.view.sel_obj:
                self.view.sel_obj["xref"] = res
        elif sel["kind"] == "image":
            old = Rect(sel["rect"])
            self.run_edit("Mover imagen", lambda d: ops.move_image(d[pno], old, xref, new), [pno])
            hit = ops.image_at(self.document.page(pno), new.tl + (new.br - new.tl) * .5)
            if hit and self.view.sel_obj:
                self.view.sel_obj.update(xref=hit[1], rect=Rect(hit[0]))
        elif sel["kind"] == "widget":
            def mv(d):
                for w in d[pno].widgets() or []:
                    if w.xref == xref:
                        w.rect = new
                        w.update()
            self.run_edit("Mover campo", mv, [pno])
        self.view.viewport().update()

    def delete_selection(self):
        sel = self.view.sel_obj
        if not sel:
            return False
        pno, xref = sel["pno"], sel["xref"]
        if sel["kind"] == "annot":
            self.run_edit("Eliminar anotación", lambda d: ops.delete_annot(d[pno], xref), [pno])
        elif sel["kind"] == "image":
            r = Rect(sel["rect"])
            self.run_edit("Eliminar imagen", lambda d: ops.delete_image(d[pno], r, xref), [pno])
        elif sel["kind"] == "widget":
            self.run_edit("Eliminar campo", lambda d: ops.delete_field(d[pno], xref), [pno])
        self.view.clear_selection()
        return True

    def on_activate(self, obj):
        pno, xref = obj["pno"], obj["xref"]
        t = obj.get("type")
        page = self.document.page(pno)
        a = ops.find_annot(page, xref)
        if a is None:
            return
        if t == pymupdf.PDF_ANNOT_FREE_TEXT:
            content = a.info.get("content", "")
            da = self.document.doc.xref_get_key(xref, "DA")[1]
            import re
            size = float((re.findall(r"([\d.]+)\s+Tf", da) or [12])[0])
            old = dict(self.styles["text"])
            self.styles["text"] = {**old, "width": size}
            self.new_text_at(pno, Rect(a.rect).tl, Rect(a.rect), xref=xref, initial=content)
            self.styles["text"] = old
        elif t == pymupdf.PDF_ANNOT_TEXT:
            text, ok = QInputDialog.getMultiLineText(self, "Nota", "Comentario:", a.info.get("content", ""))
            if ok:
                self.run_edit("Editar nota", lambda d: ops.set_annot_props(d[pno], xref, content=text), [pno])
        else:
            self.annot_properties(pno, xref)

    def annot_properties(self, pno, xref):
        page = self.document.page(pno)
        a = ops.find_annot(page, xref)
        if a is None:
            return
        props = ops.annot_props(a)
        dlg = dialogs.AnnotPropsDialog(props, self)
        if dlg.exec() == QDialog.Accepted:
            v = dlg.values()
            self.run_edit("Propiedades", lambda d: ops.set_annot_props(d[pno], xref, stroke=v["stroke"],
                                                                       fill=v["fill"], width=v["width"],
                                                                       opacity=v["opacity"], content=v["content"]),
                          [pno])

    def apply_style_to_selection(self, color=None, opacity=None, width=None):
        sel = self.view.sel_obj
        if not sel or sel["kind"] != "annot":
            return False
        pno, xref = sel["pno"], sel["xref"]
        t = sel.get("type")
        if t == pymupdf.PDF_ANNOT_FREE_TEXT:
            self.run_edit("Estilo", lambda d: ops.set_annot_props(d[pno], xref, stroke=color, opacity=opacity,
                                                                  fontsize=width if width and width > 3 else None),
                          [pno])
        else:
            self.run_edit("Estilo", lambda d: ops.set_annot_props(d[pno], xref, stroke=color, opacity=opacity,
                                                                  width=width), [pno])
        return True

    # ------------------------------------------------------- insertar cosas
    def insert_image(self, pno, pt, rect=None):
        f, _ = QFileDialog.getOpenFileName(self, "Insertar imagen", str(Path.home()),
                                           "Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)")
        if not f:
            return
        img = QImage(f)
        if img.isNull():
            return self.error("No se pudo leer la imagen")
        if rect is None:
            w = min(220, img.width() * .75)
            h = w * img.height() / max(img.width(), 1)
            rect = Rect(pt.x, pt.y, pt.x + w, pt.y + h)
        self.run_edit("Insertar imagen", lambda d: ops.insert_image(d[pno], rect, filename=f), [pno])

    def choose_signature(self):
        dlg = dialogs.SignatureDialog(self)
        if dlg.exec() == QDialog.Accepted and dlg.selected:
            self.signature_path = dlg.selected
            return True
        return False

    def place_signature(self, pno, pt, rect=None):
        if not self.signature_path or not Path(self.signature_path).exists():
            if not self.choose_signature():
                return
        img = QImage(self.signature_path)
        if rect is None or rect.width < 10:
            w = 150
            h = w * img.height() / max(img.width(), 1)
            rect = Rect(pt.x, pt.y, pt.x + w, pt.y + h)
        else:
            # Mantener proporción dentro del rectángulo
            ratio = img.height() / max(img.width(), 1)
            h = rect.width * ratio
            if h > rect.height:
                w = rect.height / ratio
                rect = Rect(rect.x0, rect.y0, rect.x0 + w, rect.y1)
            else:
                rect = Rect(rect.x0, rect.y0, rect.x1, rect.y0 + h)
        data = Path(self.signature_path).read_bytes()

        def op(d):
            a = ops.add_stamp(d[pno], rect, data)
            a.set_info(title="Firma", content="Firma")
            return a.xref
        xref = self.run_edit("Firmar", op, [pno])
        if xref:
            self.view.sel_obj = {"kind": "annot", "pno": pno, "xref": xref, "rect": rect,
                                 "type": pymupdf.PDF_ANNOT_STAMP}
            self.view.viewport().update()
            self.message.emit("Firma colocada: arrástrala para moverla o usa las asas para redimensionarla.")

    def add_link(self, pno, rect):
        t, ok = QInputDialog.getText(self, "Enlace", "URL (https://…) o número de página:")
        if not ok or not t.strip():
            return
        t = t.strip()
        if t.isdigit():
            target = int(t) - 1
            if not 0 <= target < len(self.document):
                return self.error("Página fuera de rango")
            self.run_edit("Enlace", lambda d: ops.add_link(d[pno], rect, page_target=target), [pno])
        else:
            if "://" not in t and not t.startswith("mailto:"):
                t = "https://" + t
            self.run_edit("Enlace", lambda d: ops.add_link(d[pno], rect, uri=t), [pno])

    def follow_link(self, link):
        k = link.get("kind")
        if k in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED) and link.get("page", -1) >= 0:
            to = link.get("to")
            self.view.go_to(link["page"], Rect(to.x, to.y, to.x + 1, to.y + 1) if to else None)
        elif k == pymupdf.LINK_URI and link.get("uri"):
            uri = link["uri"]
            if not safe_uri(uri):
                box = QMessageBox(QMessageBox.Warning, "Enlace bloqueado",
                                  f"Por seguridad solo se abren enlaces http, https y mailto:\n{uri[:300]}", parent=self)
                box.setTextFormat(Qt.PlainText)
                box.exec()
                return
            box = QMessageBox(QMessageBox.Question, "Abrir enlace", f"¿Abrir {uri[:300]}?",
                              QMessageBox.Yes | QMessageBox.No, self)
            box.setTextFormat(Qt.PlainText)          # un URI con HTML no puede disfrazarse
            if box.exec() == QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl(uri))

    def snapshot(self, pno, rect):
        page = self.document.page(pno)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=Rect(rect) * page.rotation_matrix, alpha=False)
        QApplication.clipboard().setImage(pix_to_qimage(pix))
        self.message.emit("Captura copiada al portapapeles")

    def crop_to(self, pno, rect):
        pages = self.selected_pages()
        scope = "esta página" if len(pages) <= 1 else f"{len(pages)} páginas seleccionadas"
        r = QMessageBox.question(self, "Recortar", f"¿Recortar {scope} al área marcada?\n"
                                 "(El contenido fuera del área se oculta, no se elimina.)")
        if r == QMessageBox.Yes:
            self.run_edit("Recortar", lambda d: ops.crop_pages(d, pages if len(pages) > 1 else [pno], rect=rect),
                          structure=True)

    # --------------------------------------------------------------- texto
    def copy_text(self):
        t = self.view.selected_text()
        if t:
            QApplication.clipboard().setText(t)
            self.message.emit("Texto copiado")
        return bool(t)

    def markup_selection(self, kind):
        if not self.view.sel_text:
            return False
        per = self.view.selection_rects()
        st = self.style_for(kind)
        if kind == "redact":
            self.run_edit("Marcar redacción",
                          lambda d: [ops.mark_redaction(d[p], r) for p, rs in per.items() for r in rs], list(per))
        else:
            self.run_edit("Marcar texto", lambda d: [ops.add_text_markup(d[p], kind, rs, st["color"], st["opacity"])
                                                     for p, rs in per.items()], list(per))
        self.view.sel_text = None
        self.view.viewport().update()
        return True

    def replace_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Reemplazar texto")
        f = QFormLayout(dlg)
        a, b = QLineEdit(self.view.selected_text()), QLineEdit()
        scope = QComboBox()
        scope.addItems(["Página actual", "Todo el documento"])
        f.addRow("Buscar", a)
        f.addRow("Reemplazar por", b)
        f.addRow("Ámbito", scope)
        f.addRow(QLabel("Se conservan posición, tamaño y color; la fuente original se usa si contiene los glifos."))
        f.addRow(dialogs.buttons(dlg, "Reemplazar"))
        if dlg.exec() != QDialog.Accepted or not a.text():
            return
        old, new = a.text(), b.text()
        pages = [self.view.current] if scope.currentIndex() == 0 else list(range(len(self.document)))

        def op(d):
            return sum(textedit.replace_text(d, d[p], old, new) for p in pages)
        n = self.run_edit("Reemplazar texto", op, pages if len(pages) == 1 else None, structure=len(pages) > 1)
        self.message.emit(f"{n or 0} líneas modificadas" if n else "Texto no encontrado")

    # ------------------------------------------------------------- páginas
    def selected_pages(self):
        if self.organizer is not None and self.center.currentWidget() is self.organizer:
            s = self.organizer.selected_pages()
            if s:
                return s
        s = self.thumbs.selected_pages() if self.side_stack.isVisible() and \
            self.side_stack.currentWidget() is self.thumbs else []
        return s if len(s) > 1 else [self.view.current]

    def show_organizer(self, on):
        if on:
            if self.organizer is None:
                self.organizer = OrganizerView(self.document, self.rm, self.reorder)
                self.organizer.pageActivated.connect(lambda p: (self.show_organizer(False), self.view.go_to(p)))
                self.center.addWidget(self.organizer)
            self.center.setCurrentWidget(self.organizer)
            i = self.organizer.model_.index(self.view.current)
            self.organizer.setCurrentIndex(i)
        else:
            self.center.setCurrentWidget(self.view)
        self.stateChanged.emit()

    def _reselect(self, pages):
        from PySide6.QtCore import QItemSelectionModel
        sm = self.organizer.selectionModel()
        m = self.organizer.model_
        for p in pages:
            if p < m.rowCount():
                sm.select(m.index(p), QItemSelectionModel.SelectionFlag.Select)

    def organizer_visible(self):
        return self.organizer is not None and self.center.currentWidget() is self.organizer

    def reorder(self, order):
        self.run_edit("Reordenar páginas", lambda d: ops.reorder(d, order), structure=True)
        self.message.emit("Páginas reordenadas")

    def rotate(self, delta):
        pages = self.selected_pages()
        self.run_edit("Girar", lambda d: ops.rotate_pages(d, pages, delta), structure=True)

    def delete_pages(self):
        pages = self.selected_pages()
        if len(pages) >= len(self.document):
            return self.error("No se pueden eliminar todas las páginas")
        txt = f"la página {pages[0] + 1}" if len(pages) == 1 else f"{len(pages)} páginas"
        if QMessageBox.question(self, "Eliminar", f"¿Eliminar {txt}?") == QMessageBox.Yes:
            self.run_edit("Eliminar páginas", lambda d: ops.delete_pages(d, pages), structure=True)

    def duplicate_pages(self):
        pages = self.selected_pages()
        self.run_edit("Duplicar páginas", lambda d: ops.duplicate_pages(d, pages), structure=True)

    def insert_blank(self):
        at = max(self.selected_pages()) + 1
        self.run_edit("Página en blanco", lambda d: ops.insert_blank(d, at), structure=True)
        self.view.go_to(at)

    def insert_file(self, files=None, at=None):
        if files is None:
            files, _ = QFileDialog.getOpenFileNames(self, "Insertar desde archivo", str(Path.home()),
                                                    "PDF e imágenes (*.pdf *.png *.jpg *.jpeg *.tif *.tiff);;Todos (*)")
        if not files:
            return
        at = max(self.selected_pages()) + 1 if at is None else at

        def op(d):
            pos = at
            for f in files:
                with pymupdf.open(f) as src:
                    if src.needs_pass:
                        raise ValueError(f"{Path(f).name} está protegido")
                    if not src.is_pdf:
                        with pymupdf.open("pdf", src.convert_to_pdf()) as pdf:
                            d.insert_pdf(pdf, start_at=pos)
                            pos += len(pdf)
                    else:
                        d.insert_pdf(src, start_at=pos)
                        pos += len(src)
        try:
            self.document.structural("Insertar páginas", op)
            self.message.emit(f"Insertados {len(files)} archivo(s)")
        except Exception as e:
            self.error(e)

    def extract_pages(self):
        pages = self.selected_pages()
        if len(pages) == 1:
            t, ok = QInputDialog.getText(self, "Extraer páginas", "Páginas (p. ej. 1-3,5):", text=str(pages[0] + 1))
            if not ok:
                return
            pages = ops.parse_ranges(self.document.doc, t)
        if not pages:
            return
        out = self.ask_save_path("Extraer páginas", f"{Path(self.document.name).stem}-extracto.pdf")
        if out:
            try:
                ops.extract_pages(self.document.doc, pages, out)
                self.message.emit(f"Extraídas {len(pages)} páginas en {out}")
            except Exception as e:
                self.error(e)

    def split(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Dividir documento")
        f = QFormLayout(dlg)
        mode = QComboBox()
        mode.addItems(["Cada N páginas", "Por rangos"])
        n = QSpinBox()
        n.setRange(1, max(1, len(self.document)))
        n.setValue(1)
        ranges = QLineEdit()
        ranges.setPlaceholderText("1-3; 4-10; 11-")
        f.addRow("Modo", mode)
        f.addRow("N", n)
        f.addRow("Rangos", ranges)
        f.addRow(dialogs.buttons(dlg, "Dividir"))
        if dlg.exec() != QDialog.Accepted:
            return
        folder = QFileDialog.getExistingDirectory(self, "Carpeta de salida", str(Path(self.document.path or
                                                                                      Path.home()).parent))
        if not folder:
            return
        pattern = str(Path(folder) / (Path(self.document.name).stem + "-parte{n}.pdf"))
        try:
            if mode.currentIndex() == 0:
                files = ops.split_document(self.document.doc, pattern, every=n.value())
            else:
                files = ops.split_document(self.document.doc, pattern,
                                           ranges=[r.strip() for r in ranges.text().split(";") if r.strip()])
            self.message.emit(f"{len(files)} archivos creados en {folder}")
        except Exception as e:
            self.error(e)

    def crop_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Recortar márgenes")
        f = QFormLayout(dlg)
        spins = []
        for name in ("Izquierda", "Arriba", "Derecha", "Abajo"):
            s = QSpinBox()
            s.setRange(0, 1000)
            s.setValue(20)
            s.setSuffix(" pt")
            spins.append(s)
            f.addRow(name, s)
        scope = QComboBox()
        scope.addItems(["Páginas seleccionadas", "Todas las páginas"])
        f.addRow("Aplicar a", scope)
        f.addRow(QLabel("Consejo: con la herramienta Recortar puedes dibujar el área sobre la página."))
        f.addRow(dialogs.buttons(dlg, "Recortar"))
        if dlg.exec() == QDialog.Accepted:
            pages = self.selected_pages() if scope.currentIndex() == 0 else list(range(len(self.document)))
            m = [s.value() for s in spins]
            self.run_edit("Recortar", lambda d: ops.crop_pages(d, pages, margins=m), structure=True)

    def page_text(self, kind):
        dlg = dialogs.PageTextDialog(kind, len(self.document), self)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        if v["image"]:
            self.run_edit("Marca de agua", lambda d: ops.add_image_watermark(d, v["image"], v["pages"],
                                                                             v["opacity"]), structure=True)
            return
        k = v["kind"]

        def op(d):
            if k == "number-header":   # numeración arriba
                return ops.add_page_text(d, "header", v["text"], v["pages"], v["fontsize"], v["color"],
                                         v["opacity"], v["position"])
            return ops.add_page_text(d, k, v["text"], v["pages"], v["fontsize"], v["color"], v["opacity"],
                                     v["position"], rotate=v["rotate"], start=v["start"])
        self.run_edit(dlg.TITLES[kind], op, structure=True)

    # ------------------------------------------------------- herramientas
    def apply_redactions(self):
        if not ops.has_redactions(self.document.doc):
            return self.error("No hay áreas marcadas para redactar. Usa la herramienta Redactar primero.")
        if QMessageBox.warning(self, "Aplicar redacción",
                               "Se eliminará de forma permanente el texto, las imágenes y los gráficos de las áreas "
                               "marcadas. ¿Continuar?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self.run_edit("Aplicar redacción", lambda d: ops.apply_redactions(d), structure=True)

    def scrub_metadata(self):
        if QMessageBox.question(self, "Metadatos", "¿Eliminar título, autor y metadatos XMP del documento?") == \
                QMessageBox.Yes:
            self.run_edit("Eliminar metadatos", ops.metadata_scrub, structure=True)

    def flatten(self):
        if QMessageBox.question(self, "Aplanar", "Las anotaciones y firmas pasarán a formar parte del contenido "
                                "y ya no podrán moverse. ¿Continuar?") == QMessageBox.Yes:
            self.run_edit("Aplanar anotaciones", lambda d: d.bake(annots=True, widgets=False), structure=True)

    def temp_copy(self):
        """Ruta de un PDF con el estado actual (para procesos de trabajo)."""
        if self.document.path and not self.document.dirty and not self.document.encrypted:
            return self.document.path, None
        fd, tmp = tempfile.mkstemp(prefix="pdfstudio-", suffix=".pdf")
        os.close(fd)
        self.document.doc.save(tmp, garbage=0)
        return tmp, tmp

    def ocr(self, pages=None, language=None, dpi=None, skip_text=True, regions=None, ask=True):
        """OCR en otro proceso. Sin argumentos muestra el diálogo (idiomas, páginas, resolución).
        regions={pno: [Rect]} reconoce solo esas áreas y muestra el texto obtenido."""
        from ..core.ops import ocr_languages, words_text
        if ask and regions is None:
            langs = ocr_languages()
            if not langs:
                self.error("OCR: instala tesseract y sus paquetes de idioma (tesseract-langpack-spa…)")
                return None
            sel = self.organizer.selected_pages() if self.organizer_visible() else []
            dlg = dialogs.OcrDialog(langs, len(self.document), self.view.current, sel, self.settings, self)
            if dlg.exec() != QDialog.Accepted:
                return None
            pages, language, dpi, skip_text = dlg.pages(), dlg.language(), dlg.dpi.currentData(), \
                dlg.skip.isChecked()
        language = language or (self.settings.value("ocr/lang", "spa+eng") if self.settings else "spa+eng")
        src, tmp = self.temp_copy()
        job = {"kind": "ocr", "src": src, "language": language, "dpi": int(dpi or 300), "skip_text": skip_text}
        if pages is not None:
            job["pages"] = pages
        if regions:
            job["regions"] = {str(p): [list(Rect(r)) for r in rs] for p, rs in regions.items()}
        task = Task(job, self, "OCR", f"Reconociendo texto ({language})…", dialog_parent=self)

        def done(res):
            if tmp:
                os.unlink(tmp)
            words = {int(k): [tuple(w) for w in v] for k, v in (res or {}).items()}
            words = {k: v for k, v in words.items() if v}
            if not words:
                if regions:
                    self.message.emit("OCR: no se reconoció texto en el área")
                else:
                    QMessageBox.information(self, "OCR", "No hay páginas escaneadas sin texto: no se necesita OCR.")
                return

            def op(d):
                return sum(ops.add_invisible_text(d[p], ws) for p, ws in words.items())
            n = self.run_edit("OCR de área" if regions else "OCR", op, list(words))
            self.message.emit(f"OCR: capa de texto buscable añadida en {len(words)} páginas ({n or 0} palabras)")
            if regions:
                text = "\n\n".join(words_text(words[p]) for p in sorted(words))
                self.last_ocr_text = text
                QApplication.clipboard().setText(text)
                if self.settings is not None and self.settings.value("ocr/show_region", True, bool):
                    dialogs.TextResultDialog("Texto reconocido (copiado al portapapeles)", text, self).show()

        def fail(msg):
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
            if msg != "Cancelado":
                self.error(f"OCR: {msg}\nRequiere tesseract con los idiomas elegidos.")
        task.finished.connect(done)
        task.failed.connect(fail)
        task.start()
        return task

    # ------------------------------------------------------- firma digital
    def signed_source(self, warn=True):
        """Bytes del PDF a firmar/validar: el archivo en disco si no hay cambios (conserva firmas)."""
        d = self.document
        if d.encrypted:
            raise ValueError("Quita la contraseña del documento antes de firmarlo")
        if d.path and not d.dirty:
            return Path(d.path).read_bytes()
        if warn and d.doc.get_sigflags() > 0 and QMessageBox.question(
                self, "Firma digital", "El documento tiene cambios sin guardar y contiene firmas: "
                "las firmas existentes quedarán invalidadas. ¿Continuar?") != QMessageBox.Yes:
            return None
        return d.doc.tobytes(garbage=0)

    def digital_sign(self):
        from ..core import sign
        if not sign.available():
            self.error("La firma digital requiere pyHanko (pip install pyhanko)")
            return
        try:
            data = self.signed_source()
        except ValueError as e:
            self.error(str(e))
            return
        if data is None:
            return
        free = [f["name"] for f in sign.signature_fields(data) if not f["signed"]]
        dlg = dialogs.DigitalSignDialog(self.settings, free, self)
        if dlg.exec() != QDialog.Accepted:
            return
        vals = dlg.values()
        if vals["mode"] == "draw":
            self._pending_sign = vals
            self.set_tool("digisign")
            self.message.emit("Dibuja el área de la firma visible en la página")
            return
        self.do_digital_sign(vals)

    def do_digital_sign(self, vals, pno=0, rect=None):
        from ..core import sign
        try:
            data = self.signed_source(warn=False)
            out = self.ask_save_path("Guardar documento firmado", f"{Path(self.document.name).stem}-firmado.pdf")
            if not out:
                return None
            kw = dict(field=vals.get("field"), page=pno, rect=list(rect) if rect is not None and
                      vals["mode"] == "draw" else None, reason=vals["reason"], location=vals["location"],
                      contact=vals["contact"], certify=vals.get("certify", False))
            if vals.get("tsa_url"):
                return self._sign_in_worker(data, out, vals, dict(kw, tsa_url=vals["tsa_url"]))
            signed = sign.sign_bytes(data, vals["p12"], vals["password"], **kw)
            tmp = out + ".tmp"
            Path(tmp).write_bytes(signed)
            os.replace(tmp, out)
        except Exception as e:
            self.error(f"Firma digital: {e}")
            return None
        self.message.emit(f"Documento firmado: {out}")
        self.openRequested.emit(out)
        return out

    def _sign_in_worker(self, data, out, vals, kw):
        """Firma con sello de tiempo en el proceso auxiliar (la petición a la TSA no congela la ventana)."""
        import tempfile
        fd, src = tempfile.mkstemp(suffix=".pdf", prefix="pdfstudio-sign-")   # 0600
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        job = {"kind": "sign", "src": src, "out": out, "p12": vals["p12"], "password": vals["password"],
               "options": kw}
        task = Task(job, self, "Firma digital", "Firmando y solicitando el sello de tiempo…", dialog_parent=self)

        def done(_res):
            os.unlink(src)
            self.message.emit(f"Documento firmado con sello de tiempo: {out}")
            self.openRequested.emit(out)

        def failed(msg):
            os.unlink(src) if os.path.exists(src) else None
            self.error(f"Firma digital: {msg}")
        task.finished.connect(done)
        task.failed.connect(failed)
        task.start()
        self._sign_task = task
        return task

    def verify_signatures(self):
        from ..core import sign
        while True:
            trust = list(self.settings.value("sign/trust", []) or []) if self.settings else []
            if isinstance(trust, str):
                trust = [trust]
            try:
                online = bool(self.settings and self.settings.value("sign/online", False, bool))
                res = self._verify_online(trust) if online else sign.verify_bytes(self.signed_source(warn=False), trust)
            except Exception as e:
                self.error(f"Validar firmas: {e}")
                return None
            if self.document.dirty and res:
                self.message.emit("Hay cambios sin guardar: se valida el estado actual, no el archivo")
            dlg = dialogs.SignatureReportDialog(res, self)
            if dlg.exec() == 2 and dlg.trust_file and self.settings:
                self.settings.setValue("sign/trust", trust + [dlg.trust_file])
                continue
            return res

    def _verify_online(self, trust):
        """Validación con OCSP/CRL en el proceso auxiliar, con diálogo de progreso cancelable."""
        import tempfile
        from PySide6.QtCore import QEventLoop
        fd, src = tempfile.mkstemp(suffix=".pdf", prefix="pdfstudio-verify-")
        with os.fdopen(fd, "wb") as f:
            f.write(self.signed_source(warn=False))
        box, loop = {}, QEventLoop()
        task = Task({"kind": "verify", "src": src, "trust": trust, "online": True}, self, "Validar firmas",
                    "Comprobando revocación de certificados (OCSP/CRL)…", dialog_parent=self)
        task.finished.connect(lambda r: (box.setdefault("r", r), loop.quit()))
        task.failed.connect(lambda m: (box.setdefault("e", m), loop.quit()))
        task.start()
        loop.exec()
        os.unlink(src)
        if "e" in box:
            raise RuntimeError(box["e"])
        return box.get("r") or []

    def ask_save_path(self, title, name, filt="PDF (*.pdf)"):
        base = Path(self.document.path).parent if self.document.path else Path.home()
        f, _ = QFileDialog.getSaveFileName(self, title, str(base / name), filt)
        if not f:
            return None
        ext = filt.split("*")[-1].rstrip(")").strip()
        if ext and ext != "" and not f.lower().endswith(ext.lower()) and "*" not in ext:
            f += ext
        if self.document.path and Path(f).resolve() == Path(self.document.path).resolve():
            self.error("Elige un archivo distinto del documento abierto")
            return None
        return f

    # ------------------------------------------------------------ contexto
    def context_menu(self, info, gpos):
        m = QMenu(self)
        v = self.view
        if v.sel_text:
            m.addAction(icons.icon("copy"), "Copiar", self.copy_text)
            m.addAction(icons.icon("highlight"), "Resaltar", lambda: self.markup_selection("highlight"))
            m.addAction(icons.icon("underline"), "Subrayar", lambda: self.markup_selection("underline"))
            m.addAction(icons.icon("strike"), "Tachar", lambda: self.markup_selection("strike"))
            m.addAction(icons.icon("redact"), "Marcar para redactar", lambda: self.markup_selection("redact"))
            m.addAction(icons.icon("search"), "Buscar", lambda: (self.show_side(3),
                                                                 self.search.focus(v.selected_text()),
                                                                 self.search.start()))
            m.addSeparator()
        obj = info.get("obj")
        if obj:
            pno, xref = obj["pno"], obj["xref"]
            m.addAction(icons.icon("properties"), "Inspector de propiedades", lambda: self.toggle_inspector(True))
            if obj["kind"] == "image":
                m.addAction(icons.icon("image"), "Sustituir imagen…", self.replace_selected_image)
                m.addAction(icons.icon("rotate-right"), "Girar imagen", lambda: self.edit_selected_image("rotate-right"))
                m.addAction(icons.icon("extract"), "Extraer imagen…", self.extract_selected_image)
            if obj["kind"] == "annot":
                m.addAction(icons.icon("properties"), "Propiedades…", lambda: self.annot_properties(pno, xref))
                m.addAction(icons.icon("eye-off"), "Ocultar", lambda: self.run_edit(
                    "Ocultar anotación", lambda d: ops.set_annot_hidden(d[pno], xref, True), [pno]))
            m.addAction(icons.icon("delete"), "Eliminar", self.delete_selection)
            m.addSeparator()
        if info.get("pno") is not None:
            pno = info["pno"]
            m.addAction(icons.icon("bookmark"), "Añadir marcador aquí", self.bookmarks.add)
            m.addAction(icons.icon("rotate-right"), "Girar página", lambda: self.rotate(90))
            m.addAction(icons.icon("blank-page"), "Insertar página en blanco", self.insert_blank)
            m.addAction(icons.icon("select"), "Seleccionar todo el texto", v.select_all_page)
        m.exec(gpos)

    # ---------------------------------------------------------------- fin
    def detach(self):
        self.finish_editor()
        self.view.detach()
        self.rm.detach()
        self.thumbs.model_.detach()
        if self.organizer is not None:
            self.organizer.model_.detach()
        self.document.remove_listener(self._doc_changed)
