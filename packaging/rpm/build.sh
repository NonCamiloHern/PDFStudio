#!/bin/sh
# Construye el RPM y el SRPM en build/rpm sin tocar el sistema (rpmbuild con _topdir propio).
# Uso: packaging/rpm/build.sh [release]   (las bibliotecas incluidas se toman de .venv)
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
VER=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/pdfstudio/__init__.py")
REL=${1:-1}
TOP="$ROOT/build/rpm"
mkdir -p "$TOP/SOURCES" "$TOP/SPECS"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
# 1) fuentes: árbol de trabajo actual (sin .venv, build ni cachés)
mkdir -p "$STAGE/pdfstudio-$VER"
( cd "$ROOT" && tar --exclude=.venv --exclude=build --exclude=references --exclude=.git \
    --exclude=__pycache__ --exclude='*.pyc' -cf - . ) | tar -xf - -C "$STAGE/pdfstudio-$VER"
tar -czf "$TOP/SOURCES/pdfstudio-$VER.tar.gz" -C "$STAGE" "pdfstudio-$VER"
# 2) bibliotecas incluidas (Python puro, MIT)
SITE=$("$ROOT/.venv/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
mkdir -p "$STAGE/vendor"
for d in pyhanko pyhanko_certvalidator docx pptx; do cp -a "$SITE/$d" "$STAGE/vendor/"; done
for d in "$SITE"/pyhanko-*.dist-info "$SITE"/pyhanko_certvalidator-*.dist-info \
         "$SITE"/python_docx-*.dist-info "$SITE"/python_pptx-*.dist-info; do cp -a "$d" "$STAGE/vendor/"; done
find "$STAGE/vendor" -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$STAGE/vendor/pyhanko/cli"          # interfaz de línea de órdenes de pyHanko (requiere click)
tar -czf "$TOP/SOURCES/pdfstudio-vendor-$VER.tar.gz" -C "$STAGE" vendor
sed -e "s/^Version:.*/Version:        $VER/" -e "s/^Release:.*/Release:        $REL%{?dist}/" \
    "$ROOT/packaging/rpm/pdfstudio.spec" > "$TOP/SPECS/pdfstudio.spec"
rpmbuild --define "_topdir $TOP" -ba "$TOP/SPECS/pdfstudio.spec" >"$TOP/build.log" 2>&1 || {
    tail -30 "$TOP/build.log"; exit 1; }
find "$TOP/RPMS" "$TOP/SRPMS" -name "pdfstudio-$VER-$REL*.rpm"
