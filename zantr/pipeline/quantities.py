"""Reading numbers out of his exact wording.

The AI only ever hands over the characters he printed ("45 1/8", "half", "75% cash"). This module turns them
into numbers, or into None when the wording does not pin a number down. Ranges stay ranges; no midpoints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_APPROX = re.compile(r"\b(around|about|near|nearly|approx(?:imately)?|roughly|almost|just (?:under|over|above|below)|area|zone|or so|ish|low|mid|high|lower|upper)\b|~", re.I)
_VAGUE_TENS = re.compile(r"\b(?:low|mid|high|lower|upper)[ -]*(?:to[ -]*(?:low|mid|high)[ -]*)?\$?\d+'?s\b", re.I)
_NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+"
_PRICE = re.compile(
    rf"\$?\s*(?:(?P<fn>\d{{1,2}})/(?P<fd>2|4|8|16|32|64)\b"                     # 7/8, a sub-dollar price in eighths
    rf"|(?P<whole>{_NUM})(?:(?:\s+(?:and\s+)?|-)(?P<n>\d{{1,2}})/(?P<d>2|4|8|16|32|64)\b)?(?!\s*%))")
_RANGE = re.compile(r"\b(?:to|and|through|thru)\b|[-–—]")


@dataclass(frozen=True)
class Price:
    low: float | None
    high: float | None
    approx: bool = False

    @property
    def exact(self) -> bool:
        return self.low is not None and self.low == self.high and not self.approx


def _price_value(m: re.Match) -> float:
    if m["fn"]:
        return int(m["fn"]) / int(m["fd"])
    value = float(m["whole"].replace(",", ""))
    if m["n"]:
        value += int(m["n"]) / int(m["d"])
    return value


def parse_price(text: str | None) -> Price:
    """'45 1/8' -> 45.125. '45-46' -> 45 to 46. 'around 45' -> 45, marked approximate. 'mid 40s' -> nothing."""
    if not text or not text.strip():
        return Price(None, None)
    text = re.sub(r"(?<![A-Za-z\d])[lI](?=\d{2}(?:\D|$))", "1", text)                  # "l88" is his typing for 188
    if _VAGUE_TENS.search(text):
        return Price(None, None, True)
    approx = bool(_APPROX.search(text))
    found: list[tuple[int, int, float]] = []
    pos = 0
    while m := _PRICE.search(text, pos):
        found.append((m.start(), m.end(), _price_value(m)))
        pos = m.end()
    if not found:
        return Price(None, None, approx)
    if len(found) == 1:
        v = found[0][2]
        return Price(v, v, approx)
    a, b = found[0], found[1]
    between = text[a[1]:b[0]]
    if len(found) == 2 and _RANGE.search(between) and re.fullmatch(r"[\s$a-z–—-]{0,16}", between, re.I):
        low, high = a[2], b[2]
        # "45-6" means 45 to 46, and "118-20" means 118 to 120.
        if high < low and "." not in text[b[0]:b[1]]:
            size = 10 ** len(str(int(high)))
            high = (low // size) * size + high
            if high < low:
                high += size
        return Price(min(low, high), max(low, high), approx)
    return Price(None, None, approx)                  # several unrelated numbers: do not guess which one is the price


_PCT = re.compile(rf"(?P<sign>[+\-−])?\s*(?P<v>{_NUM})\s*(?:%|percent\b|pct\b)", re.I)
_PCT_RANGE = re.compile(rf"(?P<a>{_NUM})\s*%?\s*(?:to|-|–)\s*(?P<b>{_NUM})\s*(?:%|percent\b|pct\b)", re.I)
_LOSS_WORDS = re.compile(r"\b(loss|lost|lose|losing|down|declin\w*|fell|drop\w*|negative)\b", re.I)


def parse_percent(text: str | None) -> tuple[float | None, float | None]:
    """Magnitude range of a percentage, unsigned unless a sign is printed."""
    if not text:
        return None, None
    if m := _PCT_RANGE.search(text):
        a, b = float(m["a"].replace(",", "")), float(m["b"].replace(",", ""))
        return min(a, b), max(a, b)
    found = list(_PCT.finditer(text))
    if len(found) != 1:
        return None, None
    v = float(found[0]["v"].replace(",", ""))
    if found[0]["sign"] in ("-", "−"):
        v = -v
    return v, v


def parse_return(text: str | None, outcome: str = "unknown") -> float | None:
    """A return he states for his own position. Needs one clear figure; sign comes from the text or the outcome."""
    low, high = parse_percent(text)
    if low is None or low != high:
        return None
    if low < 0:
        return low
    losing = bool(_LOSS_WORDS.search(text or ""))
    if outcome == "loss" or (losing and outcome != "win"):
        return -low
    return low


_MONEY = re.compile(rf"(?P<neg>-|\()?\s*\$\s*(?P<v>{_NUM})\s*(?P<u>k|thousand|m|mm|mil|million|b|billion)?\b", re.I)
_UNIT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "mil": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}


def parse_money(text: str | None, outcome: str = "unknown") -> float | None:
    if not text:
        return None
    found = list(_MONEY.finditer(text))
    if len(found) != 1:
        return None
    m = found[0]
    v = float(m["v"].replace(",", "")) * _UNIT.get((m["u"] or "").lower(), 1)
    losing = bool(m["neg"]) or outcome == "loss" or (bool(_LOSS_WORDS.search(text)) and outcome != "win")
    return -v if losing else v


_SHARES = re.compile(rf"(?P<v>{_NUM})\s*(?P<k>k)?\s*(?:more\s+|additional\s+)?(?:shares|shrs|shs|sh)\b", re.I)
_CONTRACTS = re.compile(rf"(?P<v>{_NUM})\s*(?:\w+\s+)?(?:contracts|calls|puts)\b", re.I)
_PORTFOLIO = re.compile(r"portfolio|account|capital|buying power|equity", re.I)
_PARTS = [
    (re.compile(r"\b(all|entire|rest|remaining|remainder|whole)\b", re.I), None),
    (re.compile(r"\b(half|1/2|one half)\b", re.I), 50.0),
    (re.compile(r"\b(two[- ]thirds|2/3)\b", re.I), 200 / 3),
    (re.compile(r"\b(a third|one[- ]third|1/3)\b", re.I), 100 / 3),
    (re.compile(r"\b(three[- ]quarters|3/4)\b", re.I), 75.0),
    (re.compile(r"\b(a quarter|one[- ]quarter|1/4)\b", re.I), 25.0),
]


def parse_quantity(text: str | None) -> tuple[float | None, str]:
    """(amount, unit). 'All' and 'the rest' stay unmeasured: they say nothing about size."""
    if not text or not text.strip():
        return None, "unknown"
    if m := _SHARES.search(text):
        return float(m["v"].replace(",", "")) * (1000 if m["k"] else 1), "shares"
    if m := _CONTRACTS.search(text):
        return float(m["v"].replace(",", "")), "contracts"
    low, high = parse_percent(text)
    if low is not None and low == high:
        return abs(low), "pct_of_portfolio" if _PORTFOLIO.search(text) else "pct_of_position"
    usd = parse_money(text)
    if usd is not None:
        return abs(usd), "usd"
    for pattern, value in _PARTS:
        if pattern.search(text):
            return value, "pct_of_position" if value is not None else "unknown"
    return None, "unknown"


def parse_exposure(text: str | None) -> tuple[float | None, float | None]:
    """Percent invested (0 = all cash, above 100 = margin). None when the wording gives no figure."""
    if not text:
        return None, None
    low = text.lower()
    shares = [float(n) for n in re.findall(r"(\d{1,3}(?:\.\d+)?)\s*%", low)]
    if len(shares) > 1 and not re.search(r"\d\s*%?\s*(?:-|–|to|or)\s*\d", low):        # "20% invested and 80% cash": the parts of a whole
        if m := re.search(r"(\d{1,3}(?:\.\d+)?)\s*%\s*(?:in\s+)?cash\b", low):
            return (left := max(0.0, 100 - float(m[1]))), left
        if re.search(r"\brest\s+(?:is\s+)?(?:in\s+)?cash\b", low) and sum(shares) <= 100:
            return sum(shares), sum(shares)
    a, b = parse_percent(text)
    if a is not None and b is not None:
        a, b = abs(a), abs(b)
        if re.search(r"\bcash\b|\bsidelines\b|\bout of the market\b", low) and not re.search(r"\binvested\b|\bmargin|\blong\b|\bexposed\b|\bin stocks\b", low):
            return max(0.0, 100 - b), max(0.0, 100 - a)
        if re.search(r"\binvested\b|\bmargin|\blong\b|\bexpos|\bin stocks\b|\bin the market\b", low):
            return a, b
        return None, None
    if re.search(r"\b(all|entirely|completely|totally|fully|total|complete)\s+(?:in\s+)?cash\b|\bin all cash\b|\bno positions\b|\bout of (?:the market|everything) (?:completely|entirely)\b|\bcompletely out of the market\b", low):
        return 0.0, 0.0
    if re.search(r"\bfully invested\b", low):
        return 100.0, 100.0
    if re.search(r"\bhalf (?:in )?cash\b|\bhalf invested\b", low):
        return 50.0, 50.0
    return None, None
