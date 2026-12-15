#!/bin/sh
# Lanzador de PDF Studio instalado por RPM. -s: ignora el site-packages del usuario.
APPDIR=/usr/share/pdfstudio
export PYTHONPATH="$APPDIR:$APPDIR/vendor${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 -s -m pdfstudio "$@"
