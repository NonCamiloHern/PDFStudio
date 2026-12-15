import os
import tempfile

# Aislamiento: preferencias (QSettings), recientes (recently-used.xbel, RecentDocuments), recuperación,
# firmas y cachés van a una carpeta temporal antes de importar la aplicación; los subprocesos lo heredan.
_ISO = tempfile.mkdtemp(prefix="pdfstudio-pruebas-")
for _k, _d in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"),
               ("XDG_STATE_HOME", "state")):
    os.environ[_k] = os.path.join(_ISO, _d)
    os.makedirs(os.environ[_k], exist_ok=True)

import pymupdf, pytest  # noqa: E402


@pytest.fixture
def sample(tmp_path):
    d = pymupdf.open()
    for i in range(5):
        p = d.new_page()
        p.insert_text((72, 72), f"Página {i + 1} título", fontsize=18, fontname="hebo", color=(.8, 0, 0))
        p.insert_textbox(pymupdf.Rect(72, 100, 520, 300),
                         "Este es un párrafo de prueba con varias líneas de texto para comprobar la edición "
                         "integrada de párrafos completos sin perder la posición original.", fontsize=11, fontname="tiro")
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 20), 0)
    pix.set_rect(pix.irect, (20, 120, 220))
    d[0].insert_image(pymupdf.Rect(72, 400, 192, 460), pixmap=pix)
    f = tmp_path / "sample.pdf"
    d.save(f)
    return str(f)

