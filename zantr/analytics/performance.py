"""Statistics over many trades.

Policy, shown next to every number on the site:
  * the sample is the documented one, not his account. It may leave trades out, and which ones is unknown;
  * each metric states who is eligible, how many are, and why the rest are not;
  * percent, R and dollars are never mixed, and results are unweighted because position sizes are rarely known;
  * a missing value is left out and counted as missing. It is never a zero, a win or a loss.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, fields
from statistics import mean, median
from typing import Any

from .. import db
from ..util import loads

HOLDING_BUCKETS = [("Same day", 0, 0), ("1-5 days", 1, 5), ("6-20 days", 6, 20), ("21-60 days", 21, 60), ("61-180 days", 61, 180), ("Over 180 days", 181, 10**6)]
R_LEVELS = (2, 3, 5, 10)
BIAS = ("These figures describe the trades his newsletters document well enough to measure. They are not his verified track record: a newsletter can leave trades out, "
        "and the ones that were left out cannot be counted.")


@dataclass
class Filters:
    start: str | None = None                        # ISO dates, inclusive
    end: str | None = None
    date_basis: str = "entry"                       # entry | exit | first_report
    symbol: str | None = None
    company: str | None = None
    setup: str | None = None                        # term ids
    sector: str | None = None
    industry: str | None = None
    regime: str | None = None
    outcome: str | None = None
    state: str | None = None
    direction: str | None = None
    holding: str | None = None                      # a HOLDING_BUCKETS label
    quality: str | None = None                      # full | usable | thin
    source: str | None = None                       # derived | disclosed | mixed: where the return comes from
    classification: str | None = None               # executed | retrospective
    account: str | None = None                      # model portfolio | himself | chat room | unknown
    approximate: bool = False                       # count results that rest on "around 45" prices

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> Filters:
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in raw.items() if k in known and v not in (None, "", "any")}
        if "approximate" in values:
            values["approximate"] = str(values["approximate"]).lower() in ("1", "true", "yes", "on")
        return cls(**values)

    def active(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) not in (None, False) and not (f.name == "date_basis")}


@dataclass
class Trade:
    row: dict
    metrics: dict[str, dict]
    terms: dict[str, list[dict]]                    # kind -> terms

    @property
    def id(self) -> str:
        return self.row["id"]

    def value(self, name: str) -> float | None:
        m = self.metrics.get(name)
        return m["value"] if m else None

    def date(self, basis: str) -> str | None:
        if basis == "exit":
            return self.row["exit_date"]
        if basis == "first_report":
            return self.row["first_seen_on"]
        return self.row["entry_date"] or self.row["first_seen_on"]          # most of his own trades have no day of purchase; they count in the year in which he first tells of them

    @property
    def decided(self) -> bool:
        return self.row["state"] == "closed" and self.row["outcome"] != "unknown"


@dataclass
class Stat:
    key: str
    label: str
    unit: str
    definition: str
    value: float | None
    n: int
    eligible: list[str]
    excluded: list[dict]                            # [{reason, n, ids}]
    inputs: dict[str, int] = field(default_factory=dict)
    note: str | None = None
    episode: str | None = None                      # for largest winner and loser
    parts: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {**self.__dict__, "total": self.n + sum(e["n"] for e in self.excluded)}


# ───────────────────────────── the cohort ─────────────────────────────

def bucket(days: float | None) -> str | None:
    return None if days is None else next(name for name, a, b in HOLDING_BUCKETS if a <= days <= b)


def load(conn: sqlite3.Connection, f: Filters | None = None) -> list[Trade]:
    f = f or Filters()
    metrics: dict[str, dict] = defaultdict(dict)
    for m in conn.execute("SELECT * FROM episode_metric"):
        metrics[m["episode_id"]][m["metric"]] = {**dict(m), "detail": loads(m["detail"], {})}
    terms: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    for t in conn.execute("SELECT et.episode_id, et.basis, t.id, t.kind, t.name FROM episode_term et JOIN term t ON t.id=et.term_id ORDER BY t.name"):
        if t["kind"] == "regime" and t["basis"] != "market_context":
            continue
        terms[t["episode_id"]][t["kind"]].append({"id": t["id"], "name": t["name"], "basis": t["basis"]})
    out = []
    for row in db.rows(conn, "SELECT e.*, c.name company FROM episode e LEFT JOIN company c ON c.id=e.company_id ORDER BY COALESCE(e.entry_date, e.first_seen_on, '9999'), e.id"):
        t = Trade(row, metrics[row["id"]], terms[row["id"]])
        if _matches(t, f):
            out.append(t)
    return out


def _matches(t: Trade, f: Filters) -> bool:
    r = t.row
    if f.start or f.end:
        d = t.date(f.date_basis)
        if d is None or (f.start and d < f.start) or (f.end and d > f.end):
            return False
    if f.symbol and f.symbol.upper() != r["symbol"].upper():
        return False
    for attr, value in (("company_id", f.company), ("outcome", f.outcome), ("state", f.state), ("direction", f.direction), ("quality", f.quality), ("classification", f.classification), ("account", f.account)):
        if value and r[attr] != value:
            return False
    for kind in ("setup", "sector", "industry", "regime"):
        wanted = getattr(f, kind)
        if wanted == "none":
            if t.terms.get(kind):
                return False
        elif wanted and wanted not in {x["id"] for x in t.terms.get(kind, [])}:
            return False
    if f.holding and bucket(t.value("holding_days")) != f.holding:
        return False
    return not (f.source and (t.metrics.get("return_pct") or {}).get("inputs") != f.source)


# ───────────────────────────── building one statistic ─────────────────────────────

Why = Callable[[Trade], str | None]


def _sort(trades: Iterable[Trade], why_not: Why) -> tuple[list[Trade], list[dict]]:
    ok, out = [], defaultdict(list)
    for t in trades:
        reason = why_not(t)
        if reason is None:
            ok.append(t)
        else:
            out[reason].append(t.id)
    return ok, [{"reason": k, "n": len(v), "ids": v} for k, v in sorted(out.items(), key=lambda x: -len(x[1]))]


def _inputs(trades: list[Trade], metric: str) -> dict[str, int]:
    return dict(Counter((t.metrics.get(metric) or {}).get("inputs", "none") for t in trades))


def has(metric: str, f: Filters) -> Why:
    """Eligibility for any figure built on one per-trade metric."""
    def check(t: Trade) -> str | None:
        m = t.metrics.get(metric)
        if m is None:
            return "not calculated"
        if m["value"] is None:
            return m["reason"] or "not documented"
        if not f.approximate and m["detail"].get("approximate"):
            return "the price is only approximate (switch on approximate prices to include it)"
        return None
    return check


def _both(*checks: Why) -> Why:
    return lambda t: next((r for c in checks if (r := c(t)) is not None), None)


def _is(outcome: str) -> Why:
    return lambda t: None if t.row["outcome"] == outcome else "not a closed trade with a known outcome" if not t.decided else f"not a {outcome}"


def _decided(t: Trade) -> str | None:
    if t.decided:
        return None
    return "the outcome is unknown" if t.row["state"] == "closed" else "not known to be closed"


def stats(trades: list[Trade], f: Filters | None = None) -> dict[str, dict]:
    f = f or Filters()
    out: dict[str, Stat] = {}

    def add(key: str, label: str, unit: str, definition: str, why_not: Why, compute: Callable[[list[Trade]], float | None], *, metric: str | None = None,
            note: str | None = None, pool: list[Trade] | None = None, empty: str | None = None) -> Stat:
        ok, excluded = _sort(trades if pool is None else pool, why_not)
        value = compute(ok) if ok else None
        s = Stat(key, label, unit, definition, value, len(ok), [t.id for t in ok], excluded, _inputs(ok, metric) if metric else {}, note or (empty if not ok else None))
        out[key] = s
        return s

    decided = [t for t in trades if t.decided]
    closed_first = [t for t in trades if t.row["state"] == "closed"]
    wins = lambda ts: sum(t.row["outcome"] == "win" for t in ts)          # noqa: E731

    s = add("win_rate", "Win rate", "percent", "Winning trades divided by all closed trades with a known outcome. Breakeven trades are in the total.", _decided, lambda ts: wins(ts) / len(ts) * 100)
    s.parts = dict(Counter(t.row["outcome"] for t in decided))
    add("win_rate_without_breakeven", "Win rate without breakevens", "percent", "Winning trades divided by winning plus losing trades. An alternative view; the main figure includes breakevens.",
        _both(_decided, lambda t: "breakeven" if t.row["outcome"] == "breakeven" else None), lambda ts: wins(ts) / len(ts) * 100)

    for unit, metric, short in (("percent", "return_pct", "pct"), ("R", "r_multiple", "r"), ("usd", "pnl_gross_usd", "usd")):
        ok = has(metric, f)
        values = lambda ts, m=metric: [t.value(m) for t in ts]            # noqa: E731
        word = {"percent": "return", "R": "R result", "usd": "dollar result"}[unit]
        what = {"percent": "The return is the price change on the entry price, unweighted by position size.", "R": "R is the result divided by the original entry-to-stop risk.",
                "usd": "Dollar results need the number of shares he bought, or a total he states. A gain per share, such as \"$265 in gains\", is no sum of money."}[unit]
        w = add(f"average_win_{short}", f"Average winner ({unit})", unit, f"Mean {word} of winning trades. {what}", _both(_is("win"), ok), lambda ts, v=values: mean(v(ts)), metric=metric, pool=decided)
        los = add(f"average_loss_{short}", f"Average loser ({unit})", unit, f"Mean {word} of losing trades, shown with its minus sign. {what}", _both(_is("loss"), ok), lambda ts, v=values: mean(v(ts)), metric=metric, pool=decided)
        ratio = w.value / abs(los.value) if w.value is not None and los.value else None
        out[f"payoff_{short}"] = Stat(f"payoff_{short}", f"Payoff ratio ({unit})", "ratio", f"Average winner divided by the size of the average loser, both in {unit}. This is what happened, not a planned reward-to-risk.",
                                      ratio, w.n + los.n, w.eligible + los.eligible, [], {}, None if ratio is not None else "Needs at least one measured winner and one measured loser.")
        pool_check = _both(_decided, ok)
        add(f"median_{short}", f"Median result ({unit})", unit, f"The middle {word} of all closed, measured trades.", pool_check, lambda ts, v=values: median(v(ts)), metric=metric, pool=closed_first)
        add(f"expectancy_{short}", f"Expectancy ({unit})", unit, f"Mean signed {word} over all closed, measured trades, breakevens included.", pool_check, lambda ts, v=values: mean(v(ts)), metric=metric, pool=closed_first,
            note="Average result per documented trade. Not a forecast and not an account return.")
        eligible, excluded = _sort(closed_first, pool_check)
        gains, losses = sum(v for v in values(eligible) if v > 0), abs(sum(v for v in values(eligible) if v < 0))
        out[f"profit_factor_{short}"] = Stat(
            f"profit_factor_{short}", f"Profit factor ({unit})", "ratio", f"Sum of positive {word}s divided by the size of the sum of negative ones." + ("" if unit == "usd" else f" Built on unweighted {unit} results, so it is not a cash profit factor."),
            gains / losses if losses > 0 else None, len(eligible), [t.id for t in eligible], excluded, _inputs(eligible, metric),
            None if losses > 0 else "No measured losing trades, so there is nothing to divide by." if eligible else "No measured trades.", parts={"gains": gains, "losses": losses})
        for key, label, pick in (("largest_win", "Largest winner", max), ("largest_loss", "Largest loser", min)):
            side = [t for t in eligible if (t.value(metric) > 0) == (key == "largest_win") and t.value(metric) != 0]
            best = pick(side, key=lambda t, m=metric: t.value(m)) if side else None
            out[f"{key}_{short}"] = Stat(f"{key}_{short}", f"{label} ({unit})", unit, f"The {'highest' if key == 'largest_win' else 'lowest'} {word} among closed, measured trades.", best.value(metric) if best else None, len(eligible),
                                         [best.id] if best else [], [], _inputs([best], metric) if best else {}, None if best else "None measured.", best.id if best else None)

    ok_days = _both(_decided, has("holding_days", f))
    add("average_holding", "Average holding period", "calendar days", "Mean number of calendar days from entry to final exit, for trades with both dates known to the day.", ok_days, lambda ts: mean(t.value("holding_days") for t in ts), pool=closed_first)
    add("median_holding", "Median holding period", "calendar days", "The middle holding period in calendar days.", ok_days, lambda ts: median(t.value("holding_days") for t in ts), pool=closed_first)
    add("average_planned_rr", "Average planned reward-to-risk", "ratio", "Mean of target distance divided by stop distance, for trades with both stated in advance. A plan, not a result.", has("planned_rr", f), lambda ts: mean(t.value("planned_rr") for t in ts), metric="planned_rr")
    add("average_initial_risk", "Average initial stop distance", "percent", "Mean distance from entry to first stop, in percent of the entry price.", has("initial_risk_pct", f), lambda ts: mean(t.value("initial_risk_pct") for t in ts), metric="initial_risk_pct")
    return {k: v.as_dict() for k, v in out.items()}


# ───────────────────────────── counts, shares, sequences ─────────────────────────────

def _ideas(conn: sqlite3.Connection, f: Filters) -> dict[str, int]:
    """Reports that name a stock without saying he traded it. They follow the filters an idea can have: when it was
    published, its stock and its topics. An idea has no result, holding time or market label to filter by."""
    where, args = "", []
    for column, value in (("r.published_on >= ?", f.start), ("r.published_on <= ?", f.end), ("t.company_id = ?", f.company), ("t.company_id IN (SELECT company_id FROM company_alias WHERE kind='symbol' AND alias=?)", f.symbol and f.symbol.upper()),
                          *(("r.id IN (SELECT record_id FROM record_term WHERE term_id=?)", term) for term in (f.setup, f.sector, f.industry))):
        if value:
            where += f" AND {column}"
            args.append(value)
    return {r["classification"]: r["n"] for r in conn.execute(f"SELECT t.classification, COUNT(*) n FROM trade_report t JOIN record r ON r.id=t.record_id WHERE r.status='active' AND t.classification NOT IN ('executed','retrospective'){where} GROUP BY 1", args)}


def counts(conn: sqlite3.Connection, trades: list[Trade], f: Filters | None = None) -> dict:
    state, outcome = Counter(t.row["state"] for t in trades), Counter(t.row["outcome"] for t in trades)
    ideas = _ideas(conn, f or Filters())
    return {
        "episodes": len(trades), "closed": state["closed"], "open": state["open_at_last_evidence"], "partially_exited": state["partially_exited"], "state_unknown": state["unknown"],
        "outcome_known": sum(outcome[k] for k in ("win", "loss", "breakeven")), "outcome_unknown": outcome["unknown"], "wins": outcome["win"], "losses": outcome["loss"], "breakevens": outcome["breakeven"],
        "incomplete": sum(t.row["quality"] == "thin" for t in trades), "with_open_questions": sum(bool(loads(t.row["issues"], [])) for t in trades),
        "ambiguous_reports": ideas.pop("ambiguous", 0), "ideas": ideas,
    }


def reached(trades: list[Trade], f: Filters | None = None) -> list[dict]:
    """How many trades got to 2R, 3R … as a closed result, and separately at their best point while open."""
    f = f or Filters()
    out = []
    for metric, label, check in (("r_multiple", "Closed at", _both(_decided, has("r_multiple", f))), ("mfe_r", "Touched while open", has("mfe_r", f))):
        ok, excluded = _sort(trades, check)
        out.append({"metric": metric, "label": label, "n": len(ok), "excluded": excluded,
                    "levels": [{"level": lv, "count": len(hit := [t.id for t in ok if t.value(metric) >= lv - 1e-9]), "percent": len(hit) / len(ok) * 100 if ok else None, "ids": hit} for lv in R_LEVELS]})
    return out


def streaks(trades: list[Trade]) -> dict:
    """Longest observed runs, in order of exit date. Missing trades could break any of them."""
    ok, excluded = _sort(trades, _both(_decided, lambda t: None if t.row["exit_precision"] == "day" else "the exit date is not known to the day"))
    ok.sort(key=lambda t: (t.row["exit_date"], t.row["entry_date"] or "", t.id))
    best = {"win": [], "loss": []}
    run: list[Trade] = []
    for t in ok:
        run = [*run, t] if run and run[-1].row["outcome"] == t.row["outcome"] else [t]
        o = t.row["outcome"]
        if o in best and len(run) > len(best[o]):
            best[o] = run
    days = [t.row["exit_date"] for t in ok]
    return {"n": len(ok), "excluded": excluded, "same_day_ties": len(days) - len(set(days)), "wins": {"length": len(best["win"]), "ids": [t.id for t in best["win"]]}, "losses": {"length": len(best["loss"]), "ids": [t.id for t in best["loss"]]},
            "note": "Observed sequence. Trades that were not published, or whose dates are unknown, could have interrupted it."}


def behaviour(trades: list[Trade]) -> list[dict]:
    """How often he is documented doing something, always with the number of trades it is measured against."""
    closed = [t for t in trades if t.decided]
    losers, winners = [t for t in closed if t.row["outcome"] == "loss"], [t for t in closed if t.row["outcome"] == "win"]
    rows = [
        ("Sold part of the position before the final exit", trades, lambda t: (t.value("partials_known") or 0) > 0, "all documented trades"),
        ("Added to the position", trades, lambda t: (t.value("adds_known") or 0) > 0, "all documented trades"),
        ("Stated an initial stop", trades, lambda t: t.value("initial_risk_pct") is not None or "no initial stop" not in ((t.metrics.get("initial_risk_pct") or {}).get("reason") or ""), "all documented trades"),
        ("Closed at a loss", closed, lambda t: t.row["outcome"] == "loss", "closed trades with a known outcome"),
        ("Stopped out", closed, lambda t: t.value("stop_executed") == 1, "closed trades with a known outcome"),
        ("Loss kept to 1R or less", [t for t in losers if t.value("r_multiple") is not None], lambda t: t.value("r_multiple") >= -1.0001, "losing trades with a known R"),
        ("Closed at a profit", closed, lambda t: t.row["outcome"] == "win", "closed trades with a known outcome"),
        ("Winner that was partly sold on the way", winners, lambda t: (t.value("partials_known") or 0) > 0, "winning trades"),
    ]
    out = []
    for label, pool, test, against in rows:
        hit = [t.id for t in pool if test(t)]
        out.append({"label": label, "count": len(hit), "n": len(pool), "against": against, "percent": len(hit) / len(pool) * 100 if pool else None, "ids": hit})
    return out


def concentration(trades: list[Trade], metric: str = "return_pct", f: Filters | None = None) -> dict:
    """How much of the gains came from the few biggest winners."""
    ok, excluded = _sort(trades, _both(_decided, has(metric, f or Filters())))
    ranked = sorted((t for t in ok if t.value(metric) > 0), key=lambda t: -t.value(metric))
    gains, net = sum(t.value(metric) for t in ranked), sum(t.value(metric) for t in ok)
    tops = []
    for label, k in (("Largest winner", 1), ("Three largest", 3), ("Five largest", 5), ("Top tenth of winners", max(1, round(len(ranked) / 10)))):
        if ranked and k <= len(ranked):
            part = sum(t.value(metric) for t in ranked[:k])
            tops.append({"label": label, "trades": k, "sum": part, "share_of_gains": part / gains * 100, "share_of_net": part / net * 100 if net > 0 else None, "ids": [t.id for t in ranked[:k]]})
    return {"metric": metric, "n": len(ok), "winners": len(ranked), "excluded": excluded, "gains": gains, "net": net, "tops": tops,
            "curve": [{"id": t.id, "symbol": t.row["symbol"], "value": t.value(metric), "running": sum(x.value(metric) for x in ranked[:i + 1]) / gains * 100} for i, t in enumerate(ranked)],
            "note": "Results are added up unweighted. The share of the net total is only shown when that total is clearly positive." if ranked else "No measured winners."}


def histogram(trades: list[Trade], metric: str, edges: list[float], f: Filters | None = None, *, closed_only: bool = True) -> dict:
    ok, excluded = _sort(trades, _both(_decided, has(metric, f or Filters())) if closed_only else has(metric, f or Filters()))
    bins = [{"from": a, "to": b, "ids": []} for a, b in zip([None, *edges], [*edges, None], strict=True)]
    for t in ok:
        bins[sum(t.value(metric) >= e for e in edges)]["ids"].append(t.id)
    return {"metric": metric, "n": len(ok), "excluded": excluded, "bins": [{**b, "count": len(b["ids"])} for b in bins]}


def holding_distribution(trades: list[Trade], f: Filters | None = None) -> dict:
    ok, excluded = _sort(trades, _both(_decided, has("holding_days", f or Filters())))
    held = [(name, [t for t in ok if a <= t.value("holding_days") <= b]) for name, a, b in HOLDING_BUCKETS]
    return {"n": len(ok), "excluded": excluded, "bins": [{"label": name, "ids": [t.id for t in ts], "count": len(ts), "outcomes": dict(Counter(t.row["outcome"] for t in ts))} for name, ts in held]}


def running_total(trades: list[Trade], metric: str, f: Filters | None = None) -> dict:
    ok, excluded = _sort(trades, _both(_decided, has(metric, f or Filters()), lambda t: None if t.row["exit_precision"] == "day" else "the exit date is not known to the day"))
    ok.sort(key=lambda t: (t.row["exit_date"], t.id))
    total, points = 0.0, []
    for t in ok:
        total += t.value(metric)
        points.append({"date": t.row["exit_date"], "id": t.id, "symbol": t.row["symbol"], "value": t.value(metric), "total": total})
    return {"metric": metric, "n": len(ok), "excluded": excluded, "points": points,
            "note": f"Adds up the {'R' if metric == 'r_multiple' else 'percent'} result of each measured trade in the order it was closed. It is not an account curve: position sizes, overlapping trades and unpublished trades are unknown."}


# ───────────────────────────── groups ─────────────────────────────

GROUPS = {"year": False, "sector": True, "industry": True, "setup": True, "regime": True, "holding": False, "direction": False, "quality": False, "source": False}


def breakdown(trades: list[Trade], by: str, f: Filters | None = None) -> dict:
    """One row per group. Labels such as setups can overlap; the totals row always counts every trade once."""
    f = f or Filters()
    if by not in GROUPS:
        raise ValueError(f"cannot group by {by}")
    groups: dict[tuple[str, str], list[Trade]] = defaultdict(list)
    for t in trades:
        if by == "year":
            d = t.date(f.date_basis)
            keys = [(d[:4], d[:4])] if d else []
        elif by == "holding":
            b = bucket(t.value("holding_days"))
            keys = [(b, b)] if b else []
        elif by == "source":
            keys = [((t.metrics.get("return_pct") or {}).get("inputs", "none"),) * 2]
        elif by in ("direction", "quality"):
            keys = [(t.row[by], t.row[by])]
        else:
            keys = [(x["id"], x["name"]) for x in {x["id"]: x for x in t.terms.get(by, [])}.values()]
        for k in keys or [("none", "Not stated")]:
            groups[k].append(t)
    order = {name: i for i, (name, _, _) in enumerate(HOLDING_BUCKETS)}

    def rank(item):
        (key, _), ts = item
        return (key == "none", key if by == "year" else order.get(key, 99) if by == "holding" else 0, -len(ts), key)

    rows = [_group_row(key, name, ts, f) for (key, name), ts in sorted(groups.items(), key=rank)]
    overlapping = GROUPS[by] and sum(r["trades"] for r in rows) > len(trades)
    return {"by": by, "rows": rows, "total": _group_row("all", "All trades, each counted once", trades, f), "overlapping": overlapping,
            "note": ("A trade can carry more than one label, so it can appear in several rows. The total counts it once." if overlapping else None),
            "date_basis": f.date_basis if by == "year" else None}


def _group_row(key: str, name: str, ts: list[Trade], f: Filters) -> dict:
    decided = [t for t in ts if t.decided]
    pct, _ = _sort(decided, has("return_pct", f))
    r, _ = _sort(decided, has("r_multiple", f))
    c = Counter(t.row["outcome"] for t in decided)
    v, rv = [t.value("return_pct") for t in pct], [t.value("r_multiple") for t in r]
    return {"key": key, "name": name, "trades": len(ts), "decided": len(decided), "wins": c["win"], "losses": c["loss"], "breakevens": c["breakeven"], "undecided": len(ts) - len(decided),
            "win_rate": c["win"] / len(decided) * 100 if decided else None, "with_return": len(pct), "average_return": mean(v) if v else None, "median_return": median(v) if v else None,
            "with_r": len(r), "average_r": mean(rv) if rv else None, "ids": [t.id for t in ts]}


def report(conn: sqlite3.Connection, raw: dict[str, Any]) -> dict:
    """Everything the performance page shows, from one cohort, so every number on the page reconciles."""
    f = Filters.parse(raw)
    trades = load(conn, f)
    return {
        "filters": f.active(), "date_basis": f.date_basis, "bias": BIAS, "counts": counts(conn, trades, f), "stats": stats(trades, f), "reached": reached(trades, f), "streaks": streaks(trades), "behaviour": behaviour(trades),
        "concentration": {m: concentration(trades, m, f) for m in ("return_pct", "r_multiple")},
        "returns": histogram(trades, "return_pct", [-20, -10, -5, 0, 5, 10, 20, 50, 100], f), "r_results": histogram(trades, "r_multiple", [-2, -1, 0, 1, 2, 3, 5, 10], f),
        "holding": holding_distribution(trades, f), "running": {m: running_total(trades, m, f) for m in ("r_multiple", "return_pct")},
        "groups": {by: breakdown(trades, by, f) for by in ("year", "sector", "industry", "setup", "regime", "holding")},
        "claims": db.rows(conn, "SELECT r.id, r.headline, r.published_on, r.issue_id, n.statement, n.speaker, n.detail FROM note n JOIN record r ON r.id=n.record_id WHERE r.status='active' AND n.domain='aggregate_claim' ORDER BY r.published_on"),
    }
