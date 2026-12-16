"""What the AI may hand back, as strict schemas.

Every figure is a string holding the exact characters printed in the newsletter. Code turns those strings into
numbers afterwards and rejects any figure that is not in the cited text. "Unknown" is always an explicit value or an
empty string; nothing is optional, so a gap can never be mistaken for a zero.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

Confidence = Literal["high", "medium", "low"]
Stance = Literal["bullish", "bearish", "neutral", "mixed", "unknown"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Strict):
    passage: str
    quote: str


class Label(Strict):
    name: str
    his_term: bool


class TradeEvent(Strict):
    type: Literal["planned_entry", "entry", "add", "partial_exit", "exit", "initial_stop", "stop_move", "stop_hit", "target", "target_hit", "reentry", "hold", "order_cancelled", "commentary"]
    executed: Literal["yes", "no", "unknown"]
    date_text: str
    price_text: str
    price_kind: Literal["fill", "trigger", "pivot", "limit", "stop", "target", "quote", "unknown"]
    quantity_text: str
    rationale: str
    passage: str
    quote: str


class TradeReason(Strict):
    question: Literal["interest", "evidence", "fundamentals", "market_context", "sector_context", "entry", "stop", "size", "confirmation", "warning", "hold", "add", "reduce", "stop_change", "exit", "went_right", "went_wrong", "his_lesson", "learner_lesson"]
    answer: str
    basis: Literal["reported", "paraphrase", "interpretation"]
    passage: str
    quote: str


class TradeReport(Strict):
    headline: str
    symbol: str
    company: str
    exchange: str
    direction: Literal["long", "short", "unknown"]
    classification: Literal["executed", "retrospective", "watchlist", "hypothetical", "planned", "recommendation", "ambiguous", "other"]
    state: Literal["open", "closed", "partial", "unknown"]
    outcome: Literal["win", "loss", "breakeven", "unknown"]
    return_text: str
    profit_text: str
    fees_text: str
    capital_text: str
    risk_text: str
    setups: list[Label]
    sector: str
    industry: str
    themes: list[str]
    ambiguity: str
    confidence: Confidence
    evidence: list[Evidence]
    events: list[TradeEvent]
    reasons: list[TradeReason]
    account: Literal["model portfolio", "himself", "chat room", "readers", "unknown"] = "unknown"


class Mention(Strict):
    headline: str
    symbol: str
    company: str
    exchange: str
    kind: Literal["chart_comment", "leadership", "upside_view", "warning", "news", "performance", "market_example", "other"]
    stance: Stance
    statement: str
    level_text: str
    upside_text: str
    setups: list[Label]
    sector: str
    themes: list[str]
    confidence: Confidence
    evidence: list[Evidence]


class TradesPass(Strict):
    reports: list[TradeReport]
    mentions: list[Mention]


class MarketNote(Strict):
    headline: str
    tense: Literal["contemporaneous", "retrospective", "forecast"]
    period_text: str
    stance: Stance
    what: str
    assessment: str
    indicators: list[str]
    indexes: list[str]
    price_volume: str
    posture: Literal["aggressive", "defensive", "mostly_cash", "all_cash", "normal", "unknown"]
    exposure_text: str
    exposure_move: Literal["increase", "decrease", "unchanged", "unknown"]
    advises_cash: bool
    forecast: str
    trigger_text: str
    later: str
    regimes: list[Label]
    topics: list[Label]
    confidence: Confidence
    evidence: list[Evidence]


class SectorNote(Strict):
    headline: str
    kind: Literal["leadership", "rotation", "strength", "weakness", "emerging_theme", "other"]
    stance: Stance
    statement: str
    sectors: list[str]
    themes: list[str]
    symbols: list[str]
    tense: Literal["contemporaneous", "retrospective", "general"]
    confidence: Confidence
    evidence: list[Evidence]


class Claim(Strict):
    headline: str
    statement: str
    figures_text: str
    period_text: str
    speaker: Literal["dan", "other", "unknown"]
    speaker_name: str
    confidence: Confidence
    evidence: list[Evidence]


class MarketPass(Strict):
    market_notes: list[MarketNote]
    sector_notes: list[SectorNote]
    performance_claims: list[Claim]


class Note(Strict):
    headline: str
    domain: Literal["methodology", "decision", "psychology", "cash", "lesson", "other"]
    kind: Literal["definition", "criteria", "trigger", "stop", "sizing", "management", "failure_sign", "exception", "tip", "rule", "warning", "lesson", "opinion", "rant", "reflection", "experience", "advice", "action", "reentry", "rationale", "quotation", "observation"]
    statement: str
    speaker: Literal["dan", "other", "unknown"]
    speaker_name: str
    tense: Literal["contemporaneous", "retrospective", "general"]
    context: str
    qualifiers: str
    exceptions: str
    topics: list[Label]
    lesson_categories: list[str]
    symbols: list[str]
    situation: str
    inputs: list[str]
    alternatives: str
    rationale: str
    action: str
    invalidation: str
    consequence: str
    signals: list[str]
    exposure_text: str
    personal_experience: bool
    admits_mistake: bool
    importance: Literal["core", "useful", "minor"]
    importance_reason: str
    confidence: Confidence
    evidence: list[Evidence]


class NotesPass(Strict):
    notes: list[Note]


class ChartNote(Strict):
    text: str
    meaning: str


class ChartReading(Strict):
    chart: str
    is_price_chart: bool
    symbol: str
    company: str
    timeframe: str
    printed_labels: str
    markings: list[ChartNote]
    patterns: list[Label]
    description: str
    shows_outcome: Literal["yes", "no", "unsure"]
    confidence: Confidence


class ChartsPass(Strict):
    charts: list[ChartReading]


class LeftoverPassage(Strict):
    passage: str
    verdict: Literal["record", "routine"]
    headline: str
    statement: str
    topic: str
    speaker: Literal["dan", "other", "unknown"]
    quote: str


class LeftoverPass(Strict):
    passages: list[LeftoverPassage]


PASSES: dict[str, type[Strict]] = {"trades": TradesPass, "market": MarketPass, "notes": NotesPass, "charts": ChartsPass, "leftover": LeftoverPass}


def json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Plain JSON schema without references, titles or unions, which every provider accepts."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in node.items() if not (k == "title" and isinstance(v, str))}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(raw)
