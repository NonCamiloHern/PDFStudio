# Licencias de terceros

PDF Studio se distribuye bajo **AGPL-3.0-or-later** (ver `LICENSE`). Es una consecuencia de
PyMuPDF/MuPDF, que está bajo AGPL-3.0 (o licencia comercial de Artifex): distribuir PDF Studio
con PyMuPDF exige publicar el código fuente completo bajo AGPL, o adquirir la licencia comercial.

| Componente | Licencia | Uso |
|---|---|---|
| PyMuPDF / MuPDF 1.28 | AGPL-3.0 (o comercial Artifex) | Motor PDF (enlazado) |
| PySide6 / Qt 6.12 / shiboken6 | LGPL-3.0 (o GPL-2/3) | Interfaz (enlazado dinámico) |
| python-docx 1.2 | MIT | Exportar a Word |
| openpyxl 3.1 | MIT | Exportar a Excel |
| python-pptx 1.0 | MIT | Exportar a PowerPoint |
| pyHanko 0.38 / pyhanko-certvalidator 0.33 | MIT | Firmas digitales PAdES y validación |
| cryptography, asn1crypto, oscrypto, tzlocal | Apache-2.0/BSD / MIT / MIT / MIT | Dependencias de pyHanko |
| lxml, Pillow, XlsxWriter, typing_extensions | BSD / HPND / BSD / PSF | Dependencias transitivas |
| Tesseract OCR (+ spa/eng) | Apache-2.0 | Programa externo (opcional) |
| LibreOffice | MPL-2.0 | Programa externo para Office→PDF (opcional) |
| speech-dispatcher / espeak-ng | GPL-2.0+ / GPL-3.0+ | Programa externo para voz (opcional) |

- Iconos: dibujados para este proyecto (`pdfstudio/ui/icons.py`), misma licencia que el proyecto.
- Fuentes: se usan las del sistema; no se incluye ninguna.
- Qt (LGPL): PySide6 se usa como biblioteca dinámica sustituible. En RPM se usarán los paquetes
  de Fedora (`python3-pyside6`, `python3-pymupdf`).
- pyHanko (MIT) y sus dependencias son compatibles con AGPL-3.0.
