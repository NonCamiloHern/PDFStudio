"""Proceso de trabajo: ejecuta tareas pesadas fuera de la interfaz.

Uso: python -m pdfstudio.worker '<json>'   o   python -m pdfstudio.worker - < trabajo.json
(la interfaz usa stdin: las contraseñas no aparecen en la línea de órdenes visible con ps)
Protocolo por stdout (una línea por mensaje):
  PROGRESS <hecho> <total> <etiqueta>
  SUB <hecho> <total>            (progreso dentro del archivo en curso)
  ITEM <json>                    (resultado de cada archivo de un lote)
  CANCELED <json>                (cancelado con SIGTERM: resultados parciales)
  RESULT <json>
  ERROR <mensaje>
"""
import glob
import json
import os
import signal
import sys
import traceback


class Cancelled(BaseException):
    pass


_current: list = []    # [salida en curso, existía antes]


_cancel = []


def _on_term(*_a):
    # Solo se marca: una excepción lanzada dentro de una llamada de C de MuPDF se perdería.
    # Se comprueba en cada mensaje de progreso y entre archivos.
    _cancel.append(1)


def check_cancel():
    if _cancel:
        raise Cancelled()


def _cleanup_current():
    """Borra la salida a medio escribir del archivo en curso (y sus temporales .part)."""
    if not _current:
        return
    out, existed = _current
    d, name = os.path.split(out)
    for f in glob.glob(os.path.join(glob.escape(d), "." + glob.escape(name) + ".part*")):
        try:
            os.unlink(f)
        except OSError:
            pass
    if not existed and os.path.isfile(out):
        try:
            os.unlink(out)
        except OSError:
            pass


def main(argv=None):
    argv = argv or sys.argv
    job = json.loads(sys.stdin.readline() if len(argv) < 2 or argv[1] == "-" else argv[1])
    signal.signal(signal.SIGTERM, _on_term)
    from pdfstudio.core import tools

    def say(*parts):
        if parts and parts[0] in ("PROGRESS", "SUB"):
            check_cancel()
        print(*parts, flush=True)

    results = []
    kind = job["kind"]
    try:
        if kind == "batch":
            files, op, folder, opts = job["files"], job["op"], job["folder"], job.get("options", {})
            try:
                for i, f in enumerate(files):
                    say("PROGRESS", i, len(files), json.dumps(f))
                    out = None
                    try:
                        out = tools.output_name(f, folder, op)
                        _current[:] = [out, os.path.exists(out)]
                        item = {"src": f, "ok": True, **tools.run_op(op, f, out, opts,
                                                                     progress=lambda a, b: say("SUB", a, b))}
                    except Cancelled:
                        raise
                    except Exception as e:  # seguir con el resto
                        item = {"src": f, "ok": False, "error": str(e)}
                    _current[:] = []
                    results.append(item)
                    check_cancel()
                    say("ITEM", json.dumps(item))
            except Cancelled:
                _cleanup_current()
                say("CANCELED", json.dumps(results))
                return 0
            say("PROGRESS", len(files), len(files), '""')
        elif kind == "ocr":
            words = tools.ocr_pages(job["src"], job.get("pages"), job.get("language", "spa+eng"),
                                    int(job.get("dpi", 200)),
                                    progress=lambda a, b: say("PROGRESS", a, b, '""'),
                                    skip_text=job.get("skip_text", True), regions=job.get("regions"))
            results = {str(k): v for k, v in words.items()}
        elif kind == "compare":
            from pdfstudio.core import compare
            results = compare.report(job["a"], job["b"], job["out"],
                                     progress=lambda a, b: say("PROGRESS", a, b, '""'))
        elif kind == "sign":            # con sello de tiempo: la red no bloquea la interfaz
            from pdfstudio.core import sign
            say("PROGRESS", 0, 1, '""')
            results = sign.sign_file(job["src"], job["out"], job["p12"], job["password"], **job.get("options", {}))
        elif kind == "verify":          # validación en línea (OCSP/CRL)
            from pdfstudio.core import sign
            results = sign.verify_file(job["src"], job.get("trust"), online=job.get("online", False))
        elif kind == "tts":             # síntesis frase a frase: ITEM por frase en cuanto está lista
            from pdfstudio.core import tts
            synth = tts.Synth(job["voice"], int(job.get("threads", 2)))
            try:
                for k, text in enumerate(job["sentences"]):
                    check_cancel()
                    pcm, rate = synth.generate(" " + text, float(job.get("speed", 1.0)))
                    path = os.path.join(job["outdir"], f"{job.get('start', 0) + k:05d}.wav")
                    dur = tts.write_wav(path, pcm, rate)
                    say("ITEM", json.dumps({"i": job.get("start", 0) + k, "wav": path, "dur": dur}))
            except Cancelled:
                say("CANCELED", "[]")
                return 0
            finally:
                synth.close()
            results = {"done": True}
        elif kind == "tts-download":    # motor y modelos de voz: solo a petición del usuario
            from pdfstudio.core import tts
            items = tts.missing_downloads(job["voice"])
            total = sum(i["size"] for _n, i in items) or 1
            base = 0
            for name, info in items:
                tts.download(info, progress=lambda a, b, base=base: say("PROGRESS", base + a, total, json.dumps(name)),
                             check=check_cancel)
                base += info["size"]
            results = {"ready": tts.voice_ready(job["voice"])}
        elif kind == "op":
            results = tools.run_op(job["op"], job["src"], job["out"], job.get("options", {}),
                                   progress=lambda a, b: say("PROGRESS", a, b, '""'))
        else:
            raise ValueError(kind)
        say("RESULT", json.dumps(results))
    except Cancelled:
        say("ERROR", json.dumps("Cancelado"))
        return 1
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        say("ERROR", json.dumps(str(e)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
