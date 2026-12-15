"""Utilidades de las pruebas de fidelidad Office (circuito real con LibreOffice)."""
import difflib
import io
import shutil
import statistics
import subprocess
from pathlib import Path

import pymupdf

LO = shutil.which("libreoffice") or shutil.which("soffice")


def lo_convert(src, outdir, fmt="pdf"):
    outdir = Path(outdir)
    prof = outdir / ".lo-profile"
    subprocess.run([LO, "--headless", "--norestore", f"-env:UserInstallation=file://{prof}", "--convert-to", fmt,
                    "--outdir", str(outdir), str(src)], check=True, timeout=240, capture_output=True)
    return outdir / (Path(src).stem + "." + fmt.split(":")[0])


def sample_docx(path):
    """Documento Word con los elementos habituales: título centrado, encabezados, párrafo justificado,
    texto a la derecha, lista, tabla con cabecera y celda combinada, colores, superíndice e imagen."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor, Cm
    from PIL import Image, ImageDraw
    d = Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Liberation Sans", Pt(11)
    t = d.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("Informe anual de actividad")
    r.bold, r.font.size, r.font.name = True, Pt(20), "Liberation Serif"
    d.add_paragraph("Madrid, 15 de diciembre de 2026").alignment = WD_ALIGN_PARAGRAPH.RIGHT
    h = d.add_paragraph()
    hr = h.add_run("1. Introducción")
    hr.bold, hr.font.size = True, Pt(14)
    p = d.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.add_run("Este documento resume la actividad del año. " * 3)
    rr = p.add_run("Los ingresos crecieron un 12 %")
    rr.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    p.add_run(" respecto al ejercicio anterior, y la superficie útil alcanzó 250 m")
    sup = p.add_run("2")
    sup.font.superscript = True
    p.add_run(". " + "La plantilla se mantuvo estable durante todo el periodo analizado. " * 4)
    for item in ("Primer objetivo cumplido", "Segundo objetivo en curso", "Tercer objetivo aplazado"):
        d.add_paragraph(item, style="List Bullet")
    tab = d.add_table(rows=4, cols=3)
    tab.style = "Table Grid"
    rows = [("Concepto", "2025", "2026"), ("Ingresos", "1.200", "1.344"), ("Gastos", "900", "950"),
            ("Resultado", "300", "394")]
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            tab.cell(i, j).text = v
            if i == 0:
                tab.cell(i, j).paragraphs[0].runs[0].bold = True
    img = Image.new("RGB", (400, 150), "white")
    dr = ImageDraw.Draw(img)
    for i, c in enumerate(("#1f77b4", "#ff7f0e", "#2ca02c", "#d62728")):
        dr.rectangle([20 + i * 95, 140 - 30 * (i + 1), 90 + i * 95, 140], fill=c)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    d.add_picture(buf, width=Cm(10))
    d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    d.add_page_break()
    h2 = d.add_paragraph()
    h2r = h2.add_run("2. Conclusiones")
    h2r.bold, h2r.font.size = True, Pt(14)
    d.add_paragraph("El balance general es positivo y se mantienen los objetivos para el próximo año. " * 3)
    d.save(path)
    return path


def sample_xlsx(path):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Ventas"
    ws.append(["Producto", "Unidades", "Precio", "Descuento", "Total"])
    for c in ws[1]:
        c.font = Font(bold=True)
    data = [("Lápices", 120, 0.5, 0.1), ("Cuadernos", 45, 2.75, 0.0), ("Carpetas", 30, 4.2, 0.05),
            ("Mochilas", 8, 39.9, 0.15), ("Reglas", 64, 1.1, 0.0)]
    for i, (n, u, p, d) in enumerate(data, 2):
        ws.append([n, u, p, d, f"=B{i}*C{i}*(1-D{i})"])
        ws[f"C{i}"].number_format = '#,##0.00 "€"'
        ws[f"D{i}"].number_format = "0%"
        ws[f"E{i}"].number_format = '#,##0.00 "€"'
    ws.column_dimensions["A"].width = 16
    for col in "BCDE":
        ws.column_dimensions[col].width = 13
    wb.save(path)
    return path


def words(pdf):
    with pymupdf.open(pdf) as d:
        return [(p.number, w) for p in d for w in p.get_text("words")]


def metrics(a_pdf, b_pdf):
    """Similitud entre dos PDF: texto, posiciones de palabras, fuentes, páginas y píxeles."""
    wa, wb = words(a_pdf), words(b_pdf)
    ta, tb = [w[4] for _, w in wa], [w[4] for _, w in wb]
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    dx, dy = [], []
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            (pa, a), (pb, b) = wa[blk.a + k], wb[blk.b + k]
            if pa == pb:
                dx.append(abs(a[0] - b[0]))
                dy.append(abs(a[1] - b[1]))
    with pymupdf.open(a_pdf) as A, pymupdf.open(b_pdf) as B:
        fa = {s["font"].split("+")[-1].split("-")[0] for p in A for b in p.get_text("dict")["blocks"]
              for ln in b.get("lines", []) for s in ln["spans"]}
        fb = {s["font"].split("+")[-1].split("-")[0] for p in B for b in p.get_text("dict")["blocks"]
              for ln in b.get("lines", []) for s in ln["spans"]}
        diffs = []
        for i in range(min(len(A), len(B))):
            pa, pb = A[i].get_pixmap(dpi=40, colorspace="gray"), B[i].get_pixmap(dpi=40, colorspace="gray")
            n = min(len(pa.samples), len(pb.samples))
            diffs.append(sum(abs(x - y) for x, y in zip(pa.samples[:n], pb.samples[:n])) / n / 255)
        pages = (len(A), len(B))
        imgs = (sum(len(p.get_images()) for p in A), sum(len(p.get_images()) for p in B))
    return {"text": round(sm.ratio(), 3), "matched": len(dx), "words": (len(ta), len(tb)),
            "dx": round(statistics.median(dx), 1) if dx else None, "dy": round(statistics.median(dy), 1) if dy else None,
            "dy90": round(sorted(dy)[int(len(dy) * .9)], 1) if dy else None,
            "fonts_a": sorted(fa), "fonts_b": sorted(fb), "pages": pages, "pixel": round(max(diffs), 4) if diffs else None,
            "images": imgs}
