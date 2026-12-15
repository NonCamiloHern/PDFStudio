"""PDF → Markdown: estructura, orden multicolumna, tablas, imágenes, enlaces,
cabeceras repetidas, continuidad, OCR, división y libros grandes."""
import re
import shutil
import time
from pathlib import Path

import pymupdf
import pytest

from pdfstudio.core import tools
from pdfstudio.core.markdown import MdOptions, clean, reading_order, Item, to_markdown

R = pymupdf.Rect
LOREM = ("El tratamiento inicial se basa en cambios del estilo de vida y en la evaluación del riesgo "
         "cardiovascular global de cada paciente según las guías vigentes")


def _png(w=120, h=80):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, w, h), 0)
    pix.set_rect(pix.irect, (40, 120, 200))
    return pix.tobytes("png")


@pytest.fixture
def article(tmp_path):
    """Artículo de 3 páginas a dos columnas con cabecera/pie repetidos."""
    d = pymupdf.open()
    for n in range(3):
        p = d.new_page()
        p.insert_text((72, 40), "Revista de Pruebas Clínicas · Vol. 12", fontsize=8)
        p.insert_text((290, 815), str(n + 1), fontsize=8)
        y = 110
        if n == 0:
            p.insert_text((72, y + 20), "Título del artículo de prueba", fontname="hebo", fontsize=20)
            p.insert_text((72, y + 45), "Resumen", fontname="hebo", fontsize=10)
            p.insert_textbox(R(72, y + 52, 523, y + 100), "Texto en cursiva del resumen.", fontname="heit",
                             fontsize=10)
            y = 210
        # columna izquierda y derecha
        left = f"Columna izquierda {n} empieza aquí. " + LOREM + ". " + LOREM + "."
        right = f"Columna derecha {n} sigue después. " + LOREM + ". " + LOREM + "."
        p.insert_text((72, y), "Métodos" if n == 0 else f"Sección {n}", fontname="hebo", fontsize=10)
        p.insert_textbox(R(72, y + 8, 290, y + 160), left, fontname="helv", fontsize=10)
        p.insert_textbox(R(305, y - 10, 523, y + 160), right, fontname="helv", fontsize=10)
        if n == 1:
            # tabla con bordes
            x0, y0 = 72, 420
            cells = [["Fármaco", "Dosis", "Indicación"], ["Atorvastatina", "10 a 80 mg", "Colesterol"],
                     ["Ezetimiba", "10 mg", "Absorción"]]
            for i, row in enumerate(cells):
                for j, c in enumerate(row):
                    r = R(x0 + j * 140, y0 + i * 22, x0 + (j + 1) * 140, y0 + (i + 1) * 22)
                    p.draw_rect(r, color=(0, 0, 0), width=.7)
                    p.insert_text((r.x0 + 4, r.y1 - 7), c, fontsize=9)
            # lista, enlace y negrita mezclada
            p.insert_text((72, 520), "• primer elemento de la lista", fontsize=10)
            p.insert_text((72, 534), "• segundo elemento de la lista", fontsize=10)
            p.insert_text((72, 570), "Más información en el sitio web oficial.", fontsize=10)
            p.insert_link({"kind": pymupdf.LINK_URI, "from": R(72, 560, 290, 574), "uri": "https://ejemplo.org/x"})
            p.insert_image(R(72, 600, 252, 720), stream=_png())
        if n == 2:
            # párrafo que continúa en la página siguiente no existe: el de la página 1→2 sí
            pass
    # párrafo partido entre la página 1 y la 2 (abre en minúscula)
    d[0].insert_textbox(R(72, 700, 523, 760), "Este párrafo largo queda abierto al final de la página y "
                        "continúa en la siguiente sin punto final porque", fontname="helv", fontsize=10)
    d[1].insert_text((72, 90), "termina aquí con normalidad.", fontname="helv", fontsize=10)
    d.set_toc([[1, "Título del artículo de prueba", 1]])
    f = tmp_path / "articulo.pdf"
    d.save(f)
    return str(f)


def test_markdown_structure(article, tmp_path):
    out = tmp_path / "art.md"
    with pymupdf.open(article) as d:
        res = to_markdown(d, str(out))
    md = out.read_text(encoding="utf-8")
    assert md.startswith("---\n") and "pages: 3" in md
    assert "# Título del artículo de prueba" in md
    assert re.search(r"^#{1,4} Métodos$", md, re.M)
    assert "*Texto en cursiva del resumen.*" in md
    # orden de lectura: izquierda antes que derecha en cada página
    for n in range(3):
        assert md.index(f"Columna izquierda {n}") < md.index(f"Columna derecha {n}")
    assert md.index("Columna derecha 0") < md.index("Columna izquierda 1")
    # cabeceras, pies y números de página eliminados
    assert "Revista de Pruebas" not in md
    assert not re.search(r"^\d$", md, re.M)
    # párrafo continuado entre páginas
    assert "sin punto final porque termina aquí con normalidad." in md
    # tabla, lista, enlace, imagen
    assert "| Fármaco | Dosis | Indicación |" in md and "| Ezetimiba | 10 mg | Absorción |" in md
    assert "- primer elemento de la lista\n- segundo elemento de la lista" in md
    assert "(https://ejemplo.org/x)" in md
    imgs = re.findall(r"!\[[^\]]*\]\((art_imagenes/[^)]+)\)", md)
    assert len(imgs) == 1 and (tmp_path / imgs[0]).exists()
    assert res["images"] == 1 and res["tables"] == 1
    assert "<!-- página 2 -->" in md
    # sin duplicados de párrafos
    paras = [p for p in md.split("\n\n") if len(p) > 40]
    assert len(paras) == len(set(paras))
    # el texto de la tabla no se repite fuera de ella
    assert md.count("Atorvastatina") == 1


def test_markdown_options_and_split(article, tmp_path):
    with pymupdf.open(article) as d:
        res = to_markdown(d, None, {"page_refs": False, "images": False, "front_matter": False})
        assert "<!-- página" not in res["markdown"] and "![" not in res["markdown"]
        out = tmp_path / "partes.md"
        res = to_markdown(d, str(out), {"split": "pages", "split_pages": 1, "images": False})
    assert len(res["files"]) == 4                      # índice + 3 partes
    index = out.read_text(encoding="utf-8")
    assert "partes_01_" in index and "páginas 3-3" in index
    assert all(Path(f).exists() for f in res["files"])


def test_clean_text():
    assert clean("o\ufb03ce \ufb01n") == "office fin"
    assert clean(" punto") == "• punto"
    assert clean("a\x00b�c­de") == "abcde"
    assert clean("x y z") == "x y z"


def test_reading_order_two_columns():
    def it(x0, y0, x1, y1):
        return Item("text", R(x0, y0, x1, y1), lines=[{}])
    title = it(50, 20, 550, 40)
    l1, l2 = it(50, 60, 290, 200), it(50, 214, 290, 400)
    r1, r2 = it(310, 60, 550, 210), it(310, 216, 550, 400)
    foot = it(50, 420, 550, 440)
    got = reading_order([r2, foot, l2, r1, title, l1])
    assert got == [title, l1, l2, r1, r2, foot]


def test_book_1200_pages_chapters(tmp_path):
    d = pymupdf.open()
    toc = []
    for n in range(1200):
        p = d.new_page()
        p.insert_text((72, 40), "Manual de referencia — edición de pruebas", fontsize=8)
        if n % 100 == 0:
            ch = n // 100 + 1
            p.insert_text((72, 100), f"Capítulo {ch}", fontname="hebo", fontsize=22)
            toc.append([1, f"Capítulo {ch}", n + 1])
        p.insert_textbox(R(72, 120, 523, 700), f"Página {n} del libro. " + LOREM + ".", fontsize=11)
        p.insert_text((300, 810), str(n + 1), fontsize=8)
    d.set_toc(toc)
    src = tmp_path / "libro.pdf"
    d.save(src)
    out = tmp_path / "libro.md"
    t = time.time()
    with pymupdf.open(src) as d:
        res = to_markdown(d, str(out), {"split": "chapters", "images": False})
    dt = time.time() - t
    assert dt < 90, dt
    assert len(res["files"]) == 13                     # índice + 12 capítulos
    parts = [Path(f).read_text(encoding="utf-8") for f in res["files"][1:]]
    assert parts[0].count("<!-- página") == 100 and "# Capítulo 1" in parts[0]
    allmd = "".join(parts)
    assert all(f"Página {n} del libro" in allmd for n in range(0, 1200, 37))
    assert "Manual de referencia" not in allmd
    assert not re.search(r"^\d+$", allmd, re.M)


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract no instalado")
def test_markdown_ocr_scanned(tmp_path):
    src = pymupdf.open()
    p = src.new_page()
    p.insert_text((72, 100), "Diagnóstico clínico", fontname="hebo", fontsize=18)
    p.insert_textbox(R(72, 120, 523, 400), "La hipertensión arterial es frecuente en adultos mayores "
                     "y requiere seguimiento periódico de la presión arterial.", fontsize=13)
    pix = p.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    scan = pymupdf.open()
    sp = scan.new_page()
    sp.insert_image(sp.rect, stream=pix.tobytes("png"))
    res = to_markdown(scan, None, MdOptions(images=False))
    md = res["markdown"].lower()
    assert res["ocr_pages"] == [0]
    for w in ("diagnóstico", "hipertensión", "arterial", "seguimiento", "periódico"):
        assert w in md
    assert to_markdown(scan, None, {"ocr": "never"})["ocr_pages"] == []


def test_markdown_batch_worker(article, tmp_path):
    out = tools.output_name(article, str(tmp_path), "export:MD")
    assert out.endswith("articulo.md")
    r = tools.run_op("export:MD", article, out, {"markdown": {"split": "pages", "split_pages": 2,
                                                              "source": "articulo.pdf"}})
    assert len(r["files"]) == 3 and Path(out).exists()
    assert 'source: "articulo.pdf"' in Path(out).read_text(encoding="utf-8")
