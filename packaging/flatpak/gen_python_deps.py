"""Genera python3-deps.json (módulo de flatpak-builder) con las ruedas binarias para el Python del
runtime org.kde.Platform 6.10 (CPython 3.13, x86_64), con URL de PyPI y sha256.

Uso: .venv/bin/python packaging/flatpak/gen_python_deps.py [carpeta_de_ruedas]
Las ruedas descargadas quedan en build/flatpak/wheels-pinned (también las usa build-bundle.sh)."""
import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIRECT = ["PyMuPDF", "python-docx", "openpyxl", "python-pptx", "pyHanko", "Pillow"]
PY, PLAT = "3.13", ["manylinux_2_28_x86_64", "manylinux_2_17_x86_64", "manylinux2014_x86_64"]


def pinned():
    """Las versiones exactas probadas en .venv (las del RPM y de las pruebas), con sus dependencias."""
    import importlib.metadata as md
    import re
    seen, todo = {}, list(DIRECT)
    while todo:
        n = todo.pop()
        k = n.lower().replace("_", "-")
        if k in seen:
            continue
        try:
            d = md.distribution(n)
        except md.PackageNotFoundError:
            continue
        seen[k] = d.version
        todo += [re.split(r"[ <>=!;\[(~]", r, maxsplit=1)[0] for r in d.requires or [] if "extra ==" not in r]
    return [f"{k}=={v}" for k, v in sorted(seen.items())]


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build/flatpak/wheels-pinned"
    out.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "pip", "download", "-q", "--only-binary=:all:", "--python-version", PY,
           "--implementation", "cp", "--no-deps", "-d", str(out)] + \
        [a for p in PLAT for a in ("--platform", p)] + pinned()
    subprocess.run(cmd, check=True)
    sources, names = [], []
    for whl in sorted(out.glob("*.whl")):
        name, version = whl.name.split("-")[:2]
        sha = hashlib.sha256(whl.read_bytes()).hexdigest()
        meta = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30))
        url = next(u["url"] for u in meta["urls"] if u["filename"] == whl.name)
        assert next(u["digests"]["sha256"] for u in meta["urls"] if u["filename"] == whl.name) == sha, whl
        sources.append({"type": "file", "url": url, "sha256": sha})
        names.append(name)
    module = {
        "name": "python3-deps",
        "buildsystem": "simple",
        "build-commands": ["pip3 install --verbose --exists-action=i --no-index --find-links=\"file://${PWD}\" "
                           "--prefix=${FLATPAK_DEST} --no-build-isolation --no-deps *.whl"],
        "sources": sources,
    }
    (ROOT / "packaging/flatpak/python3-deps.json").write_text(json.dumps(module, indent=2) + "\n")
    print(len(sources), "ruedas:", " ".join(names))


if __name__ == "__main__":
    main()
