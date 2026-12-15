import json
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from pdfstudio.core import convert, tools


@pytest.mark.parametrize("fmt", ["DOCX", "XLSX", "PPTX", "TXT", "RTF", "HTML", "XML"])
def test_export_formats(sample, tmp_path, fmt):
    with pymupdf.open(sample) as d:
        out = tmp_path / f"o.{fmt.lower()}"
        convert.export(d, fmt, str(out))
    assert out.stat().st_size > 100
    if fmt in ("TXT", "HTML", "XML", "RTF"):
        txt = out.read_text(encoding="utf-8" if fmt != "RTF" else "ascii")
        assert "rrafo" in txt  # "párrafo" (RTF lo escapa)
    if fmt == "DOCX":
        from docx import Document
        assert any("párrafo" in p.text for p in Document(out).paragraphs)


def test_export_images(sample, tmp_path):
    with pymupdf.open(sample) as d:
        files = convert.export(d, "JPEG", str(tmp_path / "img"), dpi=50)
    assert len(files) == 5 and all(Path(f).exists() for f in files)


def test_to_pdf_txt_and_images(tmp_path):
    t = tmp_path / "a.txt"
    t.write_text("Hola\nmundo ñandú\n" * 200, encoding="utf-8")
    out = convert.to_pdf(str(t), str(tmp_path / "a.pdf"))
    with pymupdf.open(out) as d:
        assert len(d) >= 2 and "ñandú" in d[0].get_text()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), 0)
    pix.save(str(tmp_path / "i.png"))
    convert.images_to_pdf([str(tmp_path / "i.png")] * 2, str(tmp_path / "i.pdf"))
    with pymupdf.open(tmp_path / "i.pdf") as d:
        assert len(d) == 2


def test_compress(sample, tmp_path):
    r = tools.compress(sample, str(tmp_path / "c.pdf"), "alta")
    assert Path(r["out"]).exists()


def test_worker_batch(sample, tmp_path):
    job = {"kind": "batch", "files": [sample], "op": "export:TXT", "folder": str(tmp_path)}
    root = Path(__file__).resolve().parents[2]
    p = subprocess.run([sys.executable, "-m", "pdfstudio.worker", json.dumps(job)], capture_output=True, text=True,
                       cwd=root)
    lines = p.stdout.strip().splitlines()
    assert lines[-1].startswith("RESULT")
    res = json.loads(lines[-1][7:])
    assert res[0]["ok"] and Path(res[0]["out"]).exists()


def test_ocr_worker(tmp_path):
    d = pymupdf.open()
    p = d.new_page(width=400, height=200)
    p.insert_text((40, 100), "Reconocimiento óptico", fontsize=28)
    pix = p.get_pixmap(dpi=200)
    img = pymupdf.open()
    ip = img.new_page(width=400, height=200)
    ip.insert_image(ip.rect, pixmap=pix)
    src = tmp_path / "scan.pdf"
    img.save(src)
    out = tools.ocr_file(str(src), str(tmp_path / "ocr.pdf"))
    with pymupdf.open(out["out"]) as r:
        assert r[0].search_for("óptico") or r[0].search_for("Reconocimiento")


def _complex_pdf(path):
    """Dos columnas, texto vertical, tabla con texto alrededor y caracteres de control."""
    d = pymupdf.open()
    p = d.new_page()
    left = " ".join(f"izquierda{i}" for i in range(40))
    right = " ".join(f"derecha{i}" for i in range(40))
    p.insert_textbox(pymupdf.Rect(50, 60, 280, 400), left, fontsize=10)
    p.insert_textbox(pymupdf.Rect(310, 60, 545, 400), right, fontsize=10)
    p.insert_text((40, 780), "Texto vertical lateral", rotate=90, fontsize=9)
    p.insert_text((50, 430), "Antes de la tabla", fontsize=11)
    y = 450
    for r in range(4):
        for c in range(3):
            rect = pymupdf.Rect(50 + c * 120, y + r * 22, 170 + c * 120, y + 22 + r * 22)
            p.draw_rect(rect, color=(0, 0, 0), width=.8)
            p.insert_text(rect.tl + (4, 15), f"c{r}{c}" if r else f"Col{c}", fontsize=10)
    p.insert_text((50, 560), "Despues de la tabla", fontsize=11)
    p.insert_text((50, 600), "Control\x01\x07 raro =SUMA(A1)", fontsize=11)
    d.save(path)
    return str(path)


def test_conversion_fidelity_complex(tmp_path):
    src = _complex_pdf(tmp_path / "c.pdf")
    with pymupdf.open(src) as d:
        # TXT: columnas completas en orden y texto vertical sin mezclar
        convert.export(d, "TXT", str(tmp_path / "o.txt"))
        txt = (tmp_path / "o.txt").read_text(encoding="utf-8")
        assert txt.index("izquierda39") < txt.index("derecha0")
        assert "Texto vertical lateral" in txt
        # DOCX y XLSX no fallan con caracteres de control
        convert.export(d, "DOCX", str(tmp_path / "o.docx"))
        convert.export(d, "XLSX", str(tmp_path / "o.xlsx"))
        convert.export(d, "PPTX", str(tmp_path / "o.pptx"))
    from docx import Document
    body = "\n".join(p.text for p in Document(tmp_path / "o.docx").paragraphs)
    assert body.index("izquierda39") < body.index("derecha0") and "Control raro" in body
    # XLSX: la tabla y el texto alrededor, en orden; sin fórmulas inyectadas
    import openpyxl
    ws = openpyxl.load_workbook(tmp_path / "o.xlsx").active
    vals = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
    flat = " ".join(vals)
    assert flat.index("Antes de la tabla") < flat.index("Col0") < flat.index("c32") < flat.index("Despues")
    assert not any(v.startswith("=") for v in vals) and "=SUMA(A1)" in flat
    # PPTX: texto editable (no solo una imagen) con fondo
    import pptx
    s = pptx.Presentation(tmp_path / "o.pptx").slides[0]
    texts = " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)
    assert "izquierda39" in texts and "c32" in texts and "Texto vertical lateral" in texts
    assert any(sh.shape_type == 13 for sh in s.shapes)          # imagen de fondo
    rot = [sh.rotation for sh in s.shapes if sh.has_text_frame and "vertical" in sh.text_frame.text]
    assert rot and abs(abs(rot[0]) - 90) < 1
