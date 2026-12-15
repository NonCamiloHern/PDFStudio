#!/bin/sh
# Lanzador de PDF Studio instalado por RPM. -s: ignora el site-packages del usuario; -P: no antepone
# el directorio actual a sys.path (un «pdfstudio/» en la carpeta de trabajo no se ejecuta).
APPDIR=/usr/share/pdfstudio
export PYTHONPATH="$APPDIR:$APPDIR/vendor${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -s -P -m pdfstudio "$@"
