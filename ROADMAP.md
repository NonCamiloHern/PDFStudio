# ROADMAP — PDF Studio

Última actualización: 2026-12-15 · versión 0.7.0 · 61 pruebas automáticas (núcleo, conversiones, Markdown, GUI).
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

## Correcciones de 0.7
- Tras deshacer, una inserción idéntica (texto, imagen, sello) quedaba corrupta por cachés de recursos de MuPDF: la siguiente edición se aplica sobre una copia (`_edit_rebased`).
- Deshacer/rehacer no actualizaba metadatos ni esquema cacheados por PyMuPDF (`init_doc`).
- Abrir de nuevo una imagen/EPUB/XPS ya abierto duplicaba la pestaña.
- Exportar a Word/Excel fallaba con caracteres de control; TXT mezclaba texto vertical; PowerPoint no tenía texto editable.

## Experimental (implementado, sin prueba automática completa)
- Lectura en voz alta con el motor real del sistema (la lógica está probada con un motor simulado).
- Mayús para mantener la proporción al redimensionar firmas.

## Limitaciones conocidas
- Edición integrada: si el texto crece más allá del 80 % de escala, desborda (se avisa); la justificación final puede diferir ~0,7 pt.
- Asas de redimensión en páginas giradas usan ejes sin rotar.
- Markdown: tablas sin bordes o giradas complejas salen como texto; subtítulos con la misma fuente que el cuerpo no se detectan como encabezados; maquetaciones muy irregulares pueden alterar el orden; documentos con cientos de tablas tardan (≈50 s / 300 págs. por `find_tables`).
- PowerPoint: si la fuente del PDF no está instalada, la sustituta puede ser más ancha y los cuadros se tocan.
- Zoom extremo: la imagen de página se limita a 24 MP (se escala).

## Pendiente
1. Firmas criptográficas (PAdES) — candidato pyHanko (MIT).
2. Empaquetado RPM (spec con `python3-pyside6`, `python3-pymupdf`) y Flatpak; icono de aplicación SVG.
3. Render por mosaicos para zoom > 400 %; impresión vectorial.
4. Editor de propiedades de campos (nombre, opciones, obligatorio), cálculo/validación JavaScript.
5. Panel de comentarios con respuestas/estado; importar/exportar FDF/XFDF.
6. Comparar documentos; lectura en voz alta con resaltado de la palabra.
7. Panel de propiedades lateral persistente (estilo PDFelement) para el objeto seleccionado.
