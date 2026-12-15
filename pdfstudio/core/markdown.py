"""PDF → Markdown pensado para procesamiento por LLM.

Motor propio sobre PyMuPDF (pymupdf4llm ≥1.28 exige onnxruntime, que no existe
para todas las versiones de Python; la 0.3 deja saltos de línea duros y
cabeceras repetidas). Conserva encabezados, párrafos, listas, tablas, enlaces,
imágenes, negritas y cursivas; ordena columnas (cortes XY con fusión de
franjas compatibles); elimina cabeceras/pies repetidos, números de página y
duplicados; limpia caracteres corruptos; une párrafos partidos entre páginas;
aplica OCR a páginas escaneadas o con texto ilegible. No resume ni inventa:
todo el texto procede del PDF (o del OCR)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from pymupdf import Rect

from . import compat  # noqa: F401
from .textedit import font_style, paragraphs

LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st",
             "ﬆ": "st", "­": "", " ": " ", " ": " ", " ": " ", " ": " ",
             "​": "", "﻿": "", " ": " ", " ": " "}
# Viñetas de fuentes Symbol/Wingdings en el área de uso privado.
PUA_BULLETS = {"", "", "", "", "", "", "", "", "", ""}
BULLET_CHARS = "•◦▪▫‣⁃●○■□►▶➢✓✔❖◆◇–—-·"
RE_BULLET = re.compile(r"^\s*([" + re.escape(BULLET_CHARS) + r"])\s+")
RE_NUMBER = re.compile(r"^\s*(\(?(\d{1,3}|[a-zA-Z]|[ivxIVX]{1,4})[.)])\s+")
RE_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f�]")
RE_PUA = re.compile(r"[-]")
RE_SPACES = re.compile(r"[ \t]{2,}")
RE_USPACE = re.compile(r"[\u2000-\u200a\u202f\u205f\u3000]")
TEXT_FLAGS = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP | pymupdf.TEXT_DEHYPHENATE
SPLIT_MODES = {"none": "Un solo archivo", "chapters": "Por capítulos", "pages": "Por rangos de páginas"}


@dataclass
class MdOptions:
    images: bool = True            # exportar imágenes a una carpeta asociada
    image_dir: str | None = None   # por defecto <nombre>_imagenes junto al .md
    figures: bool = True           # gráficos vectoriales → PNG
    page_refs: bool = True         # <!-- página N -->
    ocr: str = "auto"              # auto | always | never
    language: str = "spa+eng"
    ocr_dpi: int = 300
    split: str = "none"            # none | chapters | pages
    split_pages: int = 50
    tables: bool = True
    strip_headers: bool = True
    front_matter: bool = True
    min_image: float = 40          # pt: imágenes más pequeñas se ignoran

    @classmethod
    def from_dict(cls, d: dict | None):
        d = dict(d or {})
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


# ------------------------------------------------------------------ limpieza
def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    for a, b in LIGATURES.items():
        if a in text:
            text = text.replace(a, b)
    for b in PUA_BULLETS:
        if b in text:
            text = text.replace(b, "•")
    text = RE_USPACE.sub(" ", RE_PUA.sub("", RE_CTRL.sub("", text)))
    return text


RE_WORD = re.compile(r"[A-Za-zÀ-ÿ]{3,}")


def ocr_line_ok(t: str) -> bool:
    """Descarta ruido de OCR (dibujos, tramas): exige alguna palabra real y
    mayoría de letras/dígitos."""
    t = t.strip()
    chars = [c for c in t if not c.isspace()]
    if not chars:
        return False
    good = sum(c.isalnum() for c in chars) / len(chars)
    words = [w for w in RE_WORD.findall(t) if re.search(r"[aeiouáéíóúAEIOUÁÉÍÓÚyY]", w)]
    return good >= .6 and (bool(words) or re.fullmatch(r"[\d.,:%/-]+", t) is not None)


def corrupt_ratio(text: str) -> float:
    """Proporción de caracteres ilegibles (sin ToUnicode, PUA, controles)."""
    t = "".join(text.split())
    if not t:
        return 0.0
    bad = sum(1 for c in t if c == "�" or "" <= c <= "" or ord(c) < 32
              or unicodedata.category(c) in ("Co", "Cn"))
    return bad / len(t)


def _esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace("*", "\\*").replace("_", "\\_").replace("`", "\\`")


def _key(text: str) -> str:
    """Clave para detectar cabeceras/pies repetidos: solo letras (números,
    espacios y puntuación varían entre páginas). Vacía = número de página."""
    return re.sub(r"[\W\d_]+", "", clean(text).lower())


RE_PAGENUM = re.compile(r"^\W*((página|page|pág\.?|p\.)\s*)?(\d{1,5}|[ivxlcdm]{1,7})(\s*(de|of|/)\s*\d{1,5})?\W*$", re.I)


def _norm_title(t: str) -> str:
    return re.sub(r"[\W_]+", "", clean(t).lower())


def is_mono(font: str, flags: int) -> bool:
    f = font.lower()
    return bool(flags & 8) or any(k in f for k in ("mono", "courier", "consol", "menlo", "code"))


def in_margin(bbox, w, h):
    """Línea en la franja de cabecera/pie (9 %) o en los márgenes laterales (7 %)."""
    x0, y0, x1, y1 = bbox[:4]
    return y1 < h * .09 or y0 > h * .91 or x1 < w * .07 or x0 > w * .93


# ------------------------------------------------------------- orden lectura
@dataclass
class Item:
    kind: str                  # text | table | image
    bbox: Rect
    lines: list = field(default_factory=list)
    md: str = ""
    order: int = 0


def _groups(items, axis, tol):
    """Agrupa por solapamiento de proyecciones sobre un eje (0 = x, 1 = y)."""
    lo, hi = (0, 2) if axis == 0 else (1, 3)
    out, end = [], None
    for it in sorted(items, key=lambda i: i.bbox[lo]):
        a, b = it.bbox[lo], it.bbox[hi]
        if out and a < end + tol:
            out[-1].append(it)
            end = max(end, b)
        else:
            out.append([it])
            end = b
    return out


def reading_order(items):
    """Cortes XY: franjas horizontales; las franjas consecutivas que comparten
    un canal vertical (columnas) se fusionan antes de cortar en columnas, para
    que la coincidencia casual de huecos entre párrafos de dos columnas no
    intercale su lectura."""
    if len(items) <= 1:
        return list(items)
    bands = _groups(items, 1, -0.5)
    if len(bands) == 1:
        return _order_band(items)
    lh = sorted((i.bbox.height / len(i.lines)) if i.lines else 12 for i in items)[len(items) // 2]
    merged = [bands[0]]
    for b in bands[1:]:
        u = merged[-1] + b
        gap = min(i.bbox.y0 for i in b) - max(i.bbox.y1 for i in merged[-1])
        if (gap <= max(lh * 1.6, 8) and len(_groups(u, 0, 3)) > 1
                and (len(_groups(merged[-1], 0, 3)) > 1 or len(_groups(b, 0, 3)) > 1)):
            merged[-1] = u
        else:
            merged.append(b)
    out = []
    for b in merged:
        cols = _groups(b, 0, 3)
        if len(cols) > 1:
            out += [x for c in cols for x in reading_order(c)]
        else:          # franja simple (sin fusionar): nunca contiene todo si hubo varias
            out += reading_order(b) if len(b) < len(items) else sorted(b, key=lambda i: (i.bbox.y0, i.bbox.x0))
    return out


def _order_band(items):
    cols = _groups(items, 0, 3)
    if len(cols) == 1:
        if len(_groups(items, 1, -0.5)) > 1:
            return reading_order(items)
        return sorted(items, key=lambda i: (round(i.bbox.y0), i.bbox.x0))
    return [x for c in cols for x in reading_order(c)]


# ----------------------------------------------------------------- análisis
class Analysis:
    def __init__(self, doc, pages, opts: MdOptions):
        self.body = 10.0
        self.levels: list[float] = []
        self.strip: set[str] = set()
        self.repeated_xrefs: set[int] = set()
        self.toc: dict[str, list[tuple[int, int]]] = {}
        for lvl, title, pno, *_ in doc.get_toc(simple=False):
            self.toc.setdefault(_norm_title(title), []).append((lvl, pno - 1))
        sample = pages if len(pages) <= 80 else [pages[int(i * len(pages) / 80)] for i in range(80)]
        sizes, bands, xrefs = Counter(), Counter(), Counter()
        for pno in sample:
            page = doc[pno]
            h, w = page.rect.height, page.rect.width
            try:
                d = page.get_text("dict", flags=TEXT_FLAGS)
            except Exception:
                continue
            seen = set()
            for b in d["blocks"]:
                for ln in b.get("lines", []):
                    t = "".join(s["text"] for s in ln["spans"]).strip()
                    if not t:
                        continue
                    for s in ln["spans"]:
                        sizes[round(s["size"] * 2) / 2] += len(s["text"].strip())
                    k = _key(t)
                    if in_margin(ln["bbox"], w, h):
                        if k not in seen:
                            seen.add(k)
                            bands[k] += 1
            for x in {i[0] for i in page.get_images()}:
                xrefs[x] += 1
        n = max(len(sample), 1)
        if sizes:
            self.body = sizes.most_common(1)[0][0]
            total = sum(sizes.values())
            big = sorted({s for s, c in sizes.items() if s >= self.body * 1.15 and c >= 3 and c < total * .5},
                         reverse=True)
            lv = []
            for s in big:          # fusiona tamaños casi iguales
                if not lv or lv[-1] - s > .9:
                    lv.append(s)
            self.levels = lv[:3]
        if opts.strip_headers and n >= 3:
            self.strip = {k for k, c in bands.items() if c >= max(min(3, n), n * .3) and len(k) >= 3}
        if n >= 3:
            self.repeated_xrefs = {x for x, c in xrefs.items() if c >= max(3, n * .3)}

    def heading_level(self, size, bold, text, nlines, pno):
        t = text.strip()
        if not t or len(t) > 180 or nlines > 3:
            return 0
        toc = self.toc.get(_norm_title(t))
        if toc:
            for lvl, p in toc:
                if abs(p - pno) <= 1:
                    return min(lvl, 6)
        if t.endswith((".", ",", ";", ":")) and not re.match(r"^\d+(\.\d+)*\.?\s", t):
            if not (bold and nlines == 1 and len(t) < 60 and t.endswith(":") is False):
                return 0
        if not re.search(r"[A-Za-zÀ-ÿ]", t):
            return 0
        for i, s in enumerate(self.levels):
            if size >= s - .45:
                return i + 1
        if bold and size >= self.body - .6 and nlines <= 2 and len(t) < 120 and not t.endswith("."):
            return min(len(self.levels) + 1, 4) if self.levels else 2
        return 0


# ----------------------------------------------------------------- páginas
class Converter:
    def __init__(self, doc: pymupdf.Document, opts: MdOptions | None = None, out: str | None = None, progress=None):
        self.doc, self.opts, self.progress = doc, opts or MdOptions(), progress
        self.out = Path(out) if out else None
        self.img_dir = None
        if self.opts.images and self.out:
            self.img_dir = Path(self.opts.image_dir) if self.opts.image_dir else \
                self.out.with_name(self.out.stem + "_imagenes")
        self.saved: dict = {}
        self._tmp_docs: list = []
        self._ocr_page = False
        self.ocr_pages: list[int] = []
        self.stats = Counter()

    # -- imágenes
    def _save_image(self, pno, xref, clip=None, page=None, name=None):
        if not self.img_dir:
            return None
        src = page.parent if page is not None else self.doc
        key = (id(src), xref) if xref else (pno, tuple(round(v) for v in clip))
        if key in self.saved:
            return self.saved[key]
        self.img_dir.mkdir(parents=True, exist_ok=True)
        data, ext = None, "png"
        try:
            if xref:
                info = src.extract_image(xref)
                if info and info.get("ext") in ("png", "jpeg", "jpg") and not info.get("smask"):
                    data, ext = info["image"], "jpg" if info["ext"] in ("jpeg", "jpg") else "png"
                else:
                    pix = pymupdf.Pixmap(src, xref)
                    if pix.n - pix.alpha >= 4 or (pix.colorspace and pix.colorspace.n not in (1, 3)):
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    data = pix.tobytes("png")
            if data is None:
                data = page.get_pixmap(clip=clip, dpi=150, alpha=False).tobytes("png")
        except Exception:
            try:
                data = page.get_pixmap(clip=clip, dpi=150, alpha=False).tobytes("png")
            except Exception:
                return None
        digest = hashlib.sha1(data).hexdigest()[:12]
        if digest in self.saved:
            self.saved[key] = self.saved[digest]
            return self.saved[key]
        fname = name or f"p{pno + 1:04d}_{self.stats['images'] + 1:03d}.{ext}"
        (self.img_dir / fname).write_bytes(data)
        rel = f"{self.img_dir.name}/{fname}" if self.out and self.img_dir.parent == self.out.parent else str(
            self.img_dir / fname)
        self.saved[key] = self.saved[digest] = rel
        self.stats["images"] += 1
        return rel

    # -- página
    def needs_ocr(self, page, text_dict):
        if self.opts.ocr == "never":
            return False
        if self.opts.ocr == "always":
            return True
        chars = "".join(s["text"] for b in text_dict["blocks"] for ln in b.get("lines", []) for s in ln["spans"])
        if len(chars.strip()) >= 30 and corrupt_ratio(chars) < .2:
            return False
        if corrupt_ratio(chars) >= .2:
            return True
        area = page.rect.get_area() or 1
        cover = sum(Rect(i["bbox"]).intersect(page.rect).get_area() for i in page.get_image_info())
        return cover / area > .4

    def page_items(self, pno, an: Analysis):
        page = self.doc[pno]
        d = page.get_text("dict", flags=TEXT_FLAGS)
        up = self._upright(page, d)
        if up is not None:
            page = up
            d = page.get_text("dict", flags=TEXT_FLAGS)
        prect = page.rect
        scanned = False
        if self.needs_ocr(page, d):
            try:
                tp = page.get_textpage_ocr(language=self.opts.language, dpi=self.opts.ocr_dpi, full=True,
                                           flags=TEXT_FLAGS)
                d = page.get_text("dict", textpage=tp)
                scanned = True
                self.ocr_pages.append(pno)
            except Exception as e:  # tesseract ausente: se conserva lo que haya
                self.stats["ocr_errors"] += 1
                self.ocr_error = str(e)
        items: list[Item] = []
        blocked: list[Rect] = []
        # tablas
        drawings = None
        if self.opts.tables and not scanned:
            try:
                drawings = page.get_cdrawings()
            except Exception:
                drawings = []
            if len(drawings) >= 4:
                for t in find_good_tables(page):
                    md = table_md(t)
                    if md:
                        r = Rect(t.bbox)
                        items.append(Item("table", r, md=md))
                        blocked.append(r)
                        self.stats["tables"] += 1
        # imágenes y figuras
        if self.opts.images and self.img_dir and not scanned:
            for info in page.get_image_info(xrefs=True):
                r = Rect(info["bbox"]) & prect
                if r.is_empty or r.width < self.opts.min_image or r.height < self.opts.min_image:
                    continue
                if info["xref"] in an.repeated_xrefs or any(r in b for b in blocked):
                    continue
                rel = self._save_image(pno, info["xref"], clip=r, page=page)
                if rel:
                    items.append(Item("image", r, md=f"![Imagen, página {pno + 1}]({rel})"))
            if self.opts.figures:
                if drawings is None:
                    try:
                        drawings = page.get_cdrawings()
                    except Exception:
                        drawings = []
                for r in self._figures(page, drawings, blocked, d):
                    rel = self._save_image(pno, 0, clip=r, page=page)
                    if rel:
                        items.append(Item("image", r, md=f"![Figura, página {pno + 1}]({rel})"))
                        blocked.append(r)
        # texto
        h = prect.height
        self._ocr_page = scanned
        for b in d["blocks"]:
            if b.get("type") != 0:
                continue
            lines = []
            for ln in b["lines"]:
                t = "".join(s["text"] for s in ln["spans"]).strip()
                if not t:
                    continue
                if scanned and not ocr_line_ok(t):
                    self.stats["ocr_noise"] += 1
                    continue
                lr = Rect(ln["bbox"])
                if blocked and any(b2.contains(lr.tl + (lr.br - lr.tl) * .5) for b2 in blocked):
                    continue
                if self.opts.strip_headers and (
                        in_margin(lr, prect.width, h) and (_key(t) in an.strip or RE_PAGENUM.match(t))):
                    self.stats["stripped"] += 1
                    continue
                lines.append(ln)
            if not lines:
                continue
            for par in paragraphs({"lines": lines}):
                items.append(Item("text", Rect(par["bbox"]), lines=par["lines"]))
        items = reading_order(items)
        links = [(Rect(l["from"]), l["uri"]) for l in page.get_links() if l.get("kind") == pymupdf.LINK_URI
                 and l.get("uri")]
        return [self.render(it, pno, an, links) for it in items], scanned

    def _upright(self, page, d):
        """Página con el texto mayoritariamente vertical (tabla apaisada o
        página girada): se coloca en una página temporal girada para leerla
        horizontalmente (tablas y orden de lectura incluidos)."""
        cnt = Counter()
        for b in d["blocks"]:
            for ln in b.get("lines", []):
                n = sum(len(s["text"].strip()) for s in ln["spans"])
                dx, dy = ln["dir"]
                cnt["h" if abs(dx) >= .9 else ("up" if dy < 0 else "down") if abs(dy) >= .9 else "o"] += n
        total = sum(cnt.values())
        if total < 30 or cnt["up"] + cnt["down"] < total * .6:
            return None
        r = page.rect
        for rot in ((90, 270) if cnt["up"] >= cnt["down"] else (270, 90)):
            tmp = pymupdf.open()
            np_ = tmp.new_page(width=r.height, height=r.width)
            np_.show_pdf_page(np_.rect, self.doc, page.number, rotate=rot)
            lines = [ln for b in np_.get_text("dict")["blocks"] for ln in b.get("lines", [])]
            if sum(1 for ln in lines if ln["dir"][0] > .9) > len(lines) * .6:
                self._tmp_docs.append(tmp)
                self.stats["rotated"] += 1
                return np_
        return None

    def _figures(self, page, drawings, blocked, d):
        """Regiones de gráficos vectoriales (diagramas, gráficas) con poco texto."""
        if len(drawings) < 8:
            return []
        try:
            clusters = page.cluster_drawings(drawings=drawings)
        except Exception:
            return []
        area = page.rect.get_area()
        out = []
        for r in clusters:
            r = Rect(r) & page.rect
            if r.width < 60 or r.height < 40 or r.get_area() > area * .85 or r.get_area() < area * .02:
                continue
            if any(r.intersects(b) for b in blocked):
                continue
            n = sum(1 for dr in drawings if Rect(dr["rect"]) in r)
            if n < 8:
                continue
            chars = sum(len(s["text"].strip()) for b in d["blocks"] for ln in b.get("lines", [])
                        if Rect(ln["bbox"]) in r for s in ln["spans"])
            # un recuadro con párrafos no es una figura: su texto se conserva
            if chars > max(250, r.get_area() / 60):
                continue
            out.append(r)
        return out

    # -- render de elementos
    def render(self, it: Item, pno, an: Analysis, links):
        if it.kind != "text":
            return {"kind": it.kind, "md": it.md, "pno": pno}
        lines = it.lines
        spans = [s for ln in lines for s in ln["spans"] if s["text"].strip()]
        dom = max(spans, key=lambda s: len(s["text"]))
        size = max(s["size"] for s in spans)
        bold_all = all(font_style(s["font"], s["flags"])[0] for s in spans)
        plain = clean(" ".join("".join(s["text"] for s in ln["spans"]).strip() for ln in lines))
        plain = RE_SPACES.sub(" ", plain).strip()
        ph = self.doc[pno].rect.height
        margin = it.bbox.y0 > ph * .9 or it.bbox.y1 < ph * .07
        lvl = 0 if margin else an.heading_level(size, bold_all, plain, len(lines), pno)
        if lvl:
            return {"kind": "heading", "md": "#" * lvl + " " + _esc(plain), "pno": pno, "text": plain}
        if not self._ocr_page and all(is_mono(s["font"], s["flags"]) for s in spans) and len(lines) > 1:
            body = "\n".join(clean("".join(s["text"] for s in ln["spans"])).rstrip() for ln in lines)
            return {"kind": "code", "md": "```\n" + body + "\n```", "pno": pno}
        # listas: una línea que empieza por viñeta o número abre un elemento
        x0 = min(ln["bbox"][0] for ln in lines)
        items, cur = [], []
        for ln in lines:
            t = clean("".join(s["text"] for s in ln["spans"]))
            if cur and (RE_BULLET.match(t) or RE_NUMBER.match(t)) and ln["bbox"][0] <= x0 + dom["size"] * 1.5:
                items.append(cur)
                cur = []
            cur.append(ln)
        items.append(cur)
        first = clean("".join(s["text"] for s in lines[0]["spans"]))
        is_list = RE_BULLET.match(first) or (len(items) > 1 and RE_NUMBER.match(first))
        if is_list:
            md = "\n".join(self._list_item(g, links) for g in items)
            return {"kind": "list", "md": md, "pno": pno}
        md = inline(lines, links, mono=not self._ocr_page)
        if md.startswith("|"):
            md = "\\" + md
        return {"kind": "para", "md": md, "pno": pno, "style": (round(dom["size"]), dom["font"]),
                "open": len(plain) >= 50 and not re.search(r"[.!?:;»”\")\]]\s*$", plain), "lower": plain[:1].islower()}

    def _list_item(self, lines, links):
        t = inline(lines, links, mono=not self._ocr_page)
        m = RE_BULLET.match(t.replace("\\*", "*").replace("\\-", "-"))
        if m:
            t = t.replace("\\*", "*", 1) if t.startswith("\\*") else t
            return "- " + RE_BULLET.sub("", t, count=1)
        m = RE_NUMBER.match(t)
        if m:
            return f"{m.group(1)} {t[m.end():]}" if m.group(1)[-1] == "." else f"- {m.group(1)} {t[m.end():]}"
        return "  " + t

    # -- documento
    def convert(self, pages=None) -> list[tuple[int, str]]:
        """Devuelve [(pno, markdown)] por página (ya con continuidad y sin duplicados)."""
        doc = self.doc
        pages = list(range(len(doc))) if pages is None else list(pages)
        an = Analysis(doc, pages, self.opts)
        self.analysis = an
        blocks = []
        for i, pno in enumerate(pages):
            try:
                its, _ = self.page_items(pno, an)
            except Exception as e:     # una página dañada no detiene la conversión
                its = [{"kind": "para", "md": f"<!-- página {pno + 1}: no se pudo leer ({e}) -->", "pno": pno}]
                self.stats["page_errors"] += 1
            blocks.append((pno, its))
            if self.progress:
                self.progress(i + 1, len(pages))
        # continuidad (entre columnas, figuras o páginas) y duplicados
        out, prev_para, last_md, recent_heads = [], None, None, []
        for pno, its in blocks:
            page_md = []
            for b in its:
                if (b["kind"] == "para" and prev_para is not None and prev_para["open"] and b.get("lower")
                        and b.get("style", (0,))[0] == prev_para["style"][0]):
                    prev_para["md"] += " " + b["md"]
                    prev_para["open"] = b["open"]
                    self.stats["joined"] += 1
                    continue
                if b["md"] == last_md:
                    self.stats["dupes"] += 1
                    continue
                if b["kind"] == "heading":
                    k = _norm_title(b["text"])
                    if k in recent_heads:
                        self.stats["dupes"] += 1
                        continue
                    recent_heads = (recent_heads + [k])[-3:]
                elif b["kind"] == "para":
                    recent_heads = []
                last_md = b["md"]
                page_md.append(b)
                # una imagen o tabla entre medias no corta la continuidad
                if b["kind"] == "para":
                    prev_para = b
                elif b["kind"] in ("heading", "list", "code"):
                    prev_para = None
            out.append((pno, page_md))
        return out

    def page_text(self, page_md, pno):
        parts = [f"<!-- página {pno + 1} -->"] if self.opts.page_refs else []
        return "\n\n".join(parts + [b["md"] for b in page_md])


def table_suspect(t, words) -> bool:
    """Rejilla mal detectada: una celda contiene texto de varias columnas
    (hueco horizontal grande en una línea o líneas solapadas lado a lado), o
    una palabra queda cortada entre celdas."""
    tb = Rect(t.bbox)
    cells = [Rect(c) for c in t.cells if c]
    inside = [w for w in words if Rect(w[:4]).intersects(tb)]
    per_cell = [[] for _ in cells]
    for w in inside:
        wr = Rect(w[:4])
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        hits = 0
        for k, c in enumerate(cells):
            if c.x0 <= cx <= c.x1 and c.y0 <= cy <= c.y1:
                per_cell[k].append(w)
            if wr.width >= 4:
                i = c & wr
                if not i.is_empty and i.width > wr.width * .25 and i.height > wr.height * .5:
                    hits += 1
        if hits > 1:
            return True
    for ws in per_cell:
        rows = {}
        for w in ws:
            rows.setdefault((w[5], w[6]), []).append(w)
        for line in rows.values():
            line.sort(key=lambda w: w[0])
            for a, b in zip(line, line[1:]):
                if b[0] - a[2] > max(12, (a[3] - a[1]) * 1.8):
                    return True
        spans = sorted(((min(w[1] for w in l), max(w[3] for w in l), min(w[0] for w in l), max(w[2] for w in l))
                        for l in rows.values()), key=lambda x: x[0])
        for a, b in zip(spans, spans[1:]):
            if b[0] < a[1] - 1 and (b[2] > a[3] + 6 or a[2] > b[3] + 6):
                return True
    return False


def find_good_tables(page):
    """Tablas fiables (por líneas). Si la rejilla mezcla columnas o corta
    palabras se descarta: el texto se exporta como párrafos (se pierde la
    estructura, no el contenido)."""
    try:
        found = page.find_tables().tables
    except Exception:
        return []
    if not found:
        return []
    words = page.get_text("words")
    good = []
    for t in found:
        if t.row_count < 2 or t.col_count < 2:
            continue
        if not table_suspect(t, words):
            good.append(t)
    return good


def table_md(t) -> str:
    rows = t.extract()
    rows = [[re.sub(r"\s+", " ", clean(c or "")).strip().replace("|", "\\|") for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if len(rows) < 2:
        return ""
    ncol = max(len(r) for r in rows)
    keep = [j for j in range(ncol) if any(j < len(r) and r[j] for r in rows)]
    if len(keep) < 2:
        return ""
    rows = [[r[j] if j < len(r) else "" for j in keep] for r in rows]
    head = rows[0]
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def inline(lines, links, mono=True) -> str:
    """Texto de un párrafo con **negrita**, *cursiva*, `código`, <sup>, enlaces.
    Las líneas se unen con espacio; los guiones de partición ya los quitó MuPDF."""
    runs = []   # [texto, b, i, mono, sup, uri]
    for li, ln in enumerate(lines):
        if li and runs:
            prev = runs[-1][0]
            if prev.endswith("-") and len(prev) > 1 and prev[-2].isalpha():
                nxt = "".join(s["text"] for s in ln["spans"]).lstrip()[:1]
                if nxt.islower():
                    runs[-1][0] = prev[:-1]
                else:
                    pass
            elif not prev.endswith(" "):
                runs.append([" ", runs[-1][1], runs[-1][2], False, False, runs[-1][5]])
        for s in ln["spans"]:
            t = clean(s["text"])
            if not t:
                continue
            if li == 0 and not runs:
                t = t.lstrip()
            b, i = font_style(s["font"], s["flags"])
            sup = bool(s["flags"] & 1) and t.strip() and len(t.strip()) <= 12
            sr = Rect(s["bbox"])
            c = sr.tl + (sr.br - sr.tl) * .5
            uri = next((u for r, u in links if c in r), None)
            run = [t, b, i, mono and is_mono(s["font"], s["flags"]), bool(sup), uri]
            if runs and runs[-1][1:] == run[1:]:
                runs[-1][0] += t
            else:
                runs.append(run)
    # todo en negrita/cursiva: un solo marcador para el párrafo
    out = []
    for t, b, i, mono, sup, uri in runs:
        core = t.strip()
        if not core:
            out.append(" " if t else "")
            continue
        lead, trail = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):]
        if mono:
            s = "`" + core.replace("`", "'") + "`"
        else:
            s = _esc(core)
            if sup:
                s = f"<sup>{s}</sup>"
            elif b and i:
                s = f"***{s}***"
            elif b:
                s = f"**{s}**"
            elif i:
                s = f"*{s}*"
        if uri:
            s = f"[{s}]({uri.replace(' ', '%20').replace(')', '%29')})"
        out.append(lead[:1] + s + trail[:1])
    text = "".join(out)
    text = re.sub(r"\*\*(\s*)\*\*", r"\1", text)          # **a** **b** contiguos
    text = re.sub(r"(?<![*\\])\*(\s+)\*(?!\*)", r"\1", text)
    return RE_SPACES.sub(" ", text).strip()


# --------------------------------------------------------------- escritura
def _front(doc, src_name, n):
    m = doc.metadata or {}
    lines = ["---"]
    if m.get("title"):
        lines.append("title: " + _yaml(m["title"]))
    if m.get("author"):
        lines.append("author: " + _yaml(m["author"]))
    if src_name:
        lines.append("source: " + _yaml(src_name))
    lines.append(f"pages: {n}")
    lines.append("---")
    return "\n".join(lines)


def _yaml(s):
    s = clean(str(s)).replace("\n", " ").strip()
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _slug(t, n=40):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return t[:n].strip("-") or "parte"


def chapter_starts(doc, pages, conv_out):
    """Páginas donde empieza cada capítulo: índice de nivel 1 o, si no hay,
    encabezados de nivel 1."""
    toc = [(t, p - 1) for lvl, t, p, *_ in doc.get_toc() if lvl == 1 and p >= 1]
    starts = [(p, t) for t, p in toc if p in set(pages)]
    if len(starts) < 2:
        starts = []
        for pno, blocks in conv_out:
            for b in blocks:
                if b["kind"] == "heading" and b["md"].startswith("# "):
                    starts.append((pno, b["text"]))
                    break
    seen, res = set(), []
    for p, t in sorted(starts, key=lambda x: x[0]):
        if p not in seen:
            seen.add(p)
            res.append((p, t))
    return res


def to_markdown(doc: pymupdf.Document, out: str | None = None, options: dict | MdOptions | None = None,
                progress=None, pages=None, src_name: str | None = None) -> dict:
    """Convierte y escribe. Devuelve {'out', 'files', 'images', 'ocr_pages', 'markdown'(si out es None)}."""
    opts = options if isinstance(options, MdOptions) else MdOptions.from_dict(options)
    conv = Converter(doc, opts, out, progress)
    pages = list(range(len(doc))) if pages is None else list(pages)
    res = conv.convert(pages)
    src_name = src_name or (Path(doc.name).name if doc.name else "")
    head = _front(doc, src_name, len(pages)) if opts.front_matter else ""
    page_txt = {pno: conv.page_text(b, pno) for pno, b in res}
    result = {"images": conv.stats["images"], "tables": conv.stats["tables"], "ocr_pages": conv.ocr_pages,
              "stripped": conv.stats["stripped"], "joined": conv.stats["joined"], "files": []}
    if getattr(conv, "ocr_error", None):
        result["ocr_error"] = conv.ocr_error

    def join(pnos):
        return "\n\n".join(t for t in (page_txt[p] for p in pnos) if t.strip()) + "\n"

    if out is None:
        result["markdown"] = ((head + "\n\n") if head else "") + join(pages)
        return result
    outp = Path(out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    parts = []
    if opts.split == "chapters":
        starts = chapter_starts(doc, pages, res)
        if starts and starts[0][0] > pages[0]:
            starts.insert(0, (pages[0], "Inicio"))
        for k, (p, title) in enumerate(starts):
            end = starts[k + 1][0] if k + 1 < len(starts) else pages[-1] + 1
            parts.append(([q for q in pages if p <= q < end], title))
    elif opts.split == "pages":
        n = max(1, int(opts.split_pages))
        for k in range(0, len(pages), n):
            chunk = pages[k:k + n]
            parts.append((chunk, f"Páginas {chunk[0] + 1}-{chunk[-1] + 1}"))
    if len(parts) > 1:
        index = [head, f"# {_esc(clean(doc.metadata.get('title') or outp.stem))}", ""] if head else \
            [f"# {_esc(outp.stem)}", ""]
        for k, (pnos, title) in enumerate(parts, 1):
            fname = f"{outp.stem}_{k:02d}_{_slug(title)}.md"
            body = f"<!-- {clean(title)} · páginas {pnos[0] + 1}-{pnos[-1] + 1} de {src_name} -->\n\n" + join(pnos)
            _write(outp.with_name(fname), body)
            result["files"].append(str(outp.with_name(fname)))
            index.append(f"{k}. [{_esc(clean(title))}]({fname}) — páginas {pnos[0] + 1}-{pnos[-1] + 1}")
        _write(outp, "\n".join(index) + "\n")
    else:
        _write(outp, ((head + "\n\n") if head else "") + join(pages))
    result["files"].insert(0, str(outp))
    result["out"] = str(outp)
    return result


def _write(path: Path, text: str):
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
