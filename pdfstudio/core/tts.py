"""Lectura en voz alta con síntesis neuronal local (sin Qt).

Motor: sherpa-onnx (Apache-2.0, con ONNX Runtime, MIT) mediante su API en C con ctypes: no requiere
ruedas de Python (no las hay de onnxruntime para Python 3.15). Modelos: Kokoro 82M multilingüe
(Apache-2.0; voces masculinas y femeninas en español e inglés) y, como alternativa ligera, voces Piper
en español con licencia libre. Motor y modelos se descargan solo a petición del usuario, desde las
publicaciones oficiales de sherpa-onnx, con tamaño y sha256 fijados; el texto de los documentos nunca
sale del equipo. eSpeak NG / speech-dispatcher quedan como alternativa de emergencia (ui.Reader).
"""
import ctypes
import hashlib
import os
import re
import shutil
import tarfile
import tempfile
import urllib.request
import wave
from array import array
from pathlib import Path

_GH = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
# 1.12.x: la serie 2.x eliminó la fonetización con espeak-ng de Kokoro (solo léxicos inglés/chino: el
# español perdía las palabras). Las estructuras de la API en C se comprobaron contra c-api.h de esta versión.
ENGINE = dict(url=_GH + "v1.12.40/sherpa-onnx-v1.12.40-linux-x64-shared-lib.tar.bz2", size=9041931,
              sha256="818b9fc1e9c250472112e8d91ee92156481a5c163148565cbc92d7a39bdfbd0f",
              dir="sherpa-onnx-v1.12.40-linux-x64-shared-lib",
              license="sherpa-onnx Apache-2.0; ONNX Runtime MIT")
PACKS = {
    "kokoro": dict(url=_GH + "tts-models/kokoro-int8-multi-lang-v1_0.tar.bz2", size=132353410,
                   sha256="72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653",
                   dir="kokoro-int8-multi-lang-v1_0", label="Kokoro 82M multilingüe (int8)",
                   license="Apache-2.0"),
    "piper-es-davefx": dict(url=_GH + "tts-models/vits-piper-es_ES-davefx-medium-int8.tar.bz2", size=21171632,
                            sha256="8bb8ac1cefb727caec9bd9c6c3185c673c8b42c53bd29bb25d5a7715dac37125",
                            dir="vits-piper-es_ES-davefx-medium-int8", label="Piper es_ES davefx",
                            license="CC0-1.0", onnx="es_ES-davefx-medium.onnx"),
    "piper-es-claude": dict(url=_GH + "tts-models/vits-piper-es_MX-claude-high-int8.tar.bz2", size=21216685,
                            sha256="0f9fc9c07d2e17bdc0f5f33a657addae92085da85704cb86a861e59d32f3bbfa",
                            dir="vits-piper-es_MX-claude-high-int8", label="Piper es_MX claude",
                            license="Apache-2.0", onnx="es_MX-claude-high.onnx"),
}
# sid: índice del hablante en voices.bin de Kokoro v1.0 (orden oficial de sherpa-onnx)
VOICES = [
    dict(id="kokoro-es-dora", name="Dora", lang="es", gender="F", pack="kokoro", sid=28),
    dict(id="kokoro-es-alex", name="Álex", lang="es", gender="M", pack="kokoro", sid=29),
    dict(id="kokoro-en-heart", name="Heart (EE. UU.)", lang="en", gender="F", pack="kokoro", sid=3),
    dict(id="kokoro-en-michael", name="Michael (EE. UU.)", lang="en", gender="M", pack="kokoro", sid=16),
    dict(id="kokoro-en-emma", name="Emma (R. Unido)", lang="en-gb", gender="F", pack="kokoro", sid=21),
    dict(id="kokoro-en-george", name="George (R. Unido)", lang="en-gb", gender="M", pack="kokoro", sid=26),
    dict(id="piper-es-davefx", name="Davefx (ligera)", lang="es", gender="M", pack="piper-es-davefx", sid=0),
    dict(id="piper-es-claude", name="Claude (ligera, México)", lang="es", gender="F", pack="piper-es-claude", sid=0),
]
DEFAULT_VOICE = "kokoro-es-dora"


def voices_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "pdfstudio" / "voices"


def voice(vid):
    return next((v for v in VOICES if v["id"] == vid), None)


def _lib_path():
    return voices_dir() / ENGINE["dir"] / "lib" / "libsherpa-onnx-c-api.so"


def engine_installed():
    return _lib_path().is_file()


def pack_installed(pack):
    return (voices_dir() / PACKS[pack]["dir"] / "tokens.txt").is_file()


def voice_ready(vid):
    v = voice(vid)
    return bool(v) and engine_installed() and pack_installed(v["pack"])


def missing_downloads(vid):
    """[(nombre, info)] que faltan para usar la voz (motor y paquete de modelo)."""
    v = voice(vid)
    out = [] if engine_installed() else [("engine", ENGINE)]
    if v and not pack_installed(v["pack"]):
        out.append((v["pack"], PACKS[v["pack"]]))
    return out


def download(info, progress=None, check=None):
    """Descarga y extrae un paquete fijado (tamaño + sha256) en voices_dir(). progress(hecho, total)."""
    dest = voices_dir()
    dest.mkdir(parents=True, exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix=".descarga-", dir=dest))
    try:
        arch = tmpdir / "p.tar.bz2"
        h = hashlib.sha256()
        done = 0
        req = urllib.request.Request(info["url"], headers={"User-Agent": "PDFStudio"})
        with urllib.request.urlopen(req, timeout=60) as r, open(arch, "wb") as f:
            while chunk := r.read(1 << 18):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if done > info["size"]:
                    raise ValueError("Descarga mayor de lo esperado")
                if progress:
                    progress(done, info["size"])
                if check:
                    check()
        if done != info["size"] or h.hexdigest() != info["sha256"]:
            raise ValueError("La descarga no coincide con la suma de verificación publicada")
        out = tmpdir / "x"
        with tarfile.open(arch) as t:
            t.extractall(out, filter="data")      # sin rutas absolutas, «..» ni enlaces fuera
        src = out / info["dir"]
        if not src.is_dir():
            raise ValueError("Contenido inesperado en el paquete")
        final = dest / info["dir"]
        if final.exists():
            shutil.rmtree(final)
        os.replace(src, final)
        return str(final)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ------------------------------------------------------------------- texto
_SENT = re.compile(r"[^.!?;:\n]*[.!?;:]+[\"»”’)\]]*|[^.!?;:\n]+", re.S)


def sentences(text, max_len=260):
    """Divide en frases [(inicio, fin)] sobre el texto original (para resaltar lo leído)."""
    out = []
    for m in _SENT.finditer(text):
        a, b = m.span()
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        while b - a > max_len:            # frases muy largas: cortar en coma o espacio
            cut = text.rfind(",", a, a + max_len)
            cut = cut + 1 if cut > a + 40 else (text.rfind(" ", a, a + max_len) if text.rfind(" ", a, a + max_len) > a
                                                else a + max_len)
            out.append((a, cut))
            a = cut
            while a < b and text[a].isspace():
                a += 1
        if b > a and re.search(r"\w", text[a:b]):
            out.append((a, b))
    return out


# ------------------------------------------------------------------- motor (ctypes)
_c = ctypes.c_char_p
_f = ctypes.c_float
_i = ctypes.c_int32


class _Vits(ctypes.Structure):
    _fields_ = [("model", _c), ("lexicon", _c), ("tokens", _c), ("data_dir", _c), ("noise_scale", _f),
                ("noise_scale_w", _f), ("length_scale", _f), ("dict_dir", _c)]


class _Matcha(ctypes.Structure):
    _fields_ = [("acoustic_model", _c), ("vocoder", _c), ("lexicon", _c), ("tokens", _c), ("data_dir", _c),
                ("noise_scale", _f), ("length_scale", _f), ("dict_dir", _c)]


class _Kokoro(ctypes.Structure):
    _fields_ = [("model", _c), ("voices", _c), ("tokens", _c), ("data_dir", _c), ("length_scale", _f),
                ("dict_dir", _c), ("lexicon", _c), ("lang", _c)]


class _Kitten(ctypes.Structure):
    _fields_ = [("model", _c), ("voices", _c), ("tokens", _c), ("data_dir", _c), ("length_scale", _f)]


class _Zipvoice(ctypes.Structure):
    _fields_ = [("tokens", _c), ("encoder", _c), ("decoder", _c), ("vocoder", _c), ("data_dir", _c),
                ("lexicon", _c), ("feat_scale", _f), ("t_shift", _f), ("target_rms", _f), ("guidance_scale", _f)]


class _Pocket(ctypes.Structure):
    _fields_ = [("lm_flow", _c), ("lm_main", _c), ("encoder", _c), ("decoder", _c), ("text_conditioner", _c),
                ("vocab_json", _c), ("token_scores_json", _c), ("voice_embedding_cache_capacity", _i)]


class _Supertonic(ctypes.Structure):
    _fields_ = [("duration_predictor", _c), ("text_encoder", _c), ("vector_estimator", _c), ("vocoder", _c),
                ("tts_json", _c), ("unicode_indexer", _c), ("voice_style", _c)]


class _Model(ctypes.Structure):
    _fields_ = [("vits", _Vits), ("num_threads", _i), ("debug", _i), ("provider", _c), ("matcha", _Matcha),
                ("kokoro", _Kokoro), ("kitten", _Kitten), ("zipvoice", _Zipvoice), ("pocket", _Pocket),
                ("supertonic", _Supertonic)]


class _Config(ctypes.Structure):
    _fields_ = [("model", _Model), ("rule_fsts", _c), ("max_num_sentences", _i), ("rule_fars", _c),
                ("silence_scale", _f)]


class _Audio(ctypes.Structure):
    _fields_ = [("samples", ctypes.POINTER(_f)), ("n", _i), ("sample_rate", _i)]


class Synth:
    """Un modelo cargado (Kokoro o Piper) para una voz; generate() devuelve PCM de 16 bits."""

    def __init__(self, vid, threads=2):
        v = voice(vid)
        if not voice_ready(vid):
            raise RuntimeError("Voz no instalada")
        self.voice = v
        lib = ctypes.CDLL(str(_lib_path()))       # el RPATH del paquete resuelve libonnxruntime.so
        lib.SherpaOnnxCreateOfflineTts.restype = ctypes.c_void_p
        lib.SherpaOnnxCreateOfflineTts.argtypes = [ctypes.POINTER(_Config)]
        lib.SherpaOnnxOfflineTtsGenerate.restype = ctypes.POINTER(_Audio)
        lib.SherpaOnnxOfflineTtsGenerate.argtypes = [ctypes.c_void_p, _c, _i, _f]
        lib.SherpaOnnxDestroyOfflineTtsGeneratedAudio.argtypes = [ctypes.POINTER(_Audio)]
        lib.SherpaOnnxDestroyOfflineTts.argtypes = [ctypes.c_void_p]
        lib.SherpaOnnxOfflineTtsSampleRate.argtypes = [ctypes.c_void_p]
        lib.SherpaOnnxOfflineTtsSampleRate.restype = _i
        self.lib = lib
        d = voices_dir() / PACKS[v["pack"]]["dir"]
        e = lambda s: str(s).encode()  # noqa: E731
        cfg = _Config()
        m = cfg.model
        m.num_threads, m.provider = threads, b"cpu"
        if v["pack"] == "kokoro":
            k = m.kokoro
            k.model, k.voices, k.tokens = e(d / "model.int8.onnx"), e(d / "voices.bin"), e(d / "tokens.txt")
            k.data_dir, k.dict_dir = e(d / "espeak-ng-data"), e(d / "dict")
            # léxico inglés (palabras inglesas dentro del texto); el resto se fonetiza con espeak-ng-data
            # según «lang» (español incluido)
            k.lexicon = e(d / ("lexicon-gb-en.txt" if v["lang"] == "en-gb" else "lexicon-us-en.txt"))
            # nombres de voz de espeak-ng: «en» es el inglés británico (RP)
            k.lang, k.length_scale = e({"en": "en-us", "en-gb": "en"}.get(v["lang"], v["lang"])), 1.0
        else:
            p = m.vits
            p.model, p.tokens, p.data_dir = e(d / PACKS[v["pack"]]["onnx"]), e(d / "tokens.txt"), e(d / "espeak-ng-data")
            p.noise_scale, p.noise_scale_w, p.length_scale = .667, .8, 1.0
        cfg.max_num_sentences = 1
        self._keep = cfg                          # las cadenas deben vivir mientras exista el motor
        self.tts = lib.SherpaOnnxCreateOfflineTts(ctypes.byref(cfg))
        if not self.tts:
            raise RuntimeError("No se pudo cargar el modelo de voz")
        self.rate = lib.SherpaOnnxOfflineTtsSampleRate(self.tts)

    def generate(self, text, speed=1.0):
        """(pcm16 bytes, frecuencia) para un fragmento de texto."""
        a = self.lib.SherpaOnnxOfflineTtsGenerate(self.tts, text.encode("utf-8"), int(self.voice["sid"]),
                                                  float(speed))
        if not a:
            raise RuntimeError("La síntesis falló")
        try:
            n, rate = a.contents.n, a.contents.sample_rate
            s = a.contents.samples
            pcm = array("h", (max(-32768, min(32767, int(s[i] * 32767))) for i in range(n)))
        finally:
            self.lib.SherpaOnnxDestroyOfflineTtsGeneratedAudio(a)
        return pcm.tobytes(), rate

    def close(self):
        if getattr(self, "tts", None):
            self.lib.SherpaOnnxDestroyOfflineTts(self.tts)
            self.tts = None


def write_wav(path, pcm, rate):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return len(pcm) / 2 / rate
