"""Checking quotes and figures against the page they are said to come from."""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from .util import _QUOTES


@dataclass(frozen=True)
class Located:
    passage_id: str
    start: int
    end: int
    text: str                 # the real characters on the page, which is what gets stored and shown
    matched: str              # exact | normalised | close


def _normalise_with_map(text: str) -> tuple[str, list[int]]:
    out: list[str] = []
    where: list[int] = []
    space = True
    for i, ch in enumerate(text):
        for c in ch.translate(_QUOTES).lower():
            if c.isspace():
                if space:
                    continue
                space, c = True, " "
            else:
                space = False
            out.append(c)
            where.append(i)
    while out and out[-1] == " ":
        out.pop()
        where.pop()
    return "".join(out), where


def _in_passage(quote: str, passage: dict) -> Located | None:
    text = passage["text"]
    at = text.find(quote)
    if at >= 0:
        return Located(passage["id"], at, at + len(quote), quote, "exact")
    nq, _ = _normalise_with_map(quote)
    nt, where = _normalise_with_map(text)
    if nq and (at := nt.find(nq)) >= 0:
        start, end = where[at], where[at + len(nq) - 1] + 1
        return Located(passage["id"], start, end, text[start:end], "normalised")
    return None


def locate(quote: str, passages: list[dict], preferred: str | None) -> Located | None:
    """Find a quote, first in the passage named by the extractor, then anywhere in the issue.

    A near miss is accepted only for longer quotes that differ by a few characters, such as a scanning error the
    model silently corrected. What is stored is always the page's own wording.
    """
    quote = quote.strip().strip("“”\"").strip()
    if len(quote) < 3:
        return None
    ordered = sorted(passages, key=lambda p: p["id"] != preferred)
    for p in ordered:
        if hit := _in_passage(quote, p):
            return hit
    if len(quote) < 25:
        return None
    best: tuple[float, dict, int, int] | None = None
    for p in ordered:
        a = fuzz.partial_ratio_alignment(quote, p["text"], score_cutoff=93)
        if a and (best is None or a.score > best[0]):
            best = (a.score, p, a.dest_start, a.dest_end)
    if best is None:
        return None
    _, p, start, end = best
    text = p["text"]
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    while end < len(text) and not text[end].isspace():
        end += 1
    if not figures_present(text[start:end], quote) or not figures_present(quote, text[start:end]):
        return None                                  # the words are close but a number differs: not the same statement
    return Located(p["id"], start, end, text[start:end].strip(), "close")


# A number standing on its own, or with a unit ("45", "3/8", "20%", "10M", "2nd"). Digits inside a word ("ZZT1" on a
# scan that meant "ZZTI", "1am" for "I am") are reading errors or names, not figures.
_FIGURE = re.compile(r"(?<![A-Za-z])\d++(?:[.,/]\d++)*+(?!(?!(?:st|nd|rd|th|x|k|m|mm|b|bn|r|s|pm)\b)[A-Za-z])", re.I)


def _tokens(text: str) -> set[str]:
    return {t.replace(",", "").rstrip(".") for t in _FIGURE.findall(text.translate(_QUOTES))}


def figures_present(claimed: str, source: str) -> bool:
    """Every number in `claimed` is printed in `source`."""
    return _tokens(claimed) <= _tokens(source)


def wording_present(claimed: str, source: str) -> bool:
    """For figure fields: the numbers are printed, and a field without numbers repeats words that are there."""
    if not claimed.strip():
        return True
    if not figures_present(claimed, source):
        return False
    if _tokens(claimed):
        return True
    source_words = set(re.findall(r"[a-z]+", source.lower()))
    return any(w in source_words for w in re.findall(r"[a-z]+", claimed.lower()) if len(w) > 2)


_END = re.compile(r"[.!?]+[\"'”’)\]]*\s+(?=[\"'“‘(\[]?[A-Z$\d])")
_ABBREVIATION = re.compile(r"(?:\b(?:Inc|Corp|Cos?|Ltd|vs|St|Mr|Mrs|Ms|Dr|Jr|Sr|No|Nos|approx|i\.e|e\.g|etc|Intl|Bros|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec|[A-Z])|\b(?:U\.S|p\.m|a\.m|S\.A|N\.V))\.\s+$")


def sentences(text: str) -> list[tuple[int, int]]:
    """Where each sentence of a passage starts and ends. "Alphabet Inc. (GOOGL) fell." is one sentence, not two."""
    out, start = [], 0
    for m in _END.finditer(text):
        if _ABBREVIATION.search(text[start:m.end()]) or len(text[start:m.end()].split()) < 2:
            continue
        out.append((start, m.end() - len(text[start:m.end()]) + len(text[start:m.end()].rstrip())))
        start = m.end()
    if text[start:].strip():
        out.append((start, len(text.rstrip())))
    return out
