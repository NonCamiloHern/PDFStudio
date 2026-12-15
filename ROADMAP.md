# ROADMAP — PDF Studio

Última actualización: 2026-12-15 · versión 0.6.0 · 39 pruebas automáticas (núcleo + GUI).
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
- **Selección de texto** por palabras y copia (Ctrl+C); búsqueda incremental con resultados y resaltado (F3/Mayús+F3).
- **Presentación** (F5, flechas, Esc), **desplazamiento automático**, **captura** de área al portapapeles, **impresión** (rasterizada ≤300 ppp) probada a PDF.
- **Edición integrada** (herramienta Editar / Ctrl+E, doble clic): recuadro tipo Word sobre el párrafo; conserva fuente, tamaño, color, posición, interlineado y justificación; segmenta bloques en párrafos; Enter = nueva línea, Ctrl+Enter/clic fuera = confirmar, Esc = cancelar. Reemplazar texto (Ctrl+R) en página o documento.
- **Objetos**: mover/redimensionar/eliminar imágenes del contenido sin recodificarlas (reescritura del operador `Do`); insertar imágenes, enlaces (URL/página) y seguirlos.
- **Marcas de agua** (texto girado o imagen), **encabezados, pies, numeración** ({n}, {total}, rangos).
- **Anotaciones**: resaltado, subrayado, tachado, área, dibujo libre, línea, flecha, rectángulo, óvalo, notas, texto libre (editor integrado), sellos; color/opacidad/grosor desde la barra de propiedades (también sobre la selección); mover, redimensionar, ocultar, eliminar, propiedades.
- **Firmas**: dibujada/escrita/imagen guardadas localmente (`~/.local/share/pdfstudio/signatures`, permisos 600); colocación como sello movible y redimensionable sin perder la imagen (Mayús para mantener proporción: experimental).
- **Formularios**: detección y resaltado de campos; rellenar texto/casilla/desplegable; crear texto, casilla, opción, desplegable, lista, campo de firma.
- **Páginas**: cuadrícula con selección múltiple y arrastrar para reordenar, insertar en blanco/desde archivo, duplicar, extraer, eliminar, girar, recortar (márgenes o área), dividir, unir.
- **Marcadores**: ver, añadir, renombrar, eliminar, anidados; deshacibles.
- **Conversiones** (proceso aparte): Word (párrafos, estilos, tablas, imágenes), Excel (tablas detectadas), PowerPoint, PNG, JPEG, TXT, RTF (estilos), HTML, XML; TXT/imágenes → PDF.
- **Avanzadas**: OCR español/inglés con capa invisible buscable (tesseract), compresión en 3 niveles, cifrado AES-256 y apertura con contraseña, redacción segura (texto, imágenes por píxeles y vectores), procesamiento por lotes.
- **UI**: inicio con herramientas por categorías y recientes con miniaturas; cinta centrada por categorías; barra inferior con iconos; modo claro/oscuro (Ctrl+Mayús+D) comprobado en Wayland.

## Experimental (implementado, sin prueba automática completa)
- Lectura en voz alta (QTextToSpeech/speech-dispatcher, fallback spd-say/espeak-ng).
- Office/HTML → PDF con LibreOffice (requiere `libreoffice`).
- Editar campos de formulario (mover/borrar con «Editar campos»), lista de anotaciones con ocultar/mostrar todo.
- Quitar contraseña, borrar metadatos, aplanar anotaciones, propiedades del documento.
- Diálogos de firma (dibujar/escribir/imagen) — la colocación sí está verificada.
- Arrastrar y soltar archivos en la ventana; abrir XPS/EPUB/imágenes (se convierten a PDF).

## Limitaciones conocidas
- Edición integrada: solo texto horizontal en páginas sin rotar; párrafos con estilos mixtos se normalizan al estilo dominante; si el texto crece, puede solapar el contenido inferior.
- Asas de redimensión en páginas giradas usan ejes sin rotar.
- Selección de texto limitada a una página.
- Zoom extremo: la imagen de página se limita a 24 MP (se escala).

## Pendiente
1. Firmas criptográficas (PAdES) — candidato pyHanko (MIT).
2. Empaquetado RPM (spec con `python3-pyside6`, `python3-pymupdf`) y Flatpak; icono de aplicación SVG.
3. Selección de texto entre páginas; edición de texto vertical/rotado.
4. Render por mosaicos para zoom > 400 %; impresión vectorial.
5. Editor de propiedades de campos (nombre, opciones, obligatorio), cálculo/validación JavaScript.
6. Panel de comentarios con respuestas/estado; importar/exportar FDF/XFDF.
7. Comparar documentos; lectura en voz alta con resaltado de la palabra.
8. Imágenes de referencia en `references/` (no existen todavía).
