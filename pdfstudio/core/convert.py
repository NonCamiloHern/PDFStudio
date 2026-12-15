"""Conversiones desde y hacia PDF. Sin Qt: se usan desde la interfaz y desde
el proceso de trabajo en segundo plano (pdfstudio.worker)."""
from __future__ import annotations

import html
import io
import re
import statistics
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
    if fmt == "DOCX" and (options or {}).get("docx_mode") == "flow":
        return to_docx(doc, out, progress, pages, mode="flow")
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
def to_docx_flow(doc, out, progress=None, pages=None):
    """PDF → Word en modo «flujo» (texto continuo, sin reproducir la maqueta). Ver `to_docx`."""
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


def _docx_align(lines, col_x0, col_x1):
    """Alineación de un bloque de texto: CENTER, RIGHT, JUSTIFY o None (izquierda)."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH as A
    x0s = [ln["bbox"][0] for ln in lines]
    x1s = [ln["bbox"][2] for ln in lines]
    if len(lines) == 1:
        left, right = x0s[0] - col_x0, col_x1 - x1s[0]
        if left > 20 and abs(left - right) < max(6, .04 * (col_x1 - col_x0)):
            return A.CENTER
        if right < 6 and left > 60:
            return A.RIGHT
        return None
    if max(x0s) - min(x0s) > 3:
        cs = [(a + b) / 2 for a, b in zip(x0s, x1s)]
        if max(cs) - min(cs) < 3:
            return A.CENTER
        if max(x1s) - min(x1s) < 3:
            return A.RIGHT
    if max(x1s[:-1]) - min(x1s[:-1]) < 2.5 and x1s[-1] < max(x1s[:-1]) - 4 and col_x1 - max(x1s) < 4:
        return A.JUSTIFY        # todas las líneas salvo la última llegan al borde derecho
    return None


def _span_props(s, base_size):
    from .textedit import family_of, font_style
    bold, italic = font_style(s["font"], s["flags"])
    sup = bool(s["flags"] & 1) and s["size"] < base_size * .9
    return {"font": family_of(s["font"]), "size": base_size if sup else round(s["size"] * 2) / 2,
            "bold": bold, "italic": italic, "color": s["color"], "sup": sup}


def _cells_bold(page, cells):
    from .textedit import font_style
    cells = [c for c in cells if c]
    if not cells:
        return False
    clip = pymupdf.Rect(cells[0][0], cells[0][1], cells[-1][2], cells[-1][3])
    # Sin TEXT_PRESERVE_IMAGES: «dict» extraería además cada imagen de la zona (en páginas
    # escaneadas o con fotos, segundos por línea al exportar a Excel).
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    spans = [s for b in page.get_text("dict", clip=clip, flags=flags)["blocks"] for ln in b.get("lines", [])
             for s in ln["spans"] if s["text"].strip()]
    return bool(spans) and all(font_style(s["font"], s["flags"])[0] for s in spans)


def to_docx(doc, out, progress=None, pages=None, mode="layout"):
    """PDF → Word conservando la maqueta: tamaño de página y márgenes reales, posición vertical
    (espacio anterior), sangrías, alineación (centrado/derecha/justificado), interlineado exacto,
    fuentes, tamaños, colores, superíndices, imágenes en su sitio y tablas con anchos de columna,
    cabecera en negrita y celdas combinadas. mode="flow": texto continuo (`to_docx_flow`)."""
    pages = list(range(len(doc))) if pages is None else list(pages)
    if mode == "flow":
        return to_docx_flow(doc, out, progress, pages)
    from docx import Document as Docx
    from docx.enum.text import WD_LINE_SPACING
    from docx.oxml.ns import qn
    from docx.shared import Emu, Pt, RGBColor
    from .markdown import Item, reading_order

    w = Docx()
    normal = w.styles["Normal"]
    normal.paragraph_format.space_before = normal.paragraph_format.space_after = Pt(0)
    # tipografía dominante como estilo Normal (evita la fuente por defecto de la plantilla)
    use = {}
    for pno in pages[:20]:
        for b in doc[pno].get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    k = (_span_props(sp, sp["size"])["font"], round(sp["size"] * 2) / 2)
                    use[k] = use.get(k, 0) + len(sp["text"])
    if use:
        (fam, size), _n = max(use.items(), key=lambda kv: kv[1])
        normal.font.name, normal.font.size = fam, Pt(size)
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), fam)
    sec = w.sections[0]
    state = {"first": True}
    mx0 = mx1 = my0 = None
    for i, pno in enumerate(pages):
        page = doc[pno]
        pr = page.rect
        try:
            tables = [t for t in page.find_tables().tables if t.row_count > 1 and t.col_count > 1]
        except Exception:
            tables = []
        tboxes = [pymupdf.Rect(t.bbox) for t in tables]
        blocks = []
        for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT | pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
            r = pymupdf.Rect(b["bbox"])
            if any(r.intersects(t) and (r & t).get_area() > r.get_area() * .5 for t in tboxes):
                continue
            if b.get("type") == 1 or any(s["text"].strip() for ln in b["lines"] for s in ln["spans"]):
                blocks.append(b)
        blocks = _merge_list_markers(blocks)
        # márgenes: del texto (los bordes de tabla y las imágenes pueden sobresalir)
        boxes = [pymupdf.Rect(b["bbox"]) for b in blocks if b.get("type") == 0] or \
            [pymupdf.Rect(b["bbox"]) for b in blocks] + tboxes
        if mx0 is None:              # márgenes reales del contenido de la primera página
            cx0 = max(14, min((r.x0 for r in boxes), default=72))
            cx1 = min(pr.width - 14, max((r.x1 for r in boxes), default=pr.width - 72))
            # borde derecho: los glifos sobresalen del margen; se toma un percentil de las líneas largas
            x1s = sorted(ln["bbox"][2] for b in blocks if b.get("type") == 0 for ln in b["lines"]
                         if ln["bbox"][2] >= cx1 - 6)
            if x1s:
                cx1 = x1s[len(x1s) // 4]
            cx0 = _snap_margin(cx0)
            if abs((pr.width - cx1) - cx0) < 5:      # márgenes simétricos (lo habitual)
                cx1 = pr.width - cx0
            else:
                cx1 = pr.width - _snap_margin(pr.width - cx1)
            cy0 = max(14, min((r.y0 for r in boxes), default=72))
            sec.page_width, sec.page_height = Emu(int(pr.width * 12700)), Emu(int(pr.height * 12700))
            sec.left_margin, sec.right_margin = Emu(int(cx0 * 12700)), Emu(int((pr.width - cx1) * 12700))
            sec.top_margin, sec.bottom_margin = Emu(int(cy0 * 12700)), Emu(int(14 * 12700))
            sec.header_distance = sec.footer_distance = Emu(0)
            mx0, mx1, my0 = cx0, cx1, cy0
        usable = mx1 - mx0
        items = [("table", t, pymupdf.Rect(t.bbox)) for t in tables]
        items += [("image" if b.get("type") == 1 else "text", b, pymupdf.Rect(b["bbox"])) for b in blocks]
        its = [Item("table" if k == "table" else "text", r, order=n) for n, (k, _o, r) in enumerate(items)]
        state["y"], state["page_start"] = my0, True

        def place(pf, top, bottom, exact_gap=False):
            gap = max(0, min(top - state["y"], 600))
            if exact_gap:            # párrafo separador antes de una tabla
                pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                pf.line_spacing = Pt(max(1, gap))
            else:
                pf.space_before = Pt(gap)
            if state["page_start"] and not state["first"]:
                pf.page_break_before = True
            state["page_start"] = state["first"] = False
            state["y"] = max(state["y"], bottom)

        for it in reading_order(its):
            kind, obj, r = items[it.order]
            if kind == "table":
                data = obj.extract()
                ncol = max(len(row) for row in data)
                if r.y0 - state["y"] > 2 or (state["page_start"] and not state["first"]):
                    place(w.add_paragraph().paragraph_format, r.y0, r.y0, exact_gap=True)
                tab = w.add_table(rows=len(data), cols=ncol)
                tab.style = "Table Grid"
                tab.autofit = False
                try:
                    xs = [c[0] for c in obj.rows[0].cells if c] + [obj.bbox[2]]
                    widths = [max(xs[k + 1] - xs[k], 10) for k in range(len(xs) - 1)]
                except Exception:
                    widths = []
                if len(widths) != ncol:
                    widths = [r.width / ncol] * ncol
                hdr_bold = _cells_bold(page, obj.rows[0].cells) if obj.rows else False
                for ri, row in enumerate(data):
                    for ci in range(ncol):
                        cell = tab.cell(ri, ci)
                        cell.width = Emu(int(widths[ci] * 12700))
                        v = row[ci] if ci < len(row) else None
                        if v is None:
                            continue
                        run = cell.paragraphs[0].add_run(_xml_safe(v.strip()))
                        run.bold = (ri == 0 and hdr_bold) or None
                for ri, row in enumerate(data):          # celdas combinadas (None a la derecha)
                    ci = 0
                    while ci < len(row):
                        k = ci + 1
                        while k < len(row) and row[k] is None:
                            k += 1
                        if k - ci > 1:
                            tab.cell(ri, ci).merge(tab.cell(ri, k - 1))
                        ci = k
                state["y"] = max(state["y"], r.y1)
                state["page_start"] = state["first"] = False
                continue
            if kind == "image":
                img = obj.get("image")
                if not img:
                    continue
                par = w.add_paragraph()
                try:
                    par.add_run().add_picture(io.BytesIO(img), width=Emu(int(min(r.width, usable) * 12700)))
                except Exception:
                    continue
                al = _docx_align([{"bbox": tuple(r)}], mx0, mx1)
                if al is not None:
                    par.alignment = al
                elif r.x0 - mx0 > 3:
                    par.paragraph_format.left_indent = Pt(min(r.x0 - mx0, max(0, usable - r.width)))
                place(par.paragraph_format, r.y0, r.y1)
                continue
            lines = [ln for ln in obj["lines"] if any(s["text"].strip() for s in ln["spans"])]
            if not lines:
                continue
            par = w.add_paragraph()
            pf = par.paragraph_format
            marker = obj.get("marker")
            al = _docx_align(lines, mx0, mx1) if not marker else None
            if al is not None:
                par.alignment = al
            if marker:                   # elemento de lista: sangría francesa y tabulación
                tx = lines[0]["bbox"][0]
                pf.left_indent = Pt(max(0, tx - mx0))
                pf.first_line_indent = Pt(marker["bbox"][0] - tx)
                pf.tab_stops.add_tab_stop(Pt(max(0, tx - mx0)))
                pp = _span_props(marker, marker["size"])
                run = par.add_run(_xml_safe(marker["text"].strip()) + "\t")
                run.font.size = Pt(pp["size"])
                if pp["font"] != normal.font.name:
                    run.font.name = pp["font"]
            elif al is None or al.name == "JUSTIFY":
                left = lines[0]["bbox"][0] if len(lines) == 1 else min(ln["bbox"][0] for ln in lines[1:])
                if left - mx0 > 2:
                    pf.left_indent = Pt(min(left - mx0, usable - 20))
                if len(lines) > 1 and abs(lines[0]["bbox"][0] - left) > 2:
                    pf.first_line_indent = Pt(lines[0]["bbox"][0] - left)
            base = max(s["size"] for ln in lines for s in ln["spans"] if s["text"].strip())
            pitches = [g for g in (_line_gap(a, c) for a, c in zip(lines, lines[1:])) if g > base * .8]
            pitch = statistics.median(pitches) if pitches else base * 1.15
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(round(pitch, 2))
            right = max(ln["bbox"][2] for ln in lines)
            for li, ln in enumerate(lines):
                lsize = max((s["size"] for s in ln["spans"] if s["text"].strip()), default=base)
                spans = ln["spans"]
                for si, sp in enumerate(spans):
                    t = sp["text"].rstrip() if si == len(spans) - 1 else sp["text"]
                    if not t:
                        continue
                    pp = _span_props(sp, lsize)
                    run = par.add_run(_xml_safe(t))
                    run.font.size = Pt(pp["size"])
                    if pp["font"] != normal.font.name:
                        run.font.name = pp["font"]
                    run.bold, run.italic = pp["bold"] or None, pp["italic"] or None
                    if pp["sup"]:
                        run.font.superscript = True
                    if pp["color"]:
                        c = pp["color"]
                        run.font.color.rgb = RGBColor(c >> 16 & 255, c >> 8 & 255, c & 255)
                if li < len(lines) - 1:
                    last = "".join(s["text"] for s in spans).rstrip()
                    nxt = "".join(s["text"] for s in lines[li + 1]["spans"]).lstrip()
                    if al is None and ln["bbox"][2] < right - max(base * 4, 30):
                        par.add_run().add_break()        # salto de línea real (direcciones, versos)
                    elif last.endswith("-") and nxt[:1].islower() and par.runs:
                        par.runs[-1].text = par.runs[-1].text[:-1]       # guion de partición
                    else:
                        par.add_run(" ")
            first_base = lines[0]["spans"][0]["origin"][1]
            place(pf, first_base - pitch * BASELINE_RATIO, lines[-1]["spans"][0]["origin"][1] +
                  pitch * (1 - BASELINE_RATIO))
        _progress(progress, i + 1, len(pages))
    w.save(out)
    return out


COMMON_MARGINS = (36, 54, 56.69, 70.87, 72, 85.04, 90, 108)   # 0,5–1,5 in y 2–3 cm


def _snap_margin(v, tol=2.5):
    best = min(COMMON_MARGINS, key=lambda m: abs(m - v))
    return best if abs(best - v) <= tol else v


LIST_MARKER = re.compile(r"^\s*([•·▪◦‣∙●○■□–\-]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])\s*$")


def _merge_list_markers(blocks):
    """Une cada viñeta o número de lista que el PDF guarda como bloque aparte con el texto de su
    derecha en la misma línea (el bloque resultante lleva `marker`: el span de la viñeta).
    También divide los bloques cuyas líneas son «viñeta» + «texto» en un elemento por fila."""
    out = []
    for b in blocks:
        if b.get("type") != 0 or len(b["lines"]) < 2:
            out.append(b)
            continue
        rows = []                       # filas visuales (misma línea base)
        for ln in b["lines"]:
            base = ln["spans"][0]["origin"][1]
            if rows and abs(rows[-1][0] - base) < 3 and ln["dir"] == rows[-1][1][0]["dir"]:
                rows[-1][1].append(ln)
            else:
                rows.append([base, [ln]])
        items, cur = [], None
        for _base, lns in rows:
            lns.sort(key=lambda ln: ln["bbox"][0])
            first = "".join(s["text"] for s in lns[0]["spans"])
            if len(lns) > 1 and LIST_MARKER.match(first):
                sp = dict(lns[0]["spans"][0], text=first.strip(), bbox=tuple(lns[0]["bbox"]))
                cur = {"type": 0, "lines": list(lns[1:]), "marker": sp, "bbox": tuple(
                    pymupdf.Rect(lns[0]["bbox"]) | pymupdf.Rect(lns[-1]["bbox"]))}
                items.append(cur)
            elif cur is not None and lns[0]["bbox"][0] >= cur["lines"][0]["bbox"][0] - 2:
                cur["lines"].extend(lns)            # continuación del elemento
                cur["bbox"] = tuple(pymupdf.Rect(cur["bbox"]) | pymupdf.Rect(lns[-1]["bbox"]))
            else:
                cur = None
                if items and not items[-1].get("marker"):
                    items[-1]["lines"].extend(lns)
                    items[-1]["bbox"] = tuple(pymupdf.Rect(items[-1]["bbox"]) | _union(lns))
                else:
                    items.append({"type": 0, "lines": list(lns), "bbox": _union(lns)})
        out.extend(items if any(it.get("marker") for it in items) else [b])
    blocks = out
    text = [b for b in blocks if b.get("type") == 0]
    drop = set()
    for m in text:
        if len(m["lines"]) != 1 or id(m) in drop:
            continue
        spans = [s for s in m["lines"][0]["spans"] if s["text"].strip()]
        if not spans or not LIST_MARKER.match("".join(s["text"] for s in spans)):
            continue
        mr = pymupdf.Rect(m["bbox"])
        base = spans[0]["origin"][1]
        best = None
        for t in text:
            if t is m or id(t) in drop or t.get("marker"):
                continue
            tr = pymupdf.Rect(t["bbox"])
            tl = t["lines"][0]
            if 0 <= tr.x0 - mr.x1 < 60 and abs(tl["spans"][0]["origin"][1] - base) < 3 and \
                    (best is None or tr.x0 < pymupdf.Rect(best["bbox"]).x0):
                best = t
        if best is not None:
            marker = dict(spans[0], text="".join(s["text"] for s in spans), bbox=tuple(mr))
            best["marker"] = marker
            best["bbox"] = tuple(pymupdf.Rect(best["bbox"]) | mr)
            drop.add(id(m))
    return [b for b in blocks if id(b) not in drop]


BASELINE_RATIO = .8   # posición de la línea base dentro de una línea de interlineado exacto (Word/LibreOffice)


# ---------------------------------------------------------------------- Excel
CURRENCY = {"€": '#,##0.00 "€"', "$": '"$"#,##0.00', "£": '"£"#,##0.00', "USD": '#,##0.00 "USD"',
            "EUR": '#,##0.00 "EUR"'}
_NUM_RE = re.compile(r"^(?P<pre>[$£€]\s?)?(?P<sign>[-−+]?)\s?(?P<num>\d{1,3}(?:[.,\s  ]\d{3})*(?:[.,]\d+)?|"
                     r"\d+(?:[.,]\d+)?)\s?(?P<post>%|€|\$|£|EUR|USD)?$")


def cell_value(text):
    """Texto de una celda → (valor, formato numérico de Excel). Reconoce miles y decimales en
    notación española o inglesa, signo, moneda y porcentaje. Nunca crea fórmulas."""
    if text is None:
        return None, None
    s = _xml_safe(str(text)).strip()
    if not s:
        return None, None
    if s[0] in "=+@" and not _NUM_RE.match(s):
        return "'" + s if s[0] == "=" else s, None
    m = _NUM_RE.match(s)
    if not m:
        return s, None
    num = re.sub(r"[\s  ]", "", m["num"])
    if "," in num and "." in num:            # el último separador es el decimal
        dec = "," if num.rfind(",") > num.rfind(".") else "."
        num = num.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif num.count(",") == 1 and len(num.split(",")[1]) != 3:
        num = num.replace(",", ".")          # 0,50 → decimal
    elif num.count(".") == 1 and len(num.split(".")[1]) != 3:
        pass                                 # 2.75 → decimal
    else:
        num = num.replace(",", "").replace(".", "")    # 1.200 / 1,200 → miles
    try:
        v = float(num)
    except ValueError:
        return s, None
    if m["sign"] in ("-", "−"):
        v = -v
    unit = (m["post"] or m["pre"] or "").strip()
    if unit == "%":
        decimals = len(num.split(".")[1]) if "." in num else 0
        return v / 100, "0" + ("." + "0" * decimals if decimals else "") + "%"
    if unit in CURRENCY:
        return v, CURRENCY[unit]
    if v.is_integer() and "." not in num:
        return int(v), ("#,##0" if abs(v) >= 1000 and re.search(r"[.,\s]", m["num"]) else None)
    return v, None


def _page_grid(page, exclude=()):
    """Filas de texto de la página y columnas comunes a todas ellas (huecos verticales «ríos» que
    ninguna palabra atraviesa). Devuelve (bordes de columna, filas[(y, {col: texto}, rect)])."""
    words = [w for w in page.get_text("words")
             if not any(pymupdf.Rect(w[:4]).intersects(t) for t in exclude) and w[4].strip()]
    if not words:
        return [], []
    rows = []
    for w in sorted(words, key=lambda w: (round(w[3]), w[0])):
        if rows and abs(rows[-1][0] - w[3]) < 3:
            rows[-1][1].append(w)
        else:
            rows.append([w[3], [w]])
    # segmentos de cada fila: palabras separadas por menos de ~1,2 veces la altura
    segs = []
    for _y, ws in rows:
        ws.sort(key=lambda w: w[0])
        cur = [ws[0]]
        row_segs = []
        for w in ws[1:]:
            if w[0] - cur[-1][2] > (w[3] - w[1]) * .9:
                row_segs.append(cur)
                cur = []
            cur.append(w)
        row_segs.append(cur)
        segs.append(row_segs)
    # columnas: unión de los intervalos de segmentos de filas con varias celdas
    spans = sorted((s[0][0], s[-1][2]) for rs in segs if len(rs) > 1 for s in rs)
    cols = []
    for a, b in spans:
        if cols and a <= cols[-1][1] + 1:
            cols[-1][1] = max(cols[-1][1], b)
        else:
            cols.append([a, b])
    if not cols:
        cols = [[min(w[0] for w in words), max(w[2] for w in words)]]
    out = []
    for (y, ws), rs in zip(rows, segs):
        cells = {}
        for s in rs:
            cx = (s[0][0] + s[-1][2]) / 2
            k = min(range(len(cols)), key=lambda k: 0 if cols[k][0] <= cx <= cols[k][1] else
                    min(abs(cx - cols[k][0]), abs(cx - cols[k][1])))
            txt = " ".join(w[4] for w in s)
            cells[k] = (cells[k] + " " + txt) if k in cells else txt
        out.append((min(w[1] for w in ws), cells, pymupdf.Rect(min(w[0] for w in ws), min(w[1] for w in ws),
                                                               max(w[2] for w in ws), max(w[3] for w in ws))))
    # Columnas vecinas que nunca coinciden en una fila y están cerca son la misma columna lógica
    # (cabecera alineada a la izquierda sobre números alineados a la derecha).
    k = 0
    while k < len(cols) - 1:
        both = any(k in c and k + 1 in c for _y, c, _r in out)
        if not both and cols[k + 1][0] - cols[k][1] < 40:
            cols[k] = [cols[k][0], cols[k + 1][1]]
            del cols[k + 1]
            for _y, c, _r in out:
                moved = {}
                for j, t in c.items():
                    nj = j if j <= k else j - 1
                    moved[nj] = (moved[nj] + " " + t) if nj in moved else t
                c.clear()
                c.update(moved)
            continue
        k += 1
    return cols, out


def to_xlsx(doc, out, progress=None, pages=None):
    """PDF → Excel: una hoja por página; tablas detectadas y texto alineado en columnas comunes,
    números reales (miles/decimales, moneda, porcentaje) con su formato, cabeceras en negrita y
    anchos de columna según el PDF. No se generan fórmulas a partir del texto."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    pages = list(range(len(doc))) if pages is None else list(pages)
    wb = Workbook()
    wb.remove(wb.active)
    for i, pno in enumerate(pages):
        page = doc[pno]
        try:
            tables = [t for t in page.find_tables().tables if t.row_count > 1 and t.col_count > 1]
        except Exception:
            tables = []
        ws = wb.create_sheet(f"Página {pno + 1}"[:31])
        tboxes = [pymupdf.Rect(t.bbox) for t in tables]
        cols, lines = _page_grid(page, tboxes)
        widths = {}
        entries = [(y, "line", (cells, r)) for y, cells, r in lines] + [(t.bbox[1], "table", t) for t in tables]
        row = 0
        for _y, kind, obj in sorted(entries, key=lambda e: e[0]):
            if kind == "line":
                cells, r = obj
                row += 1
                bold = _cells_bold(page, [tuple(r)])
                for k, txt in cells.items():
                    v, fmt = cell_value(txt)
                    c = ws.cell(row=row, column=k + 1, value=v)
                    if fmt:
                        c.number_format = fmt
                    if bold:
                        c.font = Font(bold=True)
                    widths[k + 1] = max(widths.get(k + 1, 0), len(str(txt)) + 2)
                continue
            data = obj.extract()
            hdr_bold = _cells_bold(page, obj.rows[0].cells) if obj.rows else True
            for ri, r_ in enumerate(data):
                row += 1
                for ci, txt in enumerate(r_):
                    v, fmt = cell_value(txt)
                    c = ws.cell(row=row, column=ci + 1, value=v)
                    if fmt:
                        c.number_format = fmt
                    if ri == 0 and hdr_bold:
                        c.font = Font(bold=True)
                    widths[ci + 1] = max(widths.get(ci + 1, 0), len(str(txt or "")) + 2)
        for k, (a, b) in enumerate(cols, 1):      # ancho según el PDF (1 unidad ≈ 5,25 pt)
            widths[k] = max(widths.get(k, 0), (b - a) / 5.25 + 2)
        for k, wdt in widths.items():
            ws.column_dimensions[get_column_letter(k)].width = round(min(max(wdt, 6), 80), 1)
        _progress(progress, i + 1, len(pages))
    wb.save(out)
    return out


def to_xlsx_lines(doc, out, progress=None, pages=None):
    """PDF → Excel simple (una fila por línea; columnas por huecos de cada línea). Ver `to_xlsx`."""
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
                            "--convert-to", "pdf", "--outdir", tmp, str(Path(src).resolve())], check=True, timeout=300,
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
