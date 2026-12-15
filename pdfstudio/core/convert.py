"""Conversiones desde y hacia PDF. Sin Qt: se usan desde la interfaz y desde
el proceso de trabajo en segundo plano (pdfstudio.worker)."""
from __future__ import annotations

import html
import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

from . import compat  # noqa: F401
from .ops import int_to_rgb

EXPORT_FORMATS = {
    "DOCX": "Word (.docx)", "XLSX": "Excel (.xlsx)", "PPTX": "PowerPoint (.pptx)", "PNG": "Imágenes PNG",
    "JPEG": "Imágenes JPEG", "TXT": "Texto (.txt)", "RTF": "Texto enriquecido (.rtf)", "HTML": "Página web (.html)",
    "XML": "XML estructurado (.xml)", "MD": "Markdown (.md)",
}
EXPORT_EXT = {"DOCX": "docx", "XLSX": "xlsx", "PPTX": "pptx", "TXT": "txt", "RTF": "rtf", "HTML": "html",
              "XML": "xml", "MD": "md", "PNG": "png", "JPEG": "jpg"}
IMPORT_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp", ".txt", ".doc", ".docx", ".odt",
              ".rtf", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp", ".html", ".htm", ".xps", ".epub"}
OFFICE_EXT = {".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp", ".html", ".htm"}


def _progress(cb, i, n):
    if cb:
        cb(i, n)


def export(doc: pymupdf.Document, fmt: str, out: str, dpi: int = 150, progress=None, pages=None, options=None):
    """Exporta doc al formato fmt. Para PNG/JPEG out es una carpeta (o un patrón)
    y se devuelve la lista de archivos; para MD, la lista de archivos .md (más
    de uno si se divide); en otro caso la ruta escrita."""
    fmt = fmt.upper()
    pages = list(range(len(doc))) if pages is None else list(pages)
    if fmt == "MD":
        from .markdown import to_markdown
        options = dict(options or {})
        res = to_markdown(doc, out, options, progress=progress, pages=pages, src_name=options.pop("source", None))
        return res["files"] if len(res["files"]) > 1 else res["out"]
    fn = {"DOCX": to_docx, "XLSX": to_xlsx, "PPTX": to_pptx, "PNG": to_images, "JPEG": to_images,
          "TXT": to_txt, "RTF": to_rtf, "HTML": to_html, "XML": to_xml}[fmt]
    if fmt in ("PNG", "JPEG"):
        return fn(doc, out, fmt, dpi, progress, pages)
    return fn(doc, out, progress, pages)


# ------------------------------------------------------------------- imágenes
def to_images(doc, out, fmt="PNG", dpi=150, progress=None, pages=None):
    out = Path(out)
    if out.suffix.lower() in (".png", ".jpg", ".jpeg"):
        folder, stem = out.parent, out.stem
    else:
        folder, stem = out, Path(doc.name or "documento").stem or "documento"
    folder.mkdir(parents=True, exist_ok=True)
    ext = "png" if fmt == "PNG" else "jpg"
    files = []
    for i, pno in enumerate(pages):
        pix = doc[pno].get_pixmap(dpi=dpi, alpha=False)
        target = folder / f"{stem}-{pno + 1:0{len(str(len(doc)))}d}.{ext}"
        if fmt == "PNG":
            pix.save(str(target))
        else:
            pix.save(str(target), jpg_quality=90)
        files.append(str(target))
        _progress(progress, i + 1, len(pages))
    return files


# ---------------------------------------------------------------------- texto
def to_txt(doc, out, progress=None, pages=None):
    parts = []
    for i, pno in enumerate(pages):
        blocks = [b for b in _ordered_blocks(doc[pno]) if b.get("type") == 0]
        parts.append("\n\n".join("\n".join(_block_lines(b)) for b in blocks) + "\n")
        _progress(progress, i + 1, len(pages))
    Path(out).write_text("\n\f".join(parts), encoding="utf-8")
    return out


_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _xml_safe(t):
    """Quita caracteres de control y sustitutos sueltos (prohibidos en XML de Office)."""
    return _BAD_XML.sub("", t) if t else t


def _ordered_blocks(page, flags=None):
    """Bloques de get_text("dict") en orden de lectura (columnas, vertical),
    con el mismo algoritmo que la exportación Markdown."""
    from .markdown import Item, reading_order
    flags = pymupdf.TEXTFLAGS_DICT if flags is None else flags
    blocks = page.get_text("dict", flags=flags)["blocks"]
    items = [Item("text", pymupdf.Rect(b["bbox"]), order=i) for i, b in enumerate(blocks)]
    return [blocks[it.order] for it in reading_order(items)]


def _block_lines(b):
    return ["".join(s["text"] for s in ln["spans"]) for ln in b.get("lines", [])]


def _rtf_escape(t):
    out = []
    for c in t:
        if c in "\\{}":
            out.append("\\" + c)
        elif c == "\n":
            out.append("\\par\n")
        elif ord(c) < 128:
            out.append(c)
        else:
            for k in range(0, len(c.encode("utf-16-le")), 2):
                v = int.from_bytes(c.encode("utf-16-le")[k:k + 2], "little")
                out.append("\\u%d?" % (v if v < 32768 else v - 65536))
    return "".join(out)


def to_rtf(doc, out, progress=None, pages=None):
    """RTF con párrafos, tamaños, negrita/cursiva y colores."""
    colors = [(0, 0, 0)]
    body = []
    for i, pno in enumerate(pages):
        if i:
            body.append("\\page\n")
        for b in _ordered_blocks(doc[pno]):
            if b.get("type") != 0:
                continue
            body.append("\\pard ")
            for line in b["lines"]:
                for s in line["spans"]:
                    rgb = tuple(round(x * 255) for x in int_to_rgb(s["color"]))
                    if rgb not in colors:
                        colors.append(rgb)
                    ci = colors.index(rgb)
                    bold, italic = s["flags"] & 16, s["flags"] & 2
                    body.append("{\\fs%d\\cf%d%s%s %s}" % (round(s["size"] * 2), ci, "\\b" if bold else "",
                                                          "\\i" if italic else "", _rtf_escape(s["text"])))
                body.append(" ")
            body.append("\\par\n")
        _progress(progress, i + 1, len(pages))
    table = "{\\colortbl;" + "".join("\\red%d\\green%d\\blue%d;" % c for c in colors[1:]) + "}"
    Path(out).write_text("{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0 Liberation Sans;}}" + table + "\n" + "".join(body) + "}",
                         encoding="ascii")
    return out


def to_html(doc, out, progress=None, pages=None):
    parts = ['<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><title>%s</title>'
             '<style>body{background:#eee;margin:0;padding:20px}.page{background:#fff;margin:0 auto 20px;'
             'box-shadow:0 1px 4px #0003;position:relative;overflow:hidden}</style></head><body>'
             % html.escape(Path(doc.name or "documento").stem)]
    for i, pno in enumerate(pages):
        x = doc[pno].get_text("html")
        parts.append(x.replace('<div id="page0"', f'<div class="page" id="page{pno + 1}"', 1))
        _progress(progress, i + 1, len(pages))
    parts.append("</body></html>")
    Path(out).write_text("\n".join(parts), encoding="utf-8")
    return out


def to_xml(doc, out, progress=None, pages=None):
    import xml.etree.ElementTree as ET
    root = ET.Element("document", pages=str(len(doc)), title=doc.metadata.get("title") or "")
    for i, pno in enumerate(pages):
        page = doc[pno]
        pe = ET.SubElement(root, "page", number=str(pno + 1), width=f"{page.rect.width:g}",
                           height=f"{page.rect.height:g}")
        for b in page.get_text("dict", sort=True)["blocks"]:
            if b.get("type") == 1:
                ET.SubElement(pe, "image", bbox=" ".join(f"{v:.1f}" for v in b["bbox"]))
                continue
            be = ET.SubElement(pe, "block", bbox=" ".join(f"{v:.1f}" for v in b["bbox"]))
            for line in b["lines"]:
                le = ET.SubElement(be, "line")
                for s in line["spans"]:
                    se = ET.SubElement(le, "span", font=s["font"], size=f"{s['size']:.1f}",
                                       color=f"#{s['color']:06x}")
                    se.text = s["text"]
        _progress(progress, i + 1, len(pages))
    ET.indent(root)
    ET.ElementTree(root).write(out, encoding="utf-8", xml_declaration=True)
    return out


# ----------------------------------------------------------------------- Word
def to_docx(doc, out, progress=None, pages=None):
    from docx import Document as Docx
    from docx.enum.text import WD_BREAK
    from docx.shared import Pt, RGBColor, Emu

    w = Docx()
    sec = w.sections[0]
    if pages:
        r = doc[pages[0]].rect
        sec.page_width, sec.page_height = Emu(int(r.width * 12700)), Emu(int(r.height * 12700))
        for m in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(sec, m, Emu(int(36 * 12700)))
    usable = (sec.page_width - sec.left_margin - sec.right_margin)
    for i, pno in enumerate(pages):
        page = doc[pno]
        if i:
            w.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        tables = []
        try:
            tables = [t for t in page.find_tables().tables if t.row_count > 1 and t.col_count > 1]
        except Exception:
            tables = []
        tboxes = [pymupdf.Rect(t.bbox) for t in tables]
        items = []
        for t in tables:
            items.append((t.bbox[1], "table", t))
        from .markdown import Item, reading_order
        blocks = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT | pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
        for b in blocks:
            r = pymupdf.Rect(b["bbox"])
            if any(r.intersects(t) and (r & t).get_area() > r.get_area() * .5 for t in tboxes):
                continue
            items.append((b["bbox"][1], "block", b))
        # Orden de lectura (columnas) común a tablas, imágenes y texto
        its = [Item("table" if k == "table" else "text", pymupdf.Rect(o.bbox if k == "table" else o["bbox"]), order=n)
               for n, (_, k, o) in enumerate(items)]
        for it in reading_order(its):
            _, kind, obj = items[it.order]
            if kind == "table":
                data = obj.extract()
                tab = w.add_table(rows=len(data), cols=max(len(r) for r in data))
                tab.style = "Table Grid"
                for ri, row in enumerate(data):
                    for ci, cell in enumerate(row):
                        tab.cell(ri, ci).text = _xml_safe((cell or "").strip())
                continue
            b = obj
            if b.get("type") == 1:
                try:
                    img = b.get("image")
                    if img:
                        width = min(Emu(int((b["bbox"][2] - b["bbox"][0]) * 12700)), usable)
                        w.add_picture(io.BytesIO(img), width=width)
                except Exception:
                    pass
                continue
            p = w.add_paragraph()
            indent = b["bbox"][0] - 36
            if indent > 4:
                p.paragraph_format.left_indent = Pt(min(indent, 200))
            p.paragraph_format.space_after = Pt(4)
            for li, line in enumerate(b["lines"]):
                for s in line["spans"]:
                    run = p.add_run(_xml_safe(s["text"]))
                    run.font.size = Pt(round(s["size"] * 2) / 2)
                    run.bold = bool(s["flags"] & 16) or "Bold" in s["font"]
                    run.italic = bool(s["flags"] & 2) or "Italic" in s["font"]
                    c = s["color"]
                    if c:
                        run.font.color.rgb = RGBColor(c >> 16 & 255, c >> 8 & 255, c & 255)
                    fam = s["font"].split("+")[-1].split("-")[0].split(",")[0]
                    if fam:
                        run.font.name = fam
                if li < len(b["lines"]) - 1:
                    p.add_run(" ")
        _progress(progress, i + 1, len(pages))
    w.save(out)
    return out


# ---------------------------------------------------------------------- Excel
def to_xlsx(doc, out, progress=None, pages=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)
    for i, pno in enumerate(pages):
        page = doc[pno]
        try:
            tables = page.find_tables().tables
        except Exception:
            tables = []
        ws = wb.create_sheet(f"Página {pno + 1}"[:31])
        # Tablas (cabecera en negrita) y el resto del texto (una fila por línea,
        # columnas por huecos grandes), en el orden vertical de la página.
        tboxes = [pymupdf.Rect(t.bbox) for t in tables]
        rows = [(y, "line", cols) for y, cols in _lines_as_columns(page, exclude=tboxes, with_y=True)]
        rows += [(t.bbox[1], "table", t) for t in tables]
        for _, kind, obj in sorted(rows, key=lambda r: r[0]):
            if kind == "line":
                ws.append([_num(x) for x in obj])
                continue
            first = True
            for r in obj.extract():
                ws.append([_num(v) for v in r])
                if first:
                    for c in ws[ws.max_row]:
                        c.font = Font(bold=True)
                    first = False
        _progress(progress, i + 1, len(pages))
    wb.save(out)
    return out


def _num(v):
    if v is None:
        return None
    s = _xml_safe(str(v)).strip()
    if s.startswith("="):
        s = "'" + s          # nunca fórmulas desde el texto del PDF
    try:
        t = s.replace(".", "").replace(",", ".") if s.count(",") == 1 and s.replace(",", "").replace(".", "").isdigit() else s
        return int(t) if t.lstrip("-").isdigit() else float(t)
    except ValueError:
        return s


def _lines_as_columns(page, exclude=(), with_y=False):
    words = [w for w in page.get_text("words", sort=True)
             if not any(pymupdf.Rect(w[:4]).intersects(t) for t in exclude)]
    rows = []
    for w in words:
        if rows and abs(rows[-1][0] - w[3]) < 3:
            rows[-1][1].append(w)
        else:
            rows.append([w[3], [w]])
    out = []
    for _, ws in rows:
        cols, cur, last = [], [], None
        for w in sorted(ws, key=lambda w: w[0]):
            if last is not None and w[0] - last > (w[3] - w[1]) * 1.5:
                cols.append(" ".join(cur))
                cur = []
            cur.append(w[4])
            last = w[2]
        cols.append(" ".join(cur))
        out.append((min(w[1] for w in ws), cols) if with_y else cols)
    return out


# ----------------------------------------------------------------- PowerPoint
def to_pptx(doc, out, progress=None, pages=None):
    from pptx import Presentation
    from pptx.util import Emu
    prs = Presentation()
    if pages:
        r = doc[pages[0]].rect
        prs.slide_width, prs.slide_height = Emu(int(r.width * 12700)), Emu(int(r.height * 12700))
    for i, pno in enumerate(pages):
        page = doc[pno]
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        # Fondo: la página sin texto (gráficos e imágenes intactos); encima,
        # cuadros de texto editables con fuente, tamaño, color y estilo.
        bg, k = _page_without_text(doc, pno)
        sx = prs.slide_width / (page.rect.width * 12700)
        sy = prs.slide_height / (page.rect.height * 12700)
        scale = min(sx, sy)
        ox = int((prs.slide_width - page.rect.width * 12700 * scale) / 2)
        oy = int((prs.slide_height - page.rect.height * 12700 * scale) / 2)
        pix = bg.get_pixmap(dpi=150, alpha=False)
        slide.shapes.add_picture(io.BytesIO(pix.tobytes("png")), ox, oy,
                                 width=int(page.rect.width * 12700 * scale),
                                 height=int(page.rect.height * 12700 * scale))
        bg.parent.close()
        if k:
            _pptx_text(slide, page, scale, ox, oy)
        slide.notes_slide.notes_text_frame.text = _xml_safe(
            "\n\n".join("\n".join(_block_lines(b)) for b in _ordered_blocks(page) if b.get("type") == 0))
        _progress(progress, i + 1, len(pages))
    prs.save(out)
    return out


def _page_without_text(doc, pno):
    """Copia de la página sin texto (para usarla de fondo). Devuelve (página, hubo_texto)."""
    tmp = pymupdf.open()
    tmp.insert_pdf(doc, from_page=pno, to_page=pno)
    p = tmp[0]
    has = bool(p.get_text("words"))
    if has:
        p.add_redact_annot(p.rect)
        p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                           text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    return p, has


_FONT_CACHE: dict = {}


def _measure_font(fontname, flags):
    """Fuente del sistema que usará la presentación (fc-match) para medir anchos."""
    from .textedit import family_of, font_style, system_font
    b, i = font_style(fontname, flags)
    fam = family_of(fontname)
    key = (fam, b, i)
    if key not in _FONT_CACHE:
        f = None
        path, _ = system_font(fam, b, i)
        if path:
            try:
                f = pymupdf.Font(fontfile=path)
            except Exception:
                f = None
        _FONT_CACHE[key] = f or pymupdf.Font("helv")
    return _FONT_CACHE[key], fam, b, i


def _segments(b):
    """Divide un bloque en grupos de líneas que van juntos en un cuadro. Si alguna línea tiene
    huecos grandes entre tramos (columnas alineadas con espacios/tabuladores), cada tramo
    separado se coloca en su propio cuadro para conservar su posición."""
    lines = [ln for ln in b["lines"] if any(s["text"].strip() for s in ln["spans"])]
    if not lines:
        return []
    out, split = [], False
    pieces = []
    for ln in lines:
        cur = []
        for s in ln["spans"]:
            if not s["text"]:
                continue
            if cur and s["bbox"][0] - cur[-1]["bbox"][2] > s["size"] * 1.5:
                split = True
                pieces.append({"dir": ln["dir"], "spans": cur, "bbox": _union(cur)})
                cur = []
            cur.append(s)
        if cur:
            pieces.append({"dir": ln["dir"], "spans": cur, "bbox": _union(cur)})
    if split:
        return [[p] for p in pieces]
    # interlineado irregular (espacio entre párrafos, superíndices): cuadros separados para que
    # el interlineado exacto no acumule desplazamientos
    import math
    if len(lines) > 2:
        o = [ln["spans"][0]["origin"] for ln in lines]
        gaps = [_line_gap(lines[k], lines[k + 1]) for k in range(len(o) - 1)]
        med = sorted(gaps)[len(gaps) // 2]
        cur = [lines[0]]
        for k, g in enumerate(gaps):
            if g > med * 1.15:
                out.append(cur)
                cur = []
            cur.append(lines[k + 1])
        out.append(cur)
        return out
    out.append(lines)
    return out


def _line_gap(a, b):
    """Distancia entre líneas base, perpendicular a la dirección del texto."""
    (x1, y1), (x2, y2) = a["spans"][0]["origin"], b["spans"][0]["origin"]
    dx, dy = a["dir"]
    return abs((x2 - x1) * dy - (y2 - y1) * dx)


def _union(spans):
    r = pymupdf.Rect(spans[0]["bbox"])
    for s in spans[1:]:
        r |= s["bbox"]
    return tuple(r)


def _alignment(lines, r):
    """Alineación de un párrafo multilínea: centrado o a la derecha si los centros o los bordes
    derechos coinciden y los izquierdos no; si no, sangría por línea respecto al cuadro."""
    from pptx.enum.text import PP_ALIGN
    x0s = [ln["bbox"][0] for ln in lines]
    x1s = [ln["bbox"][2] for ln in lines]
    cs = [(a + b) / 2 for a, b in zip(x0s, x1s)]
    if max(x0s) - min(x0s) > 2:
        if max(cs) - min(cs) < 2:
            return PP_ALIGN.CENTER, None
        if max(x1s) - min(x1s) < 2:
            return PP_ALIGN.RIGHT, None
    return None, [x - r.x0 for x in x0s]


def _pptx_text(slide, page, scale, ox, oy):
    """Cuadros de texto editables. Para evitar solapamientos: interlineado exacto igual al
    del PDF, tramos separados por huecos en cuadros propios y, si la fuente sustituta es más
    ancha que la original, reducción del tamaño hasta que cada línea quepa en su anchura."""
    import math
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.util import Emu, Pt
    emu = 12700 * scale
    mat = page.rotation_matrix
    for b in _ordered_blocks(page):
        if b.get("type") != 0 or not b.get("lines"):
            continue
        for lines in _segments(b):
            r = pymupdf.Rect(lines[0]["bbox"])
            for ln in lines[1:]:
                r |= ln["bbox"]
            d0 = lines[0]["dir"]
            rot = -math.degrees(math.atan2(d0[1], d0[0])) if abs(d0[1]) > .2 else 0
            # anchura disponible por línea (a lo largo de su dirección) frente a la medida real
            shrink = 1.0
            for ln in lines:
                lb = pymupdf.Rect(ln["bbox"])
                avail = lb.width if not rot else (lb.height if abs(abs(rot) - 90) < 10 else
                                                   math.hypot(lb.width, lb.height))
                need = 0.0
                for s in ln["spans"]:
                    f, *_ = _measure_font(s["font"], s["flags"])
                    need += f.text_length(s["text"], s["size"])
                if need > avail * 1.01 and avail > 0:
                    shrink = min(shrink, avail / need)
            shrink = max(shrink, .6)
            rr = r * mat
            w, h = rr.width, rr.height
            if rot and abs(abs(rot) - 90) < 10:
                w, h = h, w
            # interlineado: distancia entre líneas base del PDF
            bases = [ln["spans"][0]["origin"] for ln in lines]
            if len(lines) > 1:
                gaps = sorted(_line_gap(lines[k], lines[k + 1]) for k in range(len(bases) - 1))
                pitch = gaps[len(gaps) // 2]
            else:
                pitch = max(s["size"] for s in lines[0]["spans"]) * 1.17
            h = max(h, pitch * len(lines))
            cx, cy = (rr.x0 + rr.x1) / 2, (rr.y0 + rr.y1) / 2
            if rot:
                x0, y0 = cx - w / 2, cy - h / 2
            else:                  # anclado arriba: un cuadro más alto crece hacia abajo
                x0, y0 = rr.x0, rr.y0
            box = slide.shapes.add_textbox(Emu(int(ox + x0 * emu)), Emu(int(oy + y0 * emu)),
                                           Emu(int(w * emu * 1.02 + 1)), Emu(int(h * emu)))
            box.rotation = rot
            tf = box.text_frame
            tf.word_wrap = False
            tf.auto_size = MSO_AUTO_SIZE.NONE
            for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
                setattr(tf, m, 0)
            align, indents = _alignment(lines, r) if not rot and len(lines) > 1 else (None, None)
            for li, ln in enumerate(lines):
                par = tf.paragraphs[0] if li == 0 else tf.add_paragraph()
                par.line_spacing = Pt(max(1, pitch * scale))
                if align is not None:
                    par.alignment = align
                elif indents and indents[li] > .5:
                    par._p.get_or_add_pPr().set("marL", str(int(indents[li] * emu)))
                par.space_before = Pt(0)
                par.space_after = Pt(0)
                for s in ln["spans"]:
                    if not s["text"]:
                        continue
                    run = par.add_run()
                    run.text = _xml_safe(s["text"])
                    f = run.font
                    _mf, fam, bold, italic = _measure_font(s["font"], s["flags"])
                    f.size = Pt(max(1, round(s["size"] * scale * shrink * 2) / 2))
                    f.bold = bold
                    f.italic = italic
                    if fam and fam != "Sans":
                        f.name = fam
                    c = s["color"]
                    f.color.rgb = RGBColor(c >> 16 & 255, c >> 8 & 255, c & 255)


def to_pdf(src: str, out: str):
    """Convierte imagen/texto/documento ofimático a PDF."""
    ext = Path(src).suffix.lower()
    if ext == ".txt":
        text = Path(src).read_text(encoding="utf-8", errors="replace")
        story = pymupdf.Story(html="<pre style='font-family:monospace;font-size:10pt;white-space:pre-wrap'>"
                              + html.escape(text) + "</pre>")
        writer = pymupdf.DocumentWriter(out)
        mediabox = pymupdf.paper_rect("a4")
        where = mediabox + (50, 50, -50, -50)
        more = True
        while more:
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
        writer.close()
        return out
    if ext in OFFICE_EXT:
        exe = shutil.which("libreoffice") or shutil.which("soffice")
        if not exe:
            raise RuntimeError("Instala LibreOffice para convertir documentos ofimáticos: sudo dnf install libreoffice")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([exe, "--headless", "--norestore", f"-env:UserInstallation=file://{tmp}/profile",
                            "--convert-to", "pdf", "--outdir", tmp, src], check=True, timeout=300,
                           capture_output=True)
            produced = Path(tmp) / (Path(src).stem + ".pdf")
            if not produced.exists():
                raise RuntimeError("LibreOffice no generó el PDF")
            shutil.move(str(produced), out)
        return out
    with pymupdf.open(src) as d:
        if d.is_pdf:
            d.save(out, garbage=3, deflate=True)
        else:
            with pymupdf.open("pdf", d.convert_to_pdf()) as pdf:
                pdf.save(out, garbage=3, deflate=True)
    return out


def images_to_pdf(files, out):
    with pymupdf.open() as d:
        for f in files:
            with pymupdf.open(f) as im:
                with pymupdf.open("pdf", im.convert_to_pdf()) as pdf:
                    d.insert_pdf(pdf)
        d.save(out, garbage=3, deflate=True)
    return out
