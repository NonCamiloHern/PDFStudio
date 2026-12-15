"""Tareas en segundo plano mediante un proceso de trabajo (QProcess).

PyMuPDF no es seguro entre hilos; un proceso aparte permite OCR, conversión y
lotes sin bloquear la interfaz y sin riesgo para el documento abierto."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal
from PySide6.QtWidgets import QProgressDialog

ROOT = Path(__file__).resolve().parents[2]


class Task(QObject):
    progress = Signal(int, int, str)
    sub = Signal(int, int)       # progreso dentro del elemento en curso
    item = Signal(object)        # resultado de cada archivo de un lote
    finished = Signal(object)    # resultado
    failed = Signal(str)

    def __init__(self, job: dict, parent=None, title="Procesando", label="Trabajando…", dialog_parent=None):
        super().__init__(parent)
        self.job = job
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONPATH", str(ROOT) + (":" + env.value("PYTHONPATH") if env.contains("PYTHONPATH") else ""))
        env.insert("OMP_THREAD_LIMIT", "2")
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(str(ROOT))
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._done)
        self._buf = b""
        self._result = None
        self._error = None
        self.partial = []           # resultados recibidos (también si se cancela)
        self.dialog = None
        if dialog_parent is not None:
            self.dialog = QProgressDialog(label, "Cancelar", 0, 0, dialog_parent)
            self.dialog.setWindowTitle(title)
            self.dialog.setMinimumDuration(300)
            self.dialog.setAutoClose(False)
            self.dialog.setAutoReset(False)
            self.dialog.canceled.connect(self.cancel)

    def start(self):
        # El trabajo va por stdin (no por argv: /proc/<pid>/cmdline es legible por otros usuarios).
        self.proc.start(sys.executable, ["-m", "pdfstudio.worker", "-"])
        self.proc.write((json.dumps(self.job) + "\n").encode())
        self.proc.closeWriteChannel()
        return self

    def cancel(self):
        """Cancela: SIGTERM (el proceso borra la salida a medias e informa de lo hecho) y,
        si no termina en 4 s, SIGKILL."""
        if self.proc.state() != QProcess.NotRunning:
            self._error = "Cancelado"
            self.proc.terminate()
            from PySide6.QtCore import QTimer
            QTimer.singleShot(4000, self._kill)

    def _kill(self):
        try:
            if self.proc.state() != QProcess.NotRunning:
                self.proc.kill()
        except RuntimeError:
            pass

    def _read(self):
        self._buf += bytes(self.proc.readAllStandardOutput())
        while b"\n" in self._buf:
            line, self._buf = self._buf.split(b"\n", 1)
            line = line.decode("utf-8", "replace").strip()
            if line.startswith("PROGRESS "):
                parts = line.split(" ", 3)
                done, total = int(parts[1]), int(parts[2])
                label = json.loads(parts[3]) if len(parts) > 3 else ""
                if self.dialog:
                    self.dialog.setMaximum(max(total, 1))
                    self.dialog.setValue(done)
                    if label:
                        self.dialog.setLabelText(Path(label).name)
                self.progress.emit(done, total, label)
            elif line.startswith("SUB "):
                parts = line.split(" ")
                self.sub.emit(int(parts[1]), int(parts[2]))
            elif line.startswith("ITEM "):
                it = json.loads(line[5:])
                self.partial.append(it)
                self.item.emit(it)
            elif line.startswith("CANCELED "):
                self.partial = json.loads(line[9:])
                self._error = "Cancelado"
            elif line.startswith("RESULT "):
                self._result = json.loads(line[7:])
            elif line.startswith("ERROR "):
                self._error = json.loads(line[6:])

    def _done(self, code, status):
        self._read()
        if self.dialog:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
        if self._error is None and self._result is None:
            err = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace").strip().splitlines()
            self._error = err[-1] if err else f"El proceso terminó con código {code}"
        if self._error is not None:
            self.failed.emit(str(self._error))
        else:
            self.finished.emit(self._result)
        self.deleteLater()
