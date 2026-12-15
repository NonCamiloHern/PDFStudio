"""Visor de páginas virtualizado.

Un único widget pinta solo las páginas visibles (sin un widget por página),
así que abrir documentos de miles de páginas es inmediato y ninguna edición
destruye widgets que estén procesando eventos (causa del antiguo
"RuntimeError: Sheet already deleted").
"""
from __future__ import annotations

import bisect
import math

import pymupdf
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QBrush
from PySide6.QtWidgets import QAbstractScrollArea, QApplication

from ..core import ops
from . import theme

Rect, Point = pymupdf.Rect, pymupdf.Point
MAX_PAGE_PX = 200_000         # lado máximo de una página en la vista (píxeles lógicos)
GAP = 14
MARGIN = 18
HANDLE = 5

ONE_SHOT = {"note", "text", "image", "signature", "stamp", "link", "snapshot", "crop", "field-text", "field-check",
            "field-radio", "field-combo", "field-list", "field-sign", "check", "cross", "dot", "square", "digisign", "ocr-region"}
MARKUP = {"highlight", "underline", "strike", "squiggly", "redact-text"}
DRAG_CREATE = {"line", "arrow", "rect", "oval", "area", "redact", "link", "snapshot", "crop", "image",
               "field-text", "field-check", "field-radio", "field-combo", "field-list", "field-sign",
               "digisign", "ocr-region"}


class Slot:
    __slots__ = ("x", "y", "w", "h", "rot", "derot", "pw", "ph")

    def __init__(self, x, y, w, h, rot, derot, pw, ph):
        self.x, self.y, self.w, self.h, self.rot, self.derot, self.pw, self.ph = x, y, w, h, rot, derot, pw, ph


class PageView(QAbstractScrollArea):
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    selectionChanged = Signal()          # texto u objeto
    placed = Signal(str, int, object)    # herramienta, página, datos
    objectTransformed = Signal(object, object)   # selección, nuevo Rect
    objectActivated = Signal(object)     # doble clic sobre objeto
    textActivated = Signal(int, object)  # doble clic sobre texto (página, Point)
    linkActivated = Signal(object)
    contextRequested = Signal(object, QPoint)    # info, posición global
    toolFinished = Signal()
    message = Signal(str)

    def __init__(self, document, renderer, parent=None):
        super().__init__(parent)
        self.document = document
        self.rm = renderer
        self.zoom = 1.0
        self.fit = "width"          # None | 'width' | 'page'
        self.spread = False         # doble página
        self.continuous = True
        self.cover = False          # en doble página, la primera sola
        self.tool = "select"
        self.tool_style = {"color": (1, .85, 0), "width": 1.5, "opacity": 1.0}
        self.current = 0
        self.slots: list[Slot] = []
        self._ys: list[float] = []
        self.content_w = self.content_h = 0
        self.sel_text = None        # {pno: [words]} (puede abarcar varias páginas)
        self.sel_obj = None         # dict(kind, pno, xref, rect)
        self.hits = {}              # pno -> [Rect]
        self.read_hl = None         # (pno, [Rect]): frase que se está leyendo en voz alta
        self.current_hit = None
        self.show_fields = True
        self.overlays = []          # [(widget, pno, Rect)]
        self._drag = None
        self._objcache = {}
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFrameShape(QAbstractScrollArea.NoFrame)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(self._scrolled)
        self.verticalScrollBar().setSingleStep(40)
        renderer.rendered.connect(self._on_rendered)
        renderer.thumbReady.connect(lambda p: self.viewport().update())
        document.add_listener(self._on_doc_change)
        self._autoscroll = QTimer(self)
        self._autoscroll.timeout.connect(self._autoscroll_step)
        self.autoscroll_speed = 2
        self.relayout()

    # =============================================================== layout
    def _on_doc_change(self, kind, pages):
        if kind == "structure":
            if self.sel_obj and self.sel_obj["pno"] >= len(self.document):
                self.sel_obj = None
            self.sel_text = None
            self.relayout(keep=True)
        self.viewport().update()

    def relayout(self, keep=False):
        anchor = self._anchor() if keep and self.slots else None
        doc = self.document
        n = len(doc)
        if self.fit:
            self.zoom = self._fit_zoom()
        z = self.zoom
        sizes = []
        for i in range(n):
            p = doc.page(i)
            r = p.rect
            sizes.append((r.width, r.height, p.rotation_matrix, p.derotation_matrix))
        # Páginas absurdamente grandes (PDF malicioso o /UserUnit enorme): limitar el zoom para que
        # las coordenadas de la vista quepan en enteros de Qt.
        big = max((max(w, h) for w, h, *_ in sizes), default=0)
        if big * z > MAX_PAGE_PX:
            z = self.zoom = MAX_PAGE_PX / big
        rows = self._rows(n)
        if not self.continuous:
            rows = [r for r in rows if self.current in r] or rows[:1]
        slots = [None] * n
        y = MARGIN
        width = 0
        for row in rows:
            w = sum(sizes[i][0] * z for i in row) + GAP * (len(row) - 1)
            width = max(width, w)
        for row in rows:
            w = sum(sizes[i][0] * z for i in row) + GAP * (len(row) - 1)
            x = MARGIN + (width - w) / 2
            h = max(sizes[i][1] * z for i in row)
            for i in row:
                pw, ph, rot, derot = sizes[i]
                slots[i] = Slot(x, y + (h - ph * z) / 2, pw * z, ph * z, rot, derot, pw, ph)
                x += pw * z + GAP
            y += h + GAP
        self.slots = slots
        self._rows_cache = rows
        self._ys = [s.y if s else -1 for s in slots]
        self.content_w = width + 2 * MARGIN
        self.content_h = y - GAP + MARGIN
        self._update_scrollbars()
        if anchor:
            self._restore_anchor(anchor)
        if self.fit and n:
            # Páginas mixtas (verticales y apaisadas): el contenido mide lo que la más ancha; al
            # ajustar, centrar la página actual en lugar de dejarla cortada a la derecha.
            s = slots[min(self.current, n - 1)] or next(x for x in slots if x)
            self.horizontalScrollBar().setValue(int(s.x + s.w / 2 - self.viewport().width() / 2))
        self.zoomChanged.emit(self.zoom)
        self._place_overlays()
        self.viewport().update()

    def _rows(self, n):
        if not self.spread:
            return [[i] for i in range(n)]
        rows, i = [], 0
        if self.cover and n:
            rows.append([0])
            i = 1
        while i < n:
            rows.append([i, i + 1] if i + 1 < n else [i])
            i += 2
        return rows

    def _fit_zoom(self):
        doc = self.document
        if not len(doc):
            return 1.0
        vw = max(self.viewport().width() - 2 * MARGIN - 4, 100)
        vh = max(self.viewport().height() - 2 * MARGIN, 100)
        p = doc.page(min(self.current, len(doc) - 1))
        w, h = p.rect.width, p.rect.height
        if self.spread:
            w = w * 2 + GAP
        zw = vw / max(w, 1)
        z = zw if self.fit == "width" else min(zw, vh / max(h, 1))
        return max(.1, min(z, 8))

    def _update_scrollbars(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        self.horizontalScrollBar().setRange(0, min(2**31 - 1, max(0, int(self.content_w - vw))))
        self.horizontalScrollBar().setPageStep(vw)
        self.verticalScrollBar().setRange(0, min(2**31 - 1, max(0, int(self.content_h - vh))))
        self.verticalScrollBar().setPageStep(vh)

    def _xoff(self):
        return max(0, (self.viewport().width() - self.content_w) / 2)

    def _anchor(self):
        """Página y punto relativo en el centro superior de la vista."""
        y = self.verticalScrollBar().value() + 1
        i = self.page_at_y(y)
        s = self.slots[i]
        return i, (y - s.y) / max(s.h, 1)

    def _restore_anchor(self, anchor):
        i, frac = anchor
        i = min(i, len(self.slots) - 1)
        s = self.slots[i]
        if s:
            self.verticalScrollBar().setValue(int(s.y + frac * s.h) - 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit:
            self.relayout(keep=True)
        else:
            self._update_scrollbars()

    # ========================================================= coordenadas
    def page_at_y(self, y):
        i = bisect.bisect_right(self._ys, y) - 1
        return max(0, min(i, len(self.slots) - 1))

    def to_view(self, pno, pt) -> QPointF:
        s = self.slots[pno]
        p = Point(pt) * s.rot
        return QPointF(s.x + p.x * self.zoom - self.horizontalScrollBar().value() + self._xoff(),
                       s.y + p.y * self.zoom - self.verticalScrollBar().value())

    def rect_to_view(self, pno, r) -> QRectF:
        r = Rect(r)
        a, b = self.to_view(pno, r.tl), self.to_view(pno, r.br)
        return QRectF(a, b).normalized()

    def from_view(self, pos, pno=None, clamp=False):
        """(página, Point sin rotar) bajo la posición de la vista, o (None, None)."""
        cx = pos.x() + self.horizontalScrollBar().value() - self._xoff()
        cy = pos.y() + self.verticalScrollBar().value()
        if pno is None:
            pno = None
            for i in self.visible_pages():
                s = self.slots[i]
                if s and s.x - GAP / 2 <= cx <= s.x + s.w + GAP / 2 and s.y - GAP / 2 <= cy <= s.y + s.h + GAP / 2:
                    pno = i
                    break
            if pno is None:
                return None, None
        s = self.slots[pno]
        x, y = (cx - s.x) / self.zoom, (cy - s.y) / self.zoom
        if clamp:
            x, y = max(0, min(x, s.pw)), max(0, min(y, s.ph))
        return pno, Point(x, y) * s.derot

    def visible_pages(self):
        if not self.slots:
            return []
        top = self.verticalScrollBar().value()
        bottom = top + self.viewport().height()
        i = self.page_at_y(top - GAP)
        # retroceder por si la fila tiene varias páginas
        while i > 0 and self.slots[i - 1] and self.slots[i - 1].y + self.slots[i - 1].h >= top:
            i -= 1
        out = []
        while i < len(self.slots) and self.slots[i] is not None and self.slots[i].y <= bottom:
            if self.slots[i].y + self.slots[i].h >= top:
                out.append(i)
            i += 1
        return out

    # ============================================================ navegación
    def go_to(self, pno, rect=None, center=False):
        if not len(self.document):
            return
        pno = max(0, min(pno, len(self.document) - 1))
        if not self.continuous and pno not in (self._rows_cache[0] if self._rows_cache else []):
            self.current = pno
            self.relayout()
        s = self.slots[pno]
        if s is None:
            return
        y = s.y - GAP / 2
        if rect is not None:
            r = self.rect_to_view(pno, rect)
            y = r.y() + self.verticalScrollBar().value() - (self.viewport().height() / 3 if center else 40)
            x = r.x() + self.horizontalScrollBar().value() - self.viewport().width() / 3
            self.horizontalScrollBar().setValue(int(x))
        self.verticalScrollBar().setValue(int(y))
        self._set_current(pno)

    def next_page(self, step=1):
        if self.spread:
            step *= 2
        self.go_to(self.current + step)

    def _set_current(self, i):
        if i != self.current:
            self.current = i
            self.pageChanged.emit(i)

    def _scrolled(self):
        if self.slots and self.continuous:
            y = self.verticalScrollBar().value() + self.viewport().height() * .35
            self._set_current(self.page_at_y(y))
        self._place_overlays()
        self.viewport().update()

    def set_zoom(self, z, anchor_pos=None):
        z = max(.1, min(float(z), 8.0))
        if abs(z - self.zoom) < 1e-4 and not self.fit:
            return
        anchor = None
        if anchor_pos is not None:
            pno, pt = self.from_view(anchor_pos)
            if pno is not None:
                anchor = (pno, pt, anchor_pos)
        keep = self._anchor() if anchor is None and self.slots else None
        self.fit = None
        self.zoom = z
        self.relayout()
        if anchor:
            pno, pt, pos = anchor
            v = self.to_view(pno, pt)
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() + v.x() - pos.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() + v.y() - pos.y()))
        elif keep:
            self._restore_anchor(keep)

    def set_fit(self, mode):
        keep = self._anchor() if self.slots else None
        self.fit = mode
        self.relayout()
        if keep:
            self._restore_anchor(keep)

    def set_spread(self, on):
        self.spread = on
        cur = self.current
        if self.fit:
            self.relayout()
        else:
            self.relayout()
        self.go_to(cur)

    def set_continuous(self, on):
        cur = self.current
        self.continuous = on
        self.relayout()
        self.go_to(cur)

    # ============================================================ autoscroll
    def toggle_autoscroll(self, on=None):
        on = not self._autoscroll.isActive() if on is None else on
        if on:
            self._autoscroll.start(30)
        else:
            self._autoscroll.stop()
        return on

    def _autoscroll_step(self):
        sb = self.verticalScrollBar()
        if sb.value() >= sb.maximum():
            self._autoscroll.stop()
            return
        sb.setValue(sb.value() + self.autoscroll_speed)

    # ================================================================ pintar
    def _on_rendered(self, pno):
        if pno in self.visible_pages():
            self.viewport().update()

    def paintEvent(self, e):
        c = theme.colors()
        q = QPainter(self.viewport())
        q.fillRect(self.viewport().rect(), QColor(c["canvas"]))
        if not self.slots:
            return
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        dpr = self.devicePixelRatioF()
        vis = self.visible_pages()
        self.rm.cancel_outside(set(vis))
        hx, vy, xo = self.horizontalScrollBar().value(), self.verticalScrollBar().value(), self._xoff()
        # Precargar la página siguiente y anterior.
        for i in vis:
            s = self.slots[i]
            r = QRectF(s.x - hx + xo, s.y - vy, s.w, s.h)
            q.fillRect(r.adjusted(1, 2, 3, 4), QColor(0, 0, 0, 30 if not theme.is_dark() else 90))
            q.fillRect(r, Qt.white)
            img = self.rm.page_image(i, self.zoom * dpr)
            if img is None:
                img = self.rm.fallback(i)
            if img is not None:
                q.drawImage(r, img)
            self._paint_page_overlays(q, i, r)
        q.end()
        nxt = (vis[-1] + 1) if vis else None
        if nxt is not None and nxt < len(self.slots):
            self.rm.page_image(nxt, self.zoom * dpr)

    def _paint_page_overlays(self, q, i, r):
        c = theme.colors()
        # Campos de formulario
        if self.show_fields:
            ws = self.objects(i)["widgets"]
            if ws:
                q.setPen(Qt.NoPen)
                q.setBrush(QColor(0, 122, 255, 28))
                for _, wr in ws:
                    q.drawRect(self.rect_to_view(i, wr))
        # Resultados de búsqueda
        for hr in self.hits.get(i, ()):
            cur = self.current_hit == (i, tuple(hr))
            q.setPen(Qt.NoPen)
            q.setBrush(QColor(255, 140, 0, 140) if cur else QColor(255, 214, 0, 110))
            q.drawRect(self.rect_to_view(i, hr))
        # Frase leída en voz alta
        if self.read_hl and self.read_hl[0] == i:
            q.setPen(Qt.NoPen)
            hl = QColor(c["accent"])
            hl.setAlpha(55)
            q.setBrush(hl)
            for r in self.read_hl[1]:
                q.drawRoundedRect(self.rect_to_view(i, r).adjusted(-2, -1, 2, 1), 3, 3)
        # Selección de texto
        if self.sel_text and self.sel_text.get(i):
            q.setPen(Qt.NoPen)
            sel = QColor(c["accent"])
            sel.setAlpha(70)
            q.setBrush(sel)
            for lr in ops.line_rects(self.sel_text[i]):
                q.drawRect(self.rect_to_view(i, lr))
        # Objeto seleccionado
        d = self._drag
        if self.sel_obj and self.sel_obj["pno"] == i:
            rr = self.rect_to_view(i, self.sel_obj["rect"])
            if d and d.get("kind") in ("move", "resize") and d.get("new"):
                q.setPen(QPen(QColor(c["accent"]), 1, Qt.DashLine))
                q.setBrush(Qt.NoBrush)
                q.drawRect(rr)
                rr = self.rect_to_view(i, d["new"])
            q.setPen(QPen(QColor(c["accent"]), 1.4))
            q.setBrush(Qt.NoBrush)
            q.drawRect(rr)
            q.setBrush(QColor("white"))
            for h in self._handles(rr).values():
                q.drawEllipse(h, HANDLE, HANDLE)
        # Herramienta en curso
        if d and d.get("pno") == i:
            col = QColor.fromRgbF(*self.tool_style["color"])
            if d["kind"] == "ink" and len(d["pts"]) > 1:
                pen = QPen(col, max(1, self.tool_style["width"] * self.zoom))
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                q.setPen(pen)
                path = QPainterPath(self.to_view(i, d["pts"][0]))
                for p in d["pts"][1:]:
                    path.lineTo(self.to_view(i, p))
                q.setBrush(Qt.NoBrush)
                q.drawPath(path)
            elif d["kind"] == "create" and d.get("cur") is not None:
                a, b = self.to_view(i, d["start"]), self.to_view(i, d["cur"])
                q.setPen(QPen(col if d["tool"] not in ("snapshot", "crop", "redact", "link", "digisign", "ocr-region") else QColor(c["accent"]),
                              1.5, Qt.SolidLine if d["tool"] in ("line", "arrow", "rect", "oval") else Qt.DashLine))
                fill = QColor(col)
                fill.setAlpha(60 if d["tool"] == "area" else 0)
                if d["tool"] == "redact":
                    fill = QColor(0, 0, 0, 90)
                q.setBrush(fill)
                rr = QRectF(a, b).normalized()
                if d["tool"] in ("line", "arrow"):
                    q.drawLine(a, b)
                elif d["tool"] == "oval":
                    q.drawEllipse(rr)
                else:
                    q.drawRect(rr)
            elif d["kind"] == "markup-area" and d.get("cur") is not None:
                q.setPen(Qt.NoPen)
                fill = QColor(col)
                fill.setAlpha(80)
                q.setBrush(fill)
                q.drawRect(QRectF(self.to_view(i, d["start"]), self.to_view(i, d["cur"])).normalized())

    def _handles(self, rr: QRectF):
        return {"tl": rr.topLeft(), "tr": rr.topRight(), "bl": rr.bottomLeft(), "br": rr.bottomRight(),
                "t": QPointF(rr.center().x(), rr.top()), "b": QPointF(rr.center().x(), rr.bottom()),
                "l": QPointF(rr.left(), rr.center().y()), "r": QPointF(rr.right(), rr.center().y())}

    def _handle_at(self, pos):
        if not self.sel_obj or self.sel_obj.get("kind") == "widget-fill":
            return None
        rr = self.rect_to_view(self.sel_obj["pno"], self.sel_obj["rect"])
        for name, h in self._handles(rr).items():
            if abs(h.x() - pos.x()) <= HANDLE + 2 and abs(h.y() - pos.y()) <= HANDLE + 2:
                return name
        return None

    # =============================================================== overlays
    def add_overlay(self, widget, pno, rect):
        widget.setParent(self.viewport())
        self.overlays.append([widget, pno, Rect(rect)])
        self._place_overlays()
        widget.show()

    def remove_overlay(self, widget):
        self.overlays = [o for o in self.overlays if o[0] is not widget]
        widget.hide()
        widget.deleteLater()

    def _place_overlays(self):
        for w, pno, r in self.overlays:
            if pno < len(self.slots) and self.slots[pno]:
                vr = self.rect_to_view(pno, r).toAlignedRect()
                if hasattr(w, "place"):
                    w.place(vr, self.zoom)
                else:
                    w.setGeometry(vr)

    # ============================================================ selección
    def clear_selection(self):
        changed = bool(self.sel_text or self.sel_obj)
        self.sel_text = None
        self.sel_obj = None
        if changed:
            self.selectionChanged.emit()
        self.viewport().update()

    def selected_text(self):
        if not self.sel_text:
            return ""
        return "\n".join(self._words_text(self.sel_text[p]) for p in sorted(self.sel_text) if self.sel_text[p])

    def selection_rects(self):
        """{pno: [rects de línea]} de la selección de texto."""
        return {p: ops.line_rects(w) for p, w in sorted((self.sel_text or {}).items()) if w}

    @staticmethod
    def _words_text(words):
        out, last = [], None
        for w in words:
            key = (w[5], w[6]) if len(w) > 6 else None
            if last is not None and key != last:
                out.append("\n" if key and last and key[0] != last[0] else " ")
            elif out:
                out.append(" ")
            out.append(w[4])
            last = key
        return "".join(out)

    def select_all_page(self):
        w = self.document.words(self.current)
        self.sel_text = {self.current: list(w)} if w else None
        self.selectionChanged.emit()
        self.viewport().update()

    def _page_near(self, pos):
        """Página bajo el cursor o, entre páginas/fuera, la más cercana en vertical."""
        pno, pt = self.from_view(pos)
        if pno is not None:
            return pno, pt
        cy = pos.y() + self.verticalScrollBar().value()
        best, bd = None, 1e18
        for i in self.visible_pages():
            s = self.slots[i]
            if not s:
                continue
            dd = 0 if s.y <= cy <= s.y + s.h else min(abs(cy - s.y), abs(cy - s.y - s.h))
            if dd < bd:
                best, bd = i, dd
        if best is None:
            return None, None
        return self.from_view(pos, best, clamp=True)

    def _range_selection(self, p0, i0, p1, i1):
        """Selección continua desde la palabra i0 de p0 hasta i1 de p1 (en
        cualquier sentido), con todas las palabras de las páginas intermedias."""
        if i1 is None:
            return {p0: [self.document.words(p0)[i0]]}
        if (p1, i1) < (p0, i0):
            p0, i0, p1, i1 = p1, i1, p0, i0
        if p0 == p1:
            return {p0: list(self.document.words(p0)[i0:i1 + 1])}
        sel = {p0: list(self.document.words(p0)[i0:])}
        for p in range(p0 + 1, p1):
            w = self.document.words(p)
            if w:
                sel[p] = list(w)
        sel[p1] = list(self.document.words(p1)[:i1 + 1])
        return sel

    def _word_index(self, pno, pt, strict=False):
        words = self.document.words(pno)
        if not words:
            return None
        best, bd = None, 1e9
        for i, w in enumerate(words):
            dx = max(w[0] - pt.x, 0, pt.x - w[2])
            dy = max(w[1] - pt.y, 0, pt.y - w[3])
            d = dx * dx * .2 + dy * dy if not strict else dx * dx + dy * dy
            if d < bd:
                best, bd = i, d
        if strict and bd > 4:
            return None
        return best

    def objects(self, pno, images=False):
        """Objetos de la página (anotaciones, campos, enlaces, imágenes) con caché
        por versión de página: el movimiento del ratón no recarga la página."""
        key = self.document.page_key(pno)
        c = self._objcache.get(pno)
        if c is None or c["key"] != key:
            page = self.document.page(pno)
            annots = []
            for a in page.annots():
                if a.type[0] in (pymupdf.PDF_ANNOT_POPUP, pymupdf.PDF_ANNOT_WIDGET):
                    continue
                annots.append((a.xref, Rect(a.rect), a.type[0], bool(a.flags & pymupdf.PDF_ANNOT_IS_HIDDEN)))
            c = {"key": key, "annots": annots,
                 "widgets": [(w.xref, Rect(w.rect)) for w in (page.widgets() or [])],
                 "links": [(Rect(lk["from"]), lk) for lk in page.get_links()], "images": None}
            self._objcache[pno] = c
            if len(self._objcache) > 64:
                self._objcache.pop(next(iter(self._objcache)))
        if images and c["images"] is None:
            c["images"] = ops.content_images(self.document.page(pno))
        return c

    def _hit_object(self, pno, pt):
        """Objeto bajo el punto: anotación, campo o imagen (según herramienta)."""
        pt = Point(pt)
        if self.tool not in ("select", "edit", "form-edit"):
            return None
        o = self.objects(pno, images=self.tool == "edit")
        if self.tool == "form-edit":
            for xref, r in o["widgets"]:
                if pt in r:
                    return {"kind": "widget", "pno": pno, "xref": xref, "rect": Rect(r)}
        hit = None
        for xref, r, t, hidden in o["annots"]:
            rr = Rect(r.x0 - 3, r.y0 - 3, r.x1 + 3, r.y1 + 3)
            if pt in rr and not hidden:
                hit = {"kind": "annot", "pno": pno, "xref": xref, "rect": Rect(r), "type": t}
        if hit:
            return hit
        if self.tool == "edit":
            for r, xref in reversed(o["images"] or []):
                if pt in r:
                    return {"kind": "image", "pno": pno, "xref": xref, "rect": Rect(r)}
        return None

    def widget_at(self, pno, pt):
        for xref, r in self.objects(pno)["widgets"]:
            if Point(pt) in r:
                return xref, r
        return None

    def link_at(self, pno, pt):
        for r, lk in self.objects(pno)["links"]:
            if Point(pt) in r:
                return lk
        return None

    # ================================================================ ratón
    def set_tool(self, tool):
        self.tool = tool
        self._drag = None
        if tool not in ("select", "edit", "form-edit"):
            self.sel_obj = None
        self.viewport().setCursor(Qt.CrossCursor if tool not in ("select", "hand", "edit", "form-edit")
                                  else Qt.ArrowCursor)
        self.viewport().update()

    def mousePressEvent(self, e):
        self.setFocus()
        if self._autoscroll.isActive():
            self._autoscroll.stop()
        pos = e.position()
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self.tool == "hand"):
            self._drag = {"kind": "pan", "origin": pos, "h": self.horizontalScrollBar().value(),
                          "v": self.verticalScrollBar().value()}
            self.viewport().setCursor(Qt.ClosedHandCursor)
            return
        pno, pt = self.from_view(pos)
        if e.button() == Qt.RightButton:
            info = {"pno": pno, "pt": pt}
            if pno is not None:
                obj = self._hit_object(pno, pt) if self.tool in ("select", "edit", "form-edit") else None
                if obj:
                    self.sel_obj = obj
                    self.sel_text = None
                    self.selectionChanged.emit()
                    self.viewport().update()
                info["obj"] = self.sel_obj
                info["text"] = bool(self.sel_text)
            self.contextRequested.emit(info, e.globalPosition().toPoint())
            return
        if e.button() != Qt.LeftButton:
            return
        # Asas de la selección actual
        h = self._handle_at(pos)
        if h:
            self._drag = {"kind": "resize", "handle": h, "pno": self.sel_obj["pno"], "start": pt,
                          "orig": Rect(self.sel_obj["rect"]), "new": None}
            return
        if pno is None:
            self.clear_selection()
            return
        self._set_current(pno)
        t = self.tool
        if t in ("select", "edit", "form-edit"):
            obj = self._hit_object(pno, pt)
            if obj:
                same = self.sel_obj and self.sel_obj["kind"] == obj["kind"] and self.sel_obj["xref"] == obj["xref"]
                self.sel_obj = obj
                self.sel_text = None
                if not same:
                    self.selectionChanged.emit()
                self._drag = {"kind": "move", "pno": pno, "start": pt, "orig": Rect(obj["rect"]), "new": None}
                self.viewport().update()
                return
            if t == "select":
                w = self.widget_at(pno, pt)
                if w is not None:
                    self.clear_selection()
                    xref, wr = w
                    QTimer.singleShot(0, lambda: self.placed.emit("fill-field", pno, {"xref": xref, "rect": wr}))
                    return
                link = self.link_at(pno, pt)
                if link is not None:
                    self._drag = {"kind": "link", "pno": pno, "start": pt, "link": link, "pos": pos}
                    return
            self.sel_obj = None
            i = self._word_index(pno, pt, strict=True)
            if i is None and self.sel_text:
                self.sel_text = None
                self.selectionChanged.emit()
            self._drag = {"kind": "text", "pno": pno, "i0": i, "start": pt}
            self.viewport().update()
            return
        if t in MARKUP:
            i = self._word_index(pno, pt, strict=True)
            if i is not None:
                self._drag = {"kind": "text", "pno": pno, "i0": i, "start": pt}
            else:
                self._drag = {"kind": "markup-area", "pno": pno, "start": pt, "cur": None}
            return
        if t == "ink":
            self._drag = {"kind": "ink", "pno": pno, "pts": [pt]}
            return
        if t in DRAG_CREATE:
            self._drag = {"kind": "create", "tool": t, "pno": pno, "start": pt, "cur": None}
            return
        if t in ONE_SHOT or t in ("text", "note"):
            self._drag = {"kind": "click", "tool": t, "pno": pno, "start": pt}

    def mouseMoveEvent(self, e):
        pos = e.position()
        d = self._drag
        if d is None:
            self._hover(pos)
            return
        k = d["kind"]
        if k == "pan":
            delta = pos - d["origin"]
            self.horizontalScrollBar().setValue(int(d["h"] - delta.x()))
            self.verticalScrollBar().setValue(int(d["v"] - delta.y()))
            return
        if k == "link":
            return
        self._edge_scroll(pos)
        _, pt = self.from_view(pos, d["pno"], clamp=True)
        if k == "text":
            if d["i0"] is None:
                d["i0"] = self._word_index(d["pno"], pt, strict=True)
                if d["i0"] is None:
                    return
            p1, pt1 = self._page_near(pos)
            if p1 is None or p1 == d["pno"] or not self.document.words(p1):
                p1, pt1 = d["pno"], pt
            i1 = self._word_index(p1, pt1)
            self.sel_text = self._range_selection(d["pno"], d["i0"], p1, i1)
        elif k == "ink":
            if abs(pt - d["pts"][-1]) * self.zoom >= 1.5:
                d["pts"].append(pt)
        elif k in ("create", "markup-area"):
            d["cur"] = pt
        elif k == "move":
            dx, dy = pt.x - d["start"].x, pt.y - d["start"].y
            if abs(dx) * self.zoom > 2 or abs(dy) * self.zoom > 2 or d["new"] is not None:
                o = d["orig"]
                d["new"] = Rect(o.x0 + dx, o.y0 + dy, o.x1 + dx, o.y1 + dy)
        elif k == "resize":
            o, hname = Rect(d["orig"]), d["handle"]
            # El asa se expresa en coordenadas de vista; convertir el punto rotado.
            r = Rect(o)
            if "l" in hname:
                r.x0 = min(pt.x, o.x1 - 4)
            if "r" in hname:
                r.x1 = max(pt.x, o.x0 + 4)
            if "t" in hname:
                r.y0 = min(pt.y, o.y1 - 4)
            if "b" in hname:
                r.y1 = max(pt.y, o.y0 + 4)
            if e.modifiers() & Qt.ShiftModifier and hname in ("tl", "tr", "bl", "br") and o.height > 0:
                ratio = o.width / o.height
                if r.width / max(r.height, 1e-3) > ratio:
                    r.x1 = r.x0 + r.height * ratio if "r" in hname else r.x1
                    r.x0 = r.x1 - r.height * ratio if "l" in hname else r.x0
                else:
                    r.y1 = r.y0 + r.width / ratio if "b" in hname else r.y1
                    r.y0 = r.y1 - r.width / ratio if "t" in hname else r.y0
            d["new"] = r
        self.viewport().update()

    def mouseReleaseEvent(self, e):
        d, self._drag = self._drag, None
        if d is None:
            return
        k = d["kind"]
        if k == "pan":
            self.viewport().setCursor(Qt.OpenHandCursor if self.tool == "hand" else Qt.ArrowCursor)
            return
        pno = d.get("pno")
        _, pt = self.from_view(e.position(), pno, clamp=True) if pno is not None else (None, None)
        # Las señales se emiten diferidas: los receptores pueden abrir diálogos
        # o modificar el documento sin estar dentro de este manejador.
        if k == "link":
            if abs(pt - d["start"]) * self.zoom < 4:
                link = d["link"]
                QTimer.singleShot(0, lambda: self.linkActivated.emit(link))
            return
        if k == "text":
            if self.tool in MARKUP and self.sel_text:
                by_page = self.selection_rects()
                tool = self.tool
                first = min(by_page)
                self.sel_text = None
                self._emit_placed(tool, first, {"rects": by_page[first], "by_page": by_page})
            else:
                self.selectionChanged.emit()
        elif k == "markup-area":
            if d.get("cur") is not None:
                r = Rect(d["start"], d["cur"])
                r.normalize()
                if r.width > 2 and r.height > 2:
                    self._emit_placed(self.tool, pno, {"rects": [r], "words": []})
        elif k == "ink":
            if len(d["pts"]) > 1:
                self._emit_placed("ink", pno, {"paths": [d["pts"]]})
        elif k == "create":
            r = Rect(d["start"], pt)
            r.normalize()
            small = r.width * self.zoom < 4 and r.height * self.zoom < 4
            if d["tool"] in ("line", "arrow"):
                if not small:
                    self._emit_placed(d["tool"], pno, {"a": d["start"], "b": pt})
            elif small and d["tool"] in ONE_SHOT:
                self._emit_placed(d["tool"], pno, {"point": d["start"], "rect": None})
            elif not small:
                self._emit_placed(d["tool"], pno, {"point": d["start"], "rect": r})
        elif k == "click":
            self._emit_placed(d["tool"], pno, {"point": d["start"], "rect": None})
        elif k in ("move", "resize"):
            if d.get("new") is not None and self.sel_obj:
                sel, new = dict(self.sel_obj), Rect(d["new"])
                self.sel_obj["rect"] = new
                QTimer.singleShot(0, lambda: self.objectTransformed.emit(sel, new))
        self.viewport().update()

    def _emit_placed(self, tool, pno, data):
        QTimer.singleShot(0, lambda: self.placed.emit(tool, pno, data))
        if tool in ONE_SHOT:
            QTimer.singleShot(0, self.toolFinished.emit)

    def mouseDoubleClickEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pno, pt = self.from_view(e.position())
        if pno is None:
            return
        self._drag = None
        if self.tool in ("select", "edit"):
            obj = self._hit_object(pno, pt)
            if obj and obj["kind"] == "annot":
                QTimer.singleShot(0, lambda: self.objectActivated.emit(obj))
                return
            if self.tool == "edit" or self.document.words(pno):
                page_has = self._word_index(pno, pt, strict=True)
                if self.tool == "edit" and page_has is not None:
                    QTimer.singleShot(0, lambda: self.textActivated.emit(pno, pt))
                    return
                if page_has is not None:
                    # Seleccionar palabra; con la herramienta Editar se abre el editor.
                    w = self.document.words(pno)[page_has]
                    self.sel_text = {pno: [w]}
                    self.selectionChanged.emit()
                    self.viewport().update()

    def _edge_scroll(self, pos):
        m = 30
        sb = self.verticalScrollBar()
        if pos.y() < m:
            sb.setValue(sb.value() - int((m - pos.y()) / 2))
        elif pos.y() > self.viewport().height() - m:
            sb.setValue(sb.value() + int((pos.y() - self.viewport().height() + m) / 2))

    def _hover(self, pos):
        if self.tool == "hand":
            self.viewport().setCursor(Qt.OpenHandCursor)
            return
        if self.tool not in ("select", "edit", "form-edit") and self.tool not in MARKUP:
            return
        h = self._handle_at(pos)
        if h:
            self.viewport().setCursor({"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor,
                                       "bl": Qt.SizeBDiagCursor, "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
                                       "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor}[h])
            return
        pno, pt = self.from_view(pos)
        cur = Qt.ArrowCursor
        if pno is not None:
            if self.tool in ("select", "edit", "form-edit") and self._hit_object(pno, pt):
                cur = Qt.SizeAllCursor
            elif self.tool == "select" and self.widget_at(pno, pt) is not None:
                cur = Qt.PointingHandCursor
            elif self.tool == "select" and self.link_at(pno, pt):
                cur = Qt.PointingHandCursor
            elif self._word_index(pno, pt, strict=True) is not None:
                cur = Qt.IBeamCursor
        self.viewport().setCursor(cur)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.set_zoom(self.zoom * f, e.position())
            return
        if not self.continuous:
            sb = self.verticalScrollBar()
            dy = e.angleDelta().y()
            if dy < 0 and sb.value() >= sb.maximum():
                self.go_to(self.current + (2 if self.spread else 1))
                return
            if dy > 0 and sb.value() <= sb.minimum() and self.current > 0:
                self.go_to(self.current - (2 if self.spread else 1))
                self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
                return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            if self._drag:
                self._drag = None
            elif self.sel_obj or self.sel_text:
                self.clear_selection()
            else:
                self.toolFinished.emit()
            self.viewport().update()
            return
        if self.sel_obj and k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and \
                self.sel_obj["kind"] in ("annot", "image", "widget"):
            step = 10 if e.modifiers() & Qt.ShiftModifier else 1
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(k, 0)
            dy = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(k, 0)
            r = Rect(self.sel_obj["rect"])
            new = Rect(r.x0 + dx, r.y0 + dy, r.x1 + dx, r.y1 + dy)
            sel = dict(self.sel_obj)
            self.sel_obj["rect"] = new
            self.objectTransformed.emit(sel, new)
            return
        if k in (Qt.Key_PageDown, Qt.Key_Space) and not self.continuous:
            self.next_page(1)
            return
        if k == Qt.Key_PageUp and not self.continuous:
            self.next_page(-1)
            return
        if k == Qt.Key_Home and e.modifiers() & Qt.ControlModifier:
            self.go_to(0)
            return
        if k == Qt.Key_End and e.modifiers() & Qt.ControlModifier:
            self.go_to(len(self.document) - 1)
            return
        super().keyPressEvent(e)

    def detach(self):
        self.document.remove_listener(self._on_doc_change)
        self._autoscroll.stop()
