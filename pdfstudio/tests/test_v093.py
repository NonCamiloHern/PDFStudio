"""0.9.3: lectura en voz alta con voces neuronales locales (Kokoro/Piper vía sherpa-onnx)."""
import hashlib
import io
import os
import tarfile
import wave
from pathlib import Path

import pymupdf
import pytest

from pdfstudio.core import tts
from pdfstudio.tests.test_gui import pump, qapp, wait_until, win  # noqa: F401

FREE = {"Apache-2.0", "CC0-1.0", "MIT"}


def test_catalog_pinned_and_free_licenses():
    assert tts.voice(tts.DEFAULT_VOICE)["pack"] == "kokoro"
    langs = {(v["lang"][:2], v["gender"]) for v in tts.VOICES}
    assert {("es", "F"), ("es", "M"), ("en", "F"), ("en", "M")} <= langs
    for info in [tts.ENGINE] + list(tts.PACKS.values()):
        assert info["url"].startswith("https://github.com/k2-fsa/sherpa-onnx/releases/download/")
        assert len(info["sha256"]) == 64 and info["size"] > 1_000_000
    assert all(p["license"] in FREE for p in tts.PACKS.values())   # sin voces no comerciales
    assert all(v["pack"] in tts.PACKS for v in tts.VOICES)


def test_sentences_spans_cover_text():
    t = "Primera frase. ¿Segunda pregunta? ¡Tercera!\nTítulo sin punto\n" + "palabra, " * 60 + "fin."
    sp = tts.sentences(t)
    parts = [t[a:b] for a, b in sp]
    assert parts[:4] == ["Primera frase.", "¿Segunda pregunta?", "¡Tercera!", "Título sin punto"]
    assert all(len(p) <= 260 for p in parts) and parts[-1].endswith("fin.")
    assert all(sp[i][1] <= sp[i + 1][0] for i in range(len(sp) - 1))


def _bz2(tmp_path, members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as t:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    f = tmp_path / "p.tar.bz2"
    f.write_bytes(buf.getvalue())
    return f, dict(url=f.as_uri(), size=f.stat().st_size, sha256=hashlib.sha256(f.read_bytes()).hexdigest(),
                   dir="pack", license="CC0-1.0")


def test_download_verifies_and_extracts_safely(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    _f, info = _bz2(tmp_path, [("pack/tokens.txt", b"a 1\n")])
    seen = []
    out = tts.download(info, progress=lambda a, b: seen.append((a, b)))
    assert Path(out, "tokens.txt").read_text() == "a 1\n" and seen[-1] == (info["size"], info["size"])
    bad = dict(info, sha256="0" * 64)
    with pytest.raises(ValueError):
        tts.download(bad)
    _f2, evil = _bz2(tmp_path, [("../fuera.txt", b"x"), ("pack/tokens.txt", b"")])
    with pytest.raises(Exception):
        tts.download(evil)
    assert not (tmp_path / "data/pdfstudio/fuera.txt").exists()
    assert [p.name for p in tts.voices_dir().iterdir()] == ["pack"]          # sin temporales


def _tone(path, sec=.3, rate=24000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * int(sec * rate))


def test_neural_reading_session_gui(win, sample, tmp_path, monkeypatch):
    """Sesión de lectura con el motor simulado (el worker real se prueba aparte): barra, resaltado
    por frase, avance de página, pausa, velocidad, lectura de la selección y limpieza."""
    from PySide6.QtCore import QObject, Signal
    from pdfstudio.ui import speech
    jobs = []

    class FakeTask(QObject):
        item, finished, failed = Signal(object), Signal(object), Signal(str)

        def __init__(self, job, parent=None, **_k):
            super().__init__(parent)
            self.job = job
            jobs.append(job)

        def start(self):
            def emit():
                if getattr(self, "dead", False):
                    return
                for k, _t in enumerate(self.job["sentences"]):
                    p = Path(self.job["outdir"], f"{self.job.get('start', 0) + k:05d}.wav")
                    _tone(p)
                    self.item.emit({"i": self.job.get("start", 0) + k, "wav": str(p), "dur": .3})
                self.finished.emit({"done": True})
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, emit)
            return self

        def cancel(self):
            self.dead = True
            self.failed.emit("Cancelado")

    monkeypatch.setattr(speech, "Task", FakeTask)
    monkeypatch.setattr(speech.WavPlayer, "cmd", ["sleep", "0.15"])   # «reproduce» 0,15 s (sin sonido)
    monkeypatch.setattr(tts, "voice_ready", lambda vid: True)
    win.settings.setValue("tts/voice", "kokoro-es-alex")
    dw = win.open_path(sample)
    pump(150)
    dw.view.go_to(3)
    pump(50)
    r = win.reader
    win.do("speak")
    n = r.neural
    assert n is not None and win.reader_bar.isVisible() and "Álex" in win.reader_bar.status.text()
    assert jobs[0]["voice"] == "kokoro-es-alex" and "Página 4" in jobs[0]["sentences"][0]
    assert wait_until(lambda: dw.view.read_hl is not None, 3000)
    assert dw.view.read_hl[0] == 3 and dw.view.read_hl[1]
    first = n.items[0]["rects"][0]
    assert any(abs(first.y0 - w[1]) < 2 for w in dw.document.words(3) if w[4].startswith("Página"))
    # la página siguiente se sintetiza por adelantado
    assert wait_until(lambda: len(jobs) >= 2, 3000) and "Página 5" in jobs[1]["sentences"][0]
    # pausa y continuar
    win.reader_bar.pause_btn.setChecked(True)
    win.reader_bar.toggle_pause()
    assert n.paused and not n.player.playing()
    win.reader_bar.pause_btn.setChecked(False)
    win.reader_bar.toggle_pause()
    assert not n.paused
    # velocidad: re-sintetiza desde la frase en curso con la nueva velocidad
    win.reader_bar.speed.setValue(130)
    assert abs(jobs[-1]["speed"] - 1.3) < 1e-6 and win.settings.value("tts/speed", type=float) == 1.3
    # fin de cada frase → siguiente, hasta pasar a la página 5 y terminar
    assert wait_until(lambda: not r.active, 15000)            # frase a frase hasta el final
    assert len({j["sentences"][0][:9] for j in jobs if "Página" in j["sentences"][0]}) >= 2
    assert not r.active and not win.reader_bar.isVisible() and dw.view.read_hl is None
    assert not Path(n.tmp).exists()                          # temporales borrados
    # lectura de la selección (solo lo seleccionado)
    jobs.clear()
    ws = [w for w in dw.document.words(1) if w[4] in ("Página", "2", "título")]
    dw.view.sel_text = {1: ws}
    win.do("speak")
    assert jobs and jobs[0]["sentences"] == ["Página 2 título"] and r.neural.next_page is None
    win.do("speak")
    assert not r.active


def test_reader_falls_back_to_system_voice(win, sample, monkeypatch):
    """Sin voz natural instalada se usa la voz del sistema (emergencia) y la barra lo indica."""
    from pdfstudio.tests.test_experimental import FakeTTS
    dw = win.open_path(sample)
    pump(100)
    win.reader.tts = FakeTTS()
    win.settings.setValue("tts/voice", "kokoro-es-dora")
    assert not tts.voice_ready("kokoro-es-dora")
    win.do("speak")
    assert win.reader.neural is None and "Voz del sistema" in win.reader_bar.status.text()
    assert "Página 1" in win.reader.tts.said[-1]
    win.do("speak")


VOICES = os.environ.get("PDFSTUDIO_TEST_VOICES")


def _f0(path):
    """Frecuencia fundamental mediana (autocorrelación) de las tramas sonoras."""
    from array import array
    with wave.open(str(path)) as w:
        rate = w.getframerate()
        a = array("h", w.readframes(w.getnframes()))
    win_, f0s = int(rate * .04), []
    for s in range(0, len(a) - win_, win_):
        x = a[s:s + win_]
        if max(abs(v) for v in x) < 3000:
            continue
        best, lag_best = 0, 0
        for lag in range(rate // 400, rate // 70):
            c = sum(x[i] * x[i + lag] for i in range(0, win_ - lag, 2))
            if c > best:
                best, lag_best = c, lag
        if lag_best:
            f0s.append(rate / lag_best)
    f0s.sort()
    return f0s[len(f0s) // 2]


@pytest.mark.skipif(not VOICES, reason="PDFSTUDIO_TEST_VOICES no apunta a voces instaladas")
def test_real_neural_synthesis_worker(tmp_path, monkeypatch):
    """Síntesis real en el proceso de trabajo con sherpa-onnx (Kokoro y Piper): audio no vacío,
    más rápida que el tiempo real y voz femenina/masculina según el catálogo."""
    import json
    import subprocess
    import sys
    import time
    env = dict(os.environ, XDG_DATA_HOME=VOICES)
    job = lambda vid, text, speed=1.0: {"kind": "tts", "voice": vid, "speed": speed,  # noqa: E731
                                        "outdir": str(tmp_path), "start": 0, "sentences": text}
    res = {}
    for vid, text in [("kokoro-es-dora", ["Hola, esta es una prueba de lectura en voz alta en español."]),
                      ("kokoro-es-alex", ["El informe muestra un crecimiento sostenido durante el año."]),
                      ("kokoro-en-heart", ["Hello, this is a natural voice reading your document."]),
                      ("kokoro-en-michael", ["The quarterly report shows steady growth this year."])]:
        out = tmp_path / vid
        out.mkdir()
        j = dict(job(vid, text), outdir=str(out))
        t = time.time()
        r = subprocess.run([sys.executable, "-m", "pdfstudio.worker", "-"], input=json.dumps(j) + "\n",
                           capture_output=True, text=True, env=env, timeout=180)
        el = time.time() - t
        items = [json.loads(ln[5:]) for ln in r.stdout.splitlines() if ln.startswith("ITEM ")]
        assert len(items) == 1 and items[0]["dur"] > 1.5, r.stderr[-800:]
        res[vid] = (_f0(items[0]["wav"]), items[0]["dur"], el)
    for vid, (f0, dur, el) in res.items():
        g = tts.voice(vid)["gender"]
        assert (f0 > 160) if g == "F" else (f0 < 165), (vid, f0)
        assert el < dur + 6, (vid, el, dur)        # incluye cargar el modelo
