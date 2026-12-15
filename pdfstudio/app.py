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
    w.show()
    for a in argv[1:]:
        if not a.startswith("-"):
            w.open_path(a)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
