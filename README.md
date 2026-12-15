# PDF Studio 0.6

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
Ctrl+Intro o clic fuera confirma, Esc cancela.

## Estado
Ver `ROADMAP.md` (funciones verificadas, experimentales y pendientes) y `CLAUDE.md` (arquitectura).

## Licencia
AGPL-3.0-or-later (ver `LICENSE` y `THIRD_PARTY.md`), requerida por PyMuPDF/MuPDF.
