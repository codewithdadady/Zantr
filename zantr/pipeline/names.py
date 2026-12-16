"""Which stock a sentence is about, from the letters alone. He nearly always prints the name with the symbol, "Tesla Motors (TSLA)",
so the archive itself teaches which name belongs to which symbol, and in which year."""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from functools import cached_property

from ..taxonomy import NOT_SYMBOLS, is_index
from .companies import MISPRINTED, clean_symbol, core

_WORD = r"(?:[A-Z0-9][\w&'’./+-]*|[a-z][A-Z][\w&'’.-]*)"
PRINTED = re.compile(rf"(?P<name>{_WORD}(?:,?\s+(?:{_WORD}|of|and|the|for|in|&|de)){{0,5}}),?\s*\(\s*(?P<s>[A-Z]{{1,5}}(?:\.[A-Z])?)\s*\)")
_START = {"a", "about", "after", "again", "all", "also", "although", "and", "another", "are", "as", "at", "before", "both", "but", "buy", "by", "charts", "even", "first", "for", "from", "gainers", "good", "had",
          "has", "here", "how", "if", "in", "is", "it", "just", "last", "late", "leaders", "let's", "let’s", "like", "look", "many", "meanwhile", "more", "most", "my", "new", "next", "no", "not", "now", "of", "on", "once",
          "one", "only", "other", "our", "over", "plus", "second", "see", "shares", "should", "since", "so", "some", "still", "stock", "stocks", "such", "that", "the", "then", "there", "these", "they", "this", "those",
          "though", "to", "today", "today's", "today’s", "tonight", "traders", "two", "up", "was", "we", "what", "when", "where", "which", "while", "will", "with", "yesterday", "yes", "yet", "you", "because", "until", "i", "monday",
          "tuesday", "wednesday", "thursday", "friday", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "example", "leading", "selections", "fellow", "watch", "either"}
_NO_NAME = {"etf", "3x etf", "leveraged etf", "stock", "symbol", "ticker", "nyse", "nasdaq", "amex"}
_TAIL = re.compile(r"[\s,.]+(?:inc|corp|corporation|co|company|ltd|limited|plc|llc|lp|group|holdings?|the|and|of|for|&|n\.?v|s\.?a|ag|adr|ads|class [ab])\.?$", re.I)


def tidy(name: str, symbol: str = "") -> str:
    """The name without the words that only begin the sentence: "Meanwhile Apple Inc." is Apple Inc., but First Solar (FSLR) keeps its First."""
    name = re.sub(r"^(?:[A-Z]{2,5}['’]?s?,?\s+(?:and|&|in|of|for)\s+)+(?=[A-Z][a-z])", "", name)            # "TBA and Tesla Motors"
    words = name.replace(" ,", ",").split()
    while words and (words[0].strip(",.:;").lower() in _START or re.fullmatch(r"[\d.,$%-]+", words[0])):
        if len(words) > 1 and symbol and words[0][0].upper() == symbol[0] != words[1][0].upper():
            break
        words = words[1:]
    while words and words[-1].lower() in ("and", "of", "the", "for", "in", "&", "de"):
        words = words[:-1]
    return " ".join(words).strip(" ,;:-").replace("’", "'")


def short(name: str) -> str:
    """Apple Inc. -> apple, Google Inc -> google, Goldman Sachs Group -> goldman sachs."""
    out = name.strip(" .,")
    while (cut := _TAIL.sub("", out)) != out and cut:
        out = cut
    return out.lower()


class Names:
    """Names printed with their symbols, with the years they were used in."""

    def __init__(self, texts: list[tuple[str, str]], symbols: set[str] | None = None):
        self.full: dict[str, Counter] = defaultdict(Counter)          # symbol -> printed names
        self.in_year: dict[tuple[str, int], Counter] = defaultdict(Counter)    # (symbol, year) -> printed names
        self.by_year: dict[tuple[str, str], Counter] = defaultdict(Counter)    # (short name, year) -> symbols
        self.any_year: dict[str, Counter] = defaultdict(Counter)
        shown = symbols or set()                                      # "(MA)" after a name is Mastercard, although MA alone is a moving average
        small, large = Counter(), Counter()
        firsts: dict[str, Counter] = defaultdict(Counter)
        for day, text in texts:
            for w in re.findall(r"[A-Za-z][a-z]{3,}", text):
                (large if w[0].isupper() else small)[w.lower()] += 1
            for m in PRINTED.finditer(text):
                symbol = clean_symbol(m["s"])
                name = tidy(m["name"], symbol)
                if not name or (symbol in NOT_SYMBOLS and symbol not in shown) or is_index(symbol) or not re.search(r"[a-zA-Z]{2}", name) or clean_symbol(name) == symbol or short(name) in _NO_NAME:
                    continue
                name = name if name.endswith(("Inc.", "Corp.", "Co.", "Ltd.")) else name.strip(" .,")
                symbol = MISPRINTED.get((symbol, core(name)), symbol)
                self.full[symbol][name] += 1
                if day:
                    self.in_year[symbol, int(day[:4])][name] += 1
                key = short(name)
                self.by_year[key, (day or "")[:4]][symbol] += 1
                self.any_year[key][symbol] += 1
                firsts[key.split()[0]][symbol] += 1
        # "Tesla" alone means Tesla Motors, when the word is no ordinary one and always goes with the same stock
        for word, found in firsts.items():
            (symbol, n), total = found.most_common(1)[0], sum(found.values())
            if len(word) >= 4 and n >= 3 and n >= 0.85 * total and small[word] <= 0.04 * (large[word] + 1) and word not in self.any_year:
                self.any_year[word][symbol] = n
        self.symbols = {s for s in shown | set(self.full) if not is_index(s)}

    @cached_property
    def _pattern(self) -> re.Pattern:
        known = sorted((k for k, v in self.any_year.items() if len(k) >= 4 and sum(v.values()) >= 2 and k not in _START), key=len, reverse=True)
        return re.compile(r"(?<![\w$])(?:" + "|".join(re.escape(k).replace(r"\ ", r"\s+") for k in known) + r")(?:['’]s)?(?![\w])", re.I) if known else re.compile(r"(?!)")

    def symbol_of(self, name: str, day: str | None) -> str | None:
        key = short(re.sub(r"['’]s$", "", " ".join(name.split())))
        found = self.by_year.get((key, (day or "")[:4])) or self.any_year.get(key)
        if not found:
            return None
        (symbol, n), total = found.most_common(1)[0], sum(found.values())
        return symbol if n >= 0.6 * total else None

    def best(self, symbol: str, first: str | None = None, last: str | None = None) -> tuple[str, int] | None:
        """The name he prints most often for a symbol, in the years given, and how often. "Apple" and "Apple Inc." count together."""
        if first and last:
            found = sum((self.in_year.get((symbol, y), Counter()) for y in range(int(first[:4]), int(last[:4]) + 1)), Counter())
        else:
            found = self.full.get(symbol, Counter())
        if not found:
            return None
        groups: Counter = Counter()
        for name, n in found.items():
            groups[short(name)] += n
        key, n = groups.most_common(1)[0]
        return max((x for x in found if short(x) == key), key=lambda x: (found[x], x)), n

    def find(self, text: str, day: str | None) -> list[tuple[int, int, str]]:
        """Every stock named in a text: start, end and symbol. A name followed by its symbol is one mention."""
        out: list[tuple[int, int, str]] = []
        for m in re.finditer(r"\(\s*([A-Z]{1,5}(?:\.[A-Z])?)\s*\)|(?<![\w$.&/-])([A-Z]{2,5}(?:\.[A-Z])?)(?![\w&/-]|\.\w)", text):
            symbol = clean_symbol(m[1] or m[2])
            if symbol not in self.symbols or (symbol in NOT_SYMBOLS and not (m[1] and symbol in self.full)):
                continue
            if m[2] and not re.search(r"[a-z]", text[max(0, m.start() - 30):m.end() + 30]):        # a line in capitals
                continue
            start = m.start()
            if m[1] and (p := [x for x in PRINTED.finditer(text[:m.end()]) if x.end() == m.end()]):
                start = p[-1].start() + max(0, p[-1]["name"].replace("’", "'").find(tidy(p[-1]["name"], symbol)))
            out.append((start, m.end(), symbol))
        for m in self._pattern.finditer(text):
            if not m[0][0].isupper() or any(a <= m.start() < b for a, b, _ in out):
                continue
            if symbol := self.symbol_of(m[0], day):
                out.append((m.start(), m.end(), symbol))
        return sorted(x for x in out if not any(x != y and y[0] <= x[0] and x[1] <= y[1] for y in out))      # "3x FANG ETF (FNGU)" is FNGU


def learn(conn: sqlite3.Connection) -> Names:
    texts = [(r[0], r[1]) for r in conn.execute("SELECT i.publication_date, p.text FROM passage p JOIN issue i ON i.id=p.issue_id WHERE i.id=i.edition_group AND p.kind NOT IN ('chart_label','table')")]
    return Names(texts, {r[0] for r in conn.execute("SELECT DISTINCT symbol FROM shown_chart WHERE is_index=0")})


def fill(conn: sqlite3.Connection, names: Names) -> int:
    """Give each stock the name printed beside its symbol, in the years that stock was in the letters. A name a person confirmed stays."""
    rows = conn.execute("SELECT id, name, symbol, valid_from, valid_to, identity FROM company WHERE symbol!=''").fetchall()
    shared = Counter(r["symbol"] for r in rows)
    given = 0
    for r in rows:
        best = names.best(r["symbol"], r["valid_from"], r["valid_to"]) or (names.best(r["symbol"]) if shared[r["symbol"]] == 1 else None)
        if best is None:
            continue
        name, n = best
        if r["identity"] != "confirmed" and name != r["name"] and (not r["name"] or n >= 3):
            conn.execute("UPDATE company SET name=? WHERE id=?", (name, r["id"]))
            given += 1
        conn.execute("INSERT OR IGNORE INTO company_alias(company_id, alias, kind) VALUES (?,?,'name')", (r["id"], name))
    return given
