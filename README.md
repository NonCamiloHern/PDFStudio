<div align="center">

<img src="pdfstudio/data/io.github.noncamilohern.PDFStudio.svg" width="110" alt="PDF Studio">

# PDF Studio

**Your documents. Your tools. Your Linux.**

A native, open-source PDF editor for Linux.

![Version](https://img.shields.io/badge/version-1.0.0-80B6FA)
![Platform](https://img.shields.io/badge/platform-Linux-blue)
![License](https://img.shields.io/badge/license-AGPL--3.0-green)
![Python](https://img.shields.io/badge/Python-PySide6-blue)

[Download](https://github.com/NonCamiloHern/PDFStudio/releases/latest) ·
[Documentation](docs/README-technical.md) ·
[Report a bug](https://github.com/NonCamiloHern/PDFStudio/issues) ·
[Español](#español)

</div>

---

## About

PDF Studio is a native PDF editor designed for Linux users
who want advanced document tools without Wine or Electron.

Built with Python, PySide6 and PyMuPDF, it combines a clean
interface, local processing and advanced PDF capabilities.

## Screenshots

### Dark mode

![Dark mode](docs/capturas/documento-dark.png)

### Light mode

![Light mode](docs/capturas/documento-light.png)

### Home

![Home](docs/capturas/inicio-dark.png)

### Neural text-to-speech

![Read aloud](docs/capturas/lectura-voz-dark.png)

## Features

| Category | Capabilities |
|---|---|
| Editing | Text, images, annotations, freehand drawing |
| Documents | Merge, split, rotate, reorder and extract pages |
| Conversion | Word, Excel, PowerPoint, Markdown and plain text |
| OCR | Optical character recognition |
| Security | Encryption, redaction and digital signatures |
| Accessibility | Local neural text-to-speech |
| Productivity | Batch processing, forms, undo and redo |
| Appearance | Light, Dark and Tahoe Blue themes |
| Desktop | KDE Plasma, Wayland and Dolphin integration |

## Local neural voices

PDF Studio supports local neural speech synthesis through
Kokoro and Piper, powered by sherpa-onnx.

- Spanish and English voices.
- Adjustable reading speed.
- Sentence highlighting.
- Pause, resume and voice preview.
- Offline synthesis after downloading the required models.

## Installation

Download the packages from the
[Releases page](https://github.com/NonCamiloHern/PDFStudio/releases).

### Fedora 45

Download the RPM package and run:

```bash
sudo dnf install ./pdfstudio-1.0.0-1.fc45.noarch.rpm
```

### Flatpak

Download the Flatpak bundle and run:

```bash
flatpak install --user ./pdfstudio-1.0.0.flatpak
```

Launch the application:

```bash
flatpak run io.github.noncamilohern.PDFStudio
```

The required KDE runtime must be available.

### Verify installation

For RPM installations:

```bash
pdfstudio --version
```

## Visual themes

- **Light:** clean and neutral.
- **Dark:** comfortable for low-light environments.
- **Tahoe Blue:** deep blue tones and simulated liquid glass,
  inspired by macOS Tahoe.

Themes do not alter the original colors of PDF documents.

## Privacy

PDF processing and neural speech synthesis are performed locally.
Internet access is required for initial voice downloads and
optional online services such as certificate validation.

## Technology

- Python
- PySide6 / Qt 6
- PyMuPDF
- pyHanko
- sherpa-onnx
- Kokoro and Piper

## Project documentation

- [Technical documentation](docs/README-technical.md)
- [Roadmap and known limitations](ROADMAP.md)
- [Changelog](CHANGELOG.md)
- [Third-party licenses](THIRD_PARTY.md)

## Known limitations

- Complex PDF-to-Office conversions may lose layout fidelity.
- Editing signed PDFs may invalidate existing signatures.
- Tahoe Blue uses simulated glass rather than real-time blur.
- RPM and Flatpak installations maintain separate voice caches.
- Office-to-PDF conversion requires additional dependencies
  and is not currently supported in the Flatpak package.

## Contributing

Bug reports, suggestions and contributions are welcome.

Please include your Linux distribution, PDF Studio version
and steps to reproduce the issue.

Do not attach confidential PDF documents to public issues.

## License

PDF Studio is distributed under the AGPL-3.0-or-later license.

See [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md).

---

## Español

PDF Studio es un editor PDF nativo, libre y de código abierto
para Linux, desarrollado con Python, PySide6 y PyMuPDF.

### Características principales

- Edición de texto e imágenes.
- Anotaciones, formularios y firmas digitales.
- Organización y extracción de páginas.
- Conversión a formatos Office, Markdown y texto.
- Reconocimiento óptico de caracteres.
- Lectura en voz alta con voces neuronales locales.
- Cifrado, redacción y procesamiento por lotes.
- Temas Claro, Oscuro y Tahoe Blue.
- Integración con KDE Plasma y Wayland.

### Descargas

Consulta las versiones disponibles en
[GitHub Releases](https://github.com/NonCamiloHern/PDFStudio/releases).

### Documentación

- [Documentación técnica](docs/README-technical.md)
- [Hoja de ruta](ROADMAP.md)
- [Registro de cambios](CHANGELOG.md)

---

<div align="center">

**Developed by NonCamiloHern**

Built for Linux. Designed for everyday use.

</div>
