"""Daily price history supplied by the user, and the checks that decide whether it may be used.

Prices come from CSV files the user has the right to use. The archive never invents a bar, and a series is only laid
under a trade when his own entry price fits inside that day's range.
"""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .. import db
from ..util import now, stable_id

TOLERANCE = 0.01                                    # his price may sit 1 % outside the day's range (rounding, fractions)


class PriceError(ValueError):
    pass


@dataclass
class Window:
    series: dict
    bars: list[dict]


@dataclass
class Fit:
    ok: bool
    factor: float = 1.0                             # his printed price / factor = price on this series
    reason: str | None = None


_HEADERS = {"date": ("date", "day", "time", "timestamp"), "open": ("open", "o"), "high": ("high", "h"), "low": ("low", "l"), "close": ("close", "c", "last"), "volume": ("volume", "vol", "v")}


def _number(text: str | None) -> float | None:
    text = (text or "").strip().replace(",", "").lstrip("$")
    if text in ("", "-", "null", "nan", "NaN", "N/A"):
        return None
    return float(text)


def _day(text: str) -> str:
    text = text.strip().split("T")[0].split(" ")[0]
    if "/" in text:
        m, d, y = text.split("/")
        return date(int(y) if len(y) == 4 else 2000 + int(y) if int(y) < 70 else 1900 + int(y), int(m), int(d)).isoformat()
    if len(text) == 8 and text.isdigit():
        return date(int(text[:4]), int(text[4:6]), int(text[6:])).isoformat()
    return date.fromisoformat(text).isoformat()


def read_csv(path: Path) -> tuple[list[tuple], list[str]]:
    """Rows as (date, open, high, low, close, volume) and a list of problems. Bad rows are reported, never repaired."""
    problems: list[str] = []
    rows: dict[str, tuple] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = [h.strip().lower().strip("<>") for h in next(reader, [])]
        index = {field: next((header.index(n) for n in names if n in header), None) for field, names in _HEADERS.items()}
        missing = [f for f in ("date", "open", "high", "low", "close") if index[f] is None]
        if missing:
            raise PriceError(f"{path.name} has no column for {', '.join(missing)}. Needed: date, open, high, low, close; volume is optional.")
        for n, row in enumerate(reader, start=2):
            if not any(c.strip() for c in row):
                continue
            try:
                day = _day(row[index["date"]])
                o, h, low, c = (_number(row[index[k]]) for k in ("open", "high", "low", "close"))
                v = _number(row[index["volume"]]) if index["volume"] is not None and index["volume"] < len(row) else None
            except (ValueError, IndexError):
                problems.append(f"line {n}: not readable")
                continue
            if None in (o, h, low, c) or min(o, h, low, c) <= 0:
                problems.append(f"line {n} ({day}): a price is missing or not positive")
            elif not (low <= min(o, c) + 1e-9 and max(o, c) <= h + 1e-9):
                problems.append(f"line {n} ({day}): high and low do not contain open and close")
            elif day in rows and rows[day][1:5] != (o, h, low, c):
                problems.append(f"line {n} ({day}): the day appears twice with different prices")
            else:
                rows[day] = (day, o, h, low, c, v)
    return [rows[d] for d in sorted(rows)], problems


def import_csv(conn: sqlite3.Connection, path: Path, symbol: str, *, source: str, adjustment: str, company_id: str | None = None, note: str | None = None) -> dict:
    rows, problems = read_csv(path)
    if not rows:
        raise PriceError(f"{path.name} holds no usable rows.")
    symbol = symbol.upper()
    if company_id is None:
        owners = db.rows(conn, "SELECT company_id id FROM company_alias WHERE kind='symbol' AND alias=?", (symbol,))
        if len(owners) > 1:
            raise PriceError(f"{symbol} stands for {len(owners)} companies in this archive. Say which one with --company.")
        company_id = owners[0]["id"] if owners else None
    sid = stable_id("ser", symbol, company_id, source, adjustment)
    with db.transaction(conn):
        db.upsert(conn, "price_series", {"id": sid, "company_id": company_id, "symbol": symbol, "source": source, "adjustment": adjustment, "timeframe": "1d",
                                         "first_date": rows[0][0], "last_date": rows[-1][0], "bars": len(rows), "imported_at": now(), "note": note})
        conn.execute("DELETE FROM price_bar WHERE series_id=?", (sid,))
        conn.executemany("INSERT INTO price_bar(series_id, date, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)", [(sid, *r) for r in rows])
    return {"series": sid, "bars": len(rows), "from": rows[0][0], "to": rows[-1][0], "problems": problems}


def add_action(conn: sqlite3.Connection, symbol: str, day: str, kind: str, source: str, *, ratio: float | None = None, new_symbol: str | None = None) -> str:
    if kind in ("split", "reverse_split") and (not ratio or ratio <= 0 or (kind == "split") != (ratio > 1)):
        raise PriceError("give the ratio as new shares per old share: 2 for a 2-for-1 split, 0.1 for a 1-for-10 reverse split")
    aid = stable_id("act", symbol.upper(), day, kind)
    db.upsert(conn, "corporate_action", {"id": aid, "symbol": symbol.upper(), "date": date.fromisoformat(day).isoformat(),
                                         "kind": kind, "ratio": ratio, "new_symbol": new_symbol, "source": source})
    return aid


def series_for(conn: sqlite3.Connection, company_id: str | None, symbol: str, start: str, end: str) -> dict | None:
    """The series that covers the dates. Linked companies win over a bare symbol, because symbols get reused."""
    found = db.rows(conn, "SELECT * FROM price_series WHERE (company_id=? OR (company_id IS NULL AND symbol=?)) AND first_date<=? AND last_date>=? ORDER BY (company_id IS NULL), (adjustment='unknown'), bars DESC",
                    (company_id, symbol.upper(), start, end))
    return found[0] if found else None


def window(conn: sqlite3.Connection, company_id: str | None, symbol: str, start: str, end: str, *, before: int, after: int) -> Window | None:
    series = series_for(conn, company_id, symbol, start, end)
    if series is None:
        return None
    bars = db.rows(conn, "SELECT * FROM (SELECT * FROM price_bar WHERE series_id=? AND date<? ORDER BY date DESC LIMIT ?) ORDER BY date", (series["id"], start, before)) if before else []
    bars += db.rows(conn, "SELECT * FROM price_bar WHERE series_id=? AND date>=? AND date<=? ORDER BY date", (series["id"], start, end))
    bars += db.rows(conn, "SELECT * FROM price_bar WHERE series_id=? AND date>? ORDER BY date LIMIT ?", (series["id"], end, after)) if after else []
    return Window(series, bars)


def split_factor(conn: sqlite3.Connection, series: dict, day: str) -> float:
    """How far later splits moved this series away from the prices printed at the time."""
    if series["adjustment"] == "unadjusted":
        return 1.0
    factor = 1.0
    for a in db.rows(conn, "SELECT ratio FROM corporate_action WHERE (company_id=? OR symbol=?) AND kind IN ('split','reverse_split') AND date>? AND date<=?",
                     (series["company_id"], series["symbol"], day, series["last_date"])):
        factor *= a["ratio"]
    return factor


def fits(conn: sqlite3.Connection, w: Window, price: float, day: str) -> Fit:
    """Does his printed price sit inside that day's range on this series, after recorded splits?"""
    bar = next((b for b in w.bars if b["date"] == day), None)
    if bar is None:
        return Fit(False, reason=f"there is no bar for {day}")
    factor = split_factor(conn, w.series, day)
    p = price / factor
    if bar["low"] * (1 - TOLERANCE) <= p <= bar["high"] * (1 + TOLERANCE):
        return Fit(True, factor)
    ratio = price / ((bar["high"] + bar["low"]) / 2)
    hint = next((f"; a {r:g}-for-1 split may be missing" for r in (2, 3, 4, 5, 10, 1.5) if abs(ratio / factor / r - 1) < 0.06), "")
    return Fit(False, factor, f"he paid {price:g}, the day's range was {bar['low'] * factor:g} to {bar['high'] * factor:g}{hint}")


def calendar_gaps(conn: sqlite3.Connection, series_id: str) -> list[str]:
    """Trading days without a bar, so a hole in the data is visible instead of silently bridged."""
    from .nyse import is_open
    days = [r["date"] for r in conn.execute("SELECT date FROM price_bar WHERE series_id=? ORDER BY date", (series_id,))]
    have, out = set(days), []
    if not days:
        return out
    d, end = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    while d <= end:
        if is_open(d) and d.isoformat() not in have:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out
