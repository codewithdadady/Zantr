"""Letters that were scanned page by page: pictures that belong together become one issue.

Pictures can belong together when they lie in one folder and their names differ only in the number at the end. Where one
letter ends and the next begins is told by the date in the name, or else by the masthead and the dates at the top of the
pages. In doubt a page starts a letter of its own: a page too many is a nuisance, a page in the wrong letter puts his
words on the wrong day.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import PurePosixPath

from rapidfuzz import fuzz

from ..util import normalise
from .dates import date_from_name, find_dates
from .layout import ParsedPage, unwrap

MOST_PAGES = 24                                     # no letter is longer; more than this means the mastheads were not recognised
_NUMBERED = re.compile(r"^(.*?)[\s_.\-(]*(?:p(?:age|g)?\.?[\s_\-]*)?(?:(\d{1,4})|(?<=[\d\s_\-])([a-h]))\)?$", re.I)


def number(path: str) -> tuple[str, int] | None:
    """The common part of the name, and the page number behind it. A number that belongs to a date is none."""
    place = PurePosixPath(path)
    m = _NUMBERED.match(place.stem)
    if not m:
        return None
    if hit := date_from_name(place.stem, where="filename"):
        at = place.stem.find(hit.text)
        if at < 0 or at + len(hit.text) > m.start(2 if m[2] else 3):
            return None
    return f"{place.parent}/{m[1].strip().lower()}", int(m[2]) if m[2] else ord(m[3].lower()) - 96


def sets(files: list[dict]) -> list[list[dict]]:
    """Pictures that differ only in their number, in the order of that number."""
    groups: dict[str, dict[int, dict]] = defaultdict(dict)
    for f in files:
        if f["format"] == "image" and (found := number(f["path"])):
            groups[found[0]].setdefault(found[1], f)
    return [[g[n] for n in sorted(g)] for g in groups.values() if len(g) > 1]


def _days(page: ParsedPage, blocks: int) -> list[str]:
    return [d.iso for d in find_dates("\n".join(unwrap(b.text) for b in page.blocks[:blocks] if b.kind != "chart_label")[:1400]) if d.precision == "day"]


def _top(page: ParsedPage, blocks: int) -> list[str]:
    return [normalise(re.sub(r"\d+", "#", unwrap(b.text))) for b in page.blocks[:blocks]]


def letters(files: list[dict], pages: list[ParsedPage]) -> list[list[ParsedPage]] | None:
    """The pages of each letter, or None when nothing shows which pages belong together."""
    named = date_from_name(PurePosixPath(number(files[0]["path"])[0]).name, where="filename")
    if named and named.precision == "day":
        return [pages] if len(pages) <= MOST_PAGES else None
    if not pages:
        return None
    head = [h for h in _top(pages[0], 3) if len(h) >= 5 and len(h.split()) <= 12]
    first = _days(pages[0], 14)
    if not head or not first:
        return None
    groups, current = [[pages[0]]], first[0]
    for page in pages[1:]:
        days = _days(page, 14)
        again = any(fuzz.partial_ratio(h, t) >= 85 for h in head for t in _top(page, 6) if len(t) >= 5)
        early = _days(page, 3)
        if (again and (not days or days[0] != current)) or (early and early[0] != current):
            groups.append([page])
            current = days[0] if days else None
        else:
            groups[-1].append(page)
    return groups if max(map(len, groups)) <= MOST_PAGES else None
