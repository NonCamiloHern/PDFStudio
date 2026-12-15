#!/bin/sh
# Construye un bundle .flatpak instalable SIN flatpak-builder ni SDK y sin instalar nada:
# runtime org.kde.Platform 6.10 (ya instalado) + ruedas de Python fijadas (gen_python_deps.py)
# + PySide6 en /app (en lugar de la base io.qt.PySide.BaseApp del manifiesto) + datos OCR.
# Comprueba la aplicación dentro del sandbox real con «flatpak build» antes de exportar.
# Salida: build/flatpak/pdfstudio-VERSIÓN.flatpak y el repositorio OSTree build/flatpak/repo.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
ID=io.github.noncamilohern.PDFStudio
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/pdfstudio/__init__.py")
B="$ROOT/build/flatpak"
APP=$(mktemp -d "$B/app-XXXXXX")
rmdir "$APP"
PY="$ROOT/.venv/bin/python"
SITE="$APP/files/lib/python3.13/site-packages"
WH="$B/wheels-pinned"; QT="$B/wheels-pyside"
[ -d "$WH" ] || "$PY" "$ROOT/packaging/flatpak/gen_python_deps.py" "$WH"
PYSIDE=$("$PY" -c 'import importlib.metadata as m; print(m.version("PySide6"))')
mkdir -p "$QT"
ls "$QT"/PySide6_Essentials-"$PYSIDE"-*.whl >/dev/null 2>&1 || "$PY" -m pip download -q --only-binary=:all: \
  --python-version 3.13 --implementation cp --platform manylinux_2_34_x86_64 --no-deps -d "$QT" \
  "PySide6-Essentials==$PYSIDE" "PySide6-Addons==$PYSIDE" "shiboken6==$PYSIDE"
flatpak build-init "$APP" "$ID" org.kde.Platform org.kde.Platform 6.10 >/dev/null
"$PY" -m pip install -q --no-deps --no-index --no-compile --only-binary=:all: --python-version 3.13 \
  --implementation cp --platform manylinux_2_34_x86_64 --platform manylinux_2_28_x86_64 --platform manylinux_2_17_x86_64 \
  --platform manylinux2014_x86_64 --target "$SITE" "$WH"/*.whl "$QT"/*.whl 2>&1 | grep -v "notice" || true
mkdir -p "$APP/files/share/pdfstudio" "$APP/files/share/tessdata"
( cd "$ROOT" && tar --exclude=tests --exclude=__pycache__ -cf - pdfstudio ) | tar -xf - -C "$APP/files/share/pdfstudio"
install -Dm755 "$ROOT/packaging/flatpak/pdfstudio.sh" "$APP/files/bin/pdfstudio"
install -Dm644 "$ROOT/packaging/$ID.desktop" "$APP/files/share/applications/$ID.desktop"
install -Dm644 "$ROOT/packaging/$ID.metainfo.xml" "$APP/files/share/metainfo/$ID.metainfo.xml"
install -Dm644 "$ROOT/pdfstudio/data/$ID.svg" "$APP/files/share/icons/hicolor/scalable/apps/$ID.svg"
for l in spa eng; do
  [ -f "$B/src/$l.traineddata" ] || curl -sSLf -m 300 -o "$B/src/$l.traineddata" \
     "https://github.com/tesseract-ocr/tessdata_fast/raw/4.1.0/$l.traineddata"
  install -m644 "$B/src/$l.traineddata" "$APP/files/share/tessdata/"
done
( cd "$B/src" && sha256sum -c --quiet - ) <<SUMS
6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464  spa.traineddata
7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2  eng.traineddata
SUMS
flatpak build "$APP" python3 -m compileall -q /app/share/pdfstudio >/dev/null
# permisos: los mismos que el manifiesto
ARGS=$(sed -n 's/^  - \(--[a-z].*\)$/\1/p' "$ROOT/packaging/flatpak/$ID.yml")
echo "$APP" > "$B/last-app"
[ "${SKIP_FINISH:-0}" = 1 ] && { echo "$APP"; exit 0; }
# shellcheck disable=SC2086
flatpak build-finish "$APP" --command=pdfstudio $ARGS >/dev/null
flatpak build-export --subject="PDF Studio $VER" "$B/repo" "$APP" >/dev/null
flatpak build-bundle "$B/repo" "$B/pdfstudio-$VER.flatpak" "$ID" \
  --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo
echo "$B/pdfstudio-$VER.flatpak"
