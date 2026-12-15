# PDF Studio 1.0

Editor PDF nativo para Fedora / KDE Plasma 6 / Wayland, escrito en Python con PySide6 y PyMuPDF.
Sin Wine ni Electron. Objetivo: la funcionalidad de PDFgear con una interfaz sobria (temas Claro, Oscuro y Tahoe Blue).

## Instalar y ejecutar
Paquetes (ver `packaging/`):
```bash
packaging/rpm/build.sh                 # build/rpm/RPMS/noarch/pdfstudio-1.0.0-1.fc45.noarch.rpm
sudo dnf install ./build/rpm/RPMS/noarch/pdfstudio-*.noarch.rpm
packaging/flatpak/build-bundle.sh      # build/flatpak/pdfstudio-1.0.0.flatpak (runtime KDE 6.10)
flatpak install --user build/flatpak/pdfstudio-1.0.0.flatpak
```
El RPM instala lanzador, asociación con PDF, icono, metainfo y el submenú «PDF Studio» de Dolphin
(convertir a Word/Excel/Markdown/texto, comprimir, OCR, numerar). Las preferencias
(`~/.config/PDFStudio/`) se conservan al actualizar y desinstalar.
Desde el código:
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python main.py [archivo.pdf ...]
```
Línea de órdenes: `pdfstudio --version`, `pdfstudio --list-ops`,
`pdfstudio --batch export:DOCX *.pdf [--out carpeta] [--headless]`, `pdfstudio --new-session`.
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
F4 panel · Ctrl+Mayús+I inspector de propiedades · F5 presentación · F11 pantalla completa · Ctrl+Mayús+D tema · Ctrl+, preferencias · Esc salir de herramienta.
Todos se pueden cambiar en Preferencias → Atajos.

Edición integrada: herramienta «Editar» y doble clic sobre un párrafo. Enter inserta línea,
Ctrl+Intro o clic fuera confirma, Esc cancela; Ctrl+B / Ctrl+I aplican negrita/cursiva a la
selección (estilos mixtos). Funciona también con texto girado y en páginas rotadas.

Selección de texto: arrastrar entre páginas selecciona el texto intermedio; copiar, resaltar,
subrayar, tachar o redactar la selección es una sola operación deshacible.

## Novedades 1.0
- Primera versión estable (ver `CHANGELOG.md`; sumas en `SHA256SUMS`).
- **Tema Tahoe Blue** (Preferencias → General → Tema): azul profundo con «vidrio líquido» simulado
  mediante degradados y transparencias estáticas, sin desenfoque ni animaciones. Claro y Oscuro no
  cambian y los colores del PDF nunca se alteran. Ctrl+Mayús+D sigue alternando Claro/Oscuro.

## Novedades 0.9
- **Paquetes** RPM (Fedora 45) y Flatpak (KDE 6.10) verificados instalándolos de verdad.
- **Escritorio**: ID `io.github.noncamilohern.PDFStudio` (app_id de Wayland), icono SVG, PDF/EPUB/XPS,
  menú de Dolphin, archivos recientes de KDE/freedesktop.
- **Preferencias** (menú → Preferencias, Ctrl+,): tema claro/oscuro/según el sistema, restaurar sesión
  (pestañas, página y zoom; geometría recolocada si falta un monitor), copia de recuperación, idiomas OCR,
  servidor de sellado de tiempo, validación en línea y **atajos personalizables** con detección de conflictos.
- **Firmas**: sello de tiempo RFC 3161 (PAdES B-T), certificado propio comprobado antes de firmar
  (vigencia y uso), validación de vigencia/emisor y revocación OCSP/CRL opcional.
- **Word/Excel** fieles a la maqueta (márgenes, posiciones, alineación, interlineado, listas, tablas;
  números con formato de moneda/porcentaje), medidos con LibreOffice.
- **Seguridad**: enlaces solo http/https/mailto, contraseñas fuera de la línea de órdenes, copias de
  recuperación privadas, PDF malformados o maliciosos sin bloqueos; arranque en 0,3 s y CPU en reposo nula.

## Novedades 0.8
- **Firma digital PAdES** (Proteger → Firma digital): certificado PKCS#12 (.p12/.pfx) o uno
  autofirmado creado en la aplicación; firma visible (dibujando el área), invisible o en un campo
  de firma existente; certificación opcional. **Validar firmas**: integridad, validez
  criptográfica, cambios posteriores y confianza (autoridades del sistema o certificados importados).
- **OCR** con idiomas instalados de tesseract, por páginas (actual, selección, rango) y
  **OCR de área** (Herramientas): el texto reconocido se añade como capa buscable y se copia.
- **Inspector de propiedades** (panel derecho): anotaciones (autor, comentario, color, opacidad,
  grosor, posición), imágenes (datos, posición/tamaño numéricos, sustituir, girar, voltear, grises,
  brillo, contraste, invertir, extraer) y campos (nombre, descripción, obligatorio, solo lectura,
  opciones). Sin selección: datos de la página y del documento.
- **Comparar** (Herramientas): diferencias de texto por palabras (tolerante a cambios de página),
  páginas añadidas/eliminadas y diferencias visuales; informe PDF lado a lado.
- **Lotes** con progreso por archivo, estado de cada archivo y cancelación limpia.
- **PowerPoint** sin solapamientos; **Markdown** con tablas sin bordes y perfiles fiel/LLM.

## PDF a Markdown
Inicio → «PDF a Markdown», Convertir → Markdown, o en lotes. Motor propio (`core/markdown.py`):
encabezados (tamaño de fuente, negrita y esquema), párrafos unidos entre columnas y páginas,
orden de lectura multicolumna, tablas validadas, listas, enlaces, negrita/cursiva, imágenes y
figuras a la carpeta `<nombre>_imagenes`, OCR automático de páginas escaneadas (tesseract),
eliminación de cabeceras/pies repetidos y números de página, referencias `<!-- página N -->`,
front matter YAML y división por capítulos o rangos de páginas. No resume ni inventa texto.
Detecta tablas sin bordes (también en páginas apaisadas), encabezados numerados («2.1 …») o en
mayúsculas con jerarquía normalizada. Perfiles: **Fiel** (formato, imágenes, referencias de página)
y **Optimizado para LLM** (texto compacto sin énfasis, llamadas de cita, imágenes ni comentarios).

## Estado
Ver `ROADMAP.md` (incluye las limitaciones conocidas) (funciones verificadas, experimentales y pendientes) y `CLAUDE.md` (arquitectura).

## Licencia
AGPL-3.0-or-later (ver `LICENSE` y `THIRD_PARTY.md`), requerida por PyMuPDF/MuPDF.
