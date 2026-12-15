# CLAUDE.md — PDF Studio

Editor PDF nativo (alternativa a PDFgear) para Fedora/KDE Plasma 6/Wayland.
Python 3.15 + PySide6 + PyMuPDF. Sin Wine ni Electron. Idioma de UI y docs: español.
Estado y pendientes: **ROADMAP.md** (leer antes de trabajar; actualizar al cerrar cada etapa).

## Reglas permanentes
- Reutilizar módulos existentes; no duplicar lógica. No eliminar funciones. Ningún botón sin acción.
- Implementar → ejecutar → probar. Nada se marca «verificado» en ROADMAP sin prueba automática
  o comprobación gráfica real.
- Un commit por etapa (mensajes en español). Respuestas breves; editar archivos, no pegar código.
- Prioridades: estabilidad → arquitectura → edición integrada → UI → anotaciones → organización →
  herramientas avanzadas → RPM/Flatpak.
- `import pymupdf` (nunca `fitz`). Importar `pdfstudio.core` aplica los parches de `core/compat.py`.

## Ejecutar y probar
- App: `.venv/bin/python main.py [archivo.pdf]` (o `python -m pdfstudio`).
- Pruebas: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` (núcleo + GUI con QTest).
- `QTest.keyClicks` solo admite ASCII (usar `insertPlainText` para acentos).
- Captura gráfica real: lanzar con `QT_QPA_PLATFORM=wayland` y `w.grab().save(...)` desde un QTimer.

## Arquitectura (pdfstudio/)
- `core/` sin Qt: `document.py` (historial, guardado atómico, recuperación), `ops.py` (anotaciones,
  páginas, formularios, imágenes, redacción, marcadores, OCR-capa), `textedit.py` (edición de
  párrafos con estilos mixtos y texto girado; maquetación propia `layout`), `convert.py`
  (Office/texto/imágenes; usa el orden de lectura de `markdown.reading_order`), `markdown.py`
  (PDF→Markdown: orden XY, encabezados, tablas validadas, OCR, división), `tools.py`
  (compresión/OCR por páginas o regiones/cifrado/lotes con escritura atómica), `sign.py` (firmas
  PAdES con pyHanko: PKCS#12, autofirmado, validación), `compare.py` (diferencias de texto y
  visuales, informe lado a lado), `compat.py`.
- `worker.py`: proceso aparte para OCR, conversiones, lotes y comparación (protocolo
  PROGRESS/SUB/ITEM/RESULT/CANCELED/ERROR; SIGTERM = cancelar: solo marca y se comprueba en cada
  mensaje de progreso, porque una excepción dentro de una llamada de C de MuPDF se pierde).
- `ui/`: `mainwindow.py` (barra superior, cinta, barra inferior, acciones), `docview.py`
  (controlador por documento), `viewer.py` (visor virtualizado), `render.py` (render bajo demanda
  + LRU dentro de un presupuesto compartido por todas las pestañas), `inspector.py` (panel de
  propiedades), `panels.py`, `editors.py`, `dialogs.py`, `home.py`, `theme.py`, `icons.py`, `tasks.py`.

## Invariantes técnicas (no romper)
- **Toda modificación del PDF pasa por `Document.edit(nombre, fn, pages)`** (operación del journal
  de MuPDF) o `Document.structural()` si injerta otro PDF (`insert_pdf`, `show_pdf_page`).
  Fuera de una operación el journal lanza «Can't alter an object other than in an operation».
- En el journal NO usar: `Document.set_toc` (usar `ops.write_toc`), `Document.new_page`
  (usar `compat.new_page`), `insert_pdf`. `get_textpage` está parcheado para no tocar la rotación.
- Tras deshacer, MuPDF conserva cachés de recursos (fuentes, imágenes, espacios de color): la
  siguiente `edit()` se hace sobre una copia (`_edit_rebased`, marca `doc._ps_stale`). Tras
  undo/redo de journal se llama a `init_doc()` (metadatos y esquema cacheados por PyMuPDF).
- No usar `get_text(sort=True)` para exportar: mezcla líneas de texto vertical y columnas; usar
  `convert._ordered_blocks` / `markdown.reading_order`.
- Conservar la referencia a `page` mientras se usan sus `Annot`/`Widget` (si no: «not bound»).
- Sellos/firmas: mover con la clave `/Rect` (no `update()`, que borra la imagen).
  Tinta/línea/polígono: recrear con vértices transformados (`ops.transform_annot`).
- Imágenes del contenido: mover/borrar reescribiendo su operador `Do` (`ops._rewrite_image_do`).
- Ningún widget se destruye dentro de su propio manejador de eventos: señales diferidas con
  `QTimer.singleShot(0, …)` y `deleteLater()`. El visor es un único widget (no hay un widget por
  página): así se eliminó el antiguo «RuntimeError: Sheet already deleted».
- PyMuPDF no es seguro entre hilos: render en el hilo principal, incremental (1 página por vuelta
  del bucle); trabajo pesado en `worker.py` vía `ui/tasks.Task` (QProcess).
- Coordenadas: PyMuPDF sin rotar (origen arriba-izquierda); la vista aplica
  `rotation_matrix`/`derotation_matrix` (`PageView.to_view/from_view`). Tras recortar, las
  coordenadas son relativas al cropbox.
- Firmas digitales: se firma/valida sobre los bytes del archivo en disco si no hay cambios
  (reescribir con `save` invalida las firmas; «Guardar como» sin cambios copia el archivo).
- Imágenes: `ops.edit_image`/`replace_image` devuelven (rect, xref) nuevos; actualizar `sel_obj`.
- Licencia del proyecto: AGPL-3.0-or-later (obligada por PyMuPDF). Ver THIRD_PARTY.md antes de
  añadir dependencias.
