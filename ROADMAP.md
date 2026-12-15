# ROADMAP — PDF Studio

Última actualización: 2026-12-15 · versión **1.0.0 estable** · 119 pruebas automáticas (núcleo, conversiones, Markdown, GUI, paquetes; 3 nuevas en `test_v100.py`; 118 pasan y 1 se omite sin voces instaladas).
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

## 1.0.0 — versión estable (verificado: `test_v100.py`, captura real en Wayland, paquetes instalados de verdad)
- **Tema Tahoe Blue** en `ui/theme.py` (paleta `TAHOE` + capa `_glass`: degradados y bordes translúcidos
  estáticos, sin desenfoque ni animaciones), aplicado a barras, cinta, Inicio, tarjetas, menús, diálogos,
  barra de lectura, campos y estados hover/pulsado/marcado. Un único `stylesheet()`; Claro y Oscuro intactos.
- Selector de tres temas (+ «Según el sistema») en Preferencias; `prefs/theme = tahoe` persiste; la clave
  antigua `dark` (0.8) sigue funcionando; `theme.apply()` acepta nombre o bool (compatibilidad).
- Pruebas: contraste WCAG (texto ≥ 7:1 sobre fondo/barras/paneles, ≥ 4,5:1 en estados, secundario y
  acento), cambio de tema y hoja de estilo, persistencia y compatibilidad. Captura Wayland de Inicio y
  editor: el PDF conserva sus colores.
- RPM 1.0.0: `verify.sh` 0.9.3 → 1.0.0 (instalar, `rpm -V`, lote, Word, firma, GUI, actualizar,
  desinstalar) completo. Flatpak 1.0.0: `verify.sh` 0.9.1 → 1.0.0 completo; síntesis Kokoro es/en real
  dentro del sandbox (`pdfstudio.worker`, 24 kHz, ≈4 s por frase incluido el arranque).
- `SHA256SUMS` de los paquetes en `build/`.

## 0.9.3 — lectura en voz alta con voces neuronales locales
- **Motor**: sherpa-onnx 1.12.40 (Apache-2.0, con ONNX Runtime) por su API en C con ctypes (`core/tts.py`): no
  hay ruedas de onnxruntime para Python 3.15, así que Kokoro/Piper en Python no son instalables; sherpa-onnx
  ejecuta ambos modelos. La serie 2.x se descartó: quitó la fonetización con espeak-ng de Kokoro y el
  español perdía las palabras. **Kokoro 82M** multilingüe int8 (Apache-2.0): Dora y Álex (español), Heart y Michael
  (inglés EE. UU.), Emma y George (inglés R. Unido). **Piper** como alternativa ligera en español: davefx
  (CC0) y claude (Apache-2.0); se descartaron voces Piper inglesas con licencias no comerciales.
- **Descarga opcional** al elegir la voz (confirmación con tamaño y licencias): motor 9 MB, Kokoro 132 MB,
  Piper 21 MB; tamaño y sha256 fijados, extracción segura (`filter="data"`), sin temporales al fallar. Los
  documentos nunca salen del equipo. No se incluyen en el RPM.
- **Lectura**: desde la selección de texto o desde la página actual; síntesis frase a frase en el proceso de
  trabajo (`worker` tipo `tts`), sin bloquear la interfaz, con la página siguiente preparada por adelantado;
  reproducción con pw-play/paplay/aplay en un proceso (pausa real con SIGSTOP/SIGCONT); **resaltado de la
  frase** que suena en la página y desplazamiento hasta ella.
- **Barra de lectura** (`ui/speech.py`): selector de voz (indica las no descargadas), vista previa,
  velocidad 0,60–1,60× (re-sintetiza desde la frase en curso), pausa/continuar y detener.
- **Emergencia**: si no hay voz natural instalada, o se elige «Voz del sistema», se usa speech-dispatcher /
  spd-say / espeak-ng como antes (ahora también con velocidad y pausa).
- **Pruebas** (`test_v093.py`): catálogo fijado y licencias libres; división en frases; descarga con sha256
  y rechazo de un tar con «../»; sesión de lectura en la interfaz con el motor simulado (resaltado por frase,
  avance de página, pausa, velocidad, selección, limpieza de temporales); alternativa de emergencia; y
  síntesis real con el worker (`PDFSTUDIO_TEST_VOICES`): duración, tiempo real y voz femenina/masculina por
  frecuencia fundamental.
- QtMultimedia se descartó para reproducir: su hilo de audio FFmpeg se bloqueaba al cambiar de fuente.
- **Verificación real** (motor y modelos descargados con sha256 en una carpeta de pruebas, no en la del
  usuario): las 6 voces Kokoro y las 2 Piper sintetizan; `test_real_neural_synthesis_worker` pasa (voz
  femenina/masculina por F0, más rápida que el tiempo real con la carga del modelo); descarga real desde el
  worker (Piper claude); sesión completa en Wayland con el worker real y sonido real por `pw-play`: voz Dora,
  resaltado de cada frase en la página 1 y paso a la página 2, pausa de 1,2 s sin avanzar, fin solo (16,8 s);
  captura `docs/capturas/lectura-voz-dark.png`. La calidad de pronunciación no se evaluó de oído.

## Correcciones de 0.9.2 (verificado: `test_v091.py`, RPM con `verify.sh`)
- Menú principal (hamburguesa) en modo oscuro: los iconos quedaban negros; ahora se redibujan con el color del tema.
- Desde Inicio, pulsar la pestaña del PDF ya activo no volvía al editor; ahora vuelve conservando página,
  zoom, desplazamiento y cambios pendientes.
- Pruebas aisladas: `conftest.py` dirige preferencias (QSettings), recientes del escritorio, recuperación y
  cachés a una carpeta temporal (también para los subprocesos); nunca se toca la configuración real.

## 0.9.1 — candidato previo a 1.0 (verificado: `pdfstudio/tests/test_v091.py`, paquetes instalados de verdad, capturas en Wayland)
- **Auditoría automática de la interfaz** (`test_every_ribbon_button_action_and_menu_entry`): pulsa los
  más de 80 botones de la cinta, todas las acciones de `actions_by_id` y todas las entradas de menú con
  diálogos simulados; ninguna excepción. Las descripciones emergentes de la cinta muestran el atajo vigente
  (también los personalizados).
- **Estrés de edición** (300 operaciones aleatorias: anotaciones, edición de párrafos, reemplazo, giro,
  redacción, insertar/eliminar páginas, deshacer/rehacer, guardar cada 50): cada estado del historial se
  reproduce idéntico en memoria, serializado y en el archivo guardado.
- **Documentos extremos**: 1201 páginas cifradas AES-256 con permisos, esquema y una página escaneada:
  abrir con contraseña (< 5 s), navegar, editar, girar, eliminar/deshacer, guardar conservando cifrado y
  OCR de la página escaneada. Prueba de humo local (no versionada) con 12 PDF reales de 3 a 295 páginas y
  hasta 98 MB: render, edición de párrafo, notas, deshacer, guardar, Word, Excel y Markdown sin errores.
- **Sesión prolongada**: 40 ciclos abriendo 4 pestañas con edición, extracción de texto, deshacer y guardado; sin
  crecimiento de descriptores, documentos vivos, widgets ni memoria residente (≈190 MB estable).
- **Paquetes**: RPM 0.9.1 verificado con `verify.sh` (instala 0.9.0, actualiza a 0.9.1 conservando
  preferencias y sesión, desinstala); Flatpak 0.9.1 (`build/flatpak/pdfstudio-0.9.1.flatpak`) construido y
  probado dentro del sandbox con `flatpak build`: versión desde una carpeta con señuelo, lote a una carpeta
  nueva, OCR con el motor de MuPDF y arranque de la interfaz con un documento. La instalación de usuario
  de 0.9.1 (`packaging/flatpak/verify.sh`) requiere autorización expresa (pendiente si no se concede).
- **Capturas reales** (Wayland, claro y oscuro): `docs/capturas/` (inicio, documento con inspector, organizador).

## Correcciones de 0.9.1
- «Dividir» fallaba (`TypeError`): el atributo del divisor de paneles tapaba el método `split()`.
- Deshacer tras una operación sin cambios (p. ej. reemplazar sin coincidencias) deshacía la operación
  anterior o fallaba con «Already at start of history»: MuPDF descarta las operaciones vacías y el
  historial ya no les crea entrada.
- Deshacer después de guardar podía quitar otra anotación: guardar con compactación (`garbage≥2`)
  renumeraba los objetos del documento en memoria y desincronizaba el journal; ahora se guarda desde una copia.
- Exportar a Excel una página con imágenes Flate tardaba > 12 s (se extraía cada imagen por línea al
  detectar negritas); ahora 0,1 s. También en Word y en la detección de texto girado de Markdown.
- «Ajustar ancho» con páginas verticales y apaisadas dejaba la página actual cortada a la derecha: se centra.
- El inspector no ajustaba el texto a su ancho (valores cortados).
- Seguridad: los lanzadores RPM y Flatpak usaban `python3 -m`, que antepone el directorio actual a
  `sys.path`: un `pdfstudio/` en la carpeta de trabajo se habría ejecutado. Ahora `python3 -s -P`
  (comprobado en `verify.sh` con un señuelo). El texto enviado a `spd-say`/`espeak-ng` y la ruta pasada a
  LibreOffice no pueden interpretarse como opciones.
- `pdfstudio --batch OP --out CARPETA` fallaba si la carpeta no existía (detectado al probar el Flatpak).
- Barras de desplazamiento translúcidas (estilo macOS) en claro y oscuro.

## Nuevo en 0.9 (verificado: `pdfstudio/tests/test_v09.py`, instalación real de paquetes y capturas en Wayland)
- **RPM** (`packaging/rpm/`: spec, `build.sh`, `verify.sh`): noarch para Fedora 45; dependencias de Fedora
  (todas resolubles en los repositorios, comprobado con `dnf repoquery`) y pyHanko/python-docx/python-pptx
  incluidos en `/usr/share/pdfstudio/vendor` (`Provides: bundled(...)`, licencias instaladas). Verificación
  real sin privilegios: `rpm` instala, actualiza (release 1→2) y desinstala en una raíz privada (espacio de
  nombres de usuario); el lanzador instalado se ejecuta con Python 3.15 y PySide6 del sistema superponiendo la
  raíz a `/usr` (overlayfs): `--version`, lotes, Word, firma, interfaz con preferencias; preferencias y sesión
  conservadas tras actualizar y desinstalar; sin restos en `/usr`.
- **Flatpak** (`packaging/flatpak/`): manifiesto de flatpak-builder (KDE 6.10 + base PySide, ruedas fijadas
  con sha256 generadas por `gen_python_deps.py`, datos OCR spa/eng, permisos mínimos: Wayland/X11, documentos,
  descargas, recientes, red para TSA/OCSP). `build-bundle.sh` construye sin SDK ni flatpak-builder un bundle
  instalable (127 MB) y lo prueba dentro del sandbox real (`flatpak build`): Python 3.13, OCR con el motor
  integrado de MuPDF, firma, Word/Excel, interfaz en Wayland a escala 1 y 2 con dos monitores.
  Instalado de verdad en Flatpak de usuario (`packaging/flatpak/verify.sh`): ejecución, lote en el sandbox,
  lanzador exportado, actualización y desinstalación conservando las preferencias en `~/.var/app`.
- **Escritorio**: ID `io.github.noncamilohern.PDFStudio` (app_id de Wayland y nombre del .desktop), icono SVG,
  .desktop validado (PDF, EPUB, XPS; acción «sin restaurar sesión»), metainfo AppStream validada, submenú de
  Dolphin (`kio/servicemenus`) que llama a `pdfstudio --batch OP` con diálogo de progreso, recientes en
  `recently-used.xbel` (sin perder entradas de otras aplicaciones, escritura atómica 0600) y `RecentDocuments`.
- **CLI**: `--version`, `--list-ops`, `--batch OP [--out] [--headless]`, `--new-session`.
- **Preferencias** (Ctrl+,): tema según el sistema (cambia en vivo con Plasma), sesión, autoguardado, recientes,
  OCR, TSA, validación en línea; **atajos personalizables** (28 acciones, conflictos detectados, restablecer).
  **Sesión**: pestañas, página, zoom y pestaña activa; geometría restaurada y recolocada si el monitor ya no existe.
- **HiDPI/Wayland**: miniaturas a resolución física, iconos con versión 2×, presentación en el monitor de la
  ventana; probado con `QT_SCALE_FACTOR=2` y en Wayland real.
- **Rendimiento**: arranque 0,71→0,29 s (síntesis de voz creada al usarla); CPU en reposo 0 ms/5 s con documento.
- **Sello de tiempo RFC 3161** (PAdES B-T) en el proceso auxiliar, probado con una TSA HTTP local real;
  validación del sello y de su TSA, vigencia/emisor del certificado, revocación OCSP/CRL opcional («soft-fail»);
  certificado propio caducado o sin uso de firma rechazado antes de firmar.
- **Word**: maqueta conservada (márgenes reales ajustados a valores estándar, espacio anterior exacto, sangrías,
  centrado/derecha/justificado, interlineado exacto, fuentes, superíndices, colores, listas con viñeta y
  tabulación, tablas con anchos, cabecera en negrita y celdas combinadas; modo «flujo» conservado). Circuito
  Word→PDF→Word→PDF con LibreOffice: desviación mediana 96→0 pt (horizontal) y 54→0,7 pt (vertical), fuentes
  idénticas, diferencia de píxeles 0,057→0,011. **Excel**: columnas comunes a toda la página, números reales
  (miles/decimales ES/EN, moneda, porcentaje) con formato, cabecera en negrita, anchos según el PDF.
- **Seguridad**: enlaces del PDF solo http/https/mailto (texto plano en el aviso); trabajos del proceso auxiliar
  por stdin (las contraseñas no se ven con `ps`); copias de recuperación 0700/0600; informe de firmas sin HTML
  del PDF; corpus de PDF maliciosos (JavaScript, Launch, bomba de imagen de 10 GB, árbol circular, truncados,
  página gigante) sin caídas con límite de 3 GB; JavaScript de MuPDF desactivado (comprobado).
- **Licencias**: cierre de dependencias auditado (todas compatibles con AGPL-3.0); `THIRD_PARTY.md` actualizado.

## Correcciones de 0.9
- Página con dimensiones enormes desbordaba enteros de Qt en el visor (OverflowError): zoom acotado.
- Contraseñas de lotes (cifrar) visibles en `/proc/<pid>/cmdline`.
- Informe de firmas interpretaba HTML del nombre del firmante/motivo.
- Word: márgenes calculados con el borde de las tablas; viñetas como párrafos separados.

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
- Firma con certificados de una CA real y TSA públicas: probado con CA y TSA locales; OCSP/CRL en línea solo
  se ejercita sin URL de revocación (no hay certificado de CA real en las pruebas).
- Instalación del RPM con `dnf` en el sistema: verificado con `rpm` en raíz privada (la instalación global
  requiere autorización del usuario).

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

- Flatpak: el bundle local lleva PySide6 en `/app` (554 MB); el manifiesto usa la base PySide (más pequeño)
  pero requiere flatpak-builder y org.kde.Sdk, no instalados aquí. Sin LibreOffice ni tesseract externos en
  el sandbox: Office→PDF no está disponible en Flatpak (el OCR sí, con el motor de MuPDF).
- Word: documentos a varias columnas se exportan en orden de lectura (una columna); Excel: columnas que
  nunca coinciden en una fila y están a < 40 pt se unen.

- Tahoe Blue: el «vidrio» es simulado (sin transparencia real de ventana ni desenfoque, por rendimiento
  y compatibilidad con Wayland); los menús emergentes usan degradados opacos.
- Flatpak: las voces se descargan en `~/.var/app/io.github.noncamilohern.PDFStudio/data` (no se comparten
  con las del RPM en `~/.local/share/pdfstudio/voices`).

## Pendiente (posterior a 1.0)
1. Publicación en Flathub/COPR (no se publica nada externamente sin autorización).
2. Firmas: guardado incremental de documentos firmados, LTV (incrustar OCSP/CRL).
3. Render por mosaicos para zoom > 400 %; impresión vectorial.
4. Cálculo/validación JavaScript de formularios.
5. Panel de comentarios con respuestas/estado; importar/exportar FDF/XFDF.
6. Lectura en voz alta con resaltado de la palabra (speechd no informa de límites de palabra).
7. Comparar: vista interactiva sincronizada (ahora es un informe PDF).
8. Word: secciones a varias columnas; Excel: celdas combinadas verticalmente.
