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


def _can_join(a, b):
    """b continúa a a por la derecha en la misma línea base (texto horizontal)."""
    if tuple(a.get("dir", (1, 0))) != (1, 0) or tuple(b.get("dir", (1, 0))) != (1, 0):
        return False
    size = _line_style(a)[1]
    return abs(a["bbox"][3] - b["bbox"][3]) < size * .25 and -size * .3 <= b["bbox"][0] - a["bbox"][2] < size * .6


def _merge_same_row(lines):
    """Funde tramos de una misma línea escritos como objetos separados (una
    palabra en negrita u otro color) aunque MuPDF los dé en otro orden."""
    out = []
    for ln in lines:
        out.append(ln)
        changed = True
        while changed:
            changed = False
            cur = out[-1]
            for j in range(len(out) - 2, max(-1, len(out) - 8), -1):
                m = out[j]
                if _can_join(m, cur):
                    a, b = m, cur
                elif _can_join(cur, m):
                    a, b = cur, m
                else:
                    continue
                del out[j]
                out[-1] = {**a, "spans": a["spans"] + b["spans"], "bbox": tuple(Rect(a["bbox"]) | Rect(b["bbox"]))}
                changed = True
                break
    return out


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
    lines = _merge_same_row(lines)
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


def same_style(a, b) -> bool:
    return (a["font"] == b["font"] and abs(a["size"] - b["size"]) < .1 and a["color"] == b["color"]
            and (a["flags"] & ~1) == (b["flags"] & ~1))


def _local(line):
    """bbox de la línea en su propio marco (eje x = dirección del texto)."""
    ux, uy = line.get("dir", (1, 0))
    if abs(ux) > .99:
        r = Rect(line["bbox"])
        return (r.x0, r.y0, r.x1, r.y1) if ux > 0 else (-r.x1, -r.y1, -r.x0, -r.y0)
    vx, vy = -uy, ux
    pts = [Point(p) for p in (Rect(line["bbox"]).tl, Rect(line["bbox"]).br, Rect(line["bbox"]).tr,
                              Rect(line["bbox"]).bl)]
    xs = [p.x * ux + p.y * uy for p in pts]
    ys = [p.x * vx + p.y * vy for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def block_runs(block):
    """Recorridos [{'text', 'span'}] del bloque en orden: un recorrido por
    tramo de estilo uniforme. Las líneas que continúan un párrafo se unen con
    espacio (o sin el guion de partición); los saltos reales son '\n'."""
    lines = [ln for ln in block.get("lines", []) if ln["spans"]]
    runs = []
    for i, line in enumerate(lines):
        join = False
        if i and runs:
            prev = lines[i - 1]
            size = max((s["size"] for s in line["spans"]), default=10)
            pr, cr, fr = _local(prev), _local(line), _local(lines[0])
            gap = cr[1] - pr[3]
            same_par = gap < size * .8 and cr[0] - fr[0] < size * 2
            if same_par:
                join = True
                if runs[-1]["text"].endswith("-"):
                    runs[-1]["text"] = runs[-1]["text"][:-1]
                else:
                    runs[-1]["text"] = runs[-1]["text"].rstrip() + " "
            else:
                runs.append({"text": "\n", "span": runs[-1]["span"]})
        for k, sp in enumerate(line["spans"]):
            t = sp["text"]
            if join and k == 0:
                t = t.lstrip()
            if not t:
                continue
            if runs and runs[-1]["text"] != "\n" and same_style(runs[-1]["span"], sp):
                runs[-1]["text"] += t
            else:
                runs.append({"text": t, "span": sp})
    return [r for r in runs if r["text"]]


def block_text(block):
    """Texto del bloque: las líneas que continúan un párrafo se unen con espacio,
    los saltos reales se conservan."""
    return "".join(r["text"] for r in block_runs(block))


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
        ux, uy = lines[0].get("dir", (1, 0))
        vx, vy = -uy, ux        # perpendicular «hacia abajo» del texto
        dy = [(lines[i + 1]["spans"][0]["origin"][0] - lines[i]["spans"][0]["origin"][0]) * vx
              + (lines[i + 1]["spans"][0]["origin"][1] - lines[i]["spans"][0]["origin"][1]) * vy
              for i in range(len(lines) - 1) if lines[i]["spans"] and lines[i + 1]["spans"]]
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


RE_TOKEN = re.compile(r"\n|[ \t]+|[^\s]+")


class EditResult:
    """Resultado de replace_block: fuente principal, escala aplicada para no
    solapar el contenido inferior (1.0 = sin cambios) y si aun así desborda."""

    def __init__(self, choice, scale=1.0, overflow=False):
        self.choice, self.scale, self.overflow = choice, scale, overflow
        self.font = choice.font if choice else None


def styled_span(span, bold, italic):
    """Copia del span con el estilo pedido (negrita/cursiva activadas o no en
    el editor). El nombre se ajusta para que resolve_font busque la variante."""
    b0, i0 = font_style(span["font"], span["flags"])
    if (b0, i0) == (bold, italic):
        return span
    sp = dict(span)
    base = re.sub(r"[-,]?(Bold|Black|Heavy|Semibold|Demi|Italic|Oblique)+\w*$", "", clean_font_name(span["font"]),
                  flags=re.I)
    suffix = ("Bold" if bold else "") + ("Italic" if italic else "")
    sp["font"] = base + ("-" + suffix if suffix else "")
    sp["flags"] = (span["flags"] & ~(FLAG_BOLD | FLAG_ITALIC)) | (FLAG_BOLD if bold else 0) | (
        FLAG_ITALIC if italic else 0)
    return sp


def _groups(tokens):
    """Agrupa tokens: espacios / palabra (trozos sin espacio de varios estilos)."""
    out = []
    for t in tokens:
        kind = t[0]
        if kind == "w" and out and out[-1][0] == "w":
            out[-1][1].append(t)
        else:
            out.append([kind, [t]])
    return out


def layout(runs, first_x, x0, right, align):
    """Corta en líneas. runs: [(texto, Font, tamaño, color)]. Devuelve
    [(x_inicio, [(dx, texto, Font, tamaño, color)], ancho_util, fin_duro, tam_max)]."""
    tokens = []
    for text, font, size, color in runs:
        for m in RE_TOKEN.finditer(text):
            tok = m.group()
            kind = "nl" if tok == "\n" else ("sp" if tok.isspace() else "w")
            w = 0.0 if kind == "nl" else font.text_length(tok, size)
            tokens.append((kind, tok, w, font, size, color))
    lines = []
    cur, curw = [], 0.0

    def avail():
        return right - (first_x if not lines else x0)

    def flush(hard):
        nonlocal cur, curw
        while cur and cur[-1][0] == "sp":
            curw -= sum(t[2] for t in cur[-1][1])
            cur.pop()
        start = first_x if not lines else x0
        toks = [t for g in cur for t in g[1]]
        lines.append((start, toks, curw, hard, max((t[4] for t in toks), default=0)))
        cur, curw = [], 0.0

    for g in _groups(tokens):
        kind, toks = g
        if kind == "nl":
            for _ in toks:
                flush(True)
            continue
        gw = sum(t[2] for t in toks)
        if kind == "sp":
            if cur:
                cur.append(g)
                curw += gw
            continue
        if cur and curw + gw > avail() + .01:
            flush(False)
        cur.append(g)
        curw += gw
    flush(True)
    # posiciones horizontales
    out = []
    for start, toks, w, hard, msize in lines:
        width = right - start
        extra = max(width - w, 0)
        nsp = sum(1 for t in toks if t[0] == "sp")
        x, add = start, 0.0
        if align == 1:
            x += extra / 2
        elif align == 2:
            x += extra
        elif align == 3 and not hard and nsp:
            add = extra / nsp
        placed = []
        for kind, tok, tw_, font, size, color in toks:
            placed.append((x - start, tok, font, size, color))
            x += tw_ + (add if kind == "sp" else 0)
        out.append((start, placed, w, hard, msize))
    return out


def _obstacle_limit(page, block, x0, x1):
    """Límite inferior disponible: lo primero que hay debajo del bloque en su
    franja horizontal (texto o imágenes), o el borde de la página."""
    bb = Rect(block["bbox"])
    own = {tuple(round(v, 1) for v in ln["bbox"]) for ln in block["lines"]}
    limit = page.rect.y1 - 4
    for b in text_blocks(page):
        for ln in b["lines"]:
            r = Rect(ln["bbox"])
            if tuple(round(v, 1) for v in ln["bbox"]) in own or r.y0 < bb.y1 - 1:
                continue
            if r.x1 > x0 + 1 and r.x0 < x1 - 1 and "".join(s["text"] for s in ln["spans"]).strip():
                limit = min(limit, r.y0 - 1)
    for info in page.get_image_info():
        r = Rect(info["bbox"])
        if r.y0 >= bb.y1 - 1 and r.x1 > x0 + 1 and r.x0 < x1 - 1:
            limit = min(limit, r.y0 - 1)
    return limit


def replace_block(doc, page, block, new):
    """Sustituye el texto de un bloque (párrafo). new: texto, o lista de
    recorridos [(texto, span)] para conservar estilos mixtos. Admite texto en
    cualquier dirección (girado o en páginas rotadas). Si el texto crece y
    solaparía lo que hay debajo, reduce la escala hasta un 80 %; si aun así no
    cabe, lo indica en EditResult.overflow. Debe ejecutarse dentro de una
    operación del journal."""
    st = block_style(block)
    dom = dominant_span(block)
    if isinstance(new, str):
        runs = [(new, dom)]
    else:
        runs = [(t, sp) for t, sp in new if t]
    full = "".join(t for t, _ in runs)
    choices = {}

    def choice_for(sp):
        key = (sp["font"], sp["flags"] & (FLAG_BOLD | FLAG_ITALIC | FLAG_SERIF | FLAG_MONO))
        if key not in choices:
            txt = "".join(t for t, s2 in runs if s2 is sp) or full
            choices[key] = resolve_font(doc, page, sp, txt)
        return choices[key]

    # marco local: u = dirección del texto, v = perpendicular hacia "abajo"
    ux, uy = st["dir"]
    vx, vy = -uy, ux
    O = Point(st["origin"])

    def local(p):
        d = Point(p) - O
        return d.x * ux + d.y * uy, d.x * vx + d.y * vy

    corners = [local(pt) for ln in block["lines"] for sp in ln["spans"]
               for pt in (Rect(sp["bbox"]).tl, Rect(sp["bbox"]).br, Rect(sp["bbox"]).tr, Rect(sp["bbox"]).bl)]
    horizontal = abs(ux) > .99 and abs(uy) < .01
    axis = horizontal or abs(uy) > .99
    # inicio de línea: por los orígenes (exacto en cualquier ángulo); fin: por
    # las cajas (exacto en ejes; en ángulos oblicuos, ligeramente holgado)
    starts = [local(ln["spans"][0]["origin"])[0] for ln in block["lines"] if ln["spans"]]
    lx0 = min(starts[1:] or starts) if not axis else min(c[0] for c in corners)
    lx1 = max(c[0] for c in corners)
    size = st["size"]
    pitch = (st["lineheight"] or 1.2) * size
    multi = len(block["lines"]) > 1
    # quitar solo el texto (no imágenes ni gráficos) del bloque
    for line in block["lines"]:
        for sp in line["spans"]:
            r = Rect(sp["bbox"])
            if abs(ux) >= abs(uy):
                h = r.height * .15
                r = Rect(r.x0 + .3, r.y0 + h, r.x1 - .3, r.y1 - h)
            else:
                w = r.width * .15
                r = Rect(r.x0 + w, r.y0 + .3, r.x1 - w, r.y1 - .3)
            page.add_redact_annot(r, fill=None)
    limit = _obstacle_limit(page, block, Rect(block["bbox"]).x0, Rect(block["bbox"]).x1) if horizontal else None
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    main = choice_for(dom)
    if not full.strip():
        return EditResult(main)
    if multi or "\n" in full:
        right = lx1 + .5
    else:   # una línea (título): puede crecer hacia la derecha sin cortarse
        if horizontal:
            right = max(lx1 + (lx1 - lx0) * .6, page.rect.x1 - O.x - 20)
        else:
            right = lx1 + (lx1 - lx0) * .6

    def build(scale):
        rr = [(t, choice_for(sp).font, sp["size"] * scale, int_to_rgb(sp["color"])) for t, sp in runs]
        lines = layout(rr, 0.0, lx0, right, st["align"] if multi else 0)
        desc = size * scale * .25
        return lines, (len(lines) - 1) * pitch * scale + desc

    scale, lines, height = 1.0, None, 0
    lines, height = build(1.0)
    orig_bottom = Rect(block["bbox"]).y1
    overflow = False
    if limit is not None and O.y + height > max(limit, orig_bottom):
        for sc in [x / 100 for x in range(97, 79, -3)]:
            l2, h2 = build(sc)
            if O.y + h2 <= max(limit, orig_bottom):
                scale, lines, height = sc, l2, h2
                break
        else:
            overflow = True
    writers = {}
    for k, (start, placed, _w, _hard, _ms) in enumerate(lines):
        y = k * pitch * scale
        for dx, tok, font, fsize, color in placed:
            tw = writers.get(color)
            if tw is None:
                tw = writers[color] = pymupdf.TextWriter(page.rect, color=color)
            tw.append(Point(O.x + start + dx, O.y + y), tok, font=font, fontsize=fsize)
    # morph de PyMuPDF trabaja en sentido inverso al de las coordenadas de página
    morph = None if horizontal else (O, pymupdf.Matrix(ux, -uy, -vx, vy, 0, 0))
    for color, tw in writers.items():
        tw.write_text(page, color=color, morph=morph)
    return EditResult(main, scale, overflow)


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
