"""Page and chart pictures, drawn from the original files when they are asked for.

The archive keeps no second copy of every page. Pictures are rendered on demand and cached; the cache can be deleted
at any time. Cropping a chart from its page keeps every mark the author drew on top of it.
"""

from __future__ import annotations

import io
import os
import sqlite3
from pathlib import Path

import pymupdf
from PIL import Image, ImageSequence

from . import db
from .config import Settings
from .pipeline.inventory import file_path
from .pipeline.readers import _open_image
from .util import loads

CACHE_LIMIT = 2 * 1024**3


class NoPicture(Exception):
    """The page has no picture of its own: plain text, HTML and e-mail issues are shown as text."""


def _cached(settings: Settings, name: str, make) -> bytes:
    path = settings.cache_dir / name
    if path.is_file():
        os.utime(path)
        return path.read_bytes()
    data = make()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return data


def _source(conn: sqlite3.Connection, settings: Settings, file_id: str) -> tuple[dict, Path]:
    row = db.one(conn, "SELECT * FROM source_file WHERE id=?", (file_id,))
    path = file_path(settings, row)
    if not path.is_file():
        raise NoPicture("The original file is no longer in the archive folder.")
    return row, path


def _raster(row: dict, path: Path, page: int, *, clip: list | None, dpi: int) -> Image.Image:
    if row["format"] == "pdf":
        with pymupdf.open(path) as doc:
            pix = doc[page].get_pixmap(dpi=dpi, clip=pymupdf.Rect(clip) if clip else None, alpha=False)
            return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    if row["format"] == "image":
        with _open_image(path) as img:
            frame = next(f.copy() for i, f in enumerate(ImageSequence.Iterator(img)) if i == page).convert("RGB")
        return frame.crop(tuple(int(v) for v in clip)) if clip else frame
    raise NoPicture("This issue was supplied as text, so there is no page picture.")


def _png(img: Image.Image, max_side: int | None, fmt: str = "PNG") -> bytes:
    if max_side and max(img.size) > max_side:
        img = img.copy()
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, format=fmt, **({"quality": 82} if fmt == "WEBP" else {"optimize": False}))
    return out.getvalue()


def page_webp(conn: sqlite3.Connection, settings: Settings, page_id: str, *, width: int) -> bytes:
    page = db.one(conn, "SELECT file_id, file_page, width FROM page WHERE id=?", (page_id,))
    if page is None:
        raise NoPicture("No such page.")
    row, path = _source(conn, settings, page["file_id"])
    dpi = min(300, max(50, int(width / max(1.0, page["width"] or 612) * 72)))
    return _cached(settings, f"pages/{row['sha256'][:24]}-{page['file_page']}-{width}.webp",
                   lambda: _png(_raster(row, path, page["file_page"], clip=None, dpi=dpi), width * 2, "WEBP"))


def chart_png(conn: sqlite3.Connection, settings: Settings, chart_id: str, *, max_side: int = 1600) -> bytes:
    c = db.one(conn, "SELECT c.*, p.file_id, p.file_page FROM chart_asset c JOIN page p ON p.id=c.page_id WHERE c.id=?", (chart_id,))
    if c is None:
        raise NoPicture("No such chart.")
    if c["stored_path"]:
        path = (settings.asset_dir / c["stored_path"]).resolve()
        if not path.is_relative_to(settings.asset_dir.resolve()) or not path.is_file():
            raise NoPicture("The picture file is missing.")
        return _cached(settings, f"charts/{c['sha256'][:24]}-{max_side}.png", lambda: _png(Image.open(path).convert("RGB"), max_side))
    row, path = _source(conn, settings, c["file_id"])
    box = loads(c["bbox"])
    return _cached(settings, f"charts/{row['sha256'][:16]}-{c['file_page']}-{c['ordinal']}-{max_side}.png",
                   lambda: _png(_raster(row, path, c["file_page"], clip=box, dpi=220), max_side))


def trim_cache(settings: Settings) -> int:
    """Drop the pictures nobody has opened for longest once the cache is over its limit."""
    files = [(p.stat().st_atime, p.stat().st_size, p) for p in settings.cache_dir.rglob("*") if p.is_file()] if settings.cache_dir.exists() else []
    total, removed = sum(f[1] for f in files), 0
    for _, size, path in sorted(files):
        if total <= CACHE_LIMIT:
            break
        path.unlink(missing_ok=True)
        total -= size
        removed += 1
    return removed
