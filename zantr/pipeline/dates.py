"""Finding and resolving dates.

Two jobs:
  * publication dates, read from mastheads, e-mail headers, file names and folders;
  * event dates inside the text ("on Friday", "March 3rd"), resolved against the issue date.
Nothing here ever looks at a file's modification time.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date, timedelta

from ..market import nyse

MONTHS = {m: i for i, names in enumerate([
    ("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"),
    ("july", "jul"), ("august", "aug"), ("september", "sept", "sep"), ("october", "oct"), ("november", "nov"),
    ("december", "dec")], start=1) for m in names}
WEEKDAYS = {d: i for i, names in enumerate([
    ("monday", "mon"), ("tuesday", "tues", "tue"), ("wednesday", "wed"), ("thursday", "thurs", "thur", "thu"),
    ("friday", "fri"), ("saturday", "sat"), ("sunday", "sun")]) for d in names}

_MON = r"(?P<mon>" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")"
_DOW = r"(?:(?P<dow>" + "|".join(sorted(WEEKDAYS, key=len, reverse=True)) + r")\.?,?\s+)?"
_YEAR = r"(?P<year>(?:19|20)\d{2}|['’]\d{2})"

_TEXT_PATTERNS = [
    ("day", re.compile(rf"\b{_DOW}{_MON}\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s+{_YEAR}\b", re.I)),
    ("day", re.compile(rf"\b{_DOW}(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MON}\.?,?\s+{_YEAR}\b", re.I)),
    ("iso", re.compile(r"\b(?P<year>(?:19|20)\d{2})[-/](?P<m>\d{1,2})[-/](?P<d>\d{1,2})\b")),
    ("num", re.compile(rf"\b{_DOW}(?P<a>\d{{1,2}})[/-](?P<b>\d{{1,2}})[/-](?P<y>(?:19|20)\d{{2}}|\d{{2}})\b", re.I)),
    ("month", re.compile(rf"\b{_MON}\.?,?\s+(?P<year>(?:19|20)\d{{2}})\b", re.I)),
]

EARLIEST = date(1985, 1, 1)


@dataclass(frozen=True)
class DateHit:
    iso: str
    precision: str                 # day | month | year
    text: str
    start: int
    where: str = "text"
    other_reading: str | None = None   # the day-first reading, when 03/04/05 could be either
    weekday_ok: bool | None = None     # False when the printed weekday does not match the date

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "start"}


def _year(raw: str, today: date) -> int:
    raw = raw.lstrip("'’")
    if len(raw) == 4:
        return int(raw)
    two = int(raw)
    return 2000 + two if 2000 + two <= today.year + 1 else 1900 + two


def _safe(y: int, m: int, d: int, today: date) -> date | None:
    try:
        value = date(y, m, d)
    except ValueError:
        return None
    return value if EARLIEST <= value <= today + timedelta(days=31) else None


def find_dates(text: str, *, where: str = "text", today: date | None = None) -> list[DateHit]:
    """Every calendar date written with a year, in reading order. Overlapping matches keep the most precise one."""
    today = today or date.today()
    hits: list[tuple[int, int, DateHit]] = []
    for kind, pattern in _TEXT_PATTERNS:
        for m in pattern.finditer(text):
            g = m.groupdict()
            other = None
            if kind in ("day", "month"):
                y, mo = _year(g["year"], today), MONTHS[g["mon"].lower()]
                value = _safe(y, mo, int(g["day"]) if kind == "day" else 1, today)
            elif kind == "iso":
                value = _safe(int(g["year"]), int(g["m"]), int(g["d"]), today)
            else:
                a, b, y = int(g["a"]), int(g["b"]), _year(g["y"], today)
                value = _safe(y, a, b, today)            # US month/day order
                swapped = _safe(y, b, a, today)
                if value is None:
                    value = swapped
                elif swapped is not None and swapped != value:
                    other = swapped.isoformat()
            if value is None:
                continue
            dow = g.get("dow")
            hits.append((m.start(), m.end(), DateHit(
                iso=value.isoformat(), precision="month" if kind == "month" else "day", text=m.group(0).strip(),
                start=m.start(), where=where, other_reading=other,
                weekday_ok=None if not dow else WEEKDAYS[dow.lower()] == value.weekday(),
            )))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    kept: list[tuple[int, int, DateHit]] = []
    for h in hits:
        if any(h[0] < k[1] and k[0] < h[1] for k in kept):
            continue
        kept.append(h)
    return [h[2] for h in kept]


_SEP = r"[ _.\-]*"
_FILE_PATTERNS = [
    ("ymd", re.compile(rf"(?<!\d)(?P<y>(?:19|20)\d{{2}}){_SEP}(?P<m>0[1-9]|1[0-2]){_SEP}(?P<d>0[1-9]|[12]\d|3[01])(?!\d)")),
    ("mdy", re.compile(r"(?<!\d)(?P<m>0?[1-9]|1[0-2])[ _.\-](?P<d>0?[1-9]|[12]\d|3[01])[ _.\-](?P<y>(?:19|20)\d{2}|\d{2})(?!\d)")),
    ("mdy", re.compile(r"(?<!\d)(?P<m>0[1-9]|1[0-2])(?P<d>0[1-9]|[12]\d|3[01])(?P<y>(?:19|20)\d{2})(?!\d)")),
    ("mdy", re.compile(r"(?<!\d)(?P<m>0[1-9]|1[0-2])(?P<d>0[1-9]|[12]\d|3[01])(?P<y>\d{2})(?!\d)")),
    ("ymd", re.compile(r"(?<!\d)(?P<y>\d{2})(?P<m>0[1-9]|1[0-2])(?P<d>0[1-9]|[12]\d|3[01])(?!\d)")),
]
_NAME_DMY = re.compile(rf"(?<![a-z\d])(?P<d>\d{{1,2}}){_SEP}{_MON}{_SEP}(?P<year>(?:19|20)\d{{2}}|\d{{2}})(?!\d)", re.I)
_NAME_MDY = re.compile(rf"(?<![a-z]){_MON}{_SEP}(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[ _.,\-]+(?P<year>(?:19|20)\d{{2}}|\d{{2}})(?!\d)", re.I)
_NAME_YMD = re.compile(rf"(?<!\d)(?P<year>(?:19|20)\d{{2}}){_SEP}{_MON}{_SEP}(?P<d>\d{{1,2}})(?!\d)", re.I)
_NAME_MY = re.compile(rf"(?<![a-z]){_MON}{_SEP}(?P<year>(?:19|20)\d{{2}})(?!\d)", re.I)
_NAME_YM = re.compile(rf"(?<!\d)(?P<year>(?:19|20)\d{{2}}){_SEP}{_MON}(?![a-z])", re.I)
_NAME_YM_NUM = re.compile(r"(?<!\d)(?P<year>(?:19|20)\d{2})[ _.\-](?P<m>0[1-9]|1[0-2])(?![\d])")
_NAME_Y = re.compile(r"(?<!\d)(?P<year>(?:19|20)\d{2})(?!\d)")


def date_from_name(name: str, *, where: str = "filename", today: date | None = None) -> DateHit | None:
    """The most precise date readable in a file or folder name."""
    today = today or date.today()
    for pattern in (_NAME_YMD, _NAME_MDY, _NAME_DMY):
        for m in pattern.finditer(name):
            v = _safe(_year(m["year"], today), MONTHS[m["mon"].lower()], int(m["d"]), today)
            if v:
                return DateHit(v.isoformat(), "day", m.group(0).strip(" _.-"), m.start(), where)
    for order, pattern in _FILE_PATTERNS:
        for m in pattern.finditer(name):
            y, mo, d = _year(m["y"], today), int(m["m"]), int(m["d"])
            v = _safe(y, mo, d, today)
            if v:
                other = _safe(y, d, mo, today) if order == "mdy" and mo != d else None
                return DateHit(v.isoformat(), "day", m.group(0).strip(" _.-"), m.start(), where,
                               other_reading=other.isoformat() if other else None)
    for pattern in (_NAME_MY, _NAME_YM):
        for m in pattern.finditer(name):
            v = _safe(int(m["year"]), MONTHS[m["mon"].lower()], 1, today)
            if v:
                return DateHit(v.isoformat(), "month", m.group(0).strip(" _.-"), m.start(), where)
    for m in _NAME_YM_NUM.finditer(name):
        v = _safe(int(m["year"]), int(m["m"]), 1, today)
        if v:
            return DateHit(v.isoformat(), "month", m.group(0), m.start(), where)
    for m in _NAME_Y.finditer(name):
        v = _safe(int(m["year"]), 1, 1, today)
        if v:
            return DateHit(v.isoformat(), "year", m.group(0), m.start(), where)
    return None


@dataclass(frozen=True)
class PublicationDate:
    iso: str | None
    precision: str
    basis: str | None
    text: str | None
    conflict: bool
    candidates: list[dict]
    notes: list[str]


_RANK = {"masthead": 0, "heading": 1, "email_header": 1, "filename": 2, "charts": 3, "folder": 4}
_WITNESS = {"masthead": "the top of the letter", "heading": "the heading in the collection", "email_header": "the e-mail", "filename": "the file name",
            "charts": "the names of its charts", "folder": "the folder"}
_PRECISION = {"day": 0, "month": 1, "year": 2}


def choose_publication_date(hits: list[DateHit]) -> PublicationDate:
    """Pick one date and keep every other as a candidate.

    Order of trust: most precise first, then masthead, e-mail header, file name, folder. Two day-precise
    sources that disagree by more than a day are a conflict: the choice still follows the order above, but the
    issue is flagged for review. When two sources agree against a third, they win: in January he often prints the old year.
    """
    if not hits:
        return PublicationDate(None, "unknown", None, None, False, [], ["no date found in the text, name or headers"])
    ordered = sorted(hits, key=lambda h: (_PRECISION[h.precision], _RANK.get(h.where, 9), h.start))
    notes: list[str] = []
    best = ordered[0]
    # 03/04/05 can be read two ways. Another source agreeing with one reading settles it.
    if best.other_reading:
        rest = [h for h in ordered[1:] if h.precision == "day" and not h.other_reading]
        if any(h.iso == best.other_reading for h in rest) and not any(h.iso == best.iso for h in rest):
            best = DateHit(best.other_reading, best.precision, best.text, best.start, best.where, best.iso, best.weekday_ok)
            notes.append("day/month order settled by another source")
        elif not any(h.iso == best.iso for h in rest):
            notes.append("read as month/day/year; day/month/year is also possible")
    witnesses: dict[str, DateHit] = {}
    for h in ordered:
        if h.precision == "day" and not h.other_reading:
            witnesses.setdefault(h.where, h)
    agree = lambda a, b: abs((date.fromisoformat(a.iso) - date.fromisoformat(b.iso)).days) <= 1      # noqa: E731
    backed = [h for h in witnesses.values() if sum(agree(h, o) for o in witnesses.values()) >= 2]
    if backed and best.where in witnesses and not any(agree(best, h) for h in backed):
        winner = min(backed, key=lambda h: _RANK.get(h.where, 9))
        others = " and ".join(_WITNESS[h.where] for h in backed if agree(h, winner))
        notes.append(f"settled: {_WITNESS[best.where]} says {best.iso}, {others} say {winner.iso}")
        best = winner
    elif not backed and best.weekday_ok is False and (c := witnesses.get("charts")) and c.weekday_ok:
        best = c                                        # the printed weekday fits the date in the chart names, not the printed date
    if best.weekday_ok is False:
        notes.append("printed weekday does not match the date")
    chosen = date.fromisoformat(best.iso)
    conflict = False
    if any(agree(best, h) for h in backed):             # nothing is open when two sources say the same
        return PublicationDate(best.iso, best.precision, best.where, best.text, False, [h.as_dict() for h in ordered], notes)
    for h in ordered:
        if h is best or h.where == best.where:
            continue
        other = date.fromisoformat(h.iso)
        if h.precision == "day" and best.precision == "day":
            alternatives = {h.iso, h.other_reading}
            if best.iso not in alternatives and abs((other - chosen).days) > (3 if "charts" in (h.where, best.where) and best.weekday_ok is not True else 1):
                conflict = True
                notes.append(f"{h.where} says {h.iso}, {best.where} says {best.iso}")
        elif h.precision == "month" and (other.year, other.month) != (chosen.year, chosen.month):
            conflict = True
            notes.append(f"{h.where} says {h.iso[:7]}, {best.where} says {best.iso}")
        elif h.precision == "year" and other.year != chosen.year:
            conflict = True
            notes.append(f"{h.where} says {h.iso[:4]}, {best.where} says {best.iso}")
    return PublicationDate(best.iso, best.precision, best.where, best.text, conflict,
                           [h.as_dict() for h in ordered], notes)


# ───────────────────────────── dates of events inside an issue ─────────────────────────────

@dataclass(frozen=True)
class EventDate:
    iso: str | None
    precision: str                 # day | month | year | approximate | unknown
    note: str | None = None


_REL_WEEKDAY = re.compile(r"\b(?P<last>last\s+|this\s+past\s+|this\s+)?(?P<dow>" +
                          "|".join(sorted((w for w in WEEKDAYS if len(w) > 3), key=len, reverse=True)) + r")\b", re.I)
_MD_WORD = re.compile(rf"\b{_MON}\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*,?\s*(?:19|20)\d{{2}})", re.I)
_MD_NUM = re.compile(r"(?<![\d/.$])(?P<m>1[0-2]|0?[1-9])/(?P<d>3[01]|[12]\d|0?[1-9])(?![\d/])")
_M_ONLY = re.compile(rf"\b(?:in|during|early|mid|late|since|back in)\s+{_MON}\b", re.I)


_ONLY_YEAR = re.compile(r"\D{0,20}\b(19[89]\d|20[0-2]\d)\b\D{0,20}")


def trading_day(d: date) -> date:
    """The day itself, or the last day before it on which the market was open."""
    while not nyse.is_open(d):
        d -= timedelta(days=1)
    return d


def resolve_event_date(text: str | None, published: str | None, published_precision: str = "day", ahead: bool = False) -> EventDate:
    """Turn his wording into a date, only as precisely as the wording allows.

    Relative words need an issue date that is known to the day. A date without a year takes the most recent
    such date on or before the issue. Vague wording ("last week", "a few days ago") keeps an anchor for
    ordering but is marked approximate, so it is never used for holding periods. `ahead` is for what he announces:
    "I will add NXTL on Monday morning", in a letter of Sunday, means the next day and not the Monday before.
    """
    if not text or not text.strip():
        return EventDate(None, "unknown")
    full = find_dates(text)
    if full:
        return EventDate(full[0].iso, full[0].precision)
    if m := _ONLY_YEAR.fullmatch(text.strip()):
        return EventDate(f"{m[1]}-01-01", "year")
    if not published or published_precision != "day":
        return EventDate(None, "unknown", "relative date, but the issue date is not known to the day")
    pub = date.fromisoformat(published)
    low = text.lower()
    m = _MD_WORD.search(text)
    md = (MONTHS[m["mon"].lower()], int(m["day"])) if m else None
    if md is None and (m := _MD_NUM.search(text)):
        md = (int(m["m"]), int(m["d"]))
    if md:
        for year in (pub.year, pub.year - 1):
            try:
                value = date(year, *md)
            except ValueError:
                continue
            if value <= pub:
                return EventDate(value.isoformat(), "day", "year taken from the issue date")
        return EventDate(None, "unknown")
    if re.search(r"\bearlier (?:in the|this) week\b", low):
        return EventDate((pub - timedelta(days=pub.weekday() or 7)).isoformat(), "approximate", "week only")       # on a Monday, the week that has just ended
    if re.search(r"\b(a few|few|couple|several)\b.*\b(days|weeks|months)\b|\brecently\b|\bearlier this\b", low):
        return EventDate(pub.isoformat(), "approximate", "vague wording")
    if re.search(r"\btoday\b", low) and pub.weekday() >= 5:
        return EventDate(trading_day(pub).isoformat(), "approximate", "\"today\" in a letter of the weekend, when the market was closed")
    if re.search(r"\btoday\b|\bthis (morning|afternoon)\b|\btoday's\b", low):
        return EventDate(pub.isoformat(), "day", "relative to the issue date")
    if re.search(r"\byesterday\b", low):
        return EventDate((pub - timedelta(days=1)).isoformat(), "day", "relative to the issue date")
    if re.search(r"\btomorrow\b", low):
        return EventDate((pub + timedelta(days=1)).isoformat(), "approximate", "announced for the next day")
    if re.search(r"\blast night\b", low):
        return EventDate((pub - timedelta(days=1)).isoformat(), "day", "relative to the issue date")
    if re.search(r"\b(last|past|prior|previous) week\b", low):
        monday = pub - timedelta(days=pub.weekday() + (0 if pub.weekday() >= 5 else 7))      # on a Sunday, last week is the one that has just ended
        if m := _REL_WEEKDAY.search(text):
            return EventDate((monday + timedelta(days=WEEKDAYS[m["dow"].lower()])).isoformat(), "day", "a weekday of last week")
        return EventDate(monday.isoformat(), "approximate", "week only")
    if m := re.search(r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+(trading\s+)?(day|night|session|week)s?\s+ago\b", low):
        n = int(m[1]) if m[1].isdigit() else ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten").index(m[1]) + 1
        back = n * 7 if m[3] == "week" else n + 2 * (n // 5) if m[2] or m[3] == "session" else n                        # five trading days are a week
        return EventDate((pub - timedelta(days=back)).isoformat(), "approximate", "counted back from the issue date")
    if m := re.search(r"\bin (?:just |only )?(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten) (trading )?(day|week)s?\b", low):          # "up $190 from my buy price in just 10 weeks"
        n = int(m[1]) if m[1].isdigit() else ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten").index(m[1]) + 1
        return EventDate(trading_day(pub - timedelta(days=n * 7 if m[3] == "week" else n + 2 * (n // 5) if m[2] else n)).isoformat(), "approximate", "counted back from the issue date")
    if re.search(r"\bthis week\b", low):
        return EventDate((pub - timedelta(days=pub.weekday())).isoformat(), "approximate", "week only")
    if ahead and not re.search(r"\blast\b|\bpast\b", low) and (m := _REL_WEEKDAY.search(text)):
        on = (WEEKDAYS[m["dow"].lower()] - pub.weekday()) % 7
        return EventDate((pub + timedelta(days=on or 7)).isoformat(), "day", "the next such weekday after the issue")
    if m := _REL_WEEKDAY.search(text):
        back = (pub.weekday() - WEEKDAYS[m["dow"].lower()]) % 7
        if back == 0:
            # "Friday" in a Friday issue could be today or a week ago.
            return EventDate(pub.isoformat(), "approximate", "same weekday as the issue")
        return EventDate((pub - timedelta(days=back)).isoformat(), "day", "most recent such weekday before the issue")
    if m := _M_ONLY.search(text):
        month = MONTHS[m["mon"].lower()]
        year = pub.year if month <= pub.month else pub.year - 1
        return EventDate(date(year, month, 1).isoformat(), "month", "year taken from the issue date")
    if re.search(r"\b(last|past) month\b", low):
        first = pub.replace(day=1) - timedelta(days=1)
        return EventDate(first.replace(day=1).isoformat(), "month", "month before the issue")
    if not ahead and re.search(r"\b(?:at|into|after|near) the open\b|\b(?:in|during|on) the day\b|\bmid-?day\b|\bpre-?market\b", low):
        return EventDate(trading_day(pub).isoformat(), "day" if pub.weekday() < 5 else "approximate", "a time of the day he writes about")
    return EventDate(None, "unknown")
