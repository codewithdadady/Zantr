"""Text recognition with Tesseract, run locally. No page ever leaves this computer at this stage."""

from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
from dataclasses import dataclass
from statistics import median

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage

LOW_CONFIDENCE = 70.0
UNREADABLE = 35.0


@dataclass
class OcrBlock:
    text: str
    bbox: tuple[float, float, float, float]      # pixels of the supplied picture
    confidence: float
    line_height: float


@dataclass
class OcrResult:
    blocks: list[OcrBlock]
    pictures: list[tuple[float, float, float, float]]   # regions Tesseract saw as pictures, not text
    confidence: float | None
    words: int


# A lone upright stroke or small L before a lower-case word is the word "I" misread, the commonest slip in letters written
# in the first person. Anything else the recogniser got wrong stays as it is, because a guess could change a fact.
_I = re.compile(r"(?<![^\s\"'\u201c\u2018(])[|l](?=\s+[a-z]|['\u2019](?:m|ve|d|ll)\b)")


# A small L read for a capital I at the start of a word: "lf", "lt", "lndex", "lBM". Only letter pairs no English word begins with.
_CAPITAL_I = re.compile(r"(?<![\w'\u2019-])l(?=[fnts]\b|[nst]['\u2019]s?\b|ts\b|nc\b|cahn\b|[nsmdtrvg][a-z]{2,}|[A-Z]{2,}\b)")


def capital_i(line: str) -> str:
    """Puts the letter I back where the recogniser read a bar or a small L."""
    line = _CAPITAL_I.sub("I", line)
    return line if line.count("|") > 2 else _I.sub("I", line)


def available() -> bool:
    return shutil.which("tesseract") is not None


def languages() -> list[str]:
    if not available():
        return []
    out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, check=False)
    return [line.strip() for line in (out.stdout or out.stderr).splitlines()[1:] if line.strip()]


def read(image: Image.Image, language: str = "eng", *, dpi: int = 300, sparse: bool = False) -> OcrResult:
    if not available():
        raise RuntimeError("Tesseract is not installed. On macOS: brew install tesseract")
    grey = ImageOps.autocontrast(ImageOps.exif_transpose(image).convert("L"), cutoff=1)
    buf = io.BytesIO()
    grey.save(buf, format="PNG")
    done = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", language, "--psm", "11" if sparse else "3", "--dpi", str(dpi), "tsv"],
        input=buf.getvalue(), capture_output=True, check=False, timeout=300)
    if done.returncode != 0:
        raise RuntimeError(f"Tesseract failed: {done.stderr.decode(errors='replace').strip()[:300]}")
    result, words = _from_tsv(done.stdout.decode("utf-8", errors="replace"), grey.size)
    result.pictures += find_pictures(grey, words)
    return result


def without_lines(image: Image.Image, width: int) -> Image.Image:
    """A copy of a chart with its frame, gridlines and price bars wiped off, so that the small print can be read."""
    factor = width / image.width
    grey = image.convert("L").resize((width, max(1, round(image.height * factor))), Image.LANCZOS)
    page = np.asarray(grey).copy()
    dark = page < 235
    longest = max(12, int(width * 0.03))                # longer than any letter is wide or high
    lines = ndimage.binary_opening(dark, structure=np.ones((1, longest))) | ndimage.binary_opening(dark, structure=np.ones((int(longest * 0.8), 1)))
    page[ndimage.binary_dilation(lines, structure=np.ones((3, 3)))] = 255
    page[page > 190] = 255
    return ImageOps.expand(Image.fromarray(page), border=40, fill=255)


def find_pictures(grey: Image.Image, words: list[dict]) -> list[tuple[float, float, float, float]]:
    """Regions whose ink is not writing: chart frames, price bars, photographs.

    Tesseract only reports a picture when it reads no text in it, and charts always carry axis labels. So the words
    it read are wiped off the page, and whatever larger ink is left belongs to a picture.
    """
    scale = min(1.0, 900 / grey.width)
    small = grey.resize((max(1, round(grey.width * scale)), max(1, round(grey.height * scale))), Image.BOX)
    page = np.asarray(small, dtype=np.int16)
    height, width = page.shape
    ink = page < np.percentile(page, 90) - 40
    real = [w for w in words if w["conf"] >= 50 and sum(c.isalnum() for c in w["text"]) >= 2]
    for w in real:
        x0, y0, x1, y1 = (round(v * scale) for v in w["box"])
        ink[max(0, y0 - 2):y1 + 3, max(0, x0 - 2):x1 + 3] = False
    grown = ndimage.binary_dilation(ink, structure=np.ones((11, 11), bool))
    regions, _ = ndimage.label(grown)
    out = []
    for n, where in enumerate(ndimage.find_objects(regions), start=1):
        y, x = where
        y0, y1, x0, x1 = y.start + 5, y.stop - 5, x.start + 5, x.stop - 5
        w, h = x1 - x0, y1 - y0
        if w < 0.16 * width or h < 0.06 * height:
            continue                                    # rules, signatures, stains
        left = ink[where] & (regions[where] == n)
        if left.sum() < 0.006 * w * h or (left.any(axis=1).mean() < 0.3 or left.any(axis=0).mean() < 0.3):
            continue                                    # an empty outline or scattered specks
        box = (x0 / scale, y0 / scale, x1 / scale, y1 / scale)
        written = sum(1 for v in real if len(v["text"]) >= 3 and v["text"].isalpha() and box[0] <= (v["box"][0] + v["box"][2]) / 2 <= box[2] and box[1] <= (v["box"][1] + v["box"][3]) / 2 <= box[3])
        if written > 45:
            continue                                    # a frame around text, or a ruled table
        out.append(box)
    return out


def _from_tsv(tsv: str, size: tuple[int, int]) -> tuple[OcrResult, list[dict]]:
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    block_boxes: dict[int, tuple[float, float, float, float]] = {}
    paragraphs: dict[tuple[int, int], dict[int, list[dict]]] = {}
    for r in reader:
        try:
            level, block = int(r["level"]), int(r["block_num"])
            x, y, w, h = (float(r[k]) for k in ("left", "top", "width", "height"))
        except (KeyError, TypeError, ValueError):
            continue
        if level == 2:
            block_boxes[block] = (x, y, x + w, y + h)
        elif level == 5 and (r["text"] or "").strip():
            word = {"text": r["text"].strip(), "conf": float(r["conf"]), "box": (x, y, x + w, y + h)}
            paragraphs.setdefault((block, int(r["par_num"])), {}).setdefault(int(r["line_num"]), []).append(word)
    blocks, confs = [], []
    with_text = set()
    for (block, _), lines in paragraphs.items():
        ws = [w for line in lines.values() for w in line]
        letters = sum(len(re.sub(r"[^A-Za-z0-9]", "", w["text"])) for w in ws)
        conf = sum(max(0.0, w["conf"]) * len(w["text"]) for w in ws) / max(1, sum(len(w["text"]) for w in ws))
        if letters < 2 or conf < 15:                    # specks and line fragments, not writing
            continue
        with_text.add(block)
        confs += [(max(0.0, w["conf"]), len(w["text"])) for w in ws]
        text = "\n".join(capital_i(" ".join(w["text"] for w in lines[n])) for n in sorted(lines))
        boxes = [w["box"] for w in ws]
        blocks.append(OcrBlock(
            text=text,
            bbox=(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)),
            confidence=round(conf, 1), line_height=median(b[3] - b[1] for b in boxes)))
    area = size[0] * size[1]
    pictures = [b for n, b in block_boxes.items()
                if n not in with_text and (b[2] - b[0]) * (b[3] - b[1]) > 0.03 * area
                and (b[2] - b[0]) > 0.12 * size[0] and (b[3] - b[1]) > 0.06 * size[1]]
    total = sum(n for _, n in confs)
    words = [w for lines in paragraphs.values() for line in lines.values() for w in line]
    return OcrResult(blocks, pictures, round(sum(c * n for c, n in confs) / total, 1) if total else None, len(confs)), words
