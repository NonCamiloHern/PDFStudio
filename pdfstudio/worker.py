"""Proceso de trabajo: ejecuta tareas pesadas fuera de la interfaz.

Uso: python -m pdfstudio.worker '<json>'
Protocolo por stdout (una línea por mensaje):
  PROGRESS <hecho> <total> <etiqueta>
  RESULT <json>
  ERROR <mensaje>
"""
import json
import sys
import traceback


def main(argv=None):
    job = json.loads((argv or sys.argv)[1])
    from pdfstudio.core import tools

    def say(*parts):
        print(*parts, flush=True)

    results = []
    kind = job["kind"]
    try:
        if kind == "batch":
            files, op, folder, opts = job["files"], job["op"], job["folder"], job.get("options", {})
            for i, f in enumerate(files):
                say("PROGRESS", i, len(files), json.dumps(f))
                try:
                    out = tools.output_name(f, folder, op)
                    results.append({"src": f, "ok": True, **tools.run_op(op, f, out, opts)})
                except Exception as e:  # seguir con el resto
                    results.append({"src": f, "ok": False, "error": str(e)})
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
        elif kind == "op":
            results = tools.run_op(job["op"], job["src"], job["out"], job.get("options", {}),
                                   progress=lambda a, b: say("PROGRESS", a, b, '""'))
        else:
            raise ValueError(kind)
        say("RESULT", json.dumps(results))
    except Exception as e:
        traceback.print_exc(file=sys.stderr)
        say("ERROR", json.dumps(str(e)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
