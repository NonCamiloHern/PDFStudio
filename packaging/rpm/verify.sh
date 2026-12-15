#!/bin/sh
# Verificación real del RPM sin privilegios ni cambios en el sistema: rpm instala, actualiza y
# desinstala en una raíz privada (espacio de nombres de usuario); para ejecutar, la raíz se
# superpone (overlayfs) a /usr dentro de un espacio de nombres de montaje propio, de modo que se
# usan el lanzador /usr/bin/pdfstudio, /usr/bin/python3 y PySide6/PyMuPDF del sistema.
# Las dependencias que dnf instalaría y faltan en el sistema se toman de .venv (mismas versiones).
# Uso: packaging/rpm/verify.sh RPM_v1 RPM_v2
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RPM1=$(realpath "$1"); RPM2=$(realpath "$2")
W="$ROOT/build/verify"
rm -rf "$W"
mkdir -p "$W/root/usr/lib/sysimage/rpm" "$W/home/.config" "$W/deps" "$W/out"
SITE=$("$ROOT/.venv/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
SITE2=$("$ROOT/.venv/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["platlib"])')
# módulos que el Python del sistema no tiene (dnf los instalaría como dependencias del RPM)
for m in $(/usr/bin/python3 -s - <<'PY'
import importlib.util
mods = ["openpyxl", "et_xmlfile", "xlsxwriter", "uritools", "oscrypto", "asn1crypto", "tzlocal", "aiohttp",
        "multidict", "yarl", "frozenlist", "propcache", "aiosignal", "aiohappyeyeballs", "attrs", "attr",
        "lxml", "cryptography", "PIL", "certifi", "typing_extensions", "idna"]
print(" ".join(m for m in mods if importlib.util.find_spec(m) is None))
PY
); do
  for s in "$SITE" "$SITE2"; do
    [ -e "$s/$m" ] && ln -sf "$s/$m" "$W/deps/$m" && break
    [ -e "$s/$m.py" ] && ln -sf "$s/$m.py" "$W/deps/$m.py" && break
  done
done
printf '%s\n' "[General]" "prefs\\theme=dark" "prefs\\autosave=90" "shortcuts\\save=Ctrl+Alt+G" \
  > "$W/home/.config/PDFStudio.conf.seed"
mkdir -p "$W/home/.config/PDFStudio"
cp "$W/home/.config/PDFStudio.conf.seed" "$W/home/.config/PDFStudio/PDFStudio.conf"
cp "$ROOT/pdfstudio/tests/data/sample.pdf" "$W/sample.pdf" 2>/dev/null || \
  "$ROOT/.venv/bin/python" -c "import pymupdf,sys;d=pymupdf.open();p=d.new_page();p.insert_text((72,72),'Hola RPM');d.save(sys.argv[1])" "$W/sample.pdf"

cat > "$W/inner.sh" <<'INNER'
set -eu
W=$1; RPM1=$2; RPM2=$3; R=$W/root
cd "$W"          # nunca desde el árbol de fuentes: el código del repositorio no debe intervenir
rpmx() { rpm --root "$R" --define "_rpmlock_path $R/.rpm.lock" --nosignature "$@"; }
ok() { echo "OK  $*"; }
run() {   # ejecuta con la raíz superpuesta a /usr/bin y /usr/share
  mount -t overlay overlay -o lowerdir="$R/usr/bin:/usr/bin" /usr/bin
  mount -t overlay overlay -o lowerdir="$R/usr/share:/usr/share" /usr/share
  set +e
  env -i PATH=/usr/bin HOME="$W/home" XDG_CONFIG_HOME="$W/home/.config" XDG_DATA_HOME="$W/home/.local/share" \
      XDG_CACHE_HOME="$W/home/.cache" QT_QPA_PLATFORM=offscreen PYTHONPATH="$W/deps" "$@"
  rc=$?
  set -e
  umount -l /usr/share; umount -l /usr/bin     # -l: el propio umount se ejecuta desde la superposición
  return $rc
}
rpmx --nodeps -i "$RPM1"
ok "instalado: $(rpmx -q pdfstudio)"
rpmx --nodeps -V pdfstudio && ok "rpm -V sin diferencias"
for f in /usr/bin/pdfstudio /usr/share/applications/io.github.noncamilohern.PDFStudio.desktop \
         /usr/share/icons/hicolor/scalable/apps/io.github.noncamilohern.PDFStudio.svg \
         /usr/share/metainfo/io.github.noncamilohern.PDFStudio.metainfo.xml \
         /usr/share/kio/servicemenus/pdfstudio-actions.desktop /usr/share/pdfstudio/vendor/pyhanko/sign/__init__.py; do
  test -e "$R$f" || { echo "FALTA $f"; exit 1; }
done
ok "archivos de escritorio, icono, metainfo, menú de Dolphin y bibliotecas incluidas"
v=$(run /usr/bin/pdfstudio --version); [ "$v" = "PDF Studio $(rpm -qp --qf '%{VERSION}' "$RPM1" 2>/dev/null)" ]
ok "lanzador instalado: $v"
run /usr/bin/python3 -s -c "import sys; sys.path[:0]=['/usr/share/pdfstudio','/usr/share/pdfstudio/vendor']
import pdfstudio, pyhanko, docx, pptx, pymupdf, PySide6
assert pdfstudio.__file__.startswith('/usr/share/pdfstudio/'), pdfstudio.__file__
assert list(pyhanko.__path__)[0].startswith('/usr/share/pdfstudio/vendor/'), pyhanko.__path__
print('módulos', pdfstudio.__file__, PySide6.__version__, pymupdf.VersionBind)"
run /usr/bin/pdfstudio --batch export:TXT "$W/sample.pdf" --out "$W/out" --headless >/dev/null
test -s "$W/out/sample.txt" && ok "lote sin interfaz (orden del menú de Dolphin)"
run /usr/bin/pdfstudio --batch export:DOCX "$W/sample.pdf" --out "$W/out" --headless >/dev/null
test -s "$W/out/sample.docx" && ok "exportación a Word con python-docx incluido"
# firma digital con pyHanko incluido
run /usr/bin/python3 -s -c "import sys; sys.path[:0]=['/usr/share/pdfstudio','/usr/share/pdfstudio/vendor']
from pdfstudio.core import sign
sign.create_self_signed('$W/out/c.p12','RPM','pw')
open('$W/out/f.pdf','wb').write(sign.sign_bytes(open('$W/sample.pdf','rb').read(),'$W/out/c.p12','pw'))
r=sign.verify_file('$W/out/f.pdf'); assert r[0]['intact'] and r[0]['valid'], r
print('firma', r[0]['summary'])"
ok "firma y validación"
# interfaz: arranca, lee las preferencias, guarda sesión al cerrar
run /usr/bin/python3 -s -c "import sys; sys.path[:0]=['/usr/share/pdfstudio','/usr/share/pdfstudio/vendor']
from PySide6.QtWidgets import QApplication; from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence
app=QApplication([]); app.setOrganizationName('PDFStudio'); app.setApplicationName('PDF Studio')
from pdfstudio.ui.mainwindow import MainWindow
w=MainWindow(); w.show(); w.open_path('$W/sample.pdf')
def chk():
    assert w.dark, 'tema'
    assert w.actions_by_id['save'].shortcut()==QKeySequence('Ctrl+Alt+G'), 'atajo'
    assert w._autosave.interval()==90000
    w.close(); app.quit()
QTimer.singleShot(800, chk); app.exec(); print('gui ok')"
ok "interfaz con PySide6 del sistema: preferencias aplicadas"
grep -q 'session' "$W/home/.config/PDFStudio/PDFStudio.conf" && ok "sesión guardada" || { echo FALLO sesion; exit 1; }
# actualización
rpmx --nodeps -U "$RPM2"
ok "actualizado: $(rpmx -q pdfstudio)"
rpmx --nodeps -V pdfstudio && ok "rpm -V tras actualizar"
grep -q '^save=Ctrl+Alt+G' "$W/home/.config/PDFStudio/PDFStudio.conf" && grep -q 'session' "$W/home/.config/PDFStudio/PDFStudio.conf" \
  && ok "preferencias y sesión conservadas tras actualizar" || { echo FALLO preferencias; exit 1; }
run /usr/bin/pdfstudio --version >/dev/null && ok "ejecuta tras actualizar"
# un «pdfstudio/» ajeno en la carpeta de trabajo no se ejecuta (lanzador con python3 -P)
mkdir -p "$W/señuelo/pdfstudio"
printf 'raise SystemExit("ejecutado código del directorio actual")\n' > "$W/señuelo/pdfstudio/__init__.py"
v2=$(cd "$W/señuelo" && run /usr/bin/pdfstudio --version)
[ "$v2" = "PDF Studio $(rpm -qp --qf '%{VERSION}' "$RPM2" 2>/dev/null)" ] \
  && ok "el directorio actual no se antepone a sys.path: $v2" || { echo "FALLO directorio actual: $v2"; exit 1; }
# desinstalación
rpmx --nodeps -e pdfstudio
left=$(find "$R/usr" -path "$R/usr/lib/sysimage" -prune -o \( -type f -print \) | wc -l)
[ "$left" = 0 ] && ok "desinstalado sin restos en /usr" || { echo FALLO restos; exit 1; }
grep -q '^save=Ctrl+Alt+G' "$W/home/.config/PDFStudio/PDFStudio.conf" && ok "preferencias conservadas tras desinstalar" || { echo FALLO preferencias; exit 1; }
echo "VERIFICACION_RPM_COMPLETA"
INNER
unshare -rm sh ${VERIFY_TRACE:+-x} "$W/inner.sh" "$W" "$RPM1" "$RPM2"
