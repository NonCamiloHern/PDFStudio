# PDF Studio — paquete RPM para Fedora (noarch).
# Las bibliotecas que Fedora no empaqueta (pyHanko, pyhanko-certvalidator, python-docx,
# python-pptx; todas MIT y puras de Python) se incluyen en %{_datadir}/pdfstudio/vendor.
%global app_id io.github.noncamilohern.PDFStudio
%global appdir %{_datadir}/pdfstudio

Name:           pdfstudio
Version:        0.9.1
Release:        1%{?dist}
Summary:        Native PDF editor for KDE Plasma and Wayland
Summary(es):    Editor PDF nativo para KDE Plasma y Wayland
License:        AGPL-3.0-or-later AND MIT
URL:            https://github.com/NonCamiloHern/pdf-studio
Source0:        %{name}-%{version}.tar.gz
Source1:        %{name}-vendor-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  python3
BuildRequires:  desktop-file-utils
BuildRequires:  appstream

Requires:       python3 >= 3.12
Requires:       python3-pyside6 >= 6.6
Requires:       python3-PyMuPDF >= 1.24
Requires:       python3-openpyxl >= 3.1
Requires:       python3-pillow >= 10
Requires:       python3-lxml >= 5.4
Requires:       python3-cryptography >= 48
Requires:       python3-asn1crypto >= 1.5.1
Requires:       python3-oscrypto >= 1.1
Requires:       python3-tzlocal >= 4.3
Requires:       python3-uritools >= 3.0.1
Requires:       python3-aiohttp >= 3.9
Requires:       python3-certifi
Requires:       python3-xlsxwriter
Requires:       python3-typing-extensions >= 4.9
Requires:       hicolor-icon-theme
Recommends:     tesseract
Recommends:     tesseract-langpack-spa
Recommends:     tesseract-langpack-eng
Recommends:     libreoffice-writer
Recommends:     libreoffice-calc
Recommends:     libreoffice-impress
Recommends:     qt6-qtspeech-speechd
Recommends:     pipewire-utils
Suggests:       espeak-ng

Provides:       bundled(python3-pyhanko) = 0.38.2
Provides:       bundled(python3-pyhanko-certvalidator) = 0.33.1
Provides:       bundled(python3-docx) = 1.2.0
Provides:       bundled(python3-pptx) = 1.0.2

%description
PDF Studio is a native PDF editor (Qt 6 and MuPDF, without Wine or Electron):
inline text editing, annotations, forms, page organization, OCR, compression,
encryption, redaction, comparison, PAdES digital signatures with RFC 3161
timestamps and conversion to Word, Excel, PowerPoint and Markdown.

%description -l es
PDF Studio es un editor PDF nativo (Qt 6 y MuPDF, sin Wine ni Electron):
edición de texto en el sitio, anotaciones, formularios, organización de páginas,
OCR, compresión, cifrado, redacción, comparación, firmas digitales PAdES con sello
de tiempo RFC 3161 y conversión a Word, Excel, PowerPoint y Markdown.

%prep
%setup -q
%setup -q -T -D -a 1

%build
# Python puro: nada que compilar.

%install
install -d %{buildroot}%{appdir}
cp -a pdfstudio %{buildroot}%{appdir}/
rm -rf %{buildroot}%{appdir}/pdfstudio/tests %{buildroot}%{appdir}/pdfstudio/__pycache__
find %{buildroot}%{appdir} -name __pycache__ -prune -exec rm -rf {} +
cp -a vendor %{buildroot}%{appdir}/vendor
find %{buildroot}%{appdir}/vendor -name '*.dist-info' -prune -exec sh -c \
    'install -d %{buildroot}%{_licensedir}/%{name}/vendor/$(basename "$1" .dist-info); \
     find "$1" -iname "LICENSE*" -o -iname "COPYING*" | xargs -r -I{} cp {} %{buildroot}%{_licensedir}/%{name}/vendor/$(basename "$1" .dist-info)/' _ {} \;
install -Dm0755 packaging/rpm/pdfstudio.sh %{buildroot}%{_bindir}/pdfstudio
install -Dm0644 packaging/%{app_id}.desktop %{buildroot}%{_datadir}/applications/%{app_id}.desktop
install -Dm0644 packaging/%{app_id}.metainfo.xml %{buildroot}%{_metainfodir}/%{app_id}.metainfo.xml
install -Dm0644 pdfstudio/data/%{app_id}.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{app_id}.svg
install -Dm0644 packaging/servicemenus/pdfstudio-actions.desktop \
    %{buildroot}%{_datadir}/kio/servicemenus/pdfstudio-actions.desktop
%{python3} -m compileall -q -o 0 -o 1 -d %{appdir} %{buildroot}%{appdir} >/dev/null

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}.desktop
appstreamcli validate --no-net --explain %{buildroot}%{_metainfodir}/%{app_id}.metainfo.xml || :
PYTHONPATH=%{buildroot}%{appdir}:%{buildroot}%{appdir}/vendor %{python3} -s -c \
    "import pdfstudio, pdfstudio.app, pdfstudio.desktop; print(pdfstudio.__version__)"

%files
%license LICENSE THIRD_PARTY.md
%license %{_licensedir}/%{name}/vendor
%doc README.md ROADMAP.md
%{_bindir}/pdfstudio
%{appdir}
%{_datadir}/applications/%{app_id}.desktop
%{_metainfodir}/%{app_id}.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/%{app_id}.svg
%dir %{_datadir}/kio
%dir %{_datadir}/kio/servicemenus
%{_datadir}/kio/servicemenus/pdfstudio-actions.desktop

%changelog
* Tue Dec 15 2026 PDF Studio contributors - 1.0.0-1
- Versión estable 1.0.0. Tema opcional Tahoe Blue (azul profundo con vidrio líquido simulado);
  los temas Claro y Oscuro no cambian.

* Tue Dec 15 2026 PDF Studio contributors - 0.9.3-1
- Lectura en voz alta con voces neuronales locales (Kokoro y Piper con sherpa-onnx), descarga
  opcional verificada, resaltado por frase, pausa, velocidad y lectura de la selección.

* Tue Dec 15 2026 PDF Studio contributors - 0.9.2-1
- Iconos del menú en modo oscuro, volver al editor desde Inicio, pruebas aisladas.

* Tue Dec 15 2026 PDF Studio contributors - 0.9.1-1
- Candidato previo a 1.0: historial y guardado robustos, documentos grandes y cifrados,
  exportación a Excel/Word más rápida, correcciones de interfaz.

* Tue Dec 15 2026 PDF Studio contributors - 0.9.0-1
- Paquete inicial: integración con KDE (lanzador, MIME, Dolphin, recientes),
  preferencias, sesión, sello de tiempo, fidelidad Word/Excel.
