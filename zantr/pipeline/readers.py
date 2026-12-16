"""Stage 2a: one reader per file format. Each returns pages of blocks and pictures in reading order.

Readers never change the original file and never fetch anything from the network: a picture an HTML newsletter
links to on the web is recorded as missing, not downloaded.
"""

from __future__ import annotations

import base64
import email
import email.policy
import hashlib
import io
import mailbox
import re
import shutil
import subprocess
import tempfile
import zipfile
from email.message import EmailMessage
from pathlib import Path
from statistics import median
from urllib.parse import unquote, urlparse

import pymupdf
from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from lxml import etree
from PIL import Image, ImageSequence, UnidentifiedImageError

from . import ocr
from .dates import find_dates
from .inventory import _email_headers
from .layout import (
    Block,
    Figure,
    ParsedDocument,
    ParsedPage,
    clean,
    inside,
    merge_boxes,
    merge_rows,
    reading_order,
    table_text,
    unwrap,
)

Image.MAX_IMAGE_PIXELS = 300_000_000
pymupdf.TOOLS.mupdf_display_errors(False)

OCR_DPI = 300
CHART_WORDS = re.compile(r"\b(volume|vol|macd|rsi|stochastics?|telechart|stockcharts|tradestation|daily|weekly|intraday|nasdaq|nyse|ma\s?\(?\d+|ema|avg)\b", re.I)
MONTH_WORDS = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b", re.I)


class NotALetter(Exception):
    """The file can be opened, but it holds no letter. The message says what it is."""


def read(path: Path, fmt: str, *, headers: dict | None = None, language: str = "eng") -> list[ParsedDocument]:
    """One entry per issue candidate; only mailboxes and collections of web pages return more than one."""
    if fmt == "pdf":
        docs = [read_pdf(path, language)]
    elif fmt == "image":
        docs = [read_image(path, language)]
    elif fmt == "text":
        docs = [read_text(_decode(path.read_bytes()))]
    elif fmt == "html":
        docs = read_web_page(path.read_bytes(), base=path.parent, language=language)
    elif fmt == "email":
        docs = [read_email(email.message_from_bytes(path.read_bytes(), policy=email.policy.default), language)]
    elif fmt == "mbox":
        docs = [read_email(email.message_from_bytes(m.as_bytes(), policy=email.policy.default), language)
                for m in mailbox.mbox(path, create=False)]
    elif fmt == "docx":
        docs = [read_docx(path, language)]
    elif fmt in ("doc", "rtf"):
        docs = [read_with_textutil(path, language)]
    else:
        raise ValueError(f"no reader for {fmt}")
    for d in docs:
        d.headers = {**(headers or {}), **d.headers}
    return docs


# ───────────────────────────── PDF ─────────────────────────────

def read_pdf(path: Path, language: str) -> ParsedDocument:
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("the PDF is locked with a password")
    meta = doc.metadata or {}
    pages = [_pdf_page(doc, i, language) for i in range(doc.page_count)]
    result = ParsedDocument(pages, title=(meta.get("title") or "").strip() or None)
    if meta.get("creationDate"):
        result.notes.append(f"PDF created {meta['creationDate']} (not used as a publication date)")
    doc.close()
    return result


def _garbled(text: str) -> bool:
    visible = [c for c in text if not c.isspace()]
    if not visible:
        return False
    bad = sum(c == "�" or "" <= c <= "" or ord(c) < 32 for c in visible)
    return bad / len(visible) > 0.08


def _pdf_page(doc: pymupdf.Document, index: int, language: str) -> ParsedPage:
    page = doc[index]
    rect = page.rect
    area = max(1.0, rect.width * rect.height)
    blocks = _pdf_blocks(page)
    text = " ".join(b.text for b in blocks)
    images = [(tuple(pymupdf.Rect(i["bbox"]) & rect), i) for i in page.get_image_info(hashes=True)]
    images = [(b, i) for b, i in images if b[2] > b[0] and b[3] > b[1]]
    scanned = any((b[2] - b[0]) * (b[3] - b[1]) > 0.8 * area for b, _ in images)
    if scanned or _garbled(text) or (len(text.split()) < 8 and images):
        return _pdf_page_by_ocr(page, index, blocks if not _garbled(text) else [], language)

    boxes = [b for b, _ in images if (b[2] - b[0]) > 60 and (b[3] - b[1]) > 45 and (b[2] - b[0]) * (b[3] - b[1]) > 0.012 * area]
    boxes += _vector_charts(page, area)
    figures = []
    for box in merge_boxes(boxes):
        sha = next((i["digest"].hex() for b, i in images if b == box), None)
        figures.append(_pdf_figure(page, box, language, sha))
    body, labels = [], []
    for b in blocks:
        (labels if any(inside(b.bbox, f.bbox) for f in figures) else body).append(b)
    for b in labels:
        b.kind = "chart_label"
    for f in figures:
        own = " ".join(unwrap(b.text) for b in labels if inside(b.bbox, f.bbox))
        f.label_text = " ".join(x for x in (own, f.label_text) if x) or None
    tables = _ruled_tables(page)
    if tables:
        body = [b for b in body if not any(inside(b.bbox, t.bbox) for t in tables)] + tables
    ordered = merge_rows(reading_order(body, rect.width)) + reading_order(labels, rect.width)
    if not ordered and not figures:
        return ParsedPage(index, rect.width, rect.height, [], method="none", status="blank")
    return ParsedPage(index, rect.width, rect.height, ordered, figures, method="native")


def _pdf_blocks(page: pymupdf.Page) -> list[Block]:
    out = []
    for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        if b["type"] != 0:
            continue
        group: list[tuple[str, tuple, float, bool]] = []
        for line in b["lines"]:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            n = sum(len(s["text"]) for s in spans)
            size = sum(s["size"] * len(s["text"]) for s in spans) / n
            bold = sum(len(s["text"]) for s in spans if s["flags"] & 16 or "bold" in s["font"].lower()) / n > 0.6
            text = "".join(s["text"] for s in line["spans"])
            # A change of size or weight inside one PDF block is a heading glued to its paragraph.
            if group and (abs(size - group[-1][2]) > 1.2 or (bold != group[-1][3] and len(text.split()) > 3)):
                out.append(_block(group))
                group = []
            group.append((text, line["bbox"], size, bold))
        if group:
            out.append(_block(group))
    return [b for b in out if b.text.strip()]


def _block(lines: list[tuple[str, tuple, float, bool]]) -> Block:
    boxes = [line[1] for line in lines]
    return Block("\n".join(line[0] for line in lines),
                 (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)),
                 median(line[2] for line in lines), all(line[3] for line in lines))


def _ruled_tables(page: pymupdf.Page) -> list[Block]:
    try:
        if not 4 <= len(page.get_drawings()) <= 2500:
            return []
        # From the drawn lines only. The default would load an AI layout model, and with it a library that calls Microsoft (see pyproject.toml).
        found = page.find_tables(use_layout=False)
        tables = [(t, t.extract()) for t in found.tables] if found else []
    except Exception:                                   # a layout PyMuPDF cannot analyse is read as plain text
        return []
    out = []
    for t, rows in tables:
        cells = [c for r in rows for c in r]
        if t.row_count < 2 or t.col_count < 2 or sum(bool((c or "").strip()) for c in cells) < 0.55 * len(cells):
            continue                                    # chart gridlines look like an empty table
        out.append(Block(table_text(rows), tuple(t.bbox), kind="table"))
    return out


def _vector_charts(page: pymupdf.Page, area: float) -> list[tuple]:
    """Charts drawn as lines rather than embedded as a picture."""
    try:
        drawings = page.get_drawings()
        if len(drawings) < 40:
            return []
        clusters = page.cluster_drawings(drawings=drawings)
    except Exception:
        return []
    out = []
    for c in clusters:
        if c.width > 140 and c.height > 90 and c.width * c.height < 0.95 * area:
            # A price bar is a line without width. It counts as empty unless it is given a hair of room.
            strokes = sum(1 for d in drawings if (pymupdf.Rect(d["rect"]) + (-0.5, -0.5, 0.5, 0.5)).intersects(c))
            if strokes >= 40:
                out.append(tuple(c))
    return out


def _pdf_figure(page: pymupdf.Page, box: tuple, language: str, sha: str | None) -> Figure:
    pix = page.get_pixmap(clip=pymupdf.Rect(box), dpi=200, alpha=False)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return Figure(box, pix.width, pix.height, sha or hashlib.sha256(pix.samples).hexdigest(), label_text=read_labels(img, language))


def _pdf_page_by_ocr(page: pymupdf.Page, index: int, layer: list[Block], language: str) -> ParsedPage:
    rect = page.rect
    pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY, alpha=False)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    scale = rect.width / pix.width
    parsed = _page_from_picture(img, index, language, scale, rect.width, rect.height)
    layer_words = sum(len(b.text.split()) for b in layer)
    if layer_words > 30 and (parsed.confidence or 0) < ocr.LOW_CONFIDENCE:
        # The scanner's own text layer reads better than a fresh attempt.
        parsed.blocks = reading_order(layer, rect.width)
        parsed.confidence, parsed.status = None, "ok"
        parsed.note = "text layer stored by the scanner; accuracy unknown"
    return parsed


def _page_from_picture(img: Image.Image, index: int, language: str, scale: float, width: float, height: float) -> ParsedPage:
    try:
        result = ocr.read(img, language, dpi=OCR_DPI)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        return ParsedPage(index, width, height, [], method="none", status="unreadable", note=str(exc))
    to_page = lambda b: tuple(round(v * scale, 2) for v in b)      # noqa: E731
    figures = []
    for box in merge_boxes(result.pictures, gap=8):
        crop = img.crop(tuple(int(v) for v in box))
        inner = " ".join(unwrap(b.text) for b in result.blocks if inside(b.bbox, box))      # labels the page reading already has
        if figure_kind(inner) != "chart":
            inner = " ".join(filter(None, (inner, read_labels(crop, language))))
        figures.append(Figure(to_page(box), crop.width, crop.height, hashlib.sha256(crop.tobytes()).hexdigest(), label_text=inner[:2000] or None))
    body, labels = [], []
    for b in result.blocks:
        block = Block(b.text, to_page(b.bbox), b.line_height * scale)
        if any(inside(block.bbox, f.bbox) for f in figures) or _looks_like_axis(b.text):
            block.kind = "chart_label"
            labels.append(block)
        else:
            body.append(block)
    ordered = merge_rows(reading_order(body, width)) + reading_order(labels, width)
    words = sum(len(b.text.split()) for b in body)
    if not result.words and not figures:
        status, note = "blank", "no writing found"
    elif result.confidence is not None and result.confidence < ocr.UNREADABLE:
        status, note = "unreadable", "the scan is too poor to read reliably"
    elif result.confidence is not None and result.confidence < ocr.LOW_CONFIDENCE and words:
        status, note = "low_confidence", "read from a poor scan; check the page picture"
    else:
        status, note = "ok", None
    return ParsedPage(index, width, height, ordered, figures, "ocr" if result.words else "none", result.confidence, status, note)


def _looks_like_axis(text: str) -> bool:
    """Price and date scales beside a chart: almost only numbers and month names."""
    tokens = text.split()
    if not tokens or len(tokens) > 40:
        return False
    axis = sum(bool(re.fullmatch(r"[\d.,:/'%$+\-KMB]+", t)) or bool(MONTH_WORDS.fullmatch(t)) for t in tokens)
    return len(tokens) >= 3 and axis / len(tokens) > 0.8


def read_labels(img: Image.Image, language: str) -> str | None:
    """Printed labels inside a chart. Handwriting is rarely recognised here; the AI chart pass can read it."""
    if not ocr.available() or img.width < 80 or img.height < 60:
        return None
    try:
        result = ocr.read(ocr.without_lines(img, 1800), language, sparse=True)
    except (RuntimeError, subprocess.TimeoutExpired):
        return None
    text = " ".join(unwrap(b.text) for b in result.blocks if b.confidence >= 45)
    return text[:2000] or None


def figure_kind(label_text: str | None, caption: str | None = None) -> str:
    text = f"{label_text or ''} {caption or ''}"
    numbers = len(re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w%])", text))
    score = (numbers >= 5) + (len(set(m.lower() for m in MONTH_WORDS.findall(text))) >= 2) + (len(CHART_WORDS.findall(text)) >= 1)
    return "chart" if score >= 2 or re.search(r"\bchart\b", caption or "", re.I) else "figure"


# ───────────────────────────── pictures ─────────────────────────────

def _open_image(path: Path) -> Image.Image:
    try:
        return Image.open(path)
    except UnidentifiedImageError:
        if path.suffix.lower() == ".heic" and shutil.which("sips"):
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "page.png"
                subprocess.run(["sips", "-s", "format", "png", str(path), "--out", str(out)], capture_output=True, check=True)
                return Image.open(io.BytesIO(out.read_bytes()))
        raise


def read_image(path: Path, language: str) -> ParsedDocument:
    pages = []
    with _open_image(path) as source:
        for i, frame in enumerate(ImageSequence.Iterator(source)):
            if i and getattr(source, "format", None) == "GIF":
                break                                   # animation frames are not pages
            img = frame.convert("L")
            width, height = float(img.width), float(img.height)
            factor = 1.0
            if img.width < 1600:
                factor = min(3.0, 1600 / img.width)
                img = img.resize((int(img.width * factor), int(img.height * factor)), Image.LANCZOS)
            pages.append(_page_from_picture(img, i, language, 1 / factor, width, height))
    return ParsedDocument(pages)


# ───────────────────────────── plain text ─────────────────────────────

def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


_COLUMNS = re.compile(r"\S(?:\t+| {2,})\S")


def _text_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    for chunk in re.split(r"\n[ \t]*\n+", clean(text)):
        lines = [line.rstrip() for line in chunk.split("\n") if line.strip()]
        if not lines:
            continue
        aligned = [bool(_COLUMNS.search(line.strip())) for line in lines]
        if len(lines) >= 2 and sum(aligned) >= 0.7 * len(lines):
            blocks.append(Block(table_text([re.split(r"\t+| {2,}", line.strip()) for line in lines]), kind="table"))
            continue
        bullets = [bool(re.match(r"\s*(?:[-*•]|\d{1,2}[.)])\s+", line)) for line in lines]
        if len(lines) >= 2 and sum(bullets) >= 2:
            item: list[str] = []
            for line, starts in zip(lines, bullets, strict=True):
                if starts and item:
                    blocks.append(Block("\n".join(item), kind="list" if re.match(r"\s*(?:[-*•]|\d{1,2}[.)])\s", item[0]) else None))
                    item = []
                item.append(line)
            blocks.append(Block("\n".join(item), kind="list"))
            continue
        short = max(len(line) for line in lines) < 60 and len(lines) > 2
        ends = sum(line.rstrip().endswith((".", "!", "?", ":")) for line in lines)
        if short and ends >= 0.7 * len(lines):          # one statement per line, not a wrapped paragraph
            blocks += [Block(line) for line in lines]
        else:
            blocks.append(Block("\n".join(lines)))
    return blocks


def read_text(text: str) -> ParsedDocument:
    pages = [ParsedPage(i, None, None, _text_blocks(chunk)) for i, chunk in enumerate(text.split("\f"))]
    for p in pages:
        if not p.blocks:
            p.method, p.status = "none", "blank"
    return ParsedDocument(pages)


# ───────────────────────────── HTML and e-mail ─────────────────────────────

BLOCK_TAGS = {"p", "div", "section", "article", "header", "footer", "main", "aside", "center", "blockquote", "pre", "ul", "ol",
              "dl", "dd", "dt", "form", "fieldset", "address", "figure", "figcaption", "table", "tbody", "thead", "tfoot", "tr", "td", "th", "hr"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
SKIP = {"script", "style", "head", "title", "meta", "link", "noscript", "template", "nav", "button", "select", "input", "svg", "iframe", "object"}


class _HtmlReader:
    def __init__(self, loader, language: str) -> None:
        self.blocks: list[Block] = []
        self.figures: list[Figure] = []
        self.missing: list[str] = []
        self.links: list[tuple[str, int]] = []
        self.loader, self.language = loader, language
        self.parts: list[str] = []
        self.strong = self.total = 0

    def flush(self, kind: str | None = None) -> None:
        raw = "".join(self.parts)
        bold = self.total > 0 and self.strong / self.total > 0.85
        self.parts, self.strong, self.total = [], 0, 0
        for chunk in re.split(r"\n\s*\n", raw):
            text = chunk.strip()
            if text:
                self.blocks.append(Block(text, bold=bold, kind=kind))

    def walk(self, node: Tag, bold: bool = False, kind: str | None = None) -> None:
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                text = re.sub(r"\s+", " ", str(child))
                if text.strip():
                    self.total += len(text.strip())
                    self.strong += len(text.strip()) if bold else 0
                if text.strip() or (self.parts and not self.parts[-1].endswith((" ", "\n"))):
                    self.parts.append(text)
                continue
            if not isinstance(child, Tag) or child.name in SKIP:
                continue
            name = child.name.lower()
            style = (child.get("style") or "").replace(" ", "").lower()
            if "display:none" in style:
                continue
            heavy = bold or name in ("b", "strong") or "font-weight:bold" in style or "font-weight:700" in style
            if name == "br":
                self.parts.append("\n")
            elif name == "img":
                self._image(child)
            elif name in HEADINGS:
                self.flush()
                self.walk(child, True, "heading")
                self.flush("heading")
            elif name == "li":
                self.flush()
                self.walk(child, heavy, "list")
                self.flush("list")
            elif name == "table" and (rows := _data_table(child)):
                self.flush()
                for img in child.find_all("img"):
                    self._image(img)
                self.blocks.append(Block(table_text(rows), kind="table"))
            elif name == "figcaption":
                self.flush()
                self.walk(child, heavy, "caption")
                self.flush("caption")
            elif name == "pre":
                self.flush()
                self.blocks += _text_blocks(child.get_text())
            elif name in BLOCK_TAGS:
                self.flush(kind)
                self.walk(child, heavy, kind)
                self.flush(kind)
            else:
                self.walk(child, heavy, kind)

    def _image(self, tag: Tag) -> None:
        src = (tag.get("src") or "").strip()
        width = re.match(r"\d+", str(tag.get("width") or ""))
        height = re.match(r"\d+", str(tag.get("height") or ""))
        if (width and int(width[0]) < 60) or (height and int(height[0]) < 45):
            return
        self.flush()
        data = self.loader(src)
        alt = (tag.get("alt") or "").strip() or None
        if data is None:
            if src:
                self.missing.append(src[:200])
                self.links.append((src[:400], len(self.blocks)))
            return
        try:
            with Image.open(io.BytesIO(data)) as img:
                if img.width < 120 or img.height < 80:
                    return
                ext = (img.format or "png").lower().replace("jpeg", "jpg")
                labels = read_labels(img.convert("RGB"), self.language)
                self.figures.append(Figure(None, img.width, img.height, hashlib.sha256(data).hexdigest(), data, ext, labels, alt, len(self.blocks)))
        except (UnidentifiedImageError, OSError):
            self.missing.append(f"unreadable picture: {src[:120]}")


def _data_table(table: Tag) -> list[list[str]] | None:
    """Rows of a real table; None for the layout tables old newsletters use to place columns."""
    if table.find("table"):
        return None
    rows = []
    for tr in table.find_all("tr"):
        cells = [re.sub(r"\s+", " ", c.get_text(" ")).strip() for c in tr.find_all(["td", "th"])]
        if any(cells):
            rows.append(cells)
    if len(rows) < 2 or max(len(r) for r in rows) < 2:
        return None
    lengths = [len(c.split()) for r in rows for c in r if c]
    return rows if median(lengths) <= 8 and max(lengths) <= 60 else None


def _read_markup(markup: bytes | str, loader, language: str) -> ParsedDocument:
    soup = BeautifulSoup(markup, "lxml")
    title = soup.title.get_text(" ", strip=True) if soup.title else None
    reader = _HtmlReader(loader, language)
    reader.walk(soup.body or soup)
    reader.flush()
    page = ParsedPage(0, None, None, reader.blocks, reader.figures, links=reader.links)
    if not reader.blocks and not reader.figures:
        page.method, page.status, page.note = "none", "blank", "the saved page is empty: it holds no letter"
    doc = ParsedDocument([page], title=title or None)
    if reader.missing:
        page.note = f"{len(reader.missing)} linked pictures are not in the archive"
        doc.notes += [f"picture not supplied: {m}" for m in reader.missing]
    return doc


_DIVIDER = re.compile(r"""<div[^>]*class=["'][^"']*divider[^"']*["'][^>]*>([^<]{4,200})</div>""", re.I)
_SCRIPT = re.compile(r"(?is)<(script|style)\b.*?</\1\s*>")


def read_web_page(data: bytes, *, base: Path, language: str) -> list[ParsedDocument]:
    """Usually one letter. A collection puts many letters on one page, each under a line with its own date."""
    text = _decode(data)
    scripts = sum(m.end() - m.start() for m in _SCRIPT.finditer(text))
    if scripts > 60_000 and len(re.sub(r"<[^>]+>", " ", _SCRIPT.sub(" ", text)).split()) < 80:
        title = re.search(r"(?is)<title>([^<$]{3,80})</title>", text)
        raise NotALetter(f"a study website{f' called “{title[1].strip()}”' if title else ''} that somebody made, not one of his letters; nothing in it counts as evidence")
    parts = _DIVIDER.split(text)
    heads = [find_dates(h.replace("_", " "), where="heading") for h in parts[1::2]]
    if len(heads) < 2 or not all(heads):
        return [read_html(data, base=base, language=language)]
    docs = []
    for hits, body in zip(heads, parts[2::2], strict=True):
        doc = read_html(body.encode(), base=base, language=language)
        doc.title, doc.headers = None, {"heading_date": next((h.iso for h in hits if h.precision == "day"), hits[0].iso)}
        docs.append(doc)
    return docs


def read_html(data: bytes, *, base: Path, language: str) -> ParsedDocument:
    root = base.resolve()

    def loader(src: str) -> bytes | None:
        if src.startswith("data:"):
            return _data_uri(src)
        parsed = urlparse(src)
        if parsed.scheme not in ("", "file") or not parsed.path or parsed.netloc:
            return None
        candidate = (root / unquote(parsed.path).lstrip("/")).resolve()
        for option in (candidate, root / Path(unquote(parsed.path)).name):
            if option.is_file() and option.resolve().is_relative_to(root):
                return option.read_bytes()
        return None

    return _read_markup(data, loader, language)


def _data_uri(src: str) -> bytes | None:
    m = re.match(r"data:image/[\w.+-]+;base64,(.+)", src, re.S)
    try:
        return base64.b64decode(m[1]) if m else None
    except ValueError:
        return None


def read_email(msg: EmailMessage, language: str) -> ParsedDocument:
    pictures: dict[str, bytes] = {}
    loose: list[bytes] = []
    for part in msg.walk():
        if part.get_content_maintype() == "image" and (payload := part.get_payload(decode=True)):
            cid = (part.get("Content-ID") or "").strip("<> ")
            name = part.get_filename()
            for key in (cid, name):
                if key:
                    pictures[key] = payload
            if part.get_content_disposition() == "attachment" or not cid:
                loose.append(payload)
    used: set[str] = set()

    def loader(src: str) -> bytes | None:
        if src.startswith("data:"):
            return _data_uri(src)
        key = unquote(src.removeprefix("cid:"))
        key = key if key in pictures else Path(urlparse(src).path).name
        if key in pictures:
            used.add(hashlib.sha256(pictures[key]).hexdigest())
            return pictures[key]
        return None

    body = msg.get_body(preferencelist=("html", "plain"))
    if body is None:
        doc = ParsedDocument([ParsedPage(0, None, None, [], method="none", status="blank")])
    elif body.get_content_type() == "text/html":
        doc = _read_markup(body.get_content(), loader, language)
    else:
        doc = read_text(body.get_content())
    extra = _HtmlReader(lambda _: None, language)
    for data in loose:
        if hashlib.sha256(data).hexdigest() not in used:
            extra.loader = lambda _, d=data: d
            extra._image(Tag(name="img", attrs={"src": "attachment"}))
    for f in extra.figures:
        f.after_block = len(doc.pages[0].blocks)
        doc.pages[0].figures.append(f)
        if doc.pages[0].status == "blank":
            doc.pages[0].status = "ok"
    doc.headers = _email_headers(msg)
    doc.title = doc.headers.get("subject") or doc.title
    return doc


# ───────────────────────────── Word and RTF ─────────────────────────────

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def read_docx(path: Path, language: str) -> ParsedDocument:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    with zipfile.ZipFile(path) as z:
        body = etree.fromstring(z.read("word/document.xml"), parser).find(f"{_W}body")
        rels = {}
        if "word/_rels/document.xml.rels" in z.namelist():
            rels = {r.get("Id"): r.get("Target") for r in etree.fromstring(z.read("word/_rels/document.xml.rels"), parser)}
        reader = _HtmlReader(lambda rid: z.read("word/" + rels[rid].lstrip("/").removeprefix("word/")) if rid in rels else None, language)
        for el in body:
            if el.tag == f"{_W}tbl":
                rows = [["".join(t.text or "" for t in c.iter(f"{_W}t")) for c in r.findall(f"{_W}tc")] for r in el.findall(f"{_W}tr")]
                if rows:
                    reader.blocks.append(Block(table_text(rows), kind="table"))
                continue
            if el.tag != f"{_W}p":
                continue
            text, bold, total = "", 0, 0
            for run in el.iter(f"{_W}r"):
                piece = "".join((n.text or "") if n.tag == f"{_W}t" else "\n" if n.tag in (f"{_W}br", f"{_W}cr") else "\t" if n.tag == f"{_W}tab" else "" for n in run)
                text += piece
                total += len(piece.strip())
                props = run.find(f"{_W}rPr")
                if props is not None and props.find(f"{_W}b") is not None:
                    bold += len(piece.strip())
            style = el.find(f"{_W}pPr/{_W}pStyle")
            heading = style is not None and (style.get(f"{_W}val") or "").lower().startswith(("heading", "title"))
            listed = el.find(f"{_W}pPr/{_W}numPr") is not None
            if text.strip():
                reader.blocks.append(Block(text, bold=total > 0 and bold / total > 0.85, kind="heading" if heading else "list" if listed else None))
            for blip in el.iter(f"{_A}blip"):
                reader._image(Tag(name="img", attrs={"src": blip.get(f"{_R}embed") or ""}))
    return ParsedDocument([ParsedPage(0, None, None, reader.blocks, reader.figures)])


def read_with_textutil(path: Path, language: str) -> ParsedDocument:
    """macOS ships a converter for old Word and RTF files."""
    if not shutil.which("textutil"):
        raise ValueError("old Word and RTF files need macOS textutil; save the file as PDF or DOCX instead")
    done = subprocess.run(["textutil", "-convert", "html", "-noload", "-stdout", str(path)], capture_output=True, check=False)
    if done.returncode != 0 or not done.stdout.strip():
        raise ValueError(f"textutil could not read the file: {done.stderr.decode(errors='replace').strip()[:200]}")
    return read_html(done.stdout, base=path.parent, language=language)
