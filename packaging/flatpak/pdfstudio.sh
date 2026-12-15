#!/bin/sh
# Lanzador dentro del Flatpak.
export PYTHONPATH="/app/share/pdfstudio${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -s -P -m pdfstudio "$@"   # -P: nunca código del directorio actual
