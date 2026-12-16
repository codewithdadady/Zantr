import { useState } from 'react';
import { useApp } from '../lib/app';
import { day } from '../lib/format';
import { Go } from '../lib/period';
import type { Cite } from '../lib/types';
import { Quote, STANCE } from './ui';

export type Sources = Record<string, Cite>;
export interface Block { kind: string; text: string; cites: string[] }
export interface Phase { from: string; to: string; market: string; stand: string; cash: string; text: string; cites: string[] }
export interface YearLine { year: string; headline: string; by: string; phases: Pick<Phase, 'from' | 'to' | 'market' | 'stand'>[] }
export interface CaseLine { id: string; title: string; kind: string; decision: string; episode: string | null }
export interface Piece { text: string; cites: string[] }
export interface Short { answers: { part: string; pieces: Piece[] }[]; sources: Sources; by: string }
export const STAND: Record<string, string> = { aggressive: 'Heavily invested', normal: 'Invested', defensive: 'Careful', mostly_cash: 'Mostly cash', all_cash: 'All in cash', unknown: 'Not stated' };
export const SAID: Record<string, string> = { finding: 'In the letters', quote: 'In his words', pattern: 'Pattern over several letters', inference: 'Our conclusion', disagreement: 'He contradicts himself', gap: 'Left open' };
export const CASE: Record<string, string> = { winner: 'Worked', loser: 'Failed', cash: 'Stayed out', mistake: 'A mistake he admits' };
export const slug = (s: string) => s.toLowerCase().replace(/[^a-z]+/g, '-');
export const brief = (iso: string | null) => (iso ? day(iso).replace(/,? \d{4}$/, '') : '');

/** The letters a statement rests on. Several places in one letter share its date. */
export function From({ cites, sources, years }: { cites: string[]; sources: Sources; years?: boolean }) {
  const { openCite } = useApp();
  const byDay: [string, Cite[]][] = [];
  for (const c of cites) { const s = sources[c]; if (!s) continue; const d = s.date ?? ''; const there = byDay.find(([k]) => k === d); if (there) there[1].push(s); else byDay.push([d, [s]]); }
  return <span className="from">{byDay.map(([d, list]) => <span key={d}>{list.map((s, n) => <button type="button" key={s.id} className="cite" onClick={() => openCite(s)} title={s.quote.length > 180 ? `${s.quote.slice(0, 180)}…` : s.quote} aria-label={`Source: letter of ${day(d)}${n ? `, place ${n + 1}` : ''}`}>{n ? n + 1 : years ? day(d) : brief(d)}</button>)}</span>)}</span>;
}

export const Say = ({ b, sources, years }: { b: Block; sources: Sources; years?: boolean }) => (
  <div className={`block ${b.kind}`}>{b.kind === 'quote' ? <Quote text={b.text} size="m" chip={false} /> : <p>{b.text}</p>}<From cites={b.cites} sources={sources} years={years} /></div>
);

/** A year as a band: how he saw the market, stretch by stretch. */
export function PhaseBand({ phases, year }: { phases: YearLine['phases']; year: string }) {
  const at = (iso: string) => (Date.parse(iso) - Date.parse(`${year}-01-01`)) / 864e5;
  return <div className="phase-band" role="img" aria-label={phases.map((p) => `${brief(p.from)} to ${brief(p.to)}: ${STANCE[p.market] ?? 'Sideways'}, ${STAND[p.stand].toLowerCase()}`).join('; ')}>{phases.map((p) => <i key={p.from} className={`${p.market} ${p.stand}`} style={{ flexGrow: Math.max(4, at(p.to) - at(p.from) + 1) }} title={`${brief(p.from)} to ${brief(p.to)}: ${STANCE[p.market] ?? 'Sideways'}, ${STAND[p.stand].toLowerCase()}`} />)}</div>;
}

/** Every year as a column, January at the top: how he saw the market and when he stood aside. */
export function YearsAtAGlance({ years }: { years: YearLine[] }) {
  const [on, setOn] = useState<YearLine | null>(null);
  const days = (p: YearLine['phases'][number]) => (Date.parse(p.to) - Date.parse(p.from)) / 864e5 + 1;
  return (
    <div className="glance" onMouseLeave={() => setOn(null)}>
      <ol>{years.map((y) => <li key={y.year}><Go to={`/study/${y.year}`} aria-label={`${y.year}: ${y.headline}`} onMouseEnter={() => setOn(y)} onFocus={() => setOn(y)} onBlur={() => setOn(null)}><span aria-hidden>{y.phases.map((p) => <i key={p.from} className={`${p.market} ${p.stand}`} style={{ height: `${(days(p) / 366) * 100}%` }} />)}</span><small>{y.year.slice(2)}</small></Go></li>)}</ol>
      <p className="glance-say" aria-hidden>{on ? <><b>{on.year}</b>{on.headline}</> : 'Every column is a year, from January at the top to December at the bottom.'}</p>
      <div className="legend"><span><i className="sw glance-bull" />Bullish</span><span><i className="sw glance-bear" />Bearish</span><span><i className="sw glance-mid" />In between</span><span><i className="sw glance-cash" />Mostly or completely in cash</span></div>
    </div>
  );
}

const SEE: Record<string, [string, string]> = { 'What he did': ['/trades', 'His trades'], 'Why he did it': ['/decisions', 'His reasons'], 'How he did it': ['/method', 'His method'], 'When he did it': ['/evolution', 'Year by year'], 'What can be learned': ['/learn', 'Practice'] };
const ASKED: Record<string, string> = { 'What he did': 'What did he do?', 'Why he did it': 'Why did he do it?', 'How he did it': 'How did he do it?', 'When he did it': 'When did he do it?', 'What can be learned': 'What can I learn?' };

/** The five questions with a short answer each. Every answer opens its sources and leads to the long version. */
export function ShortAnswers({ short }: { short: Short }) {
  return <dl className="answers">{short.answers.map((a) => <div key={a.part}>
    <dt>{ASKED[a.part] ?? a.part}</dt>
    <dd><Text pieces={a.pieces} sources={short.sources} from={1} /><p className="row small"><Go to={`/study#${slug(a.part)}`}>Read the full answer</Go>{SEE[a.part] && <Go to={SEE[a.part][0]}>{SEE[a.part][1]}</Go>}</p></dd>
  </div>)}</dl>;
}

/** Running text with its sources as small numbers. */
export function Text({ pieces, sources, from, className }: { pieces: Piece[]; sources: Sources; from: number; className?: string }) {
  const { openCite } = useApp();
  let n = from - 1;
  return <p className={className}>{pieces.map((x, k) => <span key={k}>{x.text}{x.cites.map((c) => { const s = sources[c]; if (!s) return null; n += 1; return <button type="button" key={c} className="ref" onClick={() => openCite(s)} title={day(s.date)} aria-label={`Source: letter of ${day(s.date)}`}>{n}</button>; })}</span>)}</p>;
}
export const cited = (pieces: Piece[], sources: Sources) => pieces.reduce((n, p) => n + p.cites.filter((c) => sources[c]).length, 0);

export function YearList({ years }: { years: YearLine[] }) {
  return <ol className="portraits">{years.map((y) => <li key={y.year}><Go to={`/study/${y.year}`}><b>{y.year}</b><span>{y.headline}</span><PhaseBand phases={y.phases} year={y.year} /></Go></li>)}</ol>;
}

export function CaseList({ cases }: { cases: CaseLine[] }) {
  const [ends, setEnds] = useState(false);
  return <>
    <div className="filters"><button type="button" className="btn" aria-pressed={ends} onClick={() => setEnds(!ends)}>{ends ? 'Hide how they ended' : 'Show how they ended'}</button></div>
    <ol className="case-list">{cases.map((c, n) => <li key={c.id}><Go to={`/study/case/${c.id}`}><small>{n + 1}</small><b>{c.title}</b><span>{day(c.decision)}{ends && <em className={`case-kind ${c.kind}`}>{CASE[c.kind]}</em>}</span></Go></li>)}</ol>
  </>;
}

