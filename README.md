# PDF Studio 0.7

Editor PDF nativo para Fedora / KDE Plasma 6 / Wayland, escrito en Python con PySide6 y PyMuPDF.
Sin Wine ni Electron. Objetivo: la funcionalidad de PDFgear con una interfaz sobria (claro/oscuro).

## Instalar y ejecutar
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python main.py [archivo.pdf ...]
```
Opcional: `sudo dnf install tesseract tesseract-langpack-spa libreoffice speech-dispatcher`
(OCR, Office→PDF y lectura en voz alta).

## Pruebas
```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
```

## Atajos
Ctrl+O abrir · Ctrl+S guardar · Ctrl+Mayús+S guardar como · Ctrl+P imprimir · Ctrl+W cerrar ·
Ctrl+Z / Ctrl+Y deshacer/rehacer · Ctrl+F buscar (F3 siguiente) · Ctrl+R reemplazar ·
Ctrl+E editar texto · Ctrl+H mano · Supr borrar selección · Ctrl+rueda zoom · Ctrl+0 ajustar ·
F4 panel · F5 presentación · F11 pantalla completa · Ctrl+Mayús+D tema · Esc salir de herramienta.

Edición integrada: herramienta «Editar» y doble clic sobre un párrafo. Enter inserta línea,
Ctrl+Intro o clic fuera confirma, Esc cancela; Ctrl+B / Ctrl+I aplican negrita/cursiva a la
selección (estilos mixtos). Funciona también con texto girado y en páginas rotadas.

Selección de texto: arrastrar entre páginas selecciona el texto intermedio; copiar, resaltar,
subrayar, tachar o redactar la selección es una sola operación deshacible.

## PDF a Markdown
Inicio → «PDF a Markdown», Convertir → Markdown, o en lotes. Motor propio (`core/markdown.py`):
encabezados (tamaño de fuente, negrita y esquema), párrafos unidos entre columnas y páginas,
orden de lectura multicolumna, tablas validadas, listas, enlaces, negrita/cursiva, imágenes y
figuras a la carpeta `<nombre>_imagenes`, OCR automático de páginas escaneadas (tesseract),
eliminación de cabeceras/pies repetidos y números de página, referencias `<!-- página N -->`,
front matter YAML y división por capítulos o rangos de páginas. No resume ni inventa texto.

## Estado
Ver `ROADMAP.md` (funciones verificadas, experimentales y pendientes) y `CLAUDE.md` (arquitectura).

## Licencia
AGPL-3.0-or-later (ver `LICENSE` y `THIRD_PARTY.md`), requerida por PyMuPDF/MuPDF.
