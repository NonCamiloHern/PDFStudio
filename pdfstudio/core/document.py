"""Modelo de documento: pymupdf.Document + historial eficiente + guardado atómico.

Historial
---------
Las ediciones locales (anotaciones, texto, rotación, borrar/mover páginas...)
usan el *journal* de MuPDF: solo se registran los objetos modificados, por lo
que deshacer/rehacer es O(cambio) y no O(documento).

Las operaciones que injertan objetos de otro documento (insert_pdf,
show_pdf_page) no son compatibles con el journal. Para ellas se crea una nueva
*época*: una copia del documento con su propio journal. Las épocas anteriores
se mantienen abiertas (limitadas a MAX_EPOCHS) para poder deshacer a través de
la frontera.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path

import pymupdf

from . import compat  # noqa: F401

MAX_EPOCHS = 6
RECOVERY_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "pdfstudio" / "recovery"


TEXT_CACHE_PAGES = 400      # páginas con palabras en caché (búsqueda/selección)


class DocumentError(Exception):
    pass


class _Entry:
    __slots__ = ("id", "kind", "name", "epoch_from", "epoch_to")

    def __init__(self, kind, name, epoch_from, epoch_to=None):
        self.id = uuid.uuid4().hex
        self.kind = kind            # 'j' journal | 's' estructural (cambio de época)
        self.name = name
        self.epoch_from = epoch_from
        self.epoch_to = epoch_to


class Document:
    """Documento abierto. Sin dependencias de widgets; los observadores se
    registran con add_listener(fn(kind, pages)) donde kind es 'pages'
    (pages = conjunto de índices modificados) o 'structure' (todo)."""

    def __init__(self, path: str | None = None, data: bytes | None = None, password: str | None = None):
        self.path = str(Path(path).resolve()) if path else None
        self.source = self.path
        if data is not None:
            doc = pymupdf.open("pdf", data)
        elif path:
            doc = pymupdf.open(path)
        else:
            doc = pymupdf.open()
            doc.new_page()
        if doc.needs_pass:
            if not password or not doc.authenticate(password):
                doc.close()
                raise DocumentError("Contraseña requerida o incorrecta")
        if not doc.is_pdf:
            # Imágenes, XPS, EPUB...: convertir a PDF en memoria.
            pdf = doc.convert_to_pdf()
            doc.close()
            doc = pymupdf.open("pdf", pdf)
            self.source = self.path   # archivo original (para no abrirlo dos veces)
            self.path = None
        if len(doc) == 0:
            doc.close()
            raise DocumentError("Documento vacío")
        self.password = password
        self.encrypted = bool(password)
        doc.journal_enable()
        self._epochs: list[pymupdf.Document] = [doc]
        self._ei = 0
        self._hist: list[_Entry] = []
        self._pos = 0
        self._saved_id: str | None = None
        self._autosaved_id: str | None = None
        self._listeners = []
        self._text_cache: dict = {}
        self.version = 0                    # se incrementa con cada cambio
        self.page_versions: dict[int, int] = {}
        self.recovery_id = hashlib.sha1((self.path or uuid.uuid4().hex).encode()).hexdigest()[:16]
        self.in_op = False

    # ------------------------------------------------------------------ básico
    @property
    def doc(self) -> pymupdf.Document:
        return self._epochs[self._ei]

    def __len__(self):
        return len(self.doc)

    def page(self, n: int) -> pymupdf.Page:
        return self.doc[n]

    @property
    def name(self):
        return Path(self.path).name if self.path else getattr(self, "untitled", "Sin título.pdf")

    @property
    def dirty(self) -> bool:
        cur = self._hist[self._pos - 1].id if self._pos else None
        return cur != self._saved_id

    def can_undo(self):
        return self._pos > 0

    def can_redo(self):
        return self._pos < len(self._hist)

    def undo_name(self):
        return self._hist[self._pos - 1].name if self.can_undo() else ""

    def redo_name(self):
        return self._hist[self._pos].name if self.can_redo() else ""

    def add_listener(self, fn):
        self._listeners.append(fn)

    def remove_listener(self, fn):
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _notify(self, kind, pages=None):
        self.version += 1
        if kind == "structure":
            self._text_cache.clear()
            self.page_versions.clear()
        else:
            for p in pages or ():
                self._text_cache.pop(p, None)
                self.page_versions[p] = self.page_versions.get(p, 0) + 1
        for fn in list(self._listeners):
            fn(kind, pages)

    def page_key(self, n):
        """Clave de contenido de la página n: cambia al editarla o con cambios estructurales."""
        return (self._struct_version, self.page_versions.get(n, 0))

    _struct_version = 0

    # ------------------------------------------------------------------ texto
    def words(self, n: int):
        """Palabras de la página (coordenadas sin rotar), con caché."""
        key = n
        w = self._text_cache.get(key)
        if w is None:
            w = self.doc[n].get_text("words", sort=False)
            self._text_cache[key] = w
            if len(self._text_cache) > TEXT_CACHE_PAGES:     # LRU aproximada: la más antigua fuera
                self._text_cache.pop(next(iter(self._text_cache)))
        return w

    # ---------------------------------------------------------------- edición
    def _truncate_redo(self):
        if self._pos < len(self._hist):
            del self._hist[self._pos:]
            # Cerrar épocas posteriores a la actual (ya no alcanzables)
            for d in self._epochs[self._ei + 1:]:
                d.close()
            del self._epochs[self._ei + 1:]

    def edit(self, name: str, fn, pages=None):
        """Ejecuta fn(doc) como una operación deshacible del journal.

        pages: iterable de índices afectados (None = estructura)."""
        if self.in_op:
            raise DocumentError("Operación anidada")
        self._truncate_redo()
        if getattr(self.doc, "_ps_stale", False):
            return self._edit_rebased(name, fn)
        doc = self.doc
        before = doc.journal_position()
        doc.journal_start_op(name)
        self.in_op = True
        try:
            result = fn(doc)
        except BaseException:
            self.in_op = False
            try:
                doc.journal_stop_op()
                doc.journal_undo()
            except Exception:
                pass
            doc._ps_stale = True
            # No sabemos qué se tocó antes del fallo: refrescar todo.
            self._bump_structure()
            raise
        self.in_op = False
        doc.journal_stop_op()
        if doc.journal_position() == before:
            # MuPDF descarta las operaciones vacías (p. ej. reemplazar sin coincidencias): sin entrada
            # en el historial, o deshacer quitaría la operación anterior.
            return result
        self._hist.append(_Entry("j", name, self._ei))
        self._pos = len(self._hist)
        if pages is None:
            self._bump_structure()
        else:
            self._notify("pages", set(pages))
        return result

    def _edit_rebased(self, name, fn):
        """Edición tras un deshacer en esta época. MuPDF conserva cachés de
        recursos (fuentes, imágenes, espacios de color por huella) que el
        journal no revierte: una inserción idéntica a otra deshecha reutilizaría
        un objeto eliminado («cannot find object in xref»). Se edita sobre una
        copia nueva (época) con cachés limpias; deshacer vuelve a la anterior."""
        new = pymupdf.open("pdf", self.doc.tobytes(garbage=0))
        new.journal_enable()
        new.journal_start_op(name)
        self.in_op = True
        try:
            result = fn(new)
        except BaseException:
            self.in_op = False
            new.close()
            raise
        self.in_op = False
        new.journal_stop_op()
        if new.journal_position()[0] == 0:          # nada cambió: no crear época ni entrada
            new.close()
            return result
        self._epochs.append(new)
        self._hist.append(_Entry("s", name, self._ei, len(self._epochs) - 1))
        self._ei = len(self._epochs) - 1
        self._pos = len(self._hist)
        self._limit_epochs()
        self._bump_structure()
        return result

    def structural(self, name: str, fn):
        """Operación no compatible con el journal (injerto desde otro PDF).

        fn(new_doc) modifica una copia; la copia pasa a ser la época activa."""
        if self.in_op:
            raise DocumentError("Operación anidada")
        self._truncate_redo()
        data = self.doc.tobytes(garbage=0)
        new = pymupdf.open("pdf", data)
        try:
            result = fn(new)
            data = new.tobytes(garbage=0)
        finally:
            new.close()
        new = pymupdf.open("pdf", data)
        new.journal_enable()
        self._epochs.append(new)
        self._hist.append(_Entry("s", name, self._ei, len(self._epochs) - 1))
        self._ei = len(self._epochs) - 1
        self._pos = len(self._hist)
        self._limit_epochs()
        self._bump_structure()
        return result

    def _limit_epochs(self):
        while len(self._epochs) > MAX_EPOCHS:
            # Descartar la época más antigua y el historial que la usa.
            cut = next(i for i, e in enumerate(self._hist) if e.kind == "s" and e.epoch_from == 0)
            del self._hist[:cut + 1]
            self._pos -= cut + 1
            self._epochs.pop(0).close()
            self._ei -= 1
            for e in self._hist:
                e.epoch_from -= 1
                if e.epoch_to is not None:
                    e.epoch_to -= 1

    def _bump_structure(self):
        self._struct_version += 1
        self._notify("structure")

    def _refresh_cached(self):
        """PyMuPDF cachea metadatos y esquema en Python; el journal no los actualiza. Además, las
        páginas aún cargadas (referencias vivas en la interfaz o pendientes del recolector) conservan
        su lista de anotaciones y enlaces: se sincronizan con el estado deshecho/rehecho (si no,
        una anotación deshecha seguía en memoria y reaparecía al copiar el documento)."""
        try:
            self.doc.init_doc()
        except Exception:
            pass

    def undo(self):
        if not self.can_undo():
            return False
        e = self._hist[self._pos - 1]
        if e.kind == "j":
            self.doc.journal_undo()
            self.doc._ps_stale = True
            self._refresh_cached()
        else:
            self._ei = e.epoch_from
        self._pos -= 1
        self._bump_structure()
        return True

    def redo(self):
        if not self.can_redo():
            return False
        e = self._hist[self._pos]
        if e.kind == "j":
            self.doc.journal_redo()
            self._refresh_cached()
        else:
            self._ei = e.epoch_to
        self._pos += 1
        self._bump_structure()
        return True

    # ---------------------------------------------------------------- guardar
    def save_options(self, compact=False):
        big = len(self.doc) > 400
        opts = dict(garbage=1 if big and not compact else 3, deflate=True, clean=False)
        if compact:
            opts.update(garbage=4, deflate_images=True, deflate_fonts=True, use_objstms=1)
        return opts

    def write_to(self, path: str, encryption=None, user_pw=None, owner_pw=None, permissions=None, compact=False):
        """Escritura atómica: archivo temporal en el mismo directorio + fsync + rename."""
        target = Path(path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="." + target.name + ".", suffix=".tmp", dir=str(target.parent))
        os.close(fd)
        try:
            opts = self.save_options(compact)
            if encryption is not None:
                opts.update(encryption=encryption, user_pw=user_pw or "", owner_pw=owner_pw or user_pw or "")
                if permissions is not None:
                    opts["permissions"] = permissions
            elif self.encrypted and self.password:
                # Mantener la protección del original.
                opts.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=self.password, owner_pw=self.password)
            if (encryption is None and not self.dirty and self.path and os.path.exists(self.path)
                    and self.doc.get_sigflags() > 0):
                # Sin cambios y con firmas digitales: copia exacta (reescribir invalidaría las firmas).
                shutil.copyfile(self.path, tmp)
            elif opts.get("garbage", 0) >= 2:
                # garbage>=2 compacta y renumera los objetos del documento EN MEMORIA, lo que
                # desincroniza el journal (deshacer tras guardar quitaba otra anotación): se guarda
                # desde una copia y el documento vivo queda intacto.
                with pymupdf.open("pdf", self.doc.tobytes(garbage=0, encryption=pymupdf.PDF_ENCRYPT_NONE)) as cp:
                    cp.save(tmp, **opts)
            else:
                self.doc.save(tmp, **opts)
            with open(tmp, "rb+") as f:
                os.fsync(f.fileno())
            # Verificar que el resultado se abre antes de reemplazar.
            with pymupdf.open(tmp) as chk:
                if chk.needs_pass and not chk.authenticate(user_pw or self.password or ""):
                    raise DocumentError("El archivo guardado no se pudo verificar")
                if len(chk) != len(self.doc):
                    raise DocumentError("El archivo guardado está incompleto")
            if target.exists():
                os.chmod(tmp, target.stat().st_mode & 0o777)
            else:
                os.chmod(tmp, 0o644)
            os.replace(tmp, target)
            dfd = os.open(str(target.parent), os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return str(target)

    def save(self, path: str | None = None):
        path = path or self.path
        if not path:
            raise DocumentError("Ruta no indicada")
        self.write_to(path)
        old_rid = self.recovery_id
        self.path = str(Path(path).resolve())
        self.recovery_id = hashlib.sha1(self.path.encode()).hexdigest()[:16]
        self._saved_id = self._hist[self._pos - 1].id if self._pos else None
        self.discard_recovery(old_rid)
        self.discard_recovery()

    def tobytes(self, **kw):
        return self.doc.tobytes(**kw)

    # ------------------------------------------------------------ recuperación
    def autosave(self):
        """Guarda una copia de recuperación si hay cambios nuevos. Devuelve True si escribió."""
        if not self.dirty:
            self.discard_recovery()
            return False
        cur = self._hist[self._pos - 1].id if self._pos else None
        if cur == self._autosaved_id:
            return False
        RECOVERY_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(RECOVERY_DIR, 0o700)      # la copia está sin cifrar: solo para el usuario
        pdf = RECOVERY_DIR / f"{self.recovery_id}.pdf"
        tmp = pdf.with_suffix(".tmp")
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
        self.doc.save(str(tmp), garbage=0, deflate=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, pdf)
        meta = {"source": self.path, "name": self.name, "time": time.time(), "pages": len(self.doc)}
        (RECOVERY_DIR / f"{self.recovery_id}.json").write_text(json.dumps(meta), encoding="utf-8")
        os.chmod(RECOVERY_DIR / f"{self.recovery_id}.json", 0o600)
        self._autosaved_id = cur
        return True

    def discard_recovery(self, rid=None):
        rid = rid or self.recovery_id
        for ext in (".pdf", ".json", ".tmp"):
            try:
                (RECOVERY_DIR / f"{rid}{ext}").unlink()
            except FileNotFoundError:
                pass

    @staticmethod
    def pending_recoveries():
        out = []
        if RECOVERY_DIR.is_dir():
            for meta in RECOVERY_DIR.glob("*.json"):
                pdf = meta.with_suffix(".pdf")
                if pdf.is_file():
                    try:
                        info = json.loads(meta.read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    info["recovery"] = str(pdf)
                    info["id"] = meta.stem
                    out.append(info)
        return sorted(out, key=lambda i: -i.get("time", 0))

    @classmethod
    def from_recovery(cls, info):
        d = cls(data=Path(info["recovery"]).read_bytes())
        d.path = info.get("source")
        d.recovery_id = info["id"]
        # Marcar como modificado: el contenido recuperado no está guardado.
        d._saved_id = "recovered"
        return d

    # ------------------------------------------------------------------- fin
    def close(self):
        for d in self._epochs:
            try:
                d.close()
            except Exception:
                pass
        self._epochs = []
        self._listeners.clear()
