# ROADMAP — PDF Studio

Última actualización: 2026-12-15 · versión 0.8.0 · 78 pruebas automáticas (núcleo, conversiones, Markdown, GUI; 17 nuevas en `test_v08.py`).
Leyenda: **Verificado** = prueba automática (`pdfstudio/tests`) o comprobación gráfica real en Wayland.
**Experimental** = implementado y probado a mano o parcialmente. **Pendiente** = no implementado.

## Errores críticos de 0.5
| Error | Estado |
|---|---|
| `RuntimeError: Sheet already deleted` en `mouseReleaseEvent` | **Resuelto por diseño**: visor único virtualizado (no hay widgets por página que se destruyan); señales diferidas; editores retirados con `deleteLater`. Probado: editar, deshacer con editor abierto, clic fuera, cerrar pestaña. |
| Reconstrucción completa tras cada edición | **Resuelto**: invalidación por página (`page_key`) y render incremental. |
| Historial con copias completas (12 estados) | **Resuelto**: journal de MuPDF (O(cambio)); épocas solo para injertos de otro PDF. |
| `import fitz` | **Resuelto**: `import pymupdf` en todo el código. |
| Edición de texto con fuente aproximada (Helvetica) | **Resuelto**: fuente incrustada → equivalente del sistema → base-14. |

## Verificado
- **Arquitectura**: núcleo sin Qt (`core/`), proceso de trabajo (`worker.py`), UI modular (`ui/`).
- **Historial**: deshacer/rehacer ilimitado por journal, a través de operaciones estructurales; nombre de la operación en el tooltip.
- **Guardado atómico** (temporal + fsync + verificación + rename), guardar sobre sí mismo, «Guardar como», reapertura con anotaciones.
- **Recuperación automática** cada 45 s (`~/.local/share/pdfstudio/recovery`), restauración al iniciar, borrado al guardar/cerrar.
- **Cambios pendientes**: aviso Guardar/Descartar/Cancelar al cerrar pestaña o ventana.
- **Visor**: desplazamiento continuo, página simple/doble, modo no continuo, zoom (rueda+Ctrl anclado al cursor, ajustar ancho/página), miniaturas reales perezosas, varios documentos en pestañas, documento de 1500 páginas abre < 3 s.
- **Selección de texto** por palabras, también entre páginas (arrastre que cruza páginas; copiar, resaltar, subrayar, tachar y redactar en una sola operación deshacible); copia (Ctrl+C); búsqueda incremental con resultados y resaltado (F3/Mayús+F3).
- **Presentación** (F5, flechas, Esc), **desplazamiento automático**, **captura** de área al portapapeles, **impresión** (rasterizada ≤300 ppp) probada a PDF.
- **Edición integrada** (herramienta Editar / Ctrl+E, doble clic): recuadro tipo Word sobre el párrafo; conserva fuente, tamaño, color, posición, interlineado y justificación; **estilos mixtos** por tramo (Ctrl+B/Ctrl+I en el editor enriquecido); **texto girado** (cualquier ángulo) y páginas rotadas; **prevención de solapamientos** (reduce la escala hasta el 80 % si chocaría con el contenido inferior y avisa si aun así desborda); segmenta bloques en párrafos (fusiona tramos de la misma línea escritos por separado); Enter = nueva línea, Ctrl+Enter/clic fuera = confirmar, Esc = cancelar. Reemplazar texto (Ctrl+R) en página o documento.
- **Objetos**: mover/redimensionar/eliminar imágenes del contenido sin recodificarlas (reescritura del operador `Do`); insertar imágenes, enlaces (URL/página) y seguirlos.
- **Marcas de agua** (texto girado o imagen), **encabezados, pies, numeración** ({n}, {total}, rangos).
- **Anotaciones**: resaltado, subrayado, tachado, área, dibujo libre, línea, flecha, rectángulo, óvalo, notas, texto libre (editor integrado), sellos; color/opacidad/grosor desde la barra de propiedades (también sobre la selección); mover, redimensionar, ocultar, eliminar, propiedades.
- **Firmas**: dibujada/escrita/imagen guardadas localmente (`~/.local/share/pdfstudio/signatures`, permisos 600); colocación como sello movible y redimensionable sin perder la imagen (Mayús para mantener proporción: experimental).
- **Formularios**: detección y resaltado de campos; rellenar texto/casilla/desplegable; crear texto, casilla, opción, desplegable, lista, campo de firma.
- **Páginas**: cuadrícula con selección múltiple y arrastrar para reordenar, insertar en blanco/desde archivo, duplicar, extraer, eliminar, girar, recortar (márgenes o área), dividir, unir.
- **Marcadores**: ver, añadir, renombrar, eliminar, anidados; deshacibles.
- **Conversiones** (proceso aparte): Word (párrafos, estilos, tablas, imágenes, orden de lectura por columnas), Excel (tablas + texto restante en orden; sin fórmulas inyectadas), PowerPoint (fondo gráfico + cuadros de texto editables con estilo y giro), PNG, JPEG, TXT y RTF (orden de lectura; texto vertical sin mezclar), HTML, XML; TXT/imágenes/Office → PDF. Fidelidad medida con 4 documentos reales (artículos a 2 columnas, guías clínicas con tablas, 69 págs. con tablas apaisadas): cobertura de palabras DOCX 98–100 %, XLSX 99,9–100 %, PPTX 100 %, TXT 100 %, RTF/HTML ≈100 %.
- **PDF a Markdown** (`core/markdown.py`, motor propio; PyMuPDF4LLM ≥ 0.4 exige onnxruntime, inexistente para Python 3.15, y la 0.3 deja saltos de línea duros y cabeceras repetidas): encabezados (tamaño/negrita/esquema, hasta 3 niveles), párrafos unidos entre columnas y páginas, orden multicolumna (cortes XY), tablas validadas (las dudosas salen como texto, nunca corruptas), listas, enlaces, negrita/cursiva, superíndices, imágenes y figuras vectoriales a carpeta asociada (deduplicadas), OCR automático por página (tesseract spa+eng, filtro de ruido), quitar cabeceras/pies/números de página repetidos, `<!-- página N -->`, front matter YAML, división por capítulos (esquema/encabezados) o rangos. En inicio, cinta Convertir y lotes. Probado: artículos científicos (cobertura 95–99,7 % de las palabras; lo restante son cabeceras/pies eliminados), tablas complejas, escaneado (99,1 % con OCR), libro de 1200 págs. dividido en 13 archivos (< 90 s), guía de 202 págs. en 6,4 s.
- **Avanzadas**: OCR español/inglés con capa invisible buscable (tesseract), compresión en 3 niveles, cifrado AES-256 y apertura con contraseña, redacción segura (texto, imágenes por píxeles y vectores), procesamiento por lotes.
- **UI (rediseño 0.7, referencias Acrobat/PDFelement con estética macOS)**: inicio con barra lateral (Abrir PDF, menú Crear PDF, navegación Inicio/Todas las herramientas/Recientes), herramientas rápidas en tarjetas con insignia SVG y descripción, recientes en tabla (miniatura, carpeta, fecha, tamaño) o cuadrícula; categorías centradas con subrayado de acento; cinta compacta con icono y texto en horizontal que pasa a solo iconos si no cabe; barra inferior con navegación de página centrada, tamaño de página y deslizador de zoom; flechas SVG uniformes; claro/oscuro (Ctrl+Mayús+D) comprobado en Wayland.
- **Antes experimentales, ahora con prueba automática**: lectura en voz alta (orden de páginas, parada al final, conmutador), Office→PDF con LibreOffice, abrir cifrado y quitar contraseña, propiedades, borrar metadatos, aplanar (deshacible), diálogos de firma (dibujar/escribir/imagen sin fondo/eliminar, permisos 600), arrastrar y soltar, abrir PNG/EPUB/XPS, editar campos (mover/borrar), mostrar/ocultar campos y anotaciones.

## Nuevo en 0.8 (verificado: `pdfstudio/tests/test_v08.py` + capturas reales en Wayland)
- **Firma digital PAdES** (`core/sign.py`, pyHanko 0.38): PKCS#12 con contraseña, certificado autofirmado
  (RSA 3072, permisos 600 en `~/.local/share/pdfstudio/certificates`), firma visible (dibujar área, también
  página girada), invisible o en campo existente, certificación (DocMDP). Validación: íntegra/válida/cambios
  posteriores/confianza (CA del sistema + certificados importados en el diálogo). Detecta alteración de bytes;
  segunda firma conserva la primera; «Guardar como» sin cambios conserva las firmas (copia exacta).
- **Markdown**: tablas sin bordes (canales verticales comunes; descarta texto a columnas, listas y prosa por
  continuidad en minúscula) también en páginas apaisadas; encabezados numerados (`2.1`, `5 |`) y en mayúsculas;
  jerarquía normalizada (sin saltos de nivel); perfiles **fiel** / **LLM** (sin énfasis, superíndices de cita,
  imágenes ni comentarios). Evaluado con 35 PDF reales: mismo número de palabras, +12 tablas válidas.
- **OCR**: idiomas instalados (`tesseract --list-langs`), página actual/selección/rango, resolución, y
  herramienta **OCR de área** (capa buscable + texto al portapapeles y diálogo). Coordenadas correctas en
  páginas giradas.
- **Inspector de propiedades** (`ui/inspector.py`, Ctrl+Mayús+I, visibilidad persistente): anotaciones,
  imágenes, campos (nombre, descripción, obligatorio, solo lectura, opciones) y página/documento.
- **Imágenes existentes**: sustituir (proporción conservada), girar 90°, voltear, grises, brillo, contraste,
  invertir, extraer, posición/tamaño numéricos; todo deshacible. Eliminar una imagen quita también su
  recurso (antes los datos quedaban en el archivo guardado).
- **PowerPoint**: interlineado exacto (distancia perpendicular entre líneas base), cuadros por segmento
  (tramos separados y saltos de párrafo), centrado/derecha/sangría, reducción si la fuente sustituta
  (fc-match) es más ancha, anclaje superior. Medido con LibreOffice en 5 PDF reales: solapamientos 178→35,
  líneas fuera de su cuadro 486→131. Prueba renderizada con LibreOffice.
- **Comparar** (`core/compare.py`, proceso aparte): diferencias por palabras tolerantes a reflujo,
  emparejamiento de páginas (añadidas/eliminadas), diferencias visuales por teselas (imágenes, gráficos),
  informe lado a lado con resumen. 23 págs. reales: 1,3 s.
- **Lotes**: diálogo con progreso global y del archivo en curso, estado por archivo, cancelación (SIGTERM →
  resultados parciales, salida a medias borrada; escritura atómica `.part`), abrir carpeta.
- **Voz alta con motor real**: speech-dispatcher (Hablando→Listo por página, voz es_ES, parada al final)
  y espeak-ng (genera audio); orden de lectura por columnas (ya no `sort=True`).
- **Memoria**: caché de imágenes compartida entre pestañas (≈2 % de la RAM, 96–192 MB), liberación de
  páginas a más de 12 de la actual, caché de palabras ≤400 páginas, almacén MuPDF 128 MB. 1500 páginas
  con imagen: RSS pico 537→217 MB, abrir 0,5 s.

## Correcciones de 0.8
- Interlineado de PowerPoint usaba la distancia euclídea entre orígenes (líneas centradas → separación enorme).
- Imagen eliminada seguía en el archivo guardado (recurso /XObject no se quitaba).
- Escala de grises conservaba el perfil ICC RGB (error de MuPDF «ICC profile (N=3) is not Gray»).
- Cancelar un lote mataba el proceso: se perdían los resultados y podía quedar un archivo a medias.
- Al terminar la lectura en voz alta el botón seguía marcado.
- Cerrar la ventana no liberaba la caché de imágenes de los documentos.

## Correcciones de 0.7
- Tras deshacer, una inserción idéntica (texto, imagen, sello) quedaba corrupta por cachés de recursos de MuPDF: la siguiente edición se aplica sobre una copia (`_edit_rebased`).
- Deshacer/rehacer no actualizaba metadatos ni esquema cacheados por PyMuPDF (`init_doc`).
- Abrir de nuevo una imagen/EPUB/XPS ya abierto duplicaba la pestaña.
- Exportar a Word/Excel fallaba con caracteres de control; TXT mezclaba texto vertical; PowerPoint no tenía texto editable.

## Experimental (implementado, sin prueba automática completa)
- Mayús para mantener la proporción al redimensionar firmas.
- Firma digital con certificados de una CA real y sellos de tiempo (TSA): no probado (sin certificado
  ni red); la cadena de confianza usa las CA del sistema sin descargar CRL/OCSP (`allow_fetching=False`).

## Limitaciones conocidas
- Edición integrada: si el texto crece más allá del 80 % de escala, desborda (se avisa); la justificación final puede diferir ~0,7 pt.
- Asas de redimensión en páginas giradas usan ejes sin rotar.
- Markdown: tablas sin bordes con celdas multilínea muy irregulares o texto en minúscula al inicio de celda
  salen como texto; subtítulos sin negrita/numeración/mayúsculas con la fuente del cuerpo no se detectan;
  documentos con cientos de tablas tardan (≈50 s / 300 págs. por `find_tables`).
- PowerPoint: quedan desplazamientos de 2–4 pt y algunos solapamientos en maquetaciones muy densas
  (tablas dibujadas como texto suelto); la reducción por fuente más ancha se limita al 60 %.
- Firmas: editar y guardar un PDF firmado invalida las firmas (se avisa); no hay guardado incremental.
- Comparar: diferencias visuales a 40 ppp (cambios menores de 2 pt pueden no detectarse); texto sin
  palabras (escaneados) solo se compara visualmente y por índice de página.
- Lotes: la cancelación espera a que termine la página en curso dentro de MuPDF/tesseract (máx. 4 s, luego
  se fuerza).
- Inspector: el rectángulo de anotaciones con borde incluye el grosor (±1 pt al aplicar).
- Zoom extremo: la imagen de página se limita a 24 MP (se escala).

## Pendiente (0.9)
1. Empaquetado RPM (spec con `python3-pyside6`, `python3-pymupdf`, `python3-pyhanko`) y Flatpak; icono SVG.
2. Firmas: guardado incremental de documentos firmados, sello de tiempo (TSA), LTV.
3. Render por mosaicos para zoom > 400 %; impresión vectorial.
4. Cálculo/validación JavaScript de formularios.
5. Panel de comentarios con respuestas/estado; importar/exportar FDF/XFDF.
6. Lectura en voz alta con resaltado de la palabra (speechd no informa de límites de palabra).
7. Comparar: vista interactiva sincronizada (ahora es un informe PDF).
8. Word/Excel: medir fidelidad visual renderizada como se hizo con PowerPoint.
