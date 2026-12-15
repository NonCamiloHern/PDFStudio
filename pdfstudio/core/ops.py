"""Operaciones sobre páginas y anotaciones. Funciones puras sobre PyMuPDF,
sin Qt, para poder probarlas sin interfaz. Deben ejecutarse dentro de
Document.edit() (journal) salvo que se indique lo contrario."""
from __future__ import annotations

import io
import re

import pymupdf

from . import compat  # noqa: F401

Rect, Point = pymupdf.Rect, pymupdf.Point

TEXT_MARKUP = {"highlight": "add_highlight_annot", "underline": "add_underline_annot",
               "strike": "add_strikeout_annot", "squiggly": "add_squiggly_annot"}

STAMPS = ["Aprobado", "Tal cual", "Confidencial", "Departamental", "Borrador", "Experimental",
          "Caducado", "Final", "Para comentarios", "Para divulgación pública", "No aprobado",
          "No para divulgación", "Vendido", "Alto secreto"]

# Tipos de anotación cuyo aspecto (AP) no debe regenerarse con update()
_KEEP_AP = {pymupdf.PDF_ANNOT_STAMP, pymupdf.PDF_ANNOT_FILE_ATTACHMENT, pymupdf.PDF_ANNOT_SOUND}
_VERTEX = {pymupdf.PDF_ANNOT_INK, pymupdf.PDF_ANNOT_LINE, pymupdf.PDF_ANNOT_POLYGON, pymupdf.PDF_ANNOT_POLY_LINE}
_MARKUP = {pymupdf.PDF_ANNOT_HIGHLIGHT, pymupdf.PDF_ANNOT_UNDERLINE, pymupdf.PDF_ANNOT_STRIKE_OUT,
           pymupdf.PDF_ANNOT_SQUIGGLY}


# ------------------------------------------------------------------ utilidades
def int_to_rgb(c: int):
    return ((c >> 16 & 255) / 255, (c >> 8 & 255) / 255, (c & 255) / 255)


def line_rects(words):
    """Agrupa palabras (x0,y0,x1,y1,...) por línea y devuelve un rectángulo por línea."""
    out = []
    for w in sorted(words, key=lambda w: (w[5], w[6], w[0]) if len(w) > 6 else (round(w[1]), w[0])):
        r = Rect(w[:4])
        if out and abs(out[-1].y0 - r.y0) < r.height * .5 and abs(out[-1].y1 - r.y1) < r.height * .5 \
                and r.x0 - out[-1].x1 < r.height * 2.5:
            out[-1] |= r
        else:
            out.append(r)
    return out


def _pdf_rect(page, r):
    """Rect de PyMuPDF (origen arriba-izquierda, sin rotar) -> array PDF."""
    pr = Rect(r) * ~page.transformation_matrix
    pr.normalize()
    return f"[{pr.x0:g} {pr.y0:g} {pr.x1:g} {pr.y1:g}]"


def _style(annot, stroke=None, fill=None, width=None, opacity=None):
    if stroke is not None or fill is not None:
        annot.set_colors(stroke=stroke, fill=fill)
    if width is not None:
        annot.set_border(width=width)
    if opacity is not None:
        annot.set_opacity(opacity)


# ----------------------------------------------------------------- anotaciones
def add_text_markup(page, kind, rects, color, opacity=1.0):
    if not rects:
        return None
    annot = getattr(page, TEXT_MARKUP[kind])([Rect(r).quad for r in rects])
    _style(annot, stroke=color, opacity=opacity)
    annot.update()
    return annot


def add_shape(page, kind, a, b, color, fill=None, width=1.5, opacity=1.0):
    a, b = Point(a), Point(b)
    r = Rect(a, b)
    r.normalize()
    if kind in ("line", "arrow"):
        if abs(a - b) < 1:
            return None
        annot = page.add_line_annot(a, b)
        if kind == "arrow":
            annot.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_OPEN_ARROW)
    else:
        if r.width < 2 or r.height < 2:
            return None
        annot = page.add_circle_annot(r) if kind == "oval" else page.add_rect_annot(r)
    if kind == "area":
        _style(annot, stroke=color, fill=color, width=0, opacity=min(opacity, .35))
    else:
        _style(annot, stroke=color, fill=fill, width=width, opacity=opacity)
    annot.update()
    return annot


def add_ink(page, paths, color, width=2.0, opacity=1.0):
    paths = [[tuple(Point(p)) for p in path] for path in paths if len(path) > 1]
    if not paths:
        return None
    annot = page.add_ink_annot(paths)
    _style(annot, stroke=color, width=width, opacity=opacity)
    annot.update()
    return annot


def add_note(page, pt, text, color=(1, .8, 0), icon="Comment"):
    annot = page.add_text_annot(Point(pt), text, icon=icon)
    annot.set_colors(stroke=color)
    annot.update()
    return annot


def add_freetext(page, rect, text, fontsize=12, color=(0, 0, 0), fontname="helv", fill=None,
                 align=0, border_color=None):
    rect = Rect(rect)
    annot = page.add_freetext_annot(rect, text, fontsize=fontsize, fontname=fontname,
                                    text_color=color, fill_color=fill, align=align,
                                    border_color=border_color, border_width=0 if border_color is None else 1)
    annot.update()
    return annot


def freetext_fit_rect(text, pt, fontsize=12, fontname="helv", max_width=400):
    """Rectángulo que contiene el texto de una FreeText insertada en pt."""
    font = pymupdf.Font(fontname)
    lines = text.split("\n") or [""]
    w = max(font.text_length(line, fontsize) for line in lines) + fontsize
    w = min(max(w, fontsize * 3), max_width)
    # Ajustar el número de líneas si el ancho limita.
    n = 0
    for line in lines:
        n += max(1, int(font.text_length(line, fontsize) // max(w - fontsize, 1)) + 1)
    h = n * fontsize * 1.25 + fontsize * .6
    return Rect(pt.x, pt.y, pt.x + w, pt.y + h)


def add_stamp(page, rect, stamp=0):
    """stamp: índice de sello predefinido o bytes/archivo de imagen (firmas)."""
    annot = page.add_stamp_annot(Rect(rect), stamp=stamp)
    return annot


def find_annot(page, xref):
    for a in page.annots():
        if a.xref == xref:
            return a
    return None


def annot_at(page, pt, tolerance=3):
    """Anotación bajo el punto (sin rotar). Devuelve la de mayor orden (encima)."""
    hit = None
    pt = Point(pt)
    for a in page.annots():
        if a.type[0] in (pymupdf.PDF_ANNOT_POPUP, pymupdf.PDF_ANNOT_WIDGET):
            continue
        r = Rect(a.rect)
        r.x0 -= tolerance; r.y0 -= tolerance; r.x1 += tolerance; r.y1 += tolerance
        if pt in r:
            hit = a
    return hit


def annot_props(annot):
    colors = annot.colors or {}
    border = annot.border or {}
    return {"xref": annot.xref, "type": annot.type[1], "type_id": annot.type[0], "rect": Rect(annot.rect),
            "stroke": colors.get("stroke"), "fill": colors.get("fill"), "width": border.get("width", 1) or 1,
            "opacity": annot.opacity if annot.opacity is not None and annot.opacity >= 0 else 1.0,
            "content": annot.info.get("content", ""), "hidden": bool(annot.flags & pymupdf.PDF_ANNOT_IS_HIDDEN),
            "author": annot.info.get("title", "")}


def set_annot_props(page, xref, stroke=None, fill=None, width=None, opacity=None, content=None, fontsize=None):
    a = find_annot(page, xref)
    if a is None:
        return
    t = a.type[0]
    if content is not None:
        a.set_info(content=content)
    if t in _KEEP_AP:
        if opacity is not None:
            page.parent.xref_set_key(a.xref, "CA", f"{opacity:g}")
        return
    if t == pymupdf.PDF_ANNOT_FREE_TEXT:
        if stroke is not None or fontsize is not None:
            da = page.parent.xref_get_key(a.xref, "DA")[1]
            size = fontsize or float((re.findall(r"([\d.]+)\s+Tf", da) or [12])[0])
            col = stroke or (0, 0, 0)
            a.update(fontsize=size, text_color=col)
        if fill is not None:
            a.update(fill_color=fill)
        if opacity is not None:
            a.set_opacity(opacity)
            a.update()
        return
    if t == pymupdf.PDF_ANNOT_TEXT:
        if stroke is not None:
            a.set_colors(stroke=stroke)
        if opacity is not None:
            a.set_opacity(opacity)
        a.update()
        return
    _style(a, stroke=stroke, fill=fill if t not in _MARKUP else None,
           width=width if t not in _MARKUP else None, opacity=opacity)
    a.update()


def set_annot_hidden(page, xref, hidden=True):
    a = find_annot(page, xref)
    if a is None:
        return
    flags = a.flags | pymupdf.PDF_ANNOT_IS_HIDDEN if hidden else a.flags & ~pymupdf.PDF_ANNOT_IS_HIDDEN
    # Escribir la clave directamente evita regenerar el aspecto (sellos/firmas).
    page.parent.xref_set_key(a.xref, "F", str(int(flags)))


def delete_annot(page, xref):
    a = find_annot(page, xref)
    if a is not None:
        page.delete_annot(a)


def transform_annot(page, xref, new_rect):
    """Mueve/redimensiona una anotación conservando su aspecto y propiedades."""
    a = find_annot(page, xref)
    if a is None:
        return None
    new_rect = Rect(new_rect)
    new_rect.normalize()
    old = Rect(a.rect)
    t = a.type[0]
    if t in _VERTEX:
        if old.width < 1e-3 or old.height < 1e-3:
            sx = sy = 1
        else:
            sx, sy = new_rect.width / old.width, new_rect.height / old.height
        m = pymupdf.Matrix(1, 0, 0, 1, -old.x0, -old.y0) * pymupdf.Matrix(sx if old.width > 1e-3 else 1, 0, 0,
                                                                          sy if old.height > 1e-3 else 1, 0, 0) \
            * pymupdf.Matrix(1, 0, 0, 1, new_rect.x0, new_rect.y0)
        return _recreate_vertices(page, a, m)
    if t in _KEEP_AP or t in _MARKUP:
        # Ajustar /Rect: el aspecto se escala al nuevo rectángulo.
        page.parent.xref_set_key(a.xref, "Rect", _pdf_rect(page, new_rect))
        if t in _MARKUP:
            # Desplazar también los QuadPoints para que la selección coincida.
            dx, dy = new_rect.x0 - old.x0, new_rect.y0 - old.y0
            verts = a.vertices or []
            if verts:
                pts = [Point(v) + (dx, dy) for v in verts]
                tm = ~page.transformation_matrix
                arr = " ".join(f"{(p * tm).x:g} {(p * tm).y:g}" for p in pts)
                page.parent.xref_set_key(a.xref, "QuadPoints", f"[{arr}]")
        return a.xref
    if t == pymupdf.PDF_ANNOT_TEXT:
        new_rect = Rect(new_rect.x0, new_rect.y0, new_rect.x0 + old.width, new_rect.y0 + old.height)
    a.set_rect(new_rect)
    a.update()
    return a.xref


def _recreate_vertices(page, a, m):
    t = a.type[0]
    p = annot_props(a)
    info = a.info
    verts = a.vertices
    line_ends = a.line_ends
    if t == pymupdf.PDF_ANNOT_INK:
        paths = [[tuple(Point(v) * m) for v in path] for path in verts]
        page.delete_annot(a)
        n = page.add_ink_annot(paths)
    elif t == pymupdf.PDF_ANNOT_LINE:
        pts = [Point(v) * m for v in verts]
        page.delete_annot(a)
        n = page.add_line_annot(pts[0], pts[1])
        if line_ends:
            n.set_line_ends(*line_ends)
    else:
        pts = [Point(v) * m for v in verts]
        page.delete_annot(a)
        n = page.add_polygon_annot(pts) if t == pymupdf.PDF_ANNOT_POLYGON else page.add_polyline_annot(pts)
    _style(n, stroke=p["stroke"], fill=p["fill"], width=p["width"], opacity=p["opacity"])
    n.set_info(info)
    n.update()
    return n.xref


def annotations(doc):
    """Itera (página, props) de todas las anotaciones (excepto popups/widgets)."""
    for pno in range(len(doc)):
        page = doc[pno]
        for a in page.annots():
            if a.type[0] in (pymupdf.PDF_ANNOT_POPUP, pymupdf.PDF_ANNOT_WIDGET):
                continue
            yield pno, annot_props(a)


def flatten_annotations(doc, pages=None):
    """Integra las anotaciones en el contenido (no deshacible fuera de journal)."""
    doc.bake(annots=True, widgets=False)


# ----------------------------------------------------------- imágenes/objetos
def content_images(page):
    """Imágenes del contenido (no de anotaciones): [(bbox, xref)]."""
    blocks = [Rect(b["bbox"]) for b in page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]
              if b.get("type") == 1]
    out = []
    for info in page.get_image_info(xrefs=True):
        r = Rect(info["bbox"])
        if any(abs(r.x0 - b.x0) < 1 and abs(r.y0 - b.y0) < 1 and abs(r.x1 - b.x1) < 1 and abs(r.y1 - b.y1) < 1
               for b in blocks):
            out.append((r, info.get("xref", 0)))
    return out


def image_at(page, pt):
    pt = Point(pt)
    hit = None
    for r, xref in content_images(page):
        if pt in r:
            hit = (r, xref)
    return hit


def insert_image(page, rect, filename=None, stream=None, keep_proportion=True):
    return page.insert_image(Rect(rect), filename=filename, stream=stream, keep_proportion=keep_proportion)


def _image_bytes(doc, xref):
    """Bytes PNG/JPEG de una imagen con su máscara aplicada."""
    pix = pymupdf.Pixmap(doc, xref)
    info = doc.extract_image(xref)
    smask = info.get("smask") or 0
    if smask:
        mask = pymupdf.Pixmap(doc, smask)
        try:
            pix = pymupdf.Pixmap(pix, mask)
        except Exception:
            pass
    if pix.colorspace and pix.colorspace.n > 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    if not smask and info.get("ext") in ("jpeg", "jpg") and not info.get("cs-name", "").startswith("DeviceCMYK"):
        return info["image"]
    return pix.tobytes("png")


def _content_image_infos(page, xref):
    boxes = [r for r, x in content_images(page) if x == xref]
    out = []
    for info in page.get_image_info(xrefs=True):
        if info.get("xref") != xref:
            continue
        r = Rect(info["bbox"])
        if any(abs(r.x0 - b.x0) < 1 and abs(r.y0 - b.y0) < 1 and abs(r.x1 - b.x1) < 1 and abs(r.y1 - b.y1) < 1
               for b in boxes):
            out.append(info)
    return out


def _rewrite_image_do(page, xref, old_rect, new_rect=None):
    """Edita el operador Do de la imagen en el flujo de contenido: la mueve
    (insertando una matriz cm) o la elimina. Conserva el objeto imagen original
    sin recodificar. Devuelve False si no es posible (imagen dentro de un
    XObject de formulario, imagen en línea...)."""
    doc = page.parent
    names = [i[7] for i in page.get_images(full=True) if i[0] == xref and i[9] == 0]
    if len(names) != 1:
        return False
    name = names[0]
    infos = _content_image_infos(page, xref)
    old_rect = Rect(old_rect)
    k = next((i for i, info in enumerate(infos) if abs(Rect(info["bbox"]).x0 - old_rect.x0) < 1
              and abs(Rect(info["bbox"]).y0 - old_rect.y0) < 1), None)
    if k is None:
        return False
    page.clean_contents(sanitize=False)
    conts = page.get_contents()
    if len(conts) != 1:
        return False
    data = doc.xref_stream(conts[0])
    pat = re.compile(rb"/" + re.escape(name.encode()) + rb"\s+Do\b")
    matches = list(pat.finditer(data))
    if len(matches) != len(infos):
        return False
    m = matches[k]
    if new_rect is None:
        rep = b""
    else:
        new_rect = Rect(new_rect)
        t_mu = pymupdf.Matrix(infos[k]["transform"])
        sx = new_rect.width / max(old_rect.width, 1e-6)
        sy = new_rect.height / max(old_rect.height, 1e-6)
        s_mu = pymupdf.Matrix(1, 0, 0, 1, -old_rect.x0, -old_rect.y0) * pymupdf.Matrix(sx, 0, 0, sy, 0, 0) \
            * pymupdf.Matrix(1, 0, 0, 1, new_rect.x0, new_rect.y0)
        # PyMuPDF expresa "transform" con el cuadrado unidad invertido en y:
        # T_mu = F * T_pdf * tm, con F = espejo vertical del cuadrado unidad.
        flip = pymupdf.Matrix(1, 0, 0, -1, 0, 1)
        itm = ~page.transformation_matrix
        t_pdf = flip * t_mu * itm
        n_pdf = flip * t_mu * s_mu * itm
        mm = n_pdf * ~t_pdf
        rep = (f"q {mm.a:.6f} {mm.b:.6f} {mm.c:.6f} {mm.d:.6f} {mm.e:.4f} {mm.f:.4f} cm /{name} Do Q").encode()
    doc.update_stream(conts[0], data[:m.start()] + rep + data[m.end():])
    if new_rect is None and len(matches) == 1 and _own_resources(page):
        # sin más usos en la página: quitar el recurso para que «guardar» no conserve los datos
        try:
            doc.xref_set_key(page.xref, f"Resources/XObject/{name}", "null")
        except Exception:
            pass
    return True


def _own_resources(page):
    """True si el diccionario de recursos (y su /XObject) solo lo usa esta página."""
    doc = page.parent
    res = doc.xref_get_key(page.xref, "Resources")
    if res[0] == "null" or doc.xref_get_key(page.xref, "Resources/XObject")[0] == "xref":
        return False
    if res[0] == "xref":
        return not any(doc.xref_get_key(doc.page_xref(i), "Resources") == res
                       for i in range(len(doc)) if i != page.number)
    return True


def _redact_image_area(page, rect):
    page.add_redact_annot(Rect(rect))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE, text=pymupdf.PDF_REDACT_TEXT_NONE)


def move_image(page, old_rect, xref, new_rect):
    """Mueve o redimensiona una imagen del contenido."""
    if _rewrite_image_do(page, xref, old_rect, new_rect):
        return
    data = _image_bytes(page.parent, xref)
    _redact_image_area(page, old_rect)
    page.insert_image(Rect(new_rect), stream=data, keep_proportion=False)


def delete_image(page, old_rect, xref):
    if not _rewrite_image_do(page, xref, old_rect, None):
        _redact_image_area(page, old_rect)


def image_info(page, rect, xref):
    """Datos de una imagen del contenido: píxeles, espacio de color, formato, ppp efectivos."""
    doc = page.parent
    rect = Rect(rect)
    info = doc.extract_image(xref) or {}
    w, h = info.get("width", 0), info.get("height", 0)
    return {"xref": xref, "width": w, "height": h, "ext": info.get("ext", "?"),
            "colorspace": info.get("cs-name") or {1: "Gris", 3: "RGB", 4: "CMYK"}.get(info.get("colorspace"), "?"),
            "bpc": info.get("bpc", 8), "bytes": len(info.get("image", b"")), "mask": bool(info.get("smask")),
            "dpi": (round(w / max(rect.width / 72, 1e-6)), round(h / max(rect.height / 72, 1e-6))),
            "rect": rect, "uses": sum(1 for p in doc for i in p.get_images(full=True) if i[0] == xref)}


def replace_image(page, old_rect, xref, stream=None, filename=None, keep_proportion=True, target=None):
    """Sustituye una imagen del contenido por otra (archivo o bytes) en su misma posición
    (o en `target`). Con keep_proportion la nueva se centra dentro del rectángulo.
    Devuelve (rect, xref) de la nueva imagen."""
    old_rect = Rect(old_rect)
    if filename is not None:
        with open(filename, "rb") as f:
            stream = f.read()
    box = Rect(target) if target is not None else old_rect
    delete_image(page, old_rect, xref)
    new_xref = page.insert_image(box, stream=stream, keep_proportion=keep_proportion)
    r = next((Rect(i["bbox"]) for i in page.get_image_info(xrefs=True) if i.get("xref") == new_xref), box)
    return r, new_xref


IMAGE_EDITS = {"rotate-left": "Girar a la izquierda", "rotate-right": "Girar a la derecha",
               "flip-h": "Voltear horizontal", "flip-v": "Voltear vertical", "gray": "Escala de grises",
               "brightness": "Brillo", "contrast": "Contraste", "invert": "Invertir colores"}


def edit_image(page, old_rect, xref, op, amount=1.0):
    """Edita una imagen del contenido (girar, voltear, grises, brillo, contraste, invertir) y la
    sustituye en su posición; al girar 90° se intercambian ancho y alto alrededor del centro.
    Devuelve (rect, xref) de la imagen resultante."""
    from PIL import Image, ImageEnhance, ImageOps
    doc = page.parent
    data = _image_bytes(doc, xref)
    src_ext = (doc.extract_image(xref) or {}).get("ext")
    im = Image.open(io.BytesIO(data))
    im.load()
    alpha = im.mode in ("RGBA", "LA") or "transparency" in im.info
    if op == "rotate-left":
        im = im.transpose(Image.Transpose.ROTATE_90)
    elif op == "rotate-right":
        im = im.transpose(Image.Transpose.ROTATE_270)
    elif op == "flip-h":
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    elif op == "flip-v":
        im = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    elif op == "gray":
        im = im.convert("LA" if alpha else "L")
        im.info.pop("icc_profile", None)   # el perfil RGB no vale para gris
    elif op in ("brightness", "contrast"):
        base = im.convert("RGBA" if alpha else "RGB")
        rgb = base.convert("RGB")
        rgb = (ImageEnhance.Brightness if op == "brightness" else ImageEnhance.Contrast)(rgb).enhance(float(amount))
        if alpha:
            rgb.putalpha(base.getchannel("A"))
        im = rgb
    elif op == "invert":
        base = im.convert("RGBA" if alpha else "RGB")
        inv = ImageOps.invert(base.convert("RGB"))
        if alpha:
            inv.putalpha(base.getchannel("A"))
        im = inv
    else:
        raise ValueError(op)
    out = io.BytesIO()
    if src_ext in ("jpeg", "jpg") and not alpha and im.mode in ("RGB", "L"):
        im.save(out, "JPEG", quality=92)
    else:
        im.save(out, "PNG", optimize=True)
    old_rect = Rect(old_rect)
    target = old_rect
    if op in ("rotate-left", "rotate-right"):
        c = (old_rect.tl + old_rect.br) * .5
        w, h = old_rect.height, old_rect.width
        target = Rect(c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2)
    return replace_image(page, old_rect, xref, stream=out.getvalue(), keep_proportion=False, target=target)


# ----------------------------------------------------------------- enlaces
def add_link(page, rect, uri=None, page_target=None):
    link = {"from": Rect(rect)}
    if uri:
        link.update(kind=pymupdf.LINK_URI, uri=uri)
    else:
        link.update(kind=pymupdf.LINK_GOTO, page=int(page_target), to=Point(0, 0))
    page.insert_link(link)


def link_at(page, pt):
    for link in page.get_links():
        if Point(pt) in Rect(link["from"]):
            return link
    return None


# ------------------------------------------------- texto de página (sellos)
def _page_numbers(doc, spec):
    """'1-3,5' -> [0,1,2,4]; vacío = todas."""
    n = len(doc)
    if not spec or not str(spec).strip():
        return list(range(n))
    out = []
    for part in str(spec).replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a = int(a) if a else 1
            b = int(b) if b else n
            out.extend(range(max(a, 1) - 1, min(b, n)))
        else:
            k = int(part)
            if 1 <= k <= n:
                out.append(k - 1)
    return sorted(set(out))


parse_ranges = _page_numbers


def add_page_text(doc, kind, text="", pages=None, fontsize=10, color=(.35, .35, .35), opacity=1.0,
                  position="center", margin=28, rotate=45, fontname="helv", start=1):
    """kind: 'header' | 'footer' | 'number' | 'watermark'.

    En text pueden usarse {n} (página) y {total}. Devuelve páginas modificadas."""
    pages = parse_ranges(doc, pages)
    total = len(doc)
    font = pymupdf.Font(fontname)
    for i, pno in enumerate(pages):
        page = doc[pno]
        r = page.rect  # rectángulo visible (rotado)
        t = text or ("{n}" if kind == "number" else "")
        t = t.replace("{n}", str(start + i if kind == "number" else pno + 1)).replace("{total}", str(total))
        if not t:
            continue
        tw = pymupdf.TextWriter(page.rect, opacity=opacity, color=color)
        if kind == "watermark":
            size = fontsize
            width = font.text_length(t, size)
            c = Point(r.width / 2, r.height / 2)
            tw.append(Point(c.x - width / 2, c.y + size / 3), t, font=font, fontsize=size)
            morph = (c, pymupdf.Matrix(-rotate))
        else:
            width = font.text_length(t, fontsize)
            y = margin + fontsize if kind == "header" else r.height - margin
            x = {"left": margin, "right": r.width - margin - width}.get(position, (r.width - width) / 2)
            tw.append(Point(x, y), t, font=font, fontsize=fontsize)
            morph = None
        # TextWriter usa coordenadas sin rotar: compensar la rotación de la página.
        tw.write_text(page, morph=morph, matrix=page.derotation_matrix if page.rotation else None, overlay=True)
    return pages


def add_image_watermark(doc, filename, pages=None, opacity=.25, scale=.5):
    pages = parse_ranges(doc, pages)
    with open(filename, "rb") as f:
        data = f.read()
    # Aplicar opacidad pre-multiplicando un canal alfa.
    pix = pymupdf.Pixmap(data)
    if not pix.alpha:
        pix = pymupdf.Pixmap(pix, 1)
    alpha = bytearray(pix.samples_mv[pix.n - 1::pix.n])
    alpha = bytes(int(a * opacity) for a in alpha)
    pix.set_alpha(alpha)
    png = pix.tobytes("png")
    for pno in pages:
        page = doc[pno]
        r = page.rect
        w, h = r.width * scale, r.width * scale * pix.height / max(pix.width, 1)
        box = Rect((r.width - w) / 2, (r.height - h) / 2, (r.width + w) / 2, (r.height + h) / 2) * page.derotation_matrix
        page.insert_image(box, stream=png, overlay=True)
    return pages


# ----------------------------------------------------------------- redacción
def mark_redaction(page, rect, fill=(0, 0, 0)):
    a = page.add_redact_annot(Rect(rect), fill=fill)
    return a


def apply_redactions(doc, pages=None):
    """Aplica redacciones marcadas eliminando texto, imágenes (píxeles) y vectores."""
    touched = []
    for pno in range(len(doc)) if pages is None else pages:
        page = doc[pno]
        if any(a.type[0] == pymupdf.PDF_ANNOT_REDACT for a in page.annots()):
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                                  graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                                  text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            touched.append(pno)
    return touched


def has_redactions(doc):
    return any(a.type[0] == pymupdf.PDF_ANNOT_REDACT for p in doc for a in p.annots())


# ------------------------------------------------------------------- páginas
def rotate_pages(doc, pages, delta):
    for p in pages:
        page = doc[p]
        page.set_rotation((page.rotation + delta) % 360)


def delete_pages(doc, pages):
    pages = sorted(set(pages))
    if len(pages) >= len(doc):
        raise ValueError("No se pueden eliminar todas las páginas")
    doc.delete_pages(pages)


def duplicate_pages(doc, pages):
    """Duplica cada página justo después de sí misma."""
    for p in sorted(set(pages), reverse=True):
        doc.fullcopy_page(p, p + 1)


def insert_blank(doc, at, like=None):
    ref = doc[like if like is not None else max(0, min(at - 1, len(doc) - 1))].rect
    return compat.new_page(doc, at, ref.width, ref.height)


def reorder(doc, order):
    """order: lista con la nueva secuencia de índices de página."""
    if sorted(order) != list(range(len(doc))):
        raise ValueError("Orden inválido")
    if order != list(range(len(doc))):
        doc.select(order)


def crop_pages(doc, pages, rect=None, margins=None):
    """rect: área visible a conservar en coordenadas sin rotar de la página actual.
    margins: (izq, arriba, der, abajo) en puntos."""
    for p in pages:
        page = doc[p]
        cb = Rect(page.cropbox)
        if rect is not None:
            r = Rect(rect) & Rect(0, 0, cb.width, cb.height)
            new = Rect(cb.x0 + r.x0, cb.y0 + r.y0, cb.x0 + r.x1, cb.y0 + r.y1)
        else:
            l, t, rr, b = margins
            new = Rect(cb.x0 + l, cb.y0 + t, cb.x1 - rr, cb.y1 - b)
        if new.width < 10 or new.height < 10:
            raise ValueError("Área de recorte demasiado pequeña")
        page.set_cropbox(new)


def extract_pages(doc, pages, path):
    """Guarda las páginas indicadas en un PDF nuevo (no modifica doc)."""
    with pymupdf.open() as out:
        for p in pages:
            out.insert_pdf(doc, from_page=p, to_page=p)
        out.save(path, garbage=3, deflate=True)


def split_document(doc, path_pattern, every=None, ranges=None):
    """Divide en archivos. path_pattern con {n}. every=N páginas o ranges=['1-3','4-9']."""
    groups = []
    if ranges:
        groups = [parse_ranges(doc, r) for r in ranges]
    else:
        every = max(1, int(every or 1))
        groups = [list(range(i, min(i + every, len(doc)))) for i in range(0, len(doc), every)]
    out = []
    for i, g in enumerate(groups, 1):
        if not g:
            continue
        target = path_pattern.format(n=i)
        extract_pages(doc, g, target)
        out.append(target)
    return out


def merge_files(paths, out_path=None):
    """Une PDFs/imágenes en un documento nuevo. Devuelve pymupdf.Document o guarda."""
    out = pymupdf.open()
    for p in paths:
        with pymupdf.open(p) as src:
            if not src.is_pdf:
                with pymupdf.open("pdf", src.convert_to_pdf()) as pdf:
                    out.insert_pdf(pdf)
            else:
                out.insert_pdf(src)
    if out_path:
        out.save(out_path, garbage=3, deflate=True)
        out.close()
        return out_path
    return out


# -------------------------------------------------------------- formularios
FIELD_TYPES = {"text": pymupdf.PDF_WIDGET_TYPE_TEXT, "check": pymupdf.PDF_WIDGET_TYPE_CHECKBOX,
               "combo": pymupdf.PDF_WIDGET_TYPE_COMBOBOX, "list": pymupdf.PDF_WIDGET_TYPE_LISTBOX,
               "radio": pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON, "sign": pymupdf.PDF_WIDGET_TYPE_SIGNATURE}


def unique_field_name(doc, base):
    names = {w.field_name for p in doc for w in (p.widgets() or [])}
    i = 1
    while f"{base}_{i}" in names:
        i += 1
    return f"{base}_{i}"


def add_field(page, kind, rect, name=None, choices=None, value=None):
    w = pymupdf.Widget()
    w.field_type = FIELD_TYPES[kind]
    w.field_name = name or unique_field_name(page.parent, {"text": "Texto", "check": "Casilla", "combo": "Lista",
                                                           "list": "ListaVisible", "radio": "Opcion",
                                                           "sign": "Firma"}[kind])
    w.rect = Rect(rect)
    w.text_fontsize = 0
    w.border_color = (.45, .5, .6)
    w.border_width = .8
    w.fill_color = (.93, .95, 1)
    if kind in ("combo", "list"):
        w.choice_values = list(choices or ["Opción 1", "Opción 2"])
        w.field_value = w.choice_values[0]
    if kind == "radio":
        w.field_value = False
    if kind == "check":
        w.field_value = False
    if value is not None:
        w.field_value = value
    page.add_widget(w)
    return w.field_name


def widget_at(page, pt):
    for w in page.widgets() or []:
        if Point(pt) in Rect(w.rect):
            return w
    return None


def set_field_value(page, xref, value):
    for w in page.widgets() or []:
        if w.xref == xref:
            if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
                w.field_value = w.on_state() if value else "Off"
            else:
                w.field_value = value
            w.update()
            return True
    return False


def field_props(page, xref):
    for w in page.widgets() or []:
        if w.xref == xref:
            return {"xref": xref, "name": w.field_name or "", "type": w.field_type_string, "type_id": w.field_type,
                    "value": w.field_value, "tooltip": w.field_label or "", "rect": Rect(w.rect),
                    "required": bool(w.field_flags & pymupdf.PDF_FIELD_IS_REQUIRED),
                    "readonly": bool(w.field_flags & pymupdf.PDF_FIELD_IS_READ_ONLY),
                    "choices": list(w.choice_values or [])}
    return None


def set_field_props(page, xref, name=None, tooltip=None, required=None, readonly=None, choices=None, rect=None):
    """Propiedades de un campo: nombre, información sobre herramientas, obligatorio, solo lectura,
    opciones (desplegable/lista) y rectángulo."""
    for w in page.widgets() or []:
        if w.xref != xref:
            continue
        if name is not None and name.strip():
            w.field_name = name.strip()
        if tooltip is not None:
            w.field_label = tooltip
        flags = w.field_flags or 0
        for on, bit in ((required, pymupdf.PDF_FIELD_IS_REQUIRED), (readonly, pymupdf.PDF_FIELD_IS_READ_ONLY)):
            if on is not None:
                flags = (flags | bit) if on else (flags & ~bit)
        w.field_flags = flags
        if choices is not None and w.field_type in (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX):
            w.choice_values = list(choices)
            if w.field_value not in choices:
                w.field_value = choices[0] if choices else ""
        if rect is not None:
            w.rect = Rect(rect)
        w.update()
        return True
    return False


def delete_field(page, xref):
    for w in page.widgets() or []:
        if w.xref == xref:
            page.delete_widget(w)
            return True
    return False


def form_fields(doc):
    out = []
    for pno in range(len(doc)):
        for w in doc[pno].widgets() or []:
            out.append({"page": pno, "xref": w.xref, "name": w.field_name, "type": w.field_type_string,
                        "value": w.field_value, "rect": Rect(w.rect)})
    return out


# --------------------------------------------------------------------- OCR
def ocr_words(page, language="spa+eng", dpi=200, clip=None):
    """Reconoce texto de una página (o de la región `clip`, en coordenadas sin rotar de
    una página sin rotación) y devuelve [(x0,y0,x1,y1,word)] en coordenadas de la página."""
    if clip is None:
        tp = page.get_textpage_ocr(language=language, dpi=dpi, full=True)
        return [tuple(w[:5]) for w in page.get_text("words", textpage=tp)]
    clip = Rect(clip) & page.rect
    if clip.is_empty or clip.width < 4 or clip.height < 4:
        return []
    pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
    with pymupdf.open("pdf", pix.pdfocr_tobytes(language=language)) as od:
        op = od[0]
        sx, sy = clip.width / op.rect.width, clip.height / op.rect.height
        return [(clip.x0 + w[0] * sx, clip.y0 + w[1] * sy, clip.x0 + w[2] * sx, clip.y0 + w[3] * sy, w[4])
                for w in op.get_text("words")]


OCR_LANG_NAMES = {"spa": "Español", "eng": "Inglés", "fra": "Francés", "deu": "Alemán", "ita": "Italiano",
                  "por": "Portugués", "cat": "Catalán", "glg": "Gallego", "eus": "Euskera", "nld": "Neerlandés",
                  "rus": "Ruso", "ell": "Griego", "lat": "Latín", "chi_sim": "Chino simplificado",
                  "jpn": "Japonés", "ara": "Árabe"}


def ocr_languages():
    """Idiomas instalados de tesseract (sin «osd»), o [] si no está instalado. Sin el programa
    (p. ej. en Flatpak) se usan los datos de TESSDATA_PREFIX: MuPDF lleva el motor integrado."""
    import os
    import shutil
    import subprocess
    exe = shutil.which("tesseract")
    if not exe:
        td = os.environ.get("TESSDATA_PREFIX")
        if td and os.path.isdir(td):
            return sorted(f[:-12] for f in os.listdir(td)
                          if f.endswith(".traineddata") and f[:-12] not in ("osd", "equ"))
        return []
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return []
    return [l.strip() for l in out.splitlines()[1:] if l.strip() and l.strip() not in ("osd", "equ")]


def words_text(words):
    """Texto de palabras OCR en orden de lectura (líneas por altura)."""
    lines = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        h = w[3] - w[1]
        if lines and abs((w[1] + w[3]) / 2 - lines[-1][0]) < h * .5:
            lines[-1][1].append(w)
        else:
            lines.append([(w[1] + w[3]) / 2, [w]])
    return "\n".join(" ".join(x[4] for x in sorted(l[1], key=lambda w: w[0])) for l in lines)


def add_invisible_text(page, words, fontname="helv"):
    """Capa de texto buscable invisible (render_mode=3) sobre la página."""
    font = pymupdf.Font(fontname)
    tw = pymupdf.TextWriter(page.rect)
    n = 0
    for x0, y0, x1, y1, text in words:
        if not text.strip():
            continue
        h = y1 - y0
        size = max(h * .9, 1)
        w = font.text_length(text, size)
        if w > 0 and x1 - x0 > 0:
            size = max(min(size * (x1 - x0) / w, h * 1.2), 1)
        try:
            tw.append(Point(x0, y1 - h * .2), text, font=font, fontsize=size)
            n += 1
        except Exception:
            continue
    if n:
        tw.write_text(page, render_mode=3, overlay=True)
    return n


def page_has_text(page):
    return bool(page.get_text("text").strip())


# ------------------------------------------------------------- marcadores
def add_bookmark(doc, title, pno, level=1, after=None):
    toc = doc.get_toc(simple=False)
    entry = [level, title, pno + 1, {"kind": pymupdf.LINK_GOTO, "page": pno, "to": Point(0, 0)}]
    if after is None:
        # Insertar en orden de página
        idx = len(toc)
        for i, e in enumerate(toc):
            if e[2] > pno + 1 and e[0] <= level:
                idx = i
                break
        toc.insert(idx, entry)
    else:
        toc.insert(after + 1, entry)
    _fix_levels(toc)
    write_toc(doc, toc)


def write_toc(doc, toc):
    """Escribe el índice sin borrar objetos (Document.set_toc borra xrefs y
    eso rompe el deshacer del journal). Los objetos antiguos quedan huérfanos
    y se eliminan al guardar con garbage>0."""
    cat = doc.pdf_catalog()
    if not toc:
        doc.xref_set_key(cat, "Outlines", "null")
        return
    _fix_levels(toc)
    xrefs = [doc.get_new_xref() for _ in toc]
    root = doc.get_new_xref()
    parents, items = [], []
    for i, e in enumerate(toc):
        lvl = e[0]
        parent = None
        for j in range(i - 1, -1, -1):
            if toc[j][0] < lvl:
                parent = j
                break
        parents.append(parent)
    children = {}
    for i, par in enumerate(parents):
        children.setdefault(par, []).append(i)

    def count(i):
        return sum(1 + count(c) for c in children.get(i, []))

    for i, e in enumerate(toc):
        lvl, title, pno = e[0], e[1], e[2]
        dest = e[3] if len(e) > 3 and isinstance(e[3], dict) else {}
        sib = children[parents[i]]
        k = sib.index(i)
        parts = [f"/Title {pymupdf.get_pdf_str(title)}",
                 f"/Parent {xrefs[parents[i]] if parents[i] is not None else root} 0 R"]
        if k > 0:
            parts.append(f"/Prev {xrefs[sib[k - 1]]} 0 R")
        if k < len(sib) - 1:
            parts.append(f"/Next {xrefs[sib[k + 1]]} 0 R")
        kids = children.get(i, [])
        if kids:
            n = count(i)
            collapse = dest.get("collapse", False)
            parts += [f"/First {xrefs[kids[0]]} 0 R", f"/Last {xrefs[kids[-1]]} 0 R", f"/Count {-n if collapse else n}"]
        if dest.get("kind") == pymupdf.LINK_URI and dest.get("uri"):
            parts.append(f"/A << /S /URI /URI {pymupdf.get_pdf_str(dest['uri'])} >>")
        elif 1 <= pno <= len(doc):
            page = doc[pno - 1]
            to = dest.get("to") or Point(0, 0)
            top = (Point(to) * ~page.transformation_matrix).y if dest.get("to") else page.mediabox.y1
            parts.append(f"/Dest [{page.xref} 0 R /XYZ null {top:g} null]")
        doc.update_object(xrefs[i], "<< " + " ".join(parts) + " >>")
    top = children[None]
    doc.update_object(root, f"<< /Type /Outlines /First {xrefs[top[0]]} 0 R /Last {xrefs[top[-1]]} 0 R "
                            f"/Count {count(None)} >>")
    doc.xref_set_key(cat, "Outlines", f"{root} 0 R")


def _fix_levels(toc):
    prev = 0
    for e in toc:
        e[0] = max(1, min(e[0], prev + 1))
        prev = e[0]


def rename_bookmark(doc, index, title):
    toc = doc.get_toc(simple=False)
    toc[index][1] = title
    write_toc(doc, toc)


def delete_bookmark(doc, index):
    toc = doc.get_toc(simple=False)
    lvl = toc[index][0]
    end = index + 1
    while end < len(toc) and toc[end][0] > lvl:
        end += 1
    del toc[index:end]
    _fix_levels(toc)
    write_toc(doc, toc)


def metadata_scrub(doc):
    doc.set_metadata({})
    try:
        doc.del_xml_metadata()
    except Exception:
        pass
