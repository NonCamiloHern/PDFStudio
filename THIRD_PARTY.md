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
| aiohttp, yarl, multidict, frozenlist, propcache, aiosignal, aiohappyeyeballs, attrs, idna, uritools | Apache-2.0 / MIT / BSD / PSF | Dependencias de pyhanko-certvalidator (OCSP/CRL/TSA) |
| certifi | MPL-2.0 | Raíces de confianza de respaldo (se prefieren las del sistema) |
| cffi, pycparser, et-xmlfile | MIT-0 / BSD / MIT | Dependencias transitivas |
| Tesseract OCR (+ spa/eng) | Apache-2.0 | Programa externo (opcional) |
| LibreOffice | MPL-2.0 | Programa externo para Office→PDF (opcional) |
| speech-dispatcher / espeak-ng | GPL-2.0+ / GPL-3.0+ | Programa externo para voz (emergencia, opcional) |
| sherpa-onnx 1.12.40 (+ ONNX Runtime) | Apache-2.0 (+ MIT) | Motor de voz neuronal; descarga opcional a ~/.local/share/pdfstudio/voices, no incluido en los paquetes |
| Kokoro 82M multilingüe v1.0 (int8) | Apache-2.0 | Modelo y voces naturales es/en (descarga opcional) |
| Voces Piper es_ES davefx / es_MX claude | CC0-1.0 / Apache-2.0 | Voces ligeras alternativas (descarga opcional) |
| pw-play (pipewire-utils) / paplay / aplay | MIT / LGPL / LGPL | Reproducción de audio (programa externo) |

- Iconos: dibujados para este proyecto (`pdfstudio/ui/icons.py`), misma licencia que el proyecto.
- Fuentes: se usan las del sistema; no se incluye ninguna.
- Qt (LGPL): PySide6 se usa como biblioteca dinámica sustituible. En RPM se usarán los paquetes
  de Fedora (`python3-pyside6`, `python3-pymupdf`).
- pyHanko (MIT) y sus dependencias son compatibles con AGPL-3.0.

## Auditoría (0.9; revisada para 1.0.0: sin dependencias nuevas)
Cierre completo de dependencias de Python revisado con `importlib.metadata`
(prueba `test_dependency_licenses_compatible`): todas las licencias son compatibles con
AGPL-3.0-or-later (MIT, BSD, Apache-2.0, PSF, MPL-2.0, HPND/MIT-CMU, LGPL/GPL de Qt).
El paquete RPM incluye en `/usr/lib/pdfstudio/vendor` solo las bibliotecas que Fedora 45 no
empaqueta (pyHanko, pyhanko-certvalidator, python-docx, python-pptx); sus licencias se instalan
en `/usr/share/licenses/pdfstudio/vendor`.
