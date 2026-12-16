"""What was put right after two independent readings of the same letters were compared.

Where the readings differ, the letter decides. Each decision is one line in `second-look.json` in the data folder: the sentence it rests on and
the reason. The lines are applied to the stored answer of a letter before the rules turn it into records, so they survive every recalculation,
pass the same checks of quotes and figures, and can be taken out again.

    {"ref": "2000-09-20:10", "sym": "EXTR", "by": "himself", "side": "long", "events": [["entry", "$104", "today"]], "say": "…", "why": "…"}
    {"ref": "2002-03-20:1", "sym": "NVDA", "kind": "recommendation", "why": "he shows a short idea; nobody is said to have traded it"}

A line with `market` adds what he says about the market or his cash, or with `instead` corrects the entry on that sentence. A line with `events`, `result` or `gain` adds a trade that the reading had missed, or replaces what it said about this stock in that letter when
`instead` is true. A line with only `kind` changes what the reading took it for."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from .numbering import numbers

NAME = "second-look.json"
_REF = re.compile(r"(\d{4}-\d\d-\d\d)(\w?):(\d+(?:[-,]\d+)*)$")


def _numbers(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


@lru_cache(maxsize=4)
def _read(path: Path, changed: float) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for item in json.loads(path.read_text())["items"]:
        m = _REF.match(item["ref"])
        if not m:
            raise ValueError(f"{path.name}: {item['ref']!r} is no reference to a sentence")
        out[m[1]].append({**item, "s": _numbers(m[3]), "letter": m[2]})
    return dict(out)


def items(data_dir: Path, day: str | None = None) -> list[dict]:
    path = data_dir / NAME
    if not path.exists():
        return []
    by_day = _read(path, path.stat().st_mtime)
    return by_day.get(day or "", []) if day else [i for v in by_day.values() for i in v]


def summary(data_dir: Path) -> dict | None:
    """What the comparison of the readings gave, as it was written down when it was made."""
    path = data_dir / NAME
    return json.loads(path.read_text()).get("compared") if path.exists() else None


KINDS = {"recommendation": "An idea for the readers, not a trade.", "ambiguous": "It stays open whether this was a trade.", "planned": "A plan, not a trade.", "watchlist": "A stock to watch, not a trade.", "hypothetical": "An example, not a trade.", "retrospective": "A look back at an older trade.", "none": "No trade at all."}


def in_words(item: dict) -> str:
    """One decision as a sentence for the reader."""
    return item.get("say") or (item.get("market") or {}).get("say") or KINDS.get(item.get("kind", ""), "A remark was added.")


def _symbols(entry: dict) -> list[str]:
    return [s for s in re.split(r"[\s,/&]+", str(entry.get("sym") or "").strip()) if s]


def apply(raw: dict[str, Any], found: list[dict]) -> dict[str, Any]:
    """The stored answer with the decisions worked in. The stored answer itself is not touched."""
    if not found:
        return raw
    trades = [dict(t) for t in raw.get("trades") or [] if isinstance(t, dict)]
    notes, market = (list(raw[k]) if isinstance(raw.get(k), list) else [raw[k]] if isinstance(raw.get(k), dict) else [] for k in ("notes", "market"))
    for item in found:
        if "note" in item:
            notes.append({"s": item["s"], **item["note"]})
            continue
        if "market" in item:
            if item.get("instead"):
                market = [{**m, **item["market"]} if isinstance(m, dict) and set(numbers(m.get("s"))) & set(item["s"]) else m for m in market]
            else:
                market.append({"s": item["s"], **item["market"]})
            continue
        wanted, adds = _symbols(item), any(k in item for k in ("events", "result", "gain"))
        if not adds or item.get("instead"):
            for t in list(trades):
                own = _symbols(t)
                hit = [s for s in own if s in wanted]
                if not hit or t.get("sure") or ("from" in item and t.get("by") != item["from"]):
                    continue
                if len(hit) < len(own):             # the entry names other stocks as well; only these were wrong
                    t["sym"] = ", ".join(s for s in own if s not in hit)
                    if not adds and item["kind"] != "none":
                        trades.append({**t, "sym": ", ".join(hit), "kind": item["kind"], "sure": True})
                else:
                    t["kind"] = "none" if adds else item["kind"]
                    t["sure"] = True
        if adds:
            events = [{"t": e[0], "price": e[1] if len(e) > 1 else "", "date": e[2] if len(e) > 2 else "", "qty": e[3] if len(e) > 3 else "", "s": e[4] if len(e) > 4 else item["s"][0]} for e in item.get("events", [])]
            trades.append({"s": item["s"], "sym": item["sym"], "co": item.get("co", ""), "kind": item.get("kind", "executed"), "by": item.get("by", "himself"), "side": item.get("side", "long"), "state": item.get("state", "unknown"),
                           "result": item.get("result", "unknown"), "gain": item.get("gain", ""), "say": item["say"], "events": events, "why": item.get("reasons", []), "setups": item.get("setups", []), "sure": True})
    return {**raw, "trades": [t for t in trades if t.get("kind") != "none"], "notes": notes, "market": market}
