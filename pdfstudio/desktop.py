"""Integración con el escritorio (sin Qt): archivos recientes según freedesktop
(recently-used.xbel, que leen Dolphin, KDE y GTK) y KDE (RecentDocuments)."""
from __future__ import annotations

import datetime as _dt
import fcntl
import os
import tempfile
import urllib.parse
from pathlib import Path

from . import APP_ID, APP_NAME

MAX_RECENT = 500


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def _uri(path: str) -> str:
    return "file://" + urllib.parse.quote(str(Path(path).resolve()))


def _atomic_write(target: Path, text: str):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + target.name + ".", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def add_recent_xbel(path: str, mime="application/pdf", exec_cmd=None):
    """Añade/actualiza la entrada en ~/.local/share/recently-used.xbel (formato
    freedesktop). Se analiza con ElementTree y se reescribe de forma atómica."""
    import xml.etree.ElementTree as ET
    ns = {"bookmark": "http://www.freedesktop.org/standards/desktop-bookmarks",
          "mime": "http://www.freedesktop.org/standards/shared-mime-info"}
    for k, v in ns.items():
        ET.register_namespace(k, v)
    xbel = _data_home() / "recently-used.xbel"
    lock = xbel.with_name(".recently-used.xbel.lock")
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    uri = _uri(path)
    exec_cmd = exec_cmd or "'pdfstudio %u'"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        root = None
        if xbel.exists():
            try:
                root = ET.parse(xbel).getroot()
            except ET.ParseError:
                root = None     # archivo dañado: se reconstruye
        if root is None:
            root = ET.Element("xbel", version="1.0")
        bm = next((b for b in root.findall("bookmark") if b.get("href") == uri), None)
        if bm is None:
            bm = ET.SubElement(root, "bookmark", href=uri, added=now)
        bm.set("modified", now)
        bm.set("visited", now)
        info = bm.find("info")
        if info is None:
            info = ET.SubElement(bm, "info")
        meta = info.find("metadata")
        if meta is None:
            meta = ET.SubElement(info, "metadata", owner="http://freedesktop.org")
        mt = meta.find("mime:mime-type", ns)
        if mt is None:
            mt = ET.SubElement(meta, f"{{{ns['mime']}}}mime-type")
        mt.set("type", mime)
        apps = meta.find("bookmark:applications", ns)
        if apps is None:
            apps = ET.SubElement(meta, f"{{{ns['bookmark']}}}applications")
        app = next((a for a in apps if a.get("name") == APP_NAME), None)
        if app is None:
            app = ET.SubElement(apps, f"{{{ns['bookmark']}}}application", name=APP_NAME,
                                exec=exec_cmd, count="0")
        app.set("modified", now)
        app.set("count", str(int(app.get("count", "0")) + 1))
        marks = root.findall("bookmark")
        for old in sorted(marks, key=lambda b: b.get("visited", ""))[:-MAX_RECENT] if len(marks) > MAX_RECENT else []:
            root.remove(old)
        _atomic_write(xbel, '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode"))
    return xbel


def add_recent_kde(path: str):
    """Entrada de KDE (KRecentDocument): ~/.local/share/RecentDocuments/<nombre>.desktop."""
    folder = _data_home() / "RecentDocuments"
    p = Path(path).resolve()
    target = folder / (p.name + ".desktop")
    text = ("[Desktop Entry]\n"
            f"Name={p.name}\n"
            f"Type=Link\n"
            f"URL[$e]={_uri(str(p))}\n"
            f"X-KDE-LastOpenedWith={APP_ID}\n"
            "Icon=application-pdf\n")
    _atomic_write(target, text)
    return target


def add_recent(path: str):
    """Registra el archivo en las listas de recientes del escritorio (sin fallar nunca)."""
    for fn in (add_recent_xbel, add_recent_kde):
        try:
            fn(path)
        except Exception:
            pass
