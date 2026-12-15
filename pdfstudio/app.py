"""Punto de entrada de la aplicación y línea de órdenes.

  pdfstudio [archivo ...]                     abrir en la interfaz
  pdfstudio --batch OP [--out DIR] archivo ...  procesar (diálogo de progreso; usado por Dolphin)
  pdfstudio --batch OP --headless ...         procesar sin interfaz (salida en texto)
  pdfstudio --list-ops | --version | --help
"""
import argparse
import sys


def _parser():
    from . import __version__
    p = argparse.ArgumentParser(prog="pdfstudio", description="Editor PDF nativo para KDE/Wayland.",
                                epilog="Operaciones de --batch: ver --list-ops.")
    p.add_argument("files", nargs="*", help="archivos a abrir o procesar")
    p.add_argument("--batch", metavar="OP", help="procesar los archivos con la operación OP")
    p.add_argument("--out", metavar="DIR", help="carpeta de salida (por defecto, la del primer archivo)")
    p.add_argument("--headless", action="store_true", help="con --batch: sin interfaz gráfica")
    p.add_argument("--list-ops", action="store_true", help="mostrar las operaciones de --batch")
    p.add_argument("--new-session", action="store_true", help="no restaurar la sesión anterior")
    p.add_argument("--version", action="version", version=f"PDF Studio {__version__}")
    return p


def run_cli(args) -> int | None:
    """Órdenes sin ventana principal. Devuelve el código de salida o None para abrir la GUI."""
    from pathlib import Path
    if args.list_ops:
        from .core import tools
        for k, v in tools.BATCH_OPS.items():
            print(f"{k:16} {v}")
        return 0
    if not args.batch:
        return None
    from .core import tools
    if args.batch not in tools.BATCH_OPS:
        print(f"Operación desconocida: {args.batch} (ver --list-ops)", file=sys.stderr)
        return 2
    files = [str(Path(f).resolve()) for f in args.files if Path(f).is_file()]
    if not files:
        print("No se indicaron archivos existentes", file=sys.stderr)
        return 2
    folder = str(Path(args.out).resolve()) if args.out else str(Path(files[0]).parent)
    if not args.headless:
        return -1          # lote con diálogo (necesita QApplication)
    bad = 0
    for i, f in enumerate(files, 1):
        try:
            out = tools.output_name(f, folder, args.batch)
            r = tools.run_op(args.batch, f, out, {})
            print(f"[{i}/{len(files)}] OK {f} -> {r.get('out', out)}")
        except Exception as e:
            bad += 1
            print(f"[{i}/{len(files)}] ERROR {f}: {e}", file=sys.stderr)
    return 1 if bad else 0


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    args, qt_args = _parser().parse_known_args(argv[1:])
    code = run_cli(args)
    if code is not None and code >= 0:
        return code
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication
    from . import APP_ID, APP_NAME
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication([argv[0]] + qt_args)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("PDFStudio")
    app.setDesktopFileName(APP_ID)          # app_id de Wayland = nombre del .desktop
    from .ui import icons
    app.setWindowIcon(icons.app_icon())
    if code == -1:                          # --batch con diálogo de progreso (Dolphin)
        from pathlib import Path
        from .ui import dialogs
        from .ui.tasks import Task
        files = [str(Path(f).resolve()) for f in args.files if Path(f).is_file()]
        folder = str(Path(args.out).resolve()) if args.out else str(Path(files[0]).parent)
        from .core import tools
        dlg = dialogs.BatchRunDialog(f"PDF Studio — {tools.BATCH_OPS[args.batch]}", files, folder)
        task = Task({"kind": "batch", "files": files, "op": args.batch, "folder": folder, "options": {}}, dlg)
        dlg.attach(task)
        task.start()
        dlg.exec()
        return 0 if dlg.state == "done" and all(r.get("ok") for r in dlg.results) else 1
    from .ui.mainwindow import MainWindow
    w = MainWindow()
    _install_excepthook(w)
    w.show()
    files = [a for a in args.files if not a.startswith("-")]
    if not files and not args.new_session:
        w.restore_session()
    for a in files:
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
