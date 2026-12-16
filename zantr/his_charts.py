"""Opens a chart on his own website when the reader wants to see it, and keeps it in the data folder.

The letters only link to their charts. Nothing is fetched until somebody switches this on, then one chart at a time, for the
letter that is open, the way a browser would when it shows the original page. His website learns nothing but the name of the
chart. Only addresses on his site are ever opened.
"""

from __future__ import annotations

import io
import sqlite3
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, UnidentifiedImageError

from .config import Settings

HOSTS = {"chartpattern.com", "www.chartpattern.com"}
LARGEST = 6_000_000
_FEW = threading.Semaphore(3)                      # never more than three requests at a time


class NotShown(Exception):
    pass


def allowed(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM meta WHERE key='his_charts'").fetchone()
    return bool(row and row["value"] == "on")


def allow(conn: sqlite3.Connection, on: bool) -> None:
    conn.execute("INSERT INTO meta(key, value) VALUES ('his_charts', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", ("on" if on else "off",))


class _OnlyHisSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).scheme != "https" or urlparse(newurl).hostname not in HOSTS:
            raise NotShown("His website sent the request somewhere else.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def picture(conn: sqlite3.Connection, settings: Settings, chart: dict) -> Path:
    folder = settings.data_dir / "his-charts" / chart["id"][4:6]
    kept = next(folder.glob(f"{chart['id']}.*"), None) if folder.is_dir() else None
    if kept:
        return kept
    if not allowed(conn):
        raise NotShown("His charts are switched off.")
    address = urlparse(chart["url"])
    if address.scheme != "https" or address.hostname not in HOSTS:
        raise NotShown("This chart is not on his website.")
    opener = urllib.request.build_opener(_OnlyHisSite)
    request = urllib.request.Request(chart["url"].replace("https://chartpattern.com/", "https://www.chartpattern.com/", 1), headers={"User-Agent": "Mozilla/5.0 (private reading copy)", "Accept": "image/*"})
    try:
        with _FEW, opener.open(request, timeout=20) as answer:
            data = answer.read(LARGEST + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NotShown("This chart cannot be opened on his website now.") from exc
    if len(data) > LARGEST:
        raise NotShown("This file is too large for a chart.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            kind = (img.format or "").lower()
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise NotShown("This chart is no longer on his website.") from exc
    if kind not in ("gif", "png", "jpeg", "webp"):
        raise NotShown("This file is not a picture.")
    folder.mkdir(parents=True, exist_ok=True)
    target, part = folder / f"{chart['id']}.{kind}", folder / f"{chart['id']}.part"
    part.write_bytes(data)
    part.replace(target)
    return target
