"""Edición de texto existente conservando fuente, tamaño, color y posición.

Estrategia de fuente (de mayor a menor fidelidad):
1. La fuente incrustada en el PDF, si contiene todos los glifos necesarios.
2. La fuente del sistema equivalente (fontconfig: Arial→Liberation Sans,
   Calibri→Carlito, Times→Liberation Serif...), respetando negrita/cursiva.
3. Una fuente base-14 (Helvetica/Times/Courier) con el mismo estilo.
"""
from __future__ import annotations

import functools
import re
import subprocess

import pymupdf

from . import compat  # noqa: F401
from .ops import int_to_rgb

Rect, Point = pymupdf.Rect, pymupdf.Point

FLAG_ITALIC, FLAG_SERIF, FLAG_MONO, FLAG_BOLD = 2, 4, 8, 16


def clean_font_name(name: str) -> str:
    name = re.sub(r"^[A-Z]{6}\+", "", name or "")
    return name


def font_style(name: str, flags: int):
    n = clean_font_name(name).lower()
    bold = bool(flags & FLAG_BOLD) or any(k in n for k in ("bold", "black", "heavy", "semibold", "demi"))
    italic = bool(flags & FLAG_ITALIC) or "italic" in n or "oblique" in n
    return bold, italic


def family_of(name: str) -> str:
    n = clean_font_name(name)
    n = re.split(r"[-,]", n)[0]
    n = re.sub(r"(MT|PS|Std|Pro|LT)$", "", n)
    # CamelCase -> palabras ("TimesNewRoman" -> "Times New Roman")
    n = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n)
    return n.strip() or "Sans"


@functools.lru_cache(maxsize=256)
def system_font(family: str, bold: bool, italic: bool, serif: bool = False, mono: bool = False):
    """Ruta de la fuente del sistema más parecida, vía fc-match."""
    pattern = family
    if bold:
        pattern += ":weight=bold"
    if italic:
        pattern += ":slant=italic"
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}\n%{family}", pattern], capture_output=True, text=True,
                             timeout=5).stdout.split("\n")
    except Exception:
        return None, None
    if not out or not out[0].lower().endswith((".ttf", ".otf", ".ttc", ".pfb")):
        return None, None
    return out[0], (out[1] if len(out) > 1 else "")


def base14(bold, italic, serif, mono):
    if mono:
        return {(0, 0): "cour", (1, 0): "cobo", (0, 1): "coit", (1, 1): "cobi"}[(bold, italic)]
    if serif:
        return {(0, 0): "tiro", (1, 0): "tibo", (0, 1): "tiit", (1, 1): "tibi"}[(bold, italic)]
    return {(0, 0): "helv", (1, 0): "hebo", (0, 1): "heit", (1, 1): "hebi"}[(bold, italic)]


def _embedded_font(doc, page, fontname):
    target = clean_font_name(fontname)
    for f in page.get_fonts(full=True):
        xref, ext, ftype, basefont, name = f[0], f[1], f[2], f[3], f[4]
        if clean_font_name(basefont) == target or name == fontname or basefont == fontname:
            if ext in ("n/a", "") or ftype in ("Type3",):
                return None
            try:
                _, ext2, _, buf = doc.extract_font(xref)
            except Exception:
                return None
            if buf:
                return buf
    return None


class FontChoice:
    def __init__(self, font: pymupdf.Font, source: str, buffer: bytes | None = None, path: str | None = None,
                 qt_family: str | None = None, bold=False, italic=False):
        self.font, self.source, self.buffer, self.path = font, source, buffer, path
        self.qt_family, self.bold, self.italic = qt_family, bold, italic


def resolve_font(doc, page, span, text: str) -> FontChoice:
    fontname, flags = span.get("font", ""), span.get("flags", 0)
    bold, italic = font_style(fontname, flags)
    serif, mono = bool(flags & FLAG_SERIF), bool(flags & FLAG_MONO)
    needed = {ord(c) for c in text if not c.isspace()}
    buf = _embedded_font(doc, page, fontname)
    if buf:
        try:
            f = pymupdf.Font(fontbuffer=buf)
            if all(f.has_glyph(c) for c in needed) and f.has_glyph(ord("a")):
                return FontChoice(f, "embedded", buffer=buf, qt_family=family_of(fontname), bold=bold, italic=italic)
        except Exception:
            pass
    fam = family_of(fontname)
    path, found = system_font(fam, bold, italic, serif, mono)
    if path:
        try:
            f = pymupdf.Font(fontfile=path)
            if all(f.has_glyph(c) for c in needed):
                return FontChoice(f, "system", path=path, qt_family=found or fam, bold=bold, italic=italic)
        except Exception:
            pass
    name = base14(bold, italic, serif, mono)
    return FontChoice(pymupdf.Font(name), "base14", qt_family={"c": "Liberation Mono", "t": "Liberation Serif"}
                      .get(name[0], "Liberation Sans"), bold=bold, italic=italic)


# ---------------------------------------------------------------- bloques
def text_blocks(page):
    return [b for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"] if b.get("type") == 0]


def _line_style(line):
    sp = max(line["spans"], key=lambda x: len(x["text"].strip()))
    bold, italic = font_style(sp["font"], sp["flags"])
    return clean_font_name(sp["font"]), round(sp["size"], 1), bold, italic


def paragraphs(block):
    """Divide un bloque de MuPDF en párrafos: hueco vertical mayor que el
    interlineado habitual, cambio de estilo (p. ej. un título en negrita) o
    cambio de columna."""
    lines = [ln for ln in block.get("lines", []) if ln["spans"] and "".join(s["text"] for s in ln["spans"]).strip()]
    if not lines:
        return []
    gaps = [lines[i + 1]["bbox"][1] - lines[i]["bbox"][3] for i in range(len(lines) - 1)]
    pos = sorted(g for g in gaps if g > -2)
    normal = pos[len(pos) // 4] if pos else 0
    groups = [[lines[0]]]
    for i in range(1, len(lines)):
        prev, cur = lines[i - 1], lines[i]
        size = _line_style(prev)[1]
        gap = cur["bbox"][1] - prev["bbox"][3]
        same_row = abs(cur["bbox"][1] - prev["bbox"][1]) < size * .3
        new_par = (gap > max(normal + size * .35, size * .45)
                   or _line_style(cur)[:3] != _line_style(prev)[:3] and not same_row
                   or cur["bbox"][1] < prev["bbox"][1] - size  # columna nueva
                   or cur["bbox"][0] > prev["bbox"][2] or cur["bbox"][2] < prev["bbox"][0])
        if new_par:
            groups.append([cur])
        else:
            groups[-1].append(cur)
    out = []
    for g in groups:
        r = Rect(g[0]["bbox"])
        for ln in g[1:]:
            r |= Rect(ln["bbox"])
        out.append({"type": 0, "bbox": tuple(r), "lines": g})
    return out


def page_paragraphs(page):
    """Párrafos de toda la página: se segmentan las líneas de bloques
    consecutivos juntas, de modo que un párrafo partido en varios bloques
    (p. ej. tras una edición) se reconoce como uno solo."""
    lines = [ln for b in text_blocks(page) for ln in b["lines"]]
    return paragraphs({"lines": lines})


def block_at(page, pt):
    """Párrafo bajo el punto (como bloque con 'bbox' y 'lines')."""
    pt = Point(pt)
    best, dist = None, 4.0
    for par in page_paragraphs(page):
        r = Rect(par["bbox"])
        dx = max(r.x0 - pt.x, 0, pt.x - r.x1)
        dy = max(r.y0 - pt.y, 0, pt.y - r.y1)
        d = (dx * dx + dy * dy) ** .5
        if d < dist or (d == 0 and best is not None and r.get_area() < Rect(best["bbox"]).get_area()):
            best, dist = par, d
    return best


def block_text(block):
    """Texto del bloque: las líneas que continúan un párrafo se unen con espacio,
    los saltos reales se conservan."""
    lines = block.get("lines", [])
    out = []
    for i, line in enumerate(lines):
        t = "".join(s["text"] for s in line["spans"])
        if i and out:
            prev = lines[i - 1]
            gap = line["bbox"][1] - prev["bbox"][3]
            size = max((s["size"] for s in line["spans"]), default=10)
            same_par = gap < size * .8 and line["bbox"][0] - lines[0]["bbox"][0] < size * 2
            if same_par and not out[-1].endswith("-"):
                out[-1] = out[-1].rstrip() + " " + t.lstrip()
                continue
            if same_par and out[-1].endswith("-"):
                out[-1] = out[-1][:-1] + t.lstrip()
                continue
        out.append(t)
    return "\n".join(out)


def dominant_span(block):
    best, n = None, -1
    for line in block.get("lines", []):
        for s in line["spans"]:
            k = len(s["text"].strip())
            if k > n:
                best, n = s, k
    return best


def block_style(block):
    s = dominant_span(block)
    lines = block.get("lines", [])
    lh = None
    if len(lines) > 1:
        dy = [lines[i + 1]["spans"][0]["origin"][1] - lines[i]["spans"][0]["origin"][1] for i in range(len(lines) - 1)
              if lines[i]["spans"] and lines[i + 1]["spans"]]
        dy = [d for d in dy if d > 0]
        if dy:
            lh = sorted(dy)[len(dy) // 2] / s["size"]
    first = lines[0]["spans"][0] if lines and lines[0]["spans"] else s
    return {"font": s["font"], "size": s["size"], "flags": s["flags"], "color": int_to_rgb(s["color"]),
            "origin": Point(first["origin"]), "lineheight": lh, "align": _guess_align(block),
            "dir": lines[0].get("dir", (1, 0)) if lines else (1, 0)}


def _guess_align(block):
    lines = block.get("lines", [])
    if len(lines) < 2:
        return 0
    b = Rect(block["bbox"])
    lefts = [ln["bbox"][0] - b.x0 for ln in lines]
    rights = [b.x1 - ln["bbox"][2] for ln in lines]
    if max(lefts) < 2 and max(rights[:-1] or [0]) < 3 and len(lines) > 2:
        return 3  # justificado
    if max(lefts) < 2 and len(lines) == 2 and rights[0] < 3:
        return 3
    if max(lefts) < 2:
        return 0
    if max(rights) < 2:
        return 2
    if all(abs(lf - rt) < 3 for lf, rt in zip(lefts, rights)):
        return 1
    return 0


def replace_block(doc, page, block, new_text: str):
    """Sustituye el texto de un bloque. Debe ejecutarse dentro de una operación
    del journal. Devuelve la FontChoice usada."""
    st = block_style(block)
    if abs(st["dir"][1]) > .01:
        raise ValueError("Solo se admite texto horizontal")
    span = dominant_span(block)
    choice = resolve_font(doc, page, span, new_text)
    bbox = Rect(block["bbox"])
    # Eliminar solo texto (no imágenes ni gráficos) del bloque.
    for line in block["lines"]:
        for s in line["spans"]:
            r = Rect(s["bbox"])
            # Reducir ligeramente para no tocar glifos vecinos.
            h = r.height * .15
            page.add_redact_annot(Rect(r.x0 + .3, r.y0 + h, r.x1 - .3, r.y1 - h), fill=None)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    if not new_text.strip():
        return choice
    size = st["size"]
    tw = pymupdf.TextWriter(page.rect, color=st["color"])
    single = "\n" not in new_text and len(block["lines"]) == 1
    if single and choice.font.text_length(new_text, size) <= max(bbox.width * 1.6, page.rect.width - bbox.x0 - 20):
        tw.append(st["origin"], new_text, font=choice.font, fontsize=size)
    else:
        # Rectángulo con el ancho original y alto disponible hasta el pie de página.
        # pos = línea base de la primera línea: conserva posición vertical exacta
        # y la sangría de primera línea; el resto de líneas empieza en bbox.x0.
        # fill_textbox deja 2 pt de margen izquierdo en las líneas de continuación.
        rect = Rect(bbox.x0 - 2, bbox.y0 - size, max(bbox.x1, bbox.x0 + size * 4), page.rect.height - 5)
        lh = st["lineheight"] or 1.2
        rest = tw.fill_textbox(rect, new_text, pos=st["origin"], font=choice.font, fontsize=size, lineheight=lh,
                               align=st["align"], warn=False)
        if rest:
            raise ValueError("El texto no cabe en la página")
    tw.write_text(page, color=st["color"])
    return choice


def span_at(page, pt):
    b = block_at(page, pt)
    if not b:
        return None, None
    for line in b["lines"]:
        for s in line["spans"]:
            if Point(pt) in Rect(s["bbox"]):
                return b, s
    return b, dominant_span(b)


def replace_text(doc, page, old: str, new: str, match_case=True) -> int:
    """Busca y reemplaza en la página línea a línea, conservando posición,
    tamaño, color y (si es posible) la fuente de cada línea. Devuelve el
    número de líneas modificadas."""
    import re as _re
    flags = 0 if match_case else _re.IGNORECASE
    pat = _re.compile(_re.escape(old), flags)
    todo = []
    for b in text_blocks(page):
        for line in b["lines"]:
            if abs(line.get("dir", (1, 0))[1]) > .01 or not line["spans"]:
                continue
            text = "".join(s["text"] for s in line["spans"])
            if pat.search(text):
                todo.append((line, pat.sub(lambda m: new, text)))
    if not todo:
        return 0
    for line, _ in todo:
        for s in line["spans"]:
            r = Rect(s["bbox"])
            h = r.height * .15
            page.add_redact_annot(Rect(r.x0 + .3, r.y0 + h, r.x1 - .3, r.y1 - h), fill=None)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    for line, text in todo:
        span = max(line["spans"], key=lambda s: len(s["text"].strip()))
        choice = resolve_font(doc, page, span, text)
        tw = pymupdf.TextWriter(page.rect, color=int_to_rgb(span["color"]))
        tw.append(Point(line["spans"][0]["origin"]), text, font=choice.font, fontsize=span["size"])
        tw.write_text(page)
    return len(todo)
