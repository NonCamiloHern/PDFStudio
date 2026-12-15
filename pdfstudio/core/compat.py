"""Parches mínimos de compatibilidad para PyMuPDF.

PyMuPDF 1.28 llama a pdf_undoredo_step(pdf, 0) para comprobar si hay una
operación de journal abierta; MuPDF lanza una excepción justo cuando sí la
hay, por lo que funciones como set_toc() o get_new_xref() fallan dentro de
una operación. Si la comprobación lanza, hay operación en curso: es válida.
"""
import pymupdf

_orig = getattr(pymupdf, "JM_have_operation", None)

if _orig is not None and not getattr(_orig, "_pdfstudio", False):
    def _have_operation(pdf):
        try:
            return _orig(pdf)
        except Exception:
            return 1
    _have_operation._pdfstudio = True
    pymupdf.JM_have_operation = _have_operation

# Sin el aviso de pymupdf_layout en stdout (rompería el protocolo del worker).
if hasattr(pymupdf, "no_recommend_layout"):
    pymupdf.no_recommend_layout()

# Silenciar advertencias de MuPDF en stderr (se consultan con pymupdf.TOOLS.mupdf_warnings()).
try:
    pymupdf.TOOLS.mupdf_display_warnings(False)
except Exception:
    pass


# get_textpage() de PyMuPDF pone temporalmente la rotación a 0 para extraer
# texto en coordenadas sin rotar. Con el journal activo eso es una
# modificación fuera de operación (error) o ensucia el historial. El mismo
# resultado se obtiene aplicando la matriz de desrotación a la extracción.
def _get_textpage(self, clip=None, flags: int = 0, matrix=None):
    pymupdf.CheckParent(self)
    if matrix is None:
        matrix = pymupdf.Matrix(1, 1)
    if self.rotation:
        matrix = self.derotation_matrix * pymupdf.Matrix(matrix)
    tp = pymupdf.TextPage(self._get_textpage(clip, flags=flags, matrix=matrix))
    import weakref
    tp.parent = weakref.proxy(self)
    return tp


if not getattr(pymupdf.Page.get_textpage, "_pdfstudio", False):
    _get_textpage._pdfstudio = True
    pymupdf.Page.get_textpage = _get_textpage


def new_page(doc, pno=-1, width=595, height=842):
    """Document.new_page() compatible con el journal (la versión C falla dentro
    de una operación)."""
    mupdf = pymupdf.mupdf
    pdf = pymupdf._as_pdf_document(doc)
    mediabox = mupdf.FzRect(0, 0, width, height)
    resources = mupdf.pdf_add_new_dict(pdf, 1)
    contents = mupdf.FzBuffer(0)
    page_obj = mupdf.pdf_add_page(pdf, mediabox, 0, resources, contents)
    n = len(doc)
    pos = n if pno < 0 or pno > n else pno
    mupdf.pdf_insert_page(pdf, pos, page_obj)
    if hasattr(doc, "_reset_page_refs"):
        doc._reset_page_refs()
    return doc[pos]


# Almacén interno de MuPDF (fuentes, imágenes decodificadas): limitado a 128 MB; por defecto
# crece hasta 256 MB por proceso.
try:
    pymupdf.TOOLS.store_maxsize = 128 * 1024 * 1024
except Exception:
    pass
