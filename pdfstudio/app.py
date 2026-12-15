"""Punto de entrada de la aplicación."""
import sys


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("PDF Studio")
    app.setOrganizationName("PDFStudio")
    app.setDesktopFileName("pdfstudio")
    from .ui.mainwindow import MainWindow
    w = MainWindow()
    _install_excepthook(w)
    w.show()
    for a in argv[1:]:
        if not a.startswith("-"):
            w.open_path(a)
    return app.exec()


def _install_excepthook(win):
    """Los errores no capturados en manejadores de Qt se registran y se muestran
    en la barra de estado en lugar de perderse en silencio."""
    import traceback
    old = sys.excepthook

    def hook(etype, value, tb):
        traceback.print_exception(etype, value, tb)
        try:
            win.flash(f"Error: {value}", 8000)
        except Exception:
            old(etype, value, tb)
    sys.excepthook = hook


if __name__ == "__main__":
    sys.exit(main())
