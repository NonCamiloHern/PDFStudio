"""Renderizado bajo demanda con caché LRU limitada.

PyMuPDF no admite acceso concurrente a un documento, así que el render se
hace en el hilo principal pero de forma incremental: una página por vuelta
del bucle de eventos, priorizando las visibles. La interfaz nunca se bloquea
más que el tiempo de renderizar una página.
"""
from __future__ import annotations

import os
from collections import OrderedDict

import pymupdf
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage

THUMB_W = 150


def pix_to_qimage(pix: pymupdf.Pixmap) -> QImage:
    fmt = QImage.Format_RGBA8888 if pix.alpha else QImage.Format_RGB888
    return QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()


def _ram_bytes():
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return 8 << 30


class Pool:
    """Presupuesto de memoria compartido por todas las pestañas (LRU global): abrir más
    documentos no multiplica la memoria de imágenes."""

    def __init__(self, budget_bytes):
        self.budget = budget_bytes
        self.used = 0
        self.d = OrderedDict()

    def trim(self, keep=1):
        while self.used > self.budget and len(self.d) > keep:
            _, old = self.d.popitem(last=False)
            self.used -= old.sizeInBytes()


# ~2 % de la RAM para páginas (96–192 MB) y 48 MB para miniaturas, entre todos los documentos.
PAGE_POOL = Pool(max(96 << 20, min(192 << 20, _ram_bytes() // 48)))
FAR_PAGES = 12        # páginas a más distancia de la actual pierden su imagen de vista
THUMB_POOL = Pool(48 << 20)


class LRU:
    """Caché de un documento dentro de un Pool compartido (o propio si se da budget_bytes)."""

    def __init__(self, budget_bytes=None, pool=None):
        self.pool = pool if pool is not None else Pool(budget_bytes or (64 << 20))
        self.owner = object()

    @property
    def budget(self):
        return self.pool.budget

    @property
    def used(self):
        return sum(v.sizeInBytes() for k, v in self.pool.d.items() if k[0] is self.owner)

    @property
    def d(self):
        return OrderedDict((k[1:], v) for k, v in self.pool.d.items() if k[0] is self.owner)

    def get(self, k):
        k = (self.owner, *k)
        v = self.pool.d.get(k)
        if v is not None:
            self.pool.d.move_to_end(k)
        return v

    def put(self, k, img: QImage):
        k = (self.owner, *k)
        if k in self.pool.d:
            self.pool.used -= self.pool.d.pop(k).sizeInBytes()
        self.pool.d[k] = img
        self.pool.used += img.sizeInBytes()
        self.pool.trim()

    def _drop(self, pred):
        for k in [k for k in self.pool.d if k[0] is self.owner and pred(k)]:
            self.pool.used -= self.pool.d.pop(k).sizeInBytes()

    def drop_page(self, pno):
        self._drop(lambda k: k[1] == pno)

    def clear(self):
        self._drop(lambda k: True)

    def best_for(self, pno):
        """Cualquier imagen cacheada de la página (para mostrar mientras se re-renderiza)."""
        best = None
        for k, v in reversed(self.pool.d.items()):
            if k[0] is self.owner and k[1] == pno:
                if best is None or v.width() > best.width():
                    best = v
        return best


class RenderManager(QObject):
    rendered = Signal(int)        # página con render de vista listo
    thumbReady = Signal(int)      # miniatura lista

    MAX_PIXELS = 24_000_000       # límite de una imagen de página (~96 MB RGBA)

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.cache = LRU(pool=PAGE_POOL)
        self.thumbs = LRU(pool=THUMB_POOL)
        self.stale = {}              # pno -> imagen antigua (para mostrar mientras se actualiza)
        self.queue = OrderedDict()   # (pno, scale) -> prioridad
        self.tqueue = OrderedDict()
        self.show_annots = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._work)
        document.add_listener(self._on_change)

    # -------------------------------------------------------------- cambios
    def _on_change(self, kind, pages):
        if kind == "structure":
            self.stale.clear()
            self.cache.clear()
            self.thumbs.clear()
            self.queue.clear()
            self.tqueue.clear()
        else:
            for p in pages:
                # Guardar la última imagen para evitar parpadeo hasta el nuevo render.
                old = self.cache.best_for(p)
                if old is not None:
                    self.stale[p] = old
                self.cache.drop_page(p)
                self.thumbs.drop_page(p)

    def set_show_annots(self, on):
        self.show_annots = on
        self.cache.clear()
        self.stale.clear()

    # ------------------------------------------------------------- consultas
    def _key(self, pno, scale):
        return (pno, round(scale, 3), self.document.page_key(pno), self.show_annots)

    def page_image(self, pno, scale):
        """Imagen a la escala pedida, o None (y se encola)."""
        k = self._key(pno, scale)
        img = self.cache.get(k)
        if img is None:
            self.queue[(pno, round(scale, 3))] = True
            self.queue.move_to_end((pno, round(scale, 3)))
            self._timer.start()
        return img

    def fallback(self, pno):
        """Mejor imagen disponible mientras llega la definitiva."""
        img = self.cache.best_for(pno)
        if img is None:
            img = self.stale.get(pno)
        if img is None:
            img = self.thumbs.best_for(pno)
        return img

    def thumbnail(self, pno, width=THUMB_W):
        k = (pno, width, self.document.page_key(pno), True)
        img = self.thumbs.get(k)
        if img is None:
            self.tqueue[(pno, width)] = True
            self._timer.start()
        return img

    def focus(self, current):
        """Libera las imágenes de vista de páginas lejanas (no las miniaturas)."""
        self.cache._drop(lambda k: abs(k[1] - current) > FAR_PAGES)
        for p in [p for p in self.stale if abs(p - current) > FAR_PAGES]:
            del self.stale[p]

    def cancel_outside(self, visible: set):
        for k in [k for k in self.queue if k[0] not in visible]:
            del self.queue[k]

    # --------------------------------------------------------------- trabajo
    def _work(self):
        doc = self.document
        if doc.in_op or not doc._epochs:
            self._timer.start(10)
            return
        n = len(doc)
        if self.queue:
            (pno, scale), _ = self.queue.popitem(last=True)   # lo más reciente = visible ahora
            if pno < n:
                try:
                    page = doc.page(pno)
                    r = page.rect
                    s = scale
                    if r.width * r.height * s * s > self.MAX_PIXELS:
                        s = (self.MAX_PIXELS / max(r.width * r.height, 1)) ** .5
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(s, s), alpha=False, annots=self.show_annots)
                    img = pix_to_qimage(pix)
                    img.setDevicePixelRatio(1)
                    self.cache.put(self._key(pno, scale), img)
                    self.stale.pop(pno, None)
                    self.rendered.emit(pno)
                except Exception:
                    pass
        elif self.tqueue:
            (pno, width), _ = self.tqueue.popitem(last=False)
            if pno < n:
                try:
                    page = doc.page(pno)
                    s = width / max(page.rect.width, 1)
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(s, s), alpha=False)
                    self.thumbs.put((pno, width, doc.page_key(pno), True), pix_to_qimage(pix))
                    self.thumbReady.emit(pno)
                except Exception:
                    pass
        if self.queue or self.tqueue:
            self._timer.start()

    def detach(self):
        self.document.remove_listener(self._on_change)
        self._timer.stop()
        self.cache.clear()           # liberar su parte del presupuesto compartido
        self.thumbs.clear()
        self.stale.clear()
