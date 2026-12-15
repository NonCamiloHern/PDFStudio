"""Herramientas avanzadas sin Qt: compresión, OCR, cifrado y lotes."""
from __future__ import annotations

import os
from pathlib import Path

import pymupdf

from . import compat  # noqa: F401
from . import convert, ops

COMPRESS_LEVELS = {
    "baja": dict(dpi_threshold=300, dpi_target=200, quality=85),
    "media": dict(dpi_threshold=200, dpi_target=150, quality=75),
    "alta": dict(dpi_threshold=150, dpi_target=96, quality=60),
}


def compress(src: str, out: str, level="media", progress=None):
    """Comprime: recomprime imágenes, subconjuntos de fuentes, limpieza de objetos."""
    with pymupdf.open(src) as d:
        if d.needs_pass:
            raise ValueError("PDF protegido: quita la contraseña antes de comprimir")
        p = COMPRESS_LEVELS[level]
        if progress:
            progress(0, 3)
        try:
            d.rewrite_images(dpi_threshold=p["dpi_threshold"], dpi_target=p["dpi_target"], quality=p["quality"],
                             lossy=True, lossless=True, bitonal=True, color=True, gray=True, set_to_gray=False)
        except Exception:
            pass
        if progress:
            progress(1, 3)
        try:
            d.subset_fonts()
        except Exception:
            pass
        if progress:
            progress(2, 3)
        d.save(out, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True, use_objstms=1)
    if progress:
        progress(3, 3)
    return {"before": os.path.getsize(src), "after": os.path.getsize(out), "out": out}


def ocr_pages(src: str, pages=None, language="spa+eng", dpi=200, progress=None, skip_text=True, regions=None):
    """Devuelve {pno: [(x0,y0,x1,y1,word)]} para las páginas reconocidas.

    regions: {pno: [rect, ...]} (coordenadas sin rotar) para reconocer solo esas áreas;
    con regiones no se omiten páginas con texto."""
    out = {}
    with pymupdf.open(src) as d:
        if regions:
            pages = sorted(int(k) for k in regions)
        else:
            pages = list(range(len(d))) if pages is None else list(pages)
        for i, pno in enumerate(pages):
            page = d[pno]
            if not regions and skip_text and ops.page_has_text(page):
                if progress:
                    progress(i + 1, len(pages))
                continue
            rot = page.rotation
            if rot:
                page.set_rotation(0)  # documento temporal sin journal
            if regions:
                rs = regions.get(pno, regions.get(str(pno), []))
                out[pno] = [w for r in rs for w in ops.ocr_words(page, language, dpi, clip=r)]
            else:
                out[pno] = ops.ocr_words(page, language, dpi)
            if progress:
                progress(i + 1, len(pages))
    return out


def ocr_file(src: str, out: str, language="spa+eng", dpi=200, progress=None):
    words = ocr_pages(src, language=language, dpi=dpi, progress=progress)
    with pymupdf.open(src) as d:
        for pno, ws in words.items():
            ops.add_invisible_text(d[pno], ws)
        d.save(out, garbage=3, deflate=True)
    return {"out": out, "pages": len(words)}


def encrypt_file(src: str, out: str, password: str, owner: str | None = None):
    with pymupdf.open(src) as d:
        perm = (pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY | pymupdf.PDF_PERM_ANNOTATE |
                pymupdf.PDF_PERM_FORM | pymupdf.PDF_PERM_ACCESSIBILITY | pymupdf.PDF_PERM_PRINT_HQ)
        d.save(out, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=owner or password,
               permissions=perm, garbage=3, deflate=True)
    return {"out": out}


def watermark_file(src: str, out: str, text: str, fontsize=60, opacity=.2):
    with pymupdf.open(src) as d:
        ops.add_page_text(d, "watermark", text, fontsize=fontsize, opacity=opacity)
        d.save(out, garbage=3, deflate=True)
    return {"out": out}


def number_file(src: str, out: str, text="{n}"):
    with pymupdf.open(src) as d:
        ops.add_page_text(d, "number", text, fontsize=10)
        d.save(out, garbage=3, deflate=True)
    return {"out": out}


BATCH_OPS = {
    "compress": "Comprimir",
    "ocr": "OCR (capa de texto)",
    "encrypt": "Cifrar AES-256",
    "watermark": "Marca de agua",
    "number": "Numerar páginas",
    "to_pdf": "Convertir a PDF",
    **{f"export:{k}": f"Exportar a {v}" for k, v in convert.EXPORT_FORMATS.items()},
}


# Operaciones con un único archivo de salida: se escriben en un temporal y se renombran.
ATOMIC_OPS = {"compress", "ocr", "encrypt", "watermark", "number", "to_pdf",
              *(f"export:{k}" for k in ("DOCX", "XLSX", "PPTX", "TXT", "RTF", "HTML", "XML"))}


def output_name(src: str, folder: str, op: str):
    stem = Path(src).stem
    if op.startswith("export:"):
        fmt = op.split(":")[1]
        if fmt in ("PNG", "JPEG"):
            return str(Path(folder) / f"{stem}-imagenes")
        return str(Path(folder) / f"{stem}.{convert.EXPORT_EXT[fmt]}")
    suffix = {"compress": "-comprimido", "ocr": "-ocr", "encrypt": "-protegido", "watermark": "-marca",
              "number": "-numerado", "to_pdf": ""}[op]
    target = Path(folder) / f"{stem}{suffix}.pdf"
    return str(target)


def run_op(op: str, src: str, out: str, opts: dict, progress=None):
    if Path(out).exists() and not opts.get("overwrite"):
        raise FileExistsError(f"Ya existe: {out}")
    if Path(out).resolve() == Path(src).resolve():
        raise ValueError("La salida no puede sobrescribir el original")
    Path(out).parent.mkdir(parents=True, exist_ok=True)     # --out con una carpeta nueva
    if op in ATOMIC_OPS:
        # escribir en un temporal oculto y renombrar: cancelar nunca deja un archivo a medias
        part = str(Path(out).with_name("." + Path(out).name + ".part" + Path(out).suffix))
        try:
            res = _run_op(op, src, part, opts, progress)
            os.replace(part, out)
        finally:
            if os.path.exists(part):
                os.unlink(part)
        res = dict(res)
        for k in ("out",):
            if res.get(k) == part:
                res[k] = out
        if "files" in res:
            res["files"] = [out if f == part else f for f in res["files"]]
        return res
    return _run_op(op, src, out, opts, progress)


def _run_op(op: str, src: str, out: str, opts: dict, progress=None):
    if op == "compress":
        return compress(src, out, opts.get("level", "media"), progress)
    if op == "ocr":
        return ocr_file(src, out, opts.get("language", "spa+eng"), int(opts.get("dpi", 200)), progress)
    if op == "encrypt":
        return encrypt_file(src, out, opts["password"])
    if op == "watermark":
        return watermark_file(src, out, opts.get("text", "CONFIDENCIAL"))
    if op == "number":
        return number_file(src, out, opts.get("text", "{n}"))
    if op == "to_pdf":
        return {"out": convert.to_pdf(src, out)}
    if op.startswith("export:"):
        fmt = op.split(":")[1]
        with pymupdf.open(src) as d:
            if d.needs_pass:
                raise ValueError("PDF protegido")
            res = convert.export(d, fmt, out, dpi=int(opts.get("dpi", 150)), progress=progress,
                                 options=opts.get("markdown"))
        return {"out": res if isinstance(res, str) else out, "files": res if isinstance(res, list) else [res]}
    raise ValueError(f"Operación desconocida: {op}")
