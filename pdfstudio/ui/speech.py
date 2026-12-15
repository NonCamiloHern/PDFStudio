"""Lectura en voz alta con voces neuronales locales (core.tts en el proceso de trabajo).

La síntesis va frase a frase en segundo plano (worker «tts»); la interfaz reproduce cada frase (pw-play,
paplay o aplay en un proceso) en cuanto está lista, resalta en la página la frase que suena y sintetiza por adelantado
la página siguiente. Barra de control: voz (con descarga opcional), vista previa, velocidad, pausa,
continuar y detener.
"""
import shutil
import tempfile

import pymupdf
from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QSlider, QToolButton

from ..core import ops, tts
from . import icons
from .tasks import Task

SYSTEM_VOICE = "system"
PREVIEW = {"es": "Hola, así sonará la lectura de tus documentos.",
           "en": "Hello, this is how your documents will sound.",
           "en-gb": "Hello, this is how your documents will sound."}


def segments(words_in_order, pno):
    """Texto continuo de unas palabras ya ordenadas y [(inicio, fin, palabra)] para resaltar."""
    text, spans, last = "", [], None
    for w in words_in_order:
        key = (w[5], w[6]) if len(w) > 6 else None
        if text:
            text += "\n" if key and last and key[0] != last[0] else " "
        spans.append((len(text), len(text) + len(w[4]), w))
        text += w[4]
        last = key
    return text, spans


def page_words_in_order(page, words):
    """Palabras de la página en orden de lectura (bloques ordenados como en la exportación)."""
    from ..core.convert import _ordered_blocks
    blocks = [pymupdf.Rect(b["bbox"]) for b in _ordered_blocks(page) if b.get("type") == 0]
    groups = [[] for _ in blocks]
    rest = []
    for w in words:
        c = pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
        k = next((i for i, r in enumerate(blocks) if c in r), None)
        (groups[k] if k is not None else rest).append(w)
    out = []
    for g in groups + [rest]:
        out += sorted(g, key=lambda w: (w[5], w[6], w[7]) if len(w) > 7 else (w[1], w[0]))
    return out


def sentence_items(words_in_order, pno):
    """[{texto, pno, rects}] por frase."""
    text, spans = segments(words_in_order, pno)
    items = []
    for a, b in tts.sentences(text):
        ws = [w for s, e, w in spans if s < b and e > a]
        items.append({"text": text[a:b], "pno": pno, "rects": ops.line_rects(ws)})
    return items


class WavPlayer(QObject):
    """Reproduce un WAV con PipeWire/PulseAudio/ALSA en un proceso aparte (sin bloquear la interfaz).
    Pausa real con SIGSTOP/SIGCONT; detener mata el proceso."""
    ended = Signal()
    cmd = None                       # p. ej. ["pw-play"]; se detecta al primer uso

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self.paused = False

    @classmethod
    def command(cls):
        if cls.cmd is None:
            exe = next((shutil.which(e) for e in ("pw-play", "paplay", "aplay") if shutil.which(e)), None)
            cls.cmd = [exe] if exe else []
        return cls.cmd

    def play(self, wav):
        self.stop()
        if not self.command():
            raise RuntimeError("No hay reproductor de audio (pw-play, paplay o aplay)")
        from PySide6.QtCore import QProcess
        self.proc = p = QProcess(self)
        p.finished.connect(lambda *_a, p=p: p is self.proc and (setattr(self, "proc", None), self.ended.emit()))
        p.start(self.cmd[0], self.cmd[1:] + [wav])

    def playing(self):
        return self.proc is not None and not self.paused

    def pause(self, on):
        import os
        import signal
        if self.proc is not None and self.proc.processId():
            os.kill(self.proc.processId(), signal.SIGSTOP if on else signal.SIGCONT)
        self.paused = on

    def stop(self):
        p, self.proc = self.proc, None
        if p is not None:
            if self.paused:
                self.pause(False)
            p.kill()
            p.waitForFinished(1000)
            p.deleteLater()
        self.paused = False


class NeuralReader(QObject):
    """Una sesión de lectura: cola de frases (texto, página, rectángulos, wav)."""
    finished = Signal()
    failed = Signal(str)

    def __init__(self, win, dw, voice, speed):
        super().__init__(win)
        self.win, self.dw, self.voice, self.speed = win, dw, voice, speed
        self.items, self.i = [], 0
        self.next_page = None            # siguiente página por sintetizar (None: no seguir)
        self.task = None
        self.synthesizing = False
        self.waiting = False
        self.paused = False
        self.tmp = tempfile.mkdtemp(prefix="pdfstudio-voz-")
        self.player = WavPlayer(self)
        self.player.ended.connect(self._ended)

    # ----------------------------------------------------------- cola
    def start_selection(self, sel):
        for pno in sorted(sel):
            if sel[pno]:
                self.items += sentence_items(sel[pno], pno)
        self._synth(0)
        self._play_when_ready()

    def start_page(self, pno):
        self.next_page = pno
        self._queue_next_page()
        self._play_when_ready()

    def _queue_next_page(self):
        doc = self.dw.document
        while self.next_page is not None and self.next_page < len(doc):
            pno = self.next_page
            self.next_page += 1
            items = sentence_items(page_words_in_order(doc.page(pno), doc.words(pno)), pno)
            if items:
                start = len(self.items)
                self.items += items
                self._synth(start)
                return True
        self.next_page = None
        return False

    def _synth(self, start):
        job = {"kind": "tts", "voice": self.voice, "speed": self.speed, "outdir": self.tmp, "start": start,
               "sentences": [it["text"] for it in self.items[start:]]}
        self.task = Task(job, parent=self)
        self.synthesizing = True
        self.task.item.connect(self._ready)
        self.task.finished.connect(self._synth_done)
        self.task.failed.connect(self._synth_failed)
        self.task.start()

    def _synth_failed(self, e):
        self.synthesizing = False
        if e != "Cancelado":
            self.failed.emit(e)

    def _ready(self, it):
        if it["i"] < len(self.items):
            self.items[it["i"]]["wav"] = it["wav"]
            if self.waiting and it["i"] == self.i:
                self._play_when_ready()

    def _synth_done(self, _res):
        self.synthesizing = False
        # página sintetizada: preparar ya la siguiente mientras suena esta
        if self.next_page is not None and not self._queue_next_page() and self.i >= len(self.items):
            self.finished.emit()

    # ----------------------------------------------------------- reproducción
    def _play_when_ready(self):
        if self.i >= len(self.items):
            if self.next_page is None and (self.task is None or not self._running()):
                self.finished.emit()
            else:
                self.waiting = True
            return
        it = self.items[self.i]
        if not it.get("wav"):
            self.waiting = True
            return
        self.waiting = False
        v = self.dw.view
        v.read_hl = (it["pno"], it["rects"])
        if v.current != it["pno"] or not self._visible(it):
            v.go_to(it["pno"], it["rects"][0] if it["rects"] else None)
        v.viewport().update()
        try:
            self.player.play(it["wav"])
        except RuntimeError as e:
            self.failed.emit(str(e))
            return
        if self.paused:
            self.player.pause(True)

    def _visible(self, it):
        v = self.dw.view
        if not it["rects"]:
            return True
        r = v.rect_to_view(it["pno"], it["rects"][0])
        return v.viewport().rect().contains(r.toRect())

    def _running(self):
        return self.synthesizing

    def _ended(self):
        self.i += 1
        QTimer.singleShot(30, self._play_when_ready)

    def pause(self, on):
        self.paused = on
        self.player.pause(on)

    def restart(self, voice=None, speed=None):
        """Cambio de voz o de velocidad: re-sintetizar desde la frase en curso."""
        self.voice = voice or self.voice
        self.speed = speed or self.speed
        self._cancel_task()
        self.player.stop()
        rest = self.items[self.i:]
        for it in rest:
            it.pop("wav", None)
        self.items, self.i = rest, 0
        if self.next_page is not None and rest:
            self.next_page = rest[-1]["pno"] + 1
        if rest:
            self._synth(0)
        self._play_when_ready()

    def _cancel_task(self):
        if self.task is not None and self.synthesizing:
            try:
                self.task.item.disconnect()
                self.task.finished.disconnect()
                self.task.failed.disconnect()
                self.task.cancel()
            except (RuntimeError, TypeError):    # tarea ya terminada y destruida
                pass
        self.synthesizing = False

    def stop(self):
        self._cancel_task()
        self.player.stop()
        v = self.dw.view
        v.read_hl = None
        v.viewport().update()
        shutil.rmtree(self.tmp, ignore_errors=True)


class ReaderBar(QFrame):
    """Barra de lectura: voz, vista previa, velocidad, pausa/continuar y detener."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName("ReaderBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 4, 12, 4)
        lay.setSpacing(8)
        self.icon = QLabel()
        lay.addWidget(self.icon)
        lay.addWidget(QLabel("Voz"))
        self.voice = QComboBox()
        self.voice.setMinimumWidth(260)
        lay.addWidget(self.voice)
        self.preview_btn = self._btn("speak", "Escuchar una muestra de la voz", self.preview)
        lay.addWidget(self.preview_btn)
        lay.addSpacing(12)
        lay.addWidget(QLabel("Velocidad"))
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(60, 160)
        self.speed.setSingleStep(5)
        self.speed.setPageStep(10)
        self.speed.setFixedWidth(140)
        self.speed_lbl = QLabel()
        self.speed_lbl.setMinimumWidth(40)
        lay.addWidget(self.speed)
        lay.addWidget(self.speed_lbl)
        lay.addStretch(1)
        self.status = QLabel()
        self.status.setProperty("muted", True)
        lay.addWidget(self.status)
        self.pause_btn = self._btn("pause", "Pausa / continuar", self.toggle_pause)
        self.pause_btn.setCheckable(True)
        lay.addWidget(self.pause_btn)
        lay.addWidget(self._btn("stop", "Detener la lectura", lambda: self.win.reader.stop()))
        s = win.settings
        self.speed.setValue(int(round(float(s.value("tts/speed", 1.0)) * 100)))
        self._speed_label()
        self.fill()
        self.voice.activated.connect(self._voice_chosen)
        self.speed.valueChanged.connect(self._speed_label)
        self.speed.sliderReleased.connect(self._speed_set)
        self.speed.valueChanged.connect(lambda *_: not self.speed.isSliderDown() and self._speed_set())
        self._preview = None
        self.hide()

    def _btn(self, ic, tip, fn):
        b = QToolButton()
        b.setIcon(icons.icon(ic))
        b.setProperty("icon_name", ic)
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.clicked.connect(lambda *_: fn())
        return b

    # ----------------------------------------------------------- voz
    def fill(self):
        cur = self.current_voice()
        self.voice.clear()
        for v in tts.VOICES:
            lang = {"es": "Español", "en": "Inglés", "en-gb": "Inglés"}[v["lang"]]
            g = "mujer" if v["gender"] == "F" else "hombre"
            mark = "" if tts.voice_ready(v["id"]) else "  ⤓ descargar"
            self.voice.addItem(f"{v['name']} · {lang}, {g}{mark}", v["id"])
        self.voice.addItem("Voz del sistema (eSpeak / speech-dispatcher, emergencia)", SYSTEM_VOICE)
        k = self.voice.findData(cur)
        self.voice.setCurrentIndex(max(k, 0))

    def current_voice(self):
        return self.win.settings.value("tts/voice", tts.DEFAULT_VOICE)

    def _voice_chosen(self, _i):
        vid = self.voice.currentData()
        if vid != SYSTEM_VOICE and not tts.voice_ready(vid):
            if not self.download(vid):
                self.fill()
                return
        self.win.settings.setValue("tts/voice", vid)
        self.fill()
        self.win.reader.voice_changed()

    def download(self, vid):
        """Descarga opcional (motor + modelo) tras confirmar tamaño y licencia."""
        need = tts.missing_downloads(vid)
        mb = sum(i["size"] for _n, i in need) / 1e6
        lic = "; ".join(i["license"] for _n, i in need)
        if QMessageBox.question(self.win, "Descargar voz",
                                f"La voz necesita descargar {mb:.0f} MB (una sola vez) desde las publicaciones "
                                f"oficiales de sherpa-onnx en GitHub.\nLicencias: {lic}.\n\nLos documentos nunca "
                                "se envían: la síntesis es local.\n¿Descargar ahora?") != QMessageBox.Yes:
            return False
        t = Task({"kind": "tts-download", "voice": vid}, dialog_parent=self.win,
                 title="Descargar voz", label="Descargando…")
        res = self._wait(t)
        if not tts.voice_ready(vid):
            QMessageBox.warning(self.win, "Descargar voz", f"No se pudo descargar la voz.\n{res or ''}")
            return False
        return True

    @staticmethod
    def _wait(t):
        from PySide6.QtCore import QEventLoop
        loop = QEventLoop()
        box = {}
        t.finished.connect(lambda r: (box.setdefault("r", r), loop.quit()))
        t.failed.connect(lambda e: (box.setdefault("e", e), loop.quit()))
        t.start()
        loop.exec()
        return box.get("e")

    def preview(self):
        vid = self.voice.currentData()
        if vid == SYSTEM_VOICE or not tts.voice_ready(vid):
            if vid != SYSTEM_VOICE and not self.download(vid):
                return
            if vid == SYSTEM_VOICE:
                self.win.reader.say_system(PREVIEW["es"])
                return
            self.fill()
        if self._preview is None:
            self._preview = (WavPlayer(self), None, tempfile.mkdtemp(prefix="pdfstudio-voz-"))
        p, _out, tmp = self._preview
        self.status.setText("Preparando muestra…")
        t = Task({"kind": "tts", "voice": vid, "speed": self.speed.value() / 100, "outdir": tmp,
                  "sentences": [PREVIEW[tts.voice(vid)["lang"]]]}, parent=self)
        t.item.connect(lambda it: (self.status.setText(""), p.play(it["wav"])))
        t.failed.connect(lambda e: self.status.setText(f"Error: {e}"))
        t.start()

    # ----------------------------------------------------------- velocidad y pausa
    def _speed_label(self, *_a):
        self.speed_lbl.setText(f"{self.speed.value() / 100:.2f}×".replace(".", ","))

    def _speed_set(self):
        v = self.speed.value() / 100
        if abs(float(self.win.settings.value("tts/speed", 1.0)) - v) > 1e-3:
            self.win.settings.setValue("tts/speed", v)
            self.win.reader.speed_changed()

    def toggle_pause(self):
        self.win.reader.pause(self.pause_btn.isChecked())
        self.pause_btn.setIcon(icons.icon("play" if self.pause_btn.isChecked() else "pause"))

    def shown(self, label):
        self.fill()
        self.pause_btn.setChecked(False)
        self.pause_btn.setIcon(icons.icon("pause"))
        self.icon.setPixmap(icons.icon("speak").pixmap(18, 18))
        self.status.setText(label)
        self.show()

    def cleanup(self):
        if self._preview:
            self._preview[0].stop()
            shutil.rmtree(self._preview[2], ignore_errors=True)
            self._preview = None
