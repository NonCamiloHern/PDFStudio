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
