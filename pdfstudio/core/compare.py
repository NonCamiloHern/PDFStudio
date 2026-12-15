"""Comparación de documentos PDF: diferencias de texto (por palabras, tolerante a
reflujo entre páginas) y diferencias visuales (imágenes, gráficos, posición) por
página. Genera un informe PDF con las páginas lado a lado y los cambios marcados."""
from __future__ import annotations

import difflib
import html
import io

import pymupdf

from . import compat  # noqa: F401

Rect = pymupdf.Rect
DEL, INS = (1, .23, .19), (.2, .78, .35)       # rojo (eliminado), verde (añadido)
VIS = (1, .58, 0)                               # naranja (cambio visual)


def _words(doc, pages=None):
    out = []
    for pno in (range(len(doc)) if pages is None else pages):
        for w in doc[pno].get_text("words", sort=False):
            out.append((w[4], pno, Rect(w[:4])))
    return out


def compare_text(a: pymupdf.Document, b: pymupdf.Document):
    """Cambios de texto: [{op: 'delete'|'insert'|'replace', a: [(pno, rect)], b: [...],
    old: str, new: str}], similitud y parejas de páginas. Se comparan las secuencias de palabras de todo el documento
    (así una línea que pasa a la página siguiente no cuenta como cambio)."""
    wa, wb = _words(a), _words(b)
    sm = difflib.SequenceMatcher(None, [w[0] for w in wa], [w[0] for w in wb], autojunk=False)
    changes = []
    votes = {}
    for i, j, n in sm.get_matching_blocks():
        for k in range(n):
            key = (wa[i + k][1], wb[j + k][1])
            votes[key] = votes.get(key, 0) + 1
    pairs = _pairs(len(a), len(b), votes)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        changes.append({"op": tag, "old": " ".join(w[0] for w in wa[i1:i2]), "new": " ".join(w[0] for w in wb[j1:j2]),
                        "a": [(w[1], w[2]) for w in wa[i1:i2]], "b": [(w[1], w[2]) for w in wb[j1:j2]],
                        "page_a": wa[i1][1] if i2 > i1 else (wa[i1 - 1][1] if i1 else 0),
                        "page_b": wb[j1][1] if j2 > j1 else (wb[j1 - 1][1] if j1 else 0)})
    return changes, (sm.ratio() if wa or wb else 1.0), pairs


def _pairs(na, nb, votes):
    """Emparejamiento monótono de páginas (A, B) según palabras coincidentes; las páginas
    sin pareja quedan como (i, None) o (None, j). Sin texto: por índice."""
    best = {}
    for (pa, pb), n in votes.items():
        if n > best.get(pa, (None, 0))[1]:
            best[pa] = (pb, n)
    out, j = [], 0
    for i in range(na):
        pb = best.get(i, (None, 0))[0]
        if pb is None and not votes:
            pb = i if i < nb else None
        if pb is not None and pb >= j:
            while j < pb:
                out.append((None, j))
                j += 1
            out.append((i, pb))
            j = pb + 1
        elif pb is None and j < nb and not any(k[0] == i for k in votes) and (i, j) not in out \
                and not any(k[1] == j for k in votes):
            out.append((i, j))     # páginas sin texto en ambos lados
            j += 1
        else:
            out.append((i, None))
    while j < nb:
        out.append((None, j))
        j += 1
    return out


def _gray(page, dpi, size=None):
    from PIL import Image
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    if size and im.size != size:
        im = im.resize(size)
    return im


def compare_visual(pa, pb, dpi=40, tile=6, threshold=40, ignore=()):
    """Regiones (en coordenadas de la página B) que difieren visualmente; `ignore` son
    rectángulos ya marcados como cambios de texto."""
    from PIL import ImageChops
    ib = _gray(pb, dpi)
    ia = _gray(pa, dpi, ib.size)
    diff = ImageChops.difference(ia, ib).point(lambda v: 255 if v > threshold else 0)
    if diff.getbbox() is None:
        return []
    sx = pb.rect.width / ib.size[0]
    sy = pb.rect.height / ib.size[1]
    cells = []
    for y in range(0, ib.size[1], tile):
        for x in range(0, ib.size[0], tile):
            if diff.crop((x, y, x + tile, y + tile)).getbbox():
                cells.append(Rect(x * sx, y * sy, min(x + tile, ib.size[0]) * sx, min(y + tile, ib.size[1]) * sy))
    # fusionar celdas contiguas
    rects = []
    for c in cells:
        g = Rect(c.x0 - 1, c.y0 - 1, c.x1 + 1, c.y1 + 1)
        hit = [r for r in rects if r.intersects(g)]
        for r in hit:
            rects.remove(r)
            c |= r
        rects.append(c)
    changed = True
    while changed:
        changed = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                if rects[i].intersects(rects[j]):
                    rects[i] |= rects.pop(j)
                    changed = True
                    break
            if changed:
                break
    ig = [Rect(r.x0 - 3, r.y0 - 3, r.x1 + 3, r.y1 + 3) for r in ignore]
    return [r for r in rects if not any(i.contains(r) for i in ig) and r.width * r.height > 4]


def compare(a_path: str, b_path: str, progress=None, visual=True):
    """Compara dos PDF. Devuelve dict con text (cambios), visual {pno: [rects en B]},
    similarity (0-1), pages (a, b)."""
    with pymupdf.open(a_path) as a, pymupdf.open(b_path) as b:
        changes, ratio, pairs = compare_text(a, b)
        vis = {}
        if visual:
            for k, (i, j) in enumerate(pairs):
                if i is not None and j is not None:
                    text_b = [r for c in changes for p, r in c["b"] if p == j]
                    text_b += [r for c in changes for p, r in c["a"] if p == i]
                    rs = compare_visual(a[i], b[j], ignore=text_b)
                    if rs:
                        vis[j] = rs
                if progress:
                    progress(k + 1, len(pairs))
        return {"text": changes, "visual": vis, "similarity": ratio, "pages": (len(a), len(b)), "pairs": pairs}


def _summary_html(res, name_a, name_b):
    t = res["text"]
    ins = sum(1 for c in t if c["op"] == "insert")
    dele = sum(1 for c in t if c["op"] == "delete")
    rep = sum(1 for c in t if c["op"] == "replace")
    nvis = sum(len(v) for v in res["visual"].values())
    rows = []
    for c in t[:400]:
        lab = {"insert": "Añadido", "delete": "Eliminado", "replace": "Modificado"}[c["op"]]
        txt = (f"<s style='color:#d0302a'>{html.escape(c['old'][:160])}</s> " if c["old"] else "") + \
              (f"<b style='color:#279e45'>{html.escape(c['new'][:160])}</b>" if c["new"] else "")
        rows.append(f"<tr><td>{c['page_a'] + 1}/{c['page_b'] + 1}</td><td>{lab}</td><td>{txt}</td></tr>")
    more = f"<p>… y {len(t) - 400} cambios más.</p>" if len(t) > 400 else ""
    return (f"<div style='font-size:13pt'><h1 style='font-size:26pt'>Comparación de documentos</h1>"
            f"<p><b>Original:</b> {html.escape(name_a)} ({res['pages'][0]} págs.)<br>"
            f"<b>Revisado:</b> {html.escape(name_b)} ({res['pages'][1]} págs.)</p>"
            f"<p>Similitud del texto: <b>{res['similarity'] * 100:.1f} %</b> · {rep} modificaciones, {ins} adiciones, "
            f"{dele} eliminaciones · {nvis} diferencias visuales (imágenes, gráficos o posición).</p>"
            "<p style='font-size:11pt'>Rojo: eliminado del original · Verde: añadido en la revisión · "
            "Naranja: cambio visual.</p>"
            "<table style='font-size:11pt;border-collapse:collapse' border='1' cellpadding='3'>"
            "<tr><th>Pág. orig./rev.</th><th>Cambio</th><th>Texto</th></tr>" + "".join(rows) + "</table>" + more + "</div>")


def report(a_path: str, b_path: str, out: str, progress=None, res=None):
    """Informe PDF: resumen + páginas lado a lado (original | revisado) con marcas."""
    from pathlib import Path
    res = res or compare(a_path, b_path, progress)
    with pymupdf.open(a_path) as a, pymupdf.open(b_path) as b:
        rep = pymupdf.open()
        # resumen (varias páginas si hace falta)
        story = pymupdf.Story(html=_summary_html(res, Path(a_path).name, Path(b_path).name))
        r0 = (a[0].rect if len(a) else pymupdf.paper_rect("a4"))
        r1 = (b[0].rect if len(b) else r0)
        mediabox = Rect(0, 0, r0.width + r1.width + 60, max(r0.height, r1.height) + 40)   # = páginas lado a lado
        buf = io.BytesIO()
        w = pymupdf.DocumentWriter(buf)
        more = True
        while more:
            dev = w.begin_page(mediabox)
            more, _ = story.place(mediabox + (60, 50, -60, -50))
            story.draw(dev)
            w.end_page()
        w.close()
        rep.insert_pdf(pymupdf.open("pdf", buf.getvalue()))
        marks_a, marks_b = {}, {}
        for c in res["text"]:
            col = DEL if c["op"] == "delete" else (INS if c["op"] == "insert" else None)
            for p, r in c["a"]:
                marks_a.setdefault(p, []).append((Rect(r), col or DEL))
            for p, r in c["b"]:
                marks_b.setdefault(p, []).append((Rect(r), col or INS))
        gap = 20
        pairs = res.get("pairs") or [(i if i < len(a) else None, i if i < len(b) else None)
                                     for i in range(max(len(a), len(b)))]
        for k, (i, j) in enumerate(pairs):
            ra = a[i].rect if i is not None else (b[j].rect if j is not None else Rect(0, 0, 595, 842))
            rb = b[j].rect if j is not None else ra
            pg = rep.new_page(width=ra.width + rb.width + gap * 3, height=max(ra.height, rb.height) + 40)
            pg.insert_text((gap, 24), f"Original — página {i + 1}" if i is not None else
                           "Original — (página añadida en la revisión)", fontsize=10, color=(.3, .3, .3))
            pg.insert_text((ra.width + gap * 2, 24), f"Revisado — página {j + 1}" if j is not None
                           else "Revisado — (página eliminada)", fontsize=10, color=(.3, .3, .3))
            oa = Rect(gap, 34, gap + ra.width, 34 + ra.height)
            ob = Rect(ra.width + gap * 2, 34, ra.width + gap * 2 + rb.width, 34 + rb.height)
            if i is not None:
                pg.show_pdf_page(oa, a, i)
            if j is not None:
                pg.show_pdf_page(ob, b, j)
            for (marks, org, src, n) in ((marks_a.get(i, []), oa, a, i), (marks_b.get(j, []), ob, b, j)):
                if not marks or n is None:
                    continue
                m = src[n].rotation_matrix * pymupdf.Matrix(1, 0, 0, 1, org.x0, org.y0)
                for r, col in marks:
                    pg.draw_rect(r * m, color=None, fill=col, fill_opacity=.35, overlay=True)
            for r in res["visual"].get(j, []) if j is not None else []:
                pg.draw_rect(r * pymupdf.Matrix(1, 0, 0, 1, ob.x0, ob.y0), color=VIS, width=1.2, overlay=True)
            if progress:
                progress(k + 1, len(pairs))
        rep.set_metadata({"title": "Comparación de documentos", "producer": "PDF Studio"})
        rep.save(out, garbage=3, deflate=True)
    return {"out": out, "changes": len(res["text"]), "visual": sum(len(v) for v in res["visual"].values()),
            "similarity": res["similarity"]}
