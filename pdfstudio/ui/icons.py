"""Iconos SVG de trazo uniforme (24×24, trazo 1.6), dibujados para el proyecto.
Se colorean según el tema y se cachean."""
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import theme

P = {
    "home": "M3 11 L12 4 L21 11 M5.5 9.5 V20 H10 V14 H14 V20 H18.5 V9.5",
    "open": "M3 7 V19 H19 L21.5 10 H6.5 L4 17 M3 7 V5 H9 L11 7 H18 V10",
    "save": "M5 4 H16 L20 8 V20 H4 V4 Z M8 4 V9 H15 V4 M7 20 V14 H17 V20",
    "save-as": "M5 4 H16 L20 8 V12 M12 20 H4 V4 M8 4 V9 H15 V4 M7 20 V14 H11 M15 21 L21 15 L19 13 L13 19 L13 21 Z",
    "print": "M7 9 V4 H17 V9 M6 17 H4 V9 H20 V17 H18 M7 14 H17 V20 H7 Z",
    "undo": "M9 14 L4 9 L9 4 M4 9 H14 A6 6 0 0 1 14 21 H9",
    "redo": "M15 14 L20 9 L15 4 M20 9 H10 A6 6 0 0 0 10 21 H15",
    "menu": "M4 7 H20 M4 12 H20 M4 17 H20",
    "close": "M6 6 L18 18 M18 6 L6 18",
    "plus": "M12 5 V19 M5 12 H19",
    "minus": "M5 12 H19",
    "search": "M10.5 4 A6.5 6.5 0 1 1 10.49 4 Z M15.5 15.5 L20 20",
    "select": "M6 3 L6 18 L10 14 L13 21 L15.5 20 L12.5 13 L18 13 Z",
    "hand": "M8 13 V6.5 A1.5 1.5 0 0 1 11 6.5 V11 M11 10 V4.5 A1.5 1.5 0 0 1 14 4.5 V11 M14 6 A1.5 1.5 0 0 1 17 6 V12 M17 9 A1.5 1.5 0 0 1 20 9 V14 A7 7 0 0 1 13 21 H12 A6 6 0 0 1 7 18 L4.5 13.5 A1.5 1.5 0 0 1 7.5 12 L8 13",
    "text-select": "M9 4 H15 M12 4 V20 M9 20 H15",
    "highlight": "M14 4 L20 10 L11 19 H6 V14 Z M4 21 H20 M12 6 L18 12",
    "underline": "M7 4 V11 A5 5 0 0 0 17 11 V4 M5 20 H19",
    "strike": "M16.5 7 A4.5 3.5 0 0 0 7.5 8 C7.5 11 16.5 11.5 16.5 15.5 A4.5 3.5 0 0 1 7.5 16.5 M4 12 H20",
    "squiggly": "M7 4 V10 A5 5 0 0 0 17 10 V4 M4 19 Q6 16 8 19 T12 19 T16 19 T20 19",
    "pen": "M4 20 L5 15 L16 4 L20 8 L9 19 Z M14 6 L18 10",
    "ink": "M3 17 C6 9 9 21 12 13 S17 7 21 11",
    "eraser": "M8 20 H20 M4 15 L13 6 L19 12 L12 19 H8 Z M8.5 10.5 L14.5 16.5",
    "line": "M5 19 L19 5",
    "arrow": "M5 19 L19 5 M11 5 H19 V13",
    "rect": "M4 6 H20 V18 H4 Z",
    "oval": "M12 5 A8 7 0 1 1 11.99 5 Z",
    "area": "M4 6 H20 V18 H4 Z M4 12 L10 6 M4 18 L16 6 M10 18 L20 8 M16 18 L20 14",
    "text": "M5 6 V4 H19 V6 M12 4 V20 M9 20 H15",
    "textbox": "M3 5 H21 V19 H3 Z M7 9 H17 M12 9 V16",
    "note": "M4 4 H20 V16 H13 L8 20 V16 H4 Z M8 9 H16 M8 12 H13",
    "comment": "M4 5 H20 V16 H10 L5 20 V16 H4 Z",
    "stamp": "M9 4 H15 L14 11 H10 Z M5 15 H19 V18 H5 Z M7 21 H17 M10 11 Q8 15 5 15 M14 11 Q16 15 19 15",
    "signature": "M3 17 C6 17 7 8 9 8 S9 17 11 17 S13 12 14 12 S15 16 17 16 L21 16 M3 21 H21",
    "image": "M4 5 H20 V19 H4 Z M4 16 L9 11 L13 15 L15 13 L20 18 M15 9.5 A1.5 1.5 0 1 1 14.99 9.5",
    "link": "M10 14 A4 4 0 0 1 10 8.5 L13 5.5 A4 4 0 0 1 18.5 11 L17 12.5 M14 10 A4 4 0 0 1 14 15.5 L11 18.5 A4 4 0 0 1 5.5 13 L7 11.5",
    "edit-text": "M4 20 H8 L19 9 L15 5 L4 16 Z M13 7 L17 11 M12 20 H20",
    "watermark": "M12 3 C12 3 6 10 6 14 A6 6 0 0 0 18 14 C18 10 12 3 12 3 Z M9 15 A3 3 0 0 0 12 18",
    "header": "M5 3 H19 V21 H5 Z M8 7 H16",
    "footer": "M5 3 H19 V21 H5 Z M8 17 H16",
    "number": "M5 3 H19 V21 H5 Z M10 14 L12 12.5 V18 M10.5 18 H13.5",
    "redact": "M4 7 H20 V11 H4 Z M4 14 H14 V18 H4 Z M17 14 L21 18 M21 14 L17 18",
    "snapshot": "M4 8 V5 H7 M17 5 H20 V8 M20 16 V19 H17 M7 19 H4 V16 M12 9.5 A2.5 2.5 0 1 1 11.99 9.5",
    "crop": "M7 3 V17 H21 M3 7 H17 V21",
    "rotate-left": "M4 4 V9 H9 M4.5 9 A8 8 0 1 1 6 16",
    "rotate-right": "M20 4 V9 H15 M19.5 9 A8 8 0 1 0 18 16",
    "delete": "M4 7 H20 M9 7 V4 H15 V7 M6 7 L7 20 H17 L18 7 M10 11 V16 M14 11 V16",
    "duplicate": "M8 8 H20 V20 H8 Z M16 8 V4 H4 V16 H8",
    "extract": "M6 3 H14 L18 7 V21 H6 Z M12 10 V17 M9 14 L12 17 L15 14",
    "insert": "M6 3 H14 L18 7 V21 H6 Z M12 10 V17 M8.5 13.5 H15.5",
    "blank-page": "M6 3 H14 L18 7 V21 H6 Z M14 3 V7 H18",
    "merge": "M6 4 V9 L12 14 V20 M18 4 V9 L12 14 M9 17 L12 20 L15 17",
    "split": "M12 4 V10 L6 15 V20 M12 10 L18 15 V20 M3 20 H9 M15 20 H21",
    "pages": "M4 4 H10 V10 H4 Z M14 4 H20 V10 H14 Z M4 14 H10 V20 H4 Z M14 14 H20 V20 H14 Z",
    "thumbs": "M5 3 H11 V11 H5 Z M5 13 H11 V21 H5 Z M14 5 H20 M14 8 H18 M14 15 H20 M14 18 H18",
    "bookmark": "M6 3 H18 V21 L12 16 L6 21 Z",
    "annots": "M4 5 H20 V16 H10 L5 20 V16 H4 Z M8 9 H16 M8 12 H12",
    "layers": "M12 3 L21 8 L12 13 L3 8 Z M3 12.5 L12 17.5 L21 12.5 M3 16.5 L12 21.5 L21 16.5",
    "form": "M4 4 H20 V20 H4 Z M7 8 H11 M7 12 H17 M7 16 H17 M14 7 H17 V9 H14 Z",
    "field-text": "M3 7 H21 V17 H3 Z M6 10 V14 M9 12 H13",
    "checkbox": "M4 4 H20 V20 H4 Z M8 12 L11 15 L16 9",
    "radio": "M12 4 A8 8 0 1 1 11.99 4 Z M12 9 A3 3 0 1 1 11.99 9 Z",
    "combo": "M3 7 H21 V17 H3 Z M15 7 V17 M16.5 11 L18 13 L19.5 11",
    "listbox": "M4 4 H20 V20 H4 Z M7 8 H17 M7 12 H17 M7 16 H13",
    "check": "M5 12 L10 17 L19 7",
    "cross": "M6 6 L18 18 M18 6 L6 18",
    "dot": "M12 8 A4 4 0 1 1 11.99 8 Z",
    "convert": "M4 8 H17 L13 4 M20 16 H7 L11 20",
    "word": "M6 3 H14 L18 7 V21 H6 Z M8.5 11 L9.8 17 L12 12.5 L14.2 17 L15.5 11",
    "excel": "M6 3 H14 L18 7 V21 H6 Z M9 11 L15 18 M15 11 L9 18",
    "ppt": "M6 3 H14 L18 7 V21 H6 Z M10 18 V11 H12.5 A2 2 0 0 1 12.5 15 H10",
    "img-file": "M6 3 H14 L18 7 V21 H6 Z M8 18 L11 14 L13 16 L14.5 14.5 L16 18 Z",
    "txt": "M6 3 H14 L18 7 V21 H6 Z M9 11 H15 M9 14 H15 M9 17 H13",
    "html": "M6 3 H14 L18 7 V21 H6 Z M10 12 L8 14.5 L10 17 M14 12 L16 14.5 L14 17",
    "xml": "M6 3 H14 L18 7 V21 H6 Z M9 12 L15 18 M15 12 L9 18",
    "grid": "M4 4 H10 V10 H4 Z M14 4 H20 V10 H14 Z M4 14 H10 V20 H4 Z M14 14 H20 V20 H14 Z",
    "list": "M8 6 H20 M8 12 H20 M8 18 H20 M4 6 H4.5 M4 12 H4.5 M4 18 H4.5",
    "md": "M3 6 H21 V18 H3 Z M6 15 V9 L8.5 12 L11 9 V15 M15.5 9 V15 M13.5 13 L15.5 15 L17.5 13",
    "pdf": "M6 3 H14 L18 7 V21 H6 Z M14 3 V7 H18 M8.5 17 V12 H10 A1.4 1.4 0 0 1 10 14.8 H8.5 M12.5 17 V12 H13.5 A2.3 2.5 0 0 1 13.5 17 Z",
    "to-pdf": "M6 3 H14 L18 7 V21 H6 Z M12 9 V17 M9 14 L12 17 L15 14",
    "compress": "M12 3 V9 M9 6 L12 9 L15 6 M12 21 V15 M9 18 L12 15 L15 18 M4 12 H20",
    "lock": "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11 M12 14.5 V16.5",
    "unlock": "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15 6.5 M12 14.5 V16.5",
    "shield": "M12 3 L19 6 V11 C19 16 15.5 19.5 12 21 C8.5 19.5 5 16 5 11 V6 Z M9 12 L11 14 L15 10",
    "ocr": "M4 8 V5 H7 M17 5 H20 V8 M20 16 V19 H17 M7 19 H4 V16 M8 15 L10 9 L12 15 M8.8 13 H11.2 M14 9 V15 H16.5",
    "speak": "M4 9 H8 L13 5 V19 L8 15 H4 Z M16 9 A4 4 0 0 1 16 15 M18.5 6.5 A7.5 7.5 0 0 1 18.5 17.5",
    "certificate": "M4 4 H20 V15 H13 M7 8 H17 M7 11 H12 M17 13 A3 3 0 1 1 16.99 13 Z M15 18 L14 22 L17 20.5 L20 22 L19 18",
    "verified": "M12 3 L19 6 V11 C19 16 15.5 19.5 12 21 C8.5 19.5 5 16 5 11 V6 Z M8.5 12 L11 14.5 L15.5 9.5",
    "ocr-area": "M4 8 V4 H8 M16 4 H20 V8 M20 16 V20 H16 M8 20 H4 V16 M8 9 H16 M8 12 H16 M8 15 H13",
    "inspector": "M3 4 H21 V20 H3 Z M15 4 V20 M17.5 8 H19 M17.5 11 H19 M17.5 14 H19 M6 9 H12 M6 13 H10",
    "compare": "M3 4 H10 V20 H3 Z M14 4 H21 V20 H14 Z M12 2 V22 M5.5 9 H7.5 M16.5 9 H18.5 M16.5 13 H18.5",
    "stop": "M7 7 H17 V17 H7 Z",
    "play": "M8 5.5 L18.5 12 L8 18.5 Z",
    "pause": "M9 6 V18 M15 6 V18",
    "batch": "M7 7 H19 V19 H7 Z M4 16 V4 H16",
    "info": "M12 3 A9 9 0 1 1 11.99 3 Z M12 11 V16 M12 8 V8.2",
    "metadata": "M6 3 H14 L18 7 V21 H6 Z M9 12 H15 M9 15 H15 M9 18 H12",
    "first": "M7 5 V19 M18 6 L11 12 L18 18",
    "prev": "M15 6 L9 12 L15 18",
    "next": "M9 6 L15 12 L9 18",
    "last": "M17 5 V19 M6 6 L13 12 L6 18",
    "fit-width": "M4 5 V19 M20 5 V19 M7 12 H17 M10 9 L7 12 L10 15 M14 9 L17 12 L14 15",
    "fit-page": "M6 3 H18 V21 H6 Z M9 8 L12 5 L15 8 M9 16 L12 19 L15 16",
    "single": "M7 3 H17 V21 H7 Z",
    "double": "M3 4 H11 V20 H3 Z M13 4 H21 V20 H13 Z",
    "continuous": "M7 2 H17 V10 H7 Z M7 13 H17 V21 H7 Z",
    "present": "M3 4 H21 V16 H3 Z M12 16 V20 M8 21 H16 M10 8 L15 10 L10 12 Z",
    "fullscreen": "M4 9 V4 H9 M15 4 H20 V9 M20 15 V20 H15 M9 20 H4 V15",
    "autoscroll": "M12 3 V21 M7 16 L12 21 L17 16 M9 7 L12 4 L15 7",
    "sun": "M12 8 A4 4 0 1 1 11.99 8 Z M12 2 V4 M12 20 V22 M2 12 H4 M20 12 H22 M4.9 4.9 L6.3 6.3 M17.7 17.7 L19.1 19.1 M4.9 19.1 L6.3 17.7 M17.7 6.3 L19.1 4.9",
    "moon": "M20 14.5 A8 8 0 1 1 9.5 4 A6.5 6.5 0 0 0 20 14.5 Z",
    "sidebar": "M3 4 H21 V20 H3 Z M9 4 V20",
    "eye": "M2 12 C5 6 19 6 22 12 C19 18 5 18 2 12 Z M12 9 A3 3 0 1 1 11.99 9 Z",
    "eye-off": "M2 12 C5 6 19 6 22 12 C19 18 5 18 2 12 Z M4 4 L20 20",
    "palette": "M12 3 A9 9 0 1 0 12 21 C13.5 21 13.5 19 12.5 18 C11.5 17 12.5 15.5 14 15.5 H16 A5 5 0 0 0 21 10.5 C21 6.5 17 3 12 3 Z M7.5 11 V11.2 M10 7 V7.2 M15 7 V7.2",
    "folder": "M3 6 V19 H21 V8 H11 L9 6 Z",
    "recent": "M12 4 A8 8 0 1 1 11.99 4 Z M12 8 V12 L15 14",
    "settings": "M12 9 A3 3 0 1 1 11.99 9 Z M12 2 V5 M12 19 V22 M2 12 H5 M19 12 H22 M4.9 4.9 L7 7 M17 17 L19.1 19.1 M4.9 19.1 L7 17 M17 7 L19.1 4.9",
    "file": "M6 3 H14 L18 7 V21 H6 Z M14 3 V7 H18",
    "new": "M6 3 H14 L18 7 V21 H6 Z M12 10 V17 M8.5 13.5 H15.5",
    "app": "M6 2.5 H14.5 L19 7 V21.5 H6 Z M14.5 2.5 V7 H19 M9 16 L11 11 L13 14 L14.5 12.5 L16 16",
    "copy": "M8 8 H20 V20 H8 Z M16 8 V4 H4 V16 H8",
    "properties": "M4 6 H14 M18 6 H20 M4 12 H8 M12 12 H20 M4 18 H14 M18 18 H20 M14 4 V8 M8 10 V14 M14 16 V20",
    "flatten": "M3 12 L12 7 L21 12 L12 17 Z M3 16 L12 21 L21 16",
    "ai": "M12 3 L13.8 9.2 L20 11 L13.8 12.8 L12 19 L10.2 12.8 L4 11 L10.2 9.2 Z",
}


_cache = {}


def icon(name: str, color: str | None = None, size: int = 48) -> QIcon:
    color = color or theme.colors()["text"]
    key = (name, color, size)
    if key in _cache:
        return _cache[key]
    d = P.get(name, P["file"])
    fill = "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{d}" fill="{fill}" '
           f'stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    ic = QIcon()
    rend = QSvgRenderer(QByteArray(svg.encode()))
    for px in (size, size * 2):          # 2× para pantallas HiDPI (escala 150–300 %)
        pm = QPixmap(px, px)
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.Antialiasing)
        rend.render(q, QRectF(0, 0, px, px))
        q.end()
        ic.addPixmap(pm)
    _cache[key] = ic
    return ic


def clear_cache():
    _cache.clear()


def app_icon() -> QIcon:
    """Icono de la aplicación: el del tema (instalado por el paquete) o el SVG incluido."""
    from pathlib import Path
    from .. import APP_ID
    ic = QIcon.fromTheme(APP_ID)
    if ic.isNull():
        ic = QIcon(str(Path(__file__).resolve().parents[1] / "data" / f"{APP_ID}.svg"))
    return ic
