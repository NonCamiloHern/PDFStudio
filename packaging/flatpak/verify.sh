#!/bin/sh
# Verificación real del Flatpak en la instalación de USUARIO (no toca el sistema):
# instala el bundle, ejecuta (versión, lote, preferencias), actualiza a un bundle nuevo y
# desinstala conservando los datos (~/.var/app/ID). Uso: packaging/flatpak/verify.sh BUNDLE [BUNDLE2]
set -eu
ID=io.github.noncamilohern.PDFStudio
B1=$(realpath "$1"); B2=$(realpath "${2:-$1}")
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
W="$ROOT/build/fpverify"; mkdir -p "$W/out"
"$ROOT/.venv/bin/python" -c "import pymupdf,sys;d=pymupdf.open();p=d.new_page();p.insert_text((72,72),'Hola Flatpak');d.save(sys.argv[1])" "$W/s.pdf"
ok() { echo "OK  $*"; }
flatpak --user install -y --noninteractive --bundle "$B1" >/dev/null
ok "instalado: $(flatpak --user info "$ID" | sed -n 's/^ *Commit: //p' | head -1)"
v=$(flatpak run --env=QT_QPA_PLATFORM=offscreen "$ID" --version); ok "ejecuta: $v"
flatpak run --env=QT_QPA_PLATFORM=offscreen --filesystem="$W" "$ID" --batch export:TXT "$W/s.pdf" --out "$W/out" --headless >/dev/null
test -s "$W/out/s.txt" && ok "lote dentro del sandbox"
CONF="$HOME/.var/app/$ID/config/PDFStudio/PDFStudio.conf"
mkdir -p "$(dirname "$CONF")"; printf '[shortcuts]\nsave=Ctrl+Alt+G\n' >> "$CONF"
test -f "$HOME/.local/share/flatpak/exports/share/applications/$ID.desktop" && ok "lanzador exportado al escritorio"
flatpak --user install -y --noninteractive --reinstall --bundle "$B2" >/dev/null && ok "actualizado"
grep -q 'save=Ctrl+Alt+G' "$CONF" && ok "preferencias conservadas tras actualizar"
flatpak --user uninstall -y --noninteractive "$ID" >/dev/null
flatpak --user info "$ID" >/dev/null 2>&1 && { echo "FALLO: sigue instalado"; exit 1; }
grep -q 'save=Ctrl+Alt+G' "$CONF" && ok "desinstalado; preferencias conservadas en ~/.var/app"
echo VERIFICACION_FLATPAK_COMPLETA
