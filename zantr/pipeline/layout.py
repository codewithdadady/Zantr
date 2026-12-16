"""Shared page model plus reading order, table rows and paragraph clean-up."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from statistics import median

Box = tuple[float, float, float, float]


@dataclass
class Block:
    text: str
    bbox: Box | None = None
    size: float = 0.0                  # font size, or line height for scanned pages
    bold: bool = False
    kind: str | None = None            # set when the source says what it is (heading, table, list, caption …)


@dataclass
class Figure:
    bbox: Box | None
    width: int
    height: int
    sha256: str | None = None
    data: bytes | None = None          # only when it cannot be cropped from the original page
    extension: str | None = None
    label_text: str | None = None
    alt: str | None = None
    after_block: int | None = None     # reading-order position for formats without coordinates


@dataclass
class ParsedPage:
    file_page: int
    width: float | None
    height: float | None
    blocks: list[Block]
    figures: list[Figure] = field(default_factory=list)
    method: str = "native"             # native | ocr | none
    confidence: float | None = None
    status: str = "ok"                 # ok | low_confidence | unreadable | blank
    note: str | None = None
    file_id: str | None = None         # set when the pages of one issue come from several files
    links: list[tuple[str, int]] = field(default_factory=list)      # pictures on the web: (address, number of blocks before it)


@dataclass
class ParsedDocument:
    pages: list[ParsedPage]
    title: str | None = None
    headers: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f￾￿]")


def clean(text: str) -> str:
    """Fix encoding noise and line wrapping. Wording, quotes and punctuation stay as printed."""
    text = unicodedata.normalize("NFC", _CONTROL.sub("", text))
    for a, b in ((" ", " "), ("­", ""), ("ﬀ", "ff"), ("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬃ", "ffi"), ("ﬄ", "ffl"), ("\r\n", "\n"), ("\r", "\n")):
        text = text.replace(a, b)
    return text


def unwrap(text: str) -> str:
    """Join the lines of one paragraph. 'break-\\nout' becomes 'breakout'; 'high-\\nTight' keeps its hyphen."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in clean(text).split("\n")]
    out = ""
    for line in (line for line in lines if line):
        if not out:
            out = line
        elif re.search(r"[a-z]-$", out) and re.match(r"[a-z]", line):
            out = out[:-1] + line
        else:
            out += " " + line
    return out


def table_text(rows: list[list[str]]) -> str:
    """Rows on lines, cells split by ' | '. The site turns this back into a table."""
    return "\n".join(" | ".join(re.sub(r"\s+", " ", (c or "").replace("|", "/")).strip() for c in row) for row in rows
                     if any((c or "").strip() for c in row))


def _is_prose(blocks: list[Block]) -> bool:
    counts = [len(b.text.split()) for b in blocks]
    return bool(counts) and (median(counts) >= 12 or max(counts) >= 40)


def _gaps(intervals: list[tuple[float, float]], minimum: float) -> list[float]:
    """Centres of empty bands between sorted intervals."""
    cuts, end = [], None
    for a, b in sorted(intervals):
        if end is not None and a - end >= minimum:
            cuts.append((a + end) / 2)
        end = b if end is None else max(end, b)
    return cuts


def reading_order(blocks: list[Block], width: float) -> list[Block]:
    """Recursive whitespace cuts. Columns of running text are read down; everything else across, row by row."""
    if len(blocks) <= 1:
        return blocks
    vertical = _gaps([(b.bbox[0], b.bbox[2]) for b in blocks], max(6.0, width * 0.012))
    if vertical:
        parts = _split(blocks, vertical, 0)
        if all(_is_prose(p) for p in parts):
            return [b for p in parts for b in reading_order(p, width)]
    horizontal = _gaps([(b.bbox[1], b.bbox[3]) for b in blocks], 0.5)
    if horizontal:
        return [b for p in _split(blocks, horizontal, 1) for b in reading_order(p, width)]
    if vertical:
        return [b for p in _split(blocks, vertical, 0) for b in reading_order(p, width)]
    return sorted(blocks, key=lambda b: (round(b.bbox[1], 1), b.bbox[0]))


def _split(blocks: list[Block], cuts: list[float], axis: int) -> list[list[Block]]:
    parts: list[list[Block]] = [[] for _ in range(len(cuts) + 1)]
    for b in blocks:
        centre = (b.bbox[axis] + b.bbox[axis + 2]) / 2
        parts[sum(centre > c for c in cuts)].append(b)
    return [p for p in parts if p]


def merge_rows(blocks: list[Block]) -> list[Block]:
    """Short neighbours on one baseline, three rows or more in a run, are a table set without ruling lines."""
    out: list[Block] = []
    i = 0
    while i < len(blocks):
        rows: list[list[Block]] = []
        j = i
        while j < len(blocks):
            row = [blocks[j]]
            k = j + 1
            while k < len(blocks) and _same_line(row[0], blocks[k]) and blocks[k].bbox[0] > row[-1].bbox[0]:
                row.append(blocks[k])
                k += 1
            if len(row) < 2 or any(len(b.text.split()) > 9 or b.kind for b in row):
                break
            rows.append(row)
            j = k
        if len(rows) >= 3:
            members = [b for r in rows for b in r]
            out.append(Block(table_text([[unwrap(b.text) for b in r] for r in rows]), _union([b.bbox for b in members]),
                             median(b.size for b in members), kind="table"))
            i = j
        else:
            out.append(blocks[i])
            i += 1
    return out


def _same_line(a: Block, b: Block) -> bool:
    overlap = min(a.bbox[3], b.bbox[3]) - max(a.bbox[1], b.bbox[1])
    return overlap > 0.6 * min(a.bbox[3] - a.bbox[1], b.bbox[3] - b.bbox[1])


def _union(boxes: list[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def merge_boxes(boxes: list[Box], gap: float = 3.0) -> list[Box]:
    """Pictures sliced into strips come back together."""
    boxes = [tuple(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]:
                    same_width = abs(a[0] - b[0]) < 4 and abs(a[2] - b[2]) < 4
                    same_height = abs(a[1] - b[1]) < 4 and abs(a[3] - b[3]) < 4
                    overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
                    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
                    if same_width or same_height or overlap > 0.5 * max(1, smaller):
                        boxes[i] = _union([a, b])
                        del boxes[j]
                        changed = True
                        break
            if changed:
                break
    return boxes


def inside(inner: Box, outer: Box) -> bool:
    cx, cy = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    return outer[0] <= cx <= outer[2] and outer[1] <= cy <= outer[3]
