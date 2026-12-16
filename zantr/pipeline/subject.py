"""Which stock the words of buying or selling in a sentence are about. He often names several in one breath."""

from __future__ import annotations

import re

from ..taxonomy import NO_STOCK

_TICKER = re.compile(r"(?<![A-Za-z&.])[A-Z][A-Z&]{1,5}(?![A-Za-z&])")
_SAME_LIST = re.compile(r"(?:[\s,()&]|\b(?:and|or|at|as well as)\b|\$?\d[\d./]*|\b[A-Z][\w.&'’-]*)*")                # what stands between two stocks of one list
_ACTIVE = re.compile(r"(?:added|adding|bought|purchased|picked up|sold|unloaded|dumped|liquidated|covered|exited)\b", re.I)
_PASSIVE = re.compile(r"\b(?:was|were|been|got|gets?|is|are|be|being)\s+(?:\w+\s+){0,2}$", re.I)


def stocks_named(text: str, symbol: str = "", company: str = "") -> list[tuple[int, int, str]]:
    """The stocks in a sentence and where they stand. The name of the company counts as its symbol, as in "we got out of Rambus"."""
    out = [(m.start(), m.end(), m[0]) for m in _TICKER.finditer(text) if m[0] not in NO_STOCK]
    name = next((w for w in re.findall(r"[A-Za-z]{4,}", company) if w.lower() not in ("inc", "corp", "international", "american", "united", "general", "first", "stock")), "")
    if name and symbol:
        out += [(m.start(), m.end(), symbol.split()[0]) for m in re.finditer(rf"\b{re.escape(name)}\b", text, re.I)]
    return sorted(out)


def about(text: str, deed: re.Match, symbol: str, company: str = "") -> bool:
    """Whether words of buying or selling are about this stock. In "ZZTA hit its stop, while ZZTB remains in", only ZZTA was sold.
    In "ZZTA and ZZTB were checked out while ZZTC remains in", ZZTC was not sold. The stocks stand before "got checked out" and
    after "I added" or "checked out of", and several of them form a list."""
    named = stocks_named(text, symbol, company)
    before, after = [n for n in named if n[1] <= deed.start()], [n for n in named if n[0] >= deed.end()]
    if not before and not after:
        return True
    which = before and re.fullmatch(r"\W*(?:which|that)\s+(?:\w+\s+){0,4}", text[before[-1][1]:deed.start()])                        # "Rambus (RMBS) which I added at $219"
    out_of = after and after[0][0] - deed.end() < 32 and re.match(r"\s*(?:out\s+)?of\s+(?!(?:the|our|my)\s+(?:model|portfolio))", text[deed.end():])
    object_first = after and not which and (not before or out_of or (_ACTIVE.match(deed[0]) and not _PASSIVE.search(text[:deed.start()])))
    if re.search(r"\b(?:though|although|while|but|except|however|still|hanging on)\b", text[deed.end():after[0][0]] if object_first else text[before[-1][1]:deed.start()], re.I):
        return False                                # "several were stopped out, though some are hanging on like FNGU"
    if object_first and re.search(r"\band (?:then )?(?:moved|went|bought|added|put|got|rolled|switched|jumped|used)\b|\binto\b", text[deed.end():after[0][0]], re.I):
        return False                                # "I sold what I had left and moved those funds into RIMM"
    group = []
    for n in after if object_first else reversed(before):
        if group and not _SAME_LIST.fullmatch(text[group[-1][1]:n[0]] if object_first else text[n[1]:group[-1][0]]):
            break
        group.append(n)
    return bool({n[2] for n in group} & set(symbol.split()))
