/** Shapes the server sends. A value that is not documented is null, never zero. */
export type Precision = 'day' | 'month' | 'year' | 'approximate' | 'unknown';
export type Outcome = 'win' | 'loss' | 'breakeven' | 'unknown';

export interface Cite {
  id: string; record_id: string; field: string | null; quote: string; char_start: number | null; char_end: number | null;
  matched: 'exact' | 'normalised' | 'close' | 'chart'; role: string; passage_id: string | null; chart_id: string | null;
  page: number | null; printed: string | null; scanned: number | null; section: string | null;
  issue_id: string; date: string | null; date_precision: Precision; issue_title: string | null;
}
export interface TermRef { id: string; name: string; kind: string; basis?: string }
export interface StockRef { id: string; symbol: string; name: string | null }

/** One extracted record. Fields beyond the first block depend on its type. */
export interface Rec {
  id: string; type: 'note' | 'market_note' | 'mention' | 'trade_report' | 'trade_event'; headline: string; issue_id: string;
  evidence_type: string; confidence: number | null; verification: string; ambiguity: string | null; status: string; held_reason: string | null;
  date: string | null; date_precision: Precision; cites: Cite[]; topics: TermRef[]; stocks: StockRef[]; times?: number; also?: Also[];
  domain?: string; kind?: string; statement?: string; speaker?: string; speaker_name?: string | null; tense?: string; context?: string | null; qualifiers?: string | null; exceptions?: string | null;
  detail?: { importance?: string; importance_reason?: string; situation?: string; inputs?: string[]; alternatives?: string; rationale?: string; action?: string; invalidation?: string; consequence?: string; signals?: string[]; exposure_text?: string | null; personal_experience?: boolean; admits_mistake?: boolean; figures_text?: string; period_text?: string };
  stance?: string; what?: string; assessment?: string | null; indicators?: string[]; indexes?: string[]; price_volume?: string | null; posture?: string; exposure_text?: string | null; exposure_low?: number | null; exposure_high?: number | null;
  exposure_move?: string; advises_cash?: number; forecast?: string | null; trigger_text?: string | null; later?: string | null; period_text?: string | null;
  symbol_text?: string; level_text?: string | null; upside_text?: string | null; classification?: string; direction?: string; reported_state?: string; reported_outcome?: string; return_text?: string | null; company_id?: string | null;
}
export interface Also { date: string | null; issue_id: string; record_id: string; passage_id: string | null }

export interface Metric { value: number | null; low: number | null; high: number | null; inputs: string; reason: string | null; approximate?: boolean; unit?: string; detail?: Record<string, unknown> }
export interface Trade {
  id: string; symbol: string; company: string | null; company_id: string | null; direction: 'long' | 'short' | 'unknown'; classification: string; account: string; state: string; outcome: Outcome; outcome_basis: string;
  entry_date: string | null; entry_precision: Precision; exit_date: string | null; exit_precision: Precision; first_seen_on: string | null; last_seen_on: string | null; quality: 'full' | 'usable' | 'thin';
  gaps: string[]; return: Metric; r: Metric; holding_days: number | null; setups: TermRef[]; sectors: TermRef[]; market: TermRef[];
}
export interface Stat {
  key: string; label: string; unit: string; definition: string; value: number | null; n: number; eligible: string[]; excluded: { reason: string; n: number; ids: string[] }[];
  inputs: Record<string, number>; note: string | null; episode: string | null; parts: Record<string, number>; total: number;
}
export interface Counts { episodes: number; closed: number; open: number; partially_exited: number; state_unknown: number; outcome_known: number; outcome_unknown: number; wins: number; losses: number; breakevens: number; incomplete: number; with_open_questions: number; ambiguous_reports: number; ideas: Record<string, number> }
export interface Group { key: string; name: string; trades: number; decided: number; wins: number; losses: number; breakevens: number; undecided: number; win_rate: number | null; with_return: number; average_return: number | null; median_return: number | null; with_r: number; average_r: number | null; ids: string[] }
export interface Breakdown { by: string; rows: Group[]; total: Group; overlapping: boolean; note: string | null }

export interface Topic {
  id: string; kind: string; name: string; origin: string; issues: number; records: number; wording: number; trades: number; wins: number; losses: number;
  first: string | null; last: string | null; years: Record<string, number>; lead?: (Cite & { record_id: string }) | null;
}
export interface Principle {
  id: string; statement: string; basis: 'his_words' | 'synthesised'; made_by: string; topic_id: string | null; topic: string | null; issues: number; first: string | null; last: string | null; years: string[]; trades: number;
  relations: Record<string, number>; importance: string; importance_reason: string | null; support: number; repeats: number; lead: { id: string; quote: string; passage_id: string; issue_id: string; published_on: string | null } | null;
}
export interface Paged<T> { total: number; offset: number; limit: number; items: T[] }

export interface AppState {
  workspace: string; synthetic: boolean; version: string; months: Record<string, number>; first: string | null; last: string | null; gaps: { from: string; to: string; months: number }[];
  issues: number; undated: number; unread: number; unreadable: number; files: number; trades: number; records: number; due: number; review: Record<string, number>; password: boolean;
  run: null | { id: string; command: string; status: string; started_at: string; finished_at: string | null; started_here: string | null; progress: { stages: Record<string, StageInfo> } };
  ai: { provider: string; model: string; ready: boolean; reason: string | null; answering: { ready: boolean; reason: string | null }; sends_data: boolean };
  stages: { key: string; label: string }[]; first_readings: number; his_charts: boolean; shown_charts: number;
}
export interface StageInfo { status: string; started_at: string; finished_at?: string; counts: Record<string, number | string>; error?: string }
export interface Integration { key: string; name: string; ready: boolean; detail: string; provider?: string; model?: string | null; sends_data?: boolean; waiting_issues?: number }
