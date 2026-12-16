import type { Outcome, Precision } from './types';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

/** Never shows more precision than the archive has. */
export function day(iso: string | null | undefined, precision: Precision = 'day', long = false): string {
  if (!iso) return 'Undated';
  const [y, m, d] = iso.split('-');
  if (precision === 'year') return y;
  const month = (long ? LONG : MONTHS)[Number(m) - 1];
  if (precision === 'month') return `${month} ${y}`;
  return `${precision === 'approximate' ? 'about ' : ''}${Number(d)} ${month} ${y}`;
}
export const monthName = (ym: string) => `${MONTHS[Number(ym.slice(5, 7)) - 1]} ${ym.slice(0, 4)}`;
export const weekday = (iso: string) => ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'][new Date(`${iso}T12:00:00Z`).getUTCDay()];

const minus = (s: string) => s.replace('-', '−');
export const num = (v: number | null | undefined, digits = 0) => (v == null ? '–' : minus(v.toLocaleString('en-US', { maximumFractionDigits: digits, minimumFractionDigits: digits })));
export const pct = (v: number | null | undefined, { signed = false, digits = 1 } = {}) => (v == null ? '–' : `${signed && v > 0 ? '+' : ''}${num(v, Math.abs(v) >= 100 ? 0 : digits)}%`);
export const rr = (v: number | null | undefined, signed = true) => (v == null ? '–' : `${signed && v > 0 ? '+' : ''}${num(v, Math.abs(v) >= 10 ? 1 : 2)}R`);
export const usd = (v: number | null | undefined) => (v == null ? '–' : `${v < 0 ? '−' : ''}$${Math.abs(v).toLocaleString('en-US', { maximumFractionDigits: 0 })}`);
export const price = (v: number) => v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: v < 1 ? 4 : 2 });

/** A value with its unit, the way it is written everywhere on the site. */
export function unit(v: number | null | undefined, u: string, signed = false): string {
  if (v == null) return '–';
  if (u === 'percent') return pct(v, { signed });
  if (u === 'R') return rr(v, signed);
  if (u === 'usd') return usd(v);
  if (u === 'ratio') return num(v, 2);
  if (u === 'price') return price(v);
  if (u.endsWith('days') || u === 'sessions') return `${num(v, v % 1 ? 1 : 0)} ${u === 'calendar days' ? (v === 1 ? 'day' : 'days') : u}`;
  return num(v, v % 1 ? 1 : 0);
}

export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`;
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const words = (s: string) => s.replace(/_/g, ' ');

export const OUTCOME: Record<Outcome, string> = { win: 'Win', loss: 'Loss', breakeven: 'Breakeven', unknown: 'Unknown' };
export const STATE: Record<string, string> = { closed: 'Closed', open_at_last_evidence: 'Open when last mentioned', partially_exited: 'Partly sold', unknown: 'Unknown' };
/** Whose position it was. The model portfolio was published in the letters; it is not his own account. */
export const ACCOUNT: Record<string, string> = { 'model portfolio': 'Model portfolio', himself: 'His own position', 'chat room': 'With his chat room', readers: 'Advice to readers', unknown: 'Not said whose' };
export const CLASSES: Record<string, string> = { executed: 'Trade', retrospective: 'Trade told later', watchlist: 'Watch list', hypothetical: 'Example', planned: 'Plan', recommendation: 'Advice', ambiguous: 'Unclear', unnamed: 'No stock named', other: 'Other' };
export const QUALITY: Record<string, string> = { full: 'Well documented', usable: 'Partly documented', thin: 'Barely documented' };
export const EVENT: Record<string, string> = { planned_entry: 'Buy point', entry: 'Bought', add: 'Added', partial_exit: 'Sold part', exit: 'Sold', initial_stop: 'First stop', stop_move: 'Moved the stop', stop_hit: 'Stopped out', target: 'Target', target_hit: 'Target reached', reentry: 'Bought again', hold: 'Held', order_cancelled: 'Order cancelled', commentary: 'Comment' };
/** Short positions read the other way round. */
export const eventName = (type: string, direction: string) => (direction === 'short' ? { entry: 'Sold short', add: 'Added to the short', partial_exit: 'Covered part', exit: 'Covered', reentry: 'Shorted again' }[type] ?? EVENT[type] : EVENT[type]) ?? cap(words(type));
export const KINDS: Record<string, string> = { setup: 'Setup', method: 'Method', indicator: 'Indicator', regime: 'Market', market_topic: 'Market topic', psychology: 'Psychology', cash: 'Cash', lesson: 'Lesson', decision: 'Decision', sector: 'Sector', industry: 'Industry', theme: 'Theme' };
export const INPUTS: Record<string, string> = { disclosed: 'stated by him', derived: 'calculated from his prices', reconstructed: 'rebuilt from price history', mixed: 'calculated from several kinds of source', none: 'no source' };

export function topicPath(t: { id: string; kind: string }) {
  const area = { psychology: 'mind', cash: 'cash', regime: 'market', market_topic: 'market', lesson: 'lessons', sector: 'sectors', industry: 'sectors', theme: 'sectors' }[t.kind] ?? 'method';
  return `/${area}/topic/${t.id}`;
}

/** Plain names for the statistics. The formal definition opens with the number. */
export const STAT: Record<string, string> = {
  win_rate: 'Win rate', win_rate_without_breakeven: 'Win rate without breakevens', average_win_pct: 'Average winner', average_loss_pct: 'Average loser', payoff_pct: 'Average winner against average loser', median_pct: 'Middle result', expectancy_pct: 'Average result per trade', profit_factor_pct: 'Gains against losses', largest_win_pct: 'Largest winner', largest_loss_pct: 'Largest loser',
  average_win_r: 'Average winner in R', average_loss_r: 'Average loser in R', payoff_r: 'Average winner against average loser', median_r: 'Middle result in R', expectancy_r: 'Average result in R', profit_factor_r: 'Gains against losses', largest_win_r: 'Largest winner in R', largest_loss_r: 'Largest loser in R',
  average_win_usd: 'Average winner', average_loss_usd: 'Average loser', payoff_usd: 'Average winner against average loser', median_usd: 'Middle result', expectancy_usd: 'Average result per trade', profit_factor_usd: 'Gains against losses', largest_win_usd: 'Largest winner', largest_loss_usd: 'Largest loser',
  average_holding: 'Average days held', median_holding: 'Middle number of days held', average_initial_risk: 'Average distance to the first stop', average_planned_rr: 'Average planned reward-to-risk',
};
/** True when a summary says nothing the quotation below it does not already say. */
export const sameWords = (a?: string | null, b?: string | null) => { const bare = (x?: string | null) => (x ?? '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim(); return !!b && bare(a) === bare(b); };
