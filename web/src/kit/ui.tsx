/** The pieces every page is built from. */
import type { UseQueryResult } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import type { ApiError } from '../lib/api';
import { useApp } from '../lib/app';
import { day, INPUTS, OUTCOME, plural, sameWords, STAT, topicPath, unit as withUnit } from '../lib/format';
import { Go, usePeriod, useSetPeriod } from '../lib/period';
import type { AppState, Cite, Metric, Outcome, Rec, Stat } from '../lib/types';
import { still } from '../notion/kit';

/* ───────────────────────────── icons (Phosphor, 256 grid) ───────────────────────────── */
export const ICON = {
  arrow: 'M221.66,133.66l-72,72a8,8,0,0,1-11.32-11.32L196.69,136H40a8,8,0,0,1,0-16H196.69L138.34,61.66a8,8,0,0,1,11.32-11.32l72,72A8,8,0,0,1,221.66,133.66Z',
  back: 'M224,128a8,8,0,0,1-8,8H59.31l58.35,58.34a8,8,0,0,1-11.32,11.32l-72-72a8,8,0,0,1,0-11.32l72-72a8,8,0,0,1,11.32,11.32L59.31,120H216A8,8,0,0,1,224,128Z',
  close: 'M205.66,194.34a8,8,0,0,1-11.32,11.32L128,139.31,61.66,205.66a8,8,0,0,1-11.32-11.32L116.69,128,50.34,61.66A8,8,0,0,1,61.66,50.34L128,116.69l66.34-66.35a8,8,0,0,1,11.32,11.32L139.31,128Z',
  search: 'M229.66,218.34l-50.07-50.06a88.11,88.11,0,1,0-11.31,11.31l50.06,50.07a8,8,0,0,0,11.32-11.32ZM40,112a72,72,0,1,1,72,72A72.08,72.08,0,0,1,40,112Z',
  down: 'M213.66,101.66l-80,80a8,8,0,0,1-11.32,0l-80-80A8,8,0,0,1,53.66,90.34L128,164.69l74.34-74.35a8,8,0,0,1,11.32,11.32Z',
  check: 'M229.66,77.66l-128,128a8,8,0,0,1-11.32,0l-56-56a8,8,0,0,1,11.32-11.32L96,188.69,218.34,66.34a8,8,0,0,1,11.32,11.32Z',
  sun: 'M120,40V16a8,8,0,0,1,16,0V40a8,8,0,0,1-16,0Zm72,88a64,64,0,1,1-64-64A64.07,64.07,0,0,1,192,128Zm-16,0a48,48,0,1,0-48,48A48.05,48.05,0,0,0,176,128ZM58.34,69.66A8,8,0,0,0,69.66,58.34l-16-16A8,8,0,0,0,42.34,53.66Zm0,116.68-16,16a8,8,0,0,0,11.32,11.32l16-16a8,8,0,0,0-11.32-11.32ZM192,72a8,8,0,0,0,5.66-2.34l16-16a8,8,0,0,0-11.32-11.32l-16,16A8,8,0,0,0,192,72Zm5.66,114.34a8,8,0,0,0-11.32,11.32l16,16a8,8,0,0,0,11.32-11.32ZM48,128a8,8,0,0,0-8-8H16a8,8,0,0,0,0,16H40A8,8,0,0,0,48,128Zm80,80a8,8,0,0,0-8,8v24a8,8,0,0,0,16,0V216A8,8,0,0,0,128,208Zm112-88H216a8,8,0,0,0,0,16h24a8,8,0,0,0,0-16Z',
  moon: 'M233.54,142.23a8,8,0,0,0-8-2,88.08,88.08,0,0,1-109.8-109.8,8,8,0,0,0-10-10,104.84,104.84,0,0,0-52.91,37A104,104,0,0,0,136,224a103.09,103.09,0,0,0,62.52-20.88,104.84,104.84,0,0,0,37-52.91A8,8,0,0,0,233.54,142.23ZM188.9,190.34A88,88,0,0,1,65.66,67.11a89,89,0,0,1,31.4-26A106,106,0,0,0,96,56,104.11,104.11,0,0,0,200,160a106,106,0,0,0,14.92-1.06A89,89,0,0,1,188.9,190.34Z',
  menu: 'M224,128a8,8,0,0,1-8,8H40a8,8,0,0,1,0-16H216A8,8,0,0,1,224,128ZM40,72H216a8,8,0,0,0,0-16H40a8,8,0,0,0,0,16ZM216,184H40a8,8,0,0,0,0,16H216a8,8,0,0,0,0-16Z',
  copy: 'M216,32H88a8,8,0,0,0-8,8V80H40a8,8,0,0,0-8,8V216a8,8,0,0,0,8,8H168a8,8,0,0,0,8-8V176h40a8,8,0,0,0,8-8V40A8,8,0,0,0,216,32ZM160,208H48V96H160Zm48-48H176V88a8,8,0,0,0-8-8H96V48H208Z',
  save: 'M224,144v64a8,8,0,0,1-8,8H40a8,8,0,0,1-8-8V144a8,8,0,0,1,16,0v56H208V144a8,8,0,0,1,16,0Zm-101.66,5.66a8,8,0,0,0,11.32,0l40-40a8,8,0,0,0-11.32-11.32L136,124.69V32a8,8,0,0,0-16,0v92.69L93.66,98.34a8,8,0,0,0-11.32,11.32Z',
  pencil: 'M227.31,73.37,182.63,28.68a16,16,0,0,0-22.63,0L36.69,152A15.86,15.86,0,0,0,32,163.31V208a16,16,0,0,0,16,16H92.69A15.86,15.86,0,0,0,104,219.31L227.31,96a16,16,0,0,0,0-22.63ZM92.69,208H48V163.31l88-88L180.69,120ZM192,108.68,147.31,64l24-24L216,84.68Z',
} as const;
export const I = ({ name, size = 16 }: { name: keyof typeof ICON; size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 256 256" fill="currentColor" aria-hidden="true" style={{ flex: 'none', display: 'block' }}><path d={ICON[name]} /></svg>
);

/* ───────────────────────────── page frame ───────────────────────────── */
export function Page({ area, title, intro, facts = [], actions, children, back }: { area: string; title: ReactNode; intro?: ReactNode; facts?: (string | false | null | undefined)[]; actions?: ReactNode; children?: ReactNode; back?: { to: string; label: string } }) {
  const plain = typeof title === 'string' ? title : area;
  useEffect(() => { document.title = `${plain} · Dan Zanger Archive`; }, [plain]);
  return (
    <div className="page">
      <header className="page-head">
        <div className="page-line">
          {back ? <Go to={back.to} className="backlink"><I name="back" size={14} />{back.label}</Go> : <span>{area}</span>}
          {facts.filter(Boolean).map((f) => <span key={f as string}>{f}</span>)}
        </div>
        <div className="page-title"><h1>{title}</h1>{actions && <div className="page-actions">{actions}</div>}</div>
        {intro && <p className="page-intro">{intro}</p>}
      </header>
      {children}
    </div>
  );
}

export function Section({ title, note, right, children, id, plain }: { title?: ReactNode; note?: ReactNode; right?: ReactNode; children?: ReactNode; id?: string; plain?: boolean }) {
  return (
    <section className={`section${plain ? ' plain' : ''}`} id={id}>
      {(title || right) && <div className="section-head"><div>{title && <h2>{title}</h2>}{note && <p>{note}</p>}</div>{right && <div className="section-right">{right}</div>}</div>}
      {children}
    </section>
  );
}

/** Rises into place once, when it first comes into view. */
export function Rise({ children, delay = 0, className, style }: { children: ReactNode; delay?: number; className?: string; style?: CSSProperties }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || still() || !('IntersectionObserver' in window)) return;
    if (el.getBoundingClientRect().top < window.innerHeight) { el.classList.add('rise'); return; }
    el.classList.add('waiting');
    const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) { el.classList.remove('waiting'); el.classList.add('rise'); seen.disconnect(); } }, { rootMargin: '0px 0px -40px' });
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return <div ref={ref} className={className} style={{ ...style, animationDelay: `${delay}ms` }}>{children}</div>;
}

/* ───────────────────────────── waiting, nothing, wrong ───────────────────────────── */
export function Loading({ lines = 5, label = 'Reading the archive' }: { lines?: number; label?: string }) {
  return <div className="loading" role="status"><span className="sr">{label}</span>{Array.from({ length: lines }, (_, i) => <i key={i} style={{ width: `${[92, 78, 85, 64, 71, 88][i % 6]}%` }} />)}</div>;
}
export function Wrong({ error, retry }: { error: ApiError | Error | string; retry?: () => void }) {
  const text = typeof error === 'string' ? error : error.message;
  return <div className="state wrong" role="alert"><strong>This part could not be loaded</strong><p>{text}</p>{retry && <button type="button" className="btn" onClick={retry}>Try again</button>}</div>;
}
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="state"><strong>{title}</strong>{children && <p>{children}</p>}{action}</div>;
}
/** Nothing here for the chosen years, with the way out beside it. */
export function NoneHere({ what, hint, clear }: { what: string; hint?: ReactNode; clear?: () => void }) {
  const period = usePeriod(), set = useSetPeriod();
  const { state } = useApp();
  if (state && !state.issues) return <EmptyArchive what={what} />;
  if (state && nothingRead(state)) return <NotRead what={what} />;
  return (
    <Empty title={`No ${what}${period.active ? ` in ${period.label}` : ''}`} action={<div className="row">{clear && <button type="button" className="btn" onClick={clear}>Clear the filters</button>}{period.active && <button type="button" className="btn" onClick={() => set()}>Show all years</button>}</div>}>
      {hint ?? (period.active || clear ? 'Nothing in the archive matches this combination.' : null)}{!!state?.unread && ` ${plural(state.unread, 'issue')} ${state.unread === 1 ? 'is' : 'are'} not read for meaning yet, so this may still change.`}
    </Empty>
  );
}
export const nothingRead = (s: AppState) => s.issues > 0 && s.unread + s.unreadable >= s.issues;
/** The letters are there but have not been read for meaning. That is something else than finding nothing in them. */
export function NotRead({ what }: { what: string }) {
  const { state } = useApp();
  return (
    <Empty title={`Nothing is known about ${what} yet`} action={<div className="row"><Go to={state?.ai.ready ? '/quality#run' : '/quality#setup'} className="btn solid">{state?.ai.ready ? 'Start reading' : 'How to switch it on'}</Go><Go to="/search" className="btn">Search the text</Go></div>}>
      {plural(state?.issues ?? 0, 'issue')} can be opened and searched, but none has been read for meaning. So this is not a zero. Trades, rules and market notes appear here once AI reading {state?.ai.ready ? 'has run' : 'is switched on and has run'}.
    </Empty>
  );
}
export function EmptyArchive({ what = 'content' }: { what?: string }) {
  return <Empty title={`No ${what} yet`} action={<Go to="/quality#add" className="btn solid">Add newsletters</Go>}>This page fills itself from the newsletters. There are none in the archive so far.</Empty>;
}

/** Every data block goes through here, so waiting and failing look the same everywhere. Old results stay visible while new ones load. */
export function Load<T>({ q, children, lines }: { q: UseQueryResult<T, ApiError>; children: (data: T) => ReactNode; lines?: number }) {
  if (q.data !== undefined) return <div className={q.isPlaceholderData ? 'stale' : undefined}>{q.error && <Wrong error={q.error} retry={() => void q.refetch()} />}{children(q.data)}</div>;
  if (q.error) return <Wrong error={q.error} retry={() => void q.refetch()} />;
  return <Loading lines={lines} />;
}

/* ───────────────────────────── evidence ───────────────────────────── */
/** What kind of statement this is. Shape and word carry it, not colour. */
const BASIS: Record<string, [string, string, string]> = {
  his_words: ['“', 'His words', 'Copied character for character from the newsletter.'],
  reported: ['“', 'Stated by him', 'He says this himself. The quotation is attached.'],
  paraphrase: ['≈', 'In other words', 'A short restatement of what he wrote. The quotation is attached.'],
  derived: ['Σ', 'Calculated', 'Worked out by code from documented values.'],
  reconstructed: ['◫', 'Rebuilt', 'Rebuilt from price history that is not part of the newsletters.'],
  interpretation: ['◇', 'Interpretation', 'A reading of the evidence. He did not say it in these words.'],
  synthesised: ['◇', 'Summarised', 'Written from several passages. Each of them is listed.'],
  unknown: ['?', 'Unclear', 'The source does not settle this.'],
};
export function Basis({ type }: { type: string }) {
  const [glyph, label, text] = BASIS[type] ?? BASIS.unknown;
  return <span className="basis" title={text}><b aria-hidden>{glyph}</b>{label}</span>;
}

export function CiteChip({ cite, short }: { cite: Cite; short?: boolean }) {
  const { openCite } = useApp();
  return (
    <button type="button" className="cite" onClick={(e) => { e.preventDefault(); e.stopPropagation(); openCite(cite); }} title="Show this in the newsletter">
      {day(cite.date, cite.date_precision)}{!short && cite.page ? `, p. ${cite.page}` : ''}{cite.scanned ? <span className="sr"> (scanned page)</span> : null}
    </button>
  );
}

/** His exact words. The highlighter colour is used for nothing else on the site. */
export function Quote({ cite, text, size = 'm', chip = true, other }: { cite?: Cite | null; text?: string; size?: 's' | 'm' | 'l' | 'xl'; chip?: boolean; other?: boolean }) {
  const words = text ?? cite?.quote;
  if (!words) return null;
  return <blockquote className={`quote ${size}`}>{other ? <q>{words}</q> : <mark>{words}</mark>}{cite && chip && <> <CiteChip cite={cite} /></>}</blockquote>;
}

export function OutcomeMark({ outcome, label = true }: { outcome: Outcome; label?: boolean }) {
  return <span className={`outcome ${outcome}`}><i aria-hidden />{label ? OUTCOME[outcome] : <span className="sr">{OUTCOME[outcome]}</span>}</span>;
}

/** A number, or the reason there is none. */
export function Value({ m, unit, signed = true, plain }: { m: Metric; unit: string; signed?: boolean; plain?: boolean }) {
  if (m.value != null) {
    const tone = plain || !signed ? '' : m.value > 0 ? 'up' : m.value < 0 ? 'down' : '';
    return <span className={`value ${tone}`} title={INPUTS[m.inputs] ? `${withUnit(m.value, unit, signed)}, ${INPUTS[m.inputs]}` : undefined}>{m.approximate ? '~' : ''}{withUnit(m.value, unit, signed)}</span>;
  }
  if (m.low != null && m.high != null) return <span className="value range" title="He gave a price range, so the result is a range too.">{withUnit(m.low, unit, signed)} to {withUnit(m.high, unit, signed)}</span>;
  return <span className="value none" title={m.reason ?? 'Not documented'}>not known</span>;
}

/* ───────────────────────────── controls ───────────────────────────── */
export function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { id: T; name: string; n?: number }[]; onChange: (v: T) => void }) {
  return (
    <div className="choice" role="radiogroup" aria-label={label}>
      {options.map((o) => <button key={o.id} type="button" role="radio" aria-checked={o.id === value} onClick={() => onChange(o.id)}>{o.name}{o.n !== undefined && <small>{o.n.toLocaleString('en-US')}</small>}</button>)}
    </div>
  );
}
export function Pick({ label, value, options, onChange, all = 'All' }: { label: string; value: string | undefined; options: { id: string; name: string; n?: number }[]; onChange: (v: string | null) => void; all?: string | null }) {
  const id = useId();
  return (
    <span className={`pick${value ? ' on' : ''}`}>
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value ?? ''} onChange={(e) => onChange(e.target.value || null)}>
        {all !== null && <option value="">{all}</option>}
        {value && !options.some((o) => o.id === value) && <option value={value}>{value}</option>}
        {options.map((o) => <option key={o.id} value={o.id}>{o.name}{o.n !== undefined ? ` (${o.n})` : ''}</option>)}
      </select>
      <I name="down" size={11} />
    </span>
  );
}
export function Switch({ label, on, onChange, hint }: { label: string; on: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return <button type="button" role="switch" aria-checked={on} className="switch" title={hint} onClick={() => onChange(!on)}><i aria-hidden />{label}</button>;
}
/** Typing settles for a moment before anything is searched. */
export function Find({ value, onChange, placeholder, label }: { value: string; onChange: (v: string) => void; placeholder: string; label?: string }) {
  const [text, setText] = useState(value);
  const last = useRef(value);
  useEffect(() => { if (value !== last.current) { last.current = value; setText(value); } }, [value]);
  useEffect(() => {
    if (text === last.current) return;
    const t = setTimeout(() => { last.current = text; onChange(text); }, 280);
    return () => clearTimeout(t);
  }, [text, onChange]);
  return (
    <span className="find"><I name="search" size={14} /><input type="search" value={text} placeholder={placeholder} aria-label={label ?? placeholder} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { last.current = text; onChange(text); } }} /></span>
  );
}
export function Pager({ total, offset, limit, onChange, what = 'entry' }: { total: number; offset: number; limit: number; onChange: (page: number) => void; what?: string }) {
  if (total <= limit && !offset) return null;
  const page = Math.floor(offset / limit) + 1, pages = Math.max(1, Math.ceil(total / limit));
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" className="btn" disabled={page <= 1} onClick={() => onChange(page - 1)}>Previous</button>
      <span>{(offset + 1).toLocaleString('en-US')} to {Math.min(total, offset + limit).toLocaleString('en-US')} of {plural(total, what, what.endsWith('y') ? `${what.slice(0, -1)}ies` : `${what}s`)}</span>
      <button type="button" className="btn" disabled={page >= pages} onClick={() => onChange(page + 1)}>Next</button>
    </nav>
  );
}

/* ───────────────────────────── layers ───────────────────────────── */
/** The browser's own dialog: it keeps the keyboard inside, closes with Escape and gives the focus back. */
export function Layer({ open, onClose, title, children, side, wide }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; side?: boolean; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} className={`layer${side ? ' side' : ''}${wide ? ' wide' : ''}`} onClose={onClose} onClick={(e) => { if (e.target === ref.current) ref.current?.close(); }}>
      {open && <div className="layer-in"><header><h2>{title}</h2><button type="button" className="icon" aria-label="Close" onClick={() => ref.current?.close()}><I name="close" /></button></header>{children}</div>}
    </dialog>
  );
}

export function Fold({ title, children, open, count }: { title: ReactNode; children: ReactNode; open?: boolean; count?: number }) {
  return <details className="fold" open={open}><summary><span>{title}</span>{count !== undefined && <small>{count}</small>}<I name="down" size={13} /></summary><div>{children}</div></details>;
}

/* ───────────────────────────── numbers that open up ───────────────────────────── */
function Roll({ text }: { text: string }) {
  return <span className="roll" role="img" aria-label={text}>{[...text].map((c, i) => (/\d/.test(c) ? <span key={i} aria-hidden><i style={{ transform: `translateY(${-Number(c) * 10}%)` }}>{'0123456789'.split('').map((d) => <b key={d}>{d}</b>)}</i></span> : <em key={i} aria-hidden>{c}</em>))}</span>;
}
/** One statistic: what it is, how many trades it rests on, and behind it the trades themselves. */
export function StatTile({ s, big, label }: { s: Stat; big?: boolean; label?: string }) {
  const { openDrill } = useApp();
  const signed = s.unit !== 'ratio' && !s.unit.endsWith('days') && !s.key.startsWith('win_rate') && s.key !== 'average_initial_risk';
  return (
    <button type="button" className={`stat${big ? ' big' : ''}${s.value == null ? ' none' : ''}`} onClick={() => openDrill({ title: s.label, ids: s.eligible, definition: s.definition, note: s.note, excluded: s.excluded, inputs: s.inputs })}>
      <span>{label ?? STAT[s.key] ?? s.label}</span>
      <strong>{s.value == null ? 'not enough data' : <Roll text={withUnit(s.value, s.unit, signed)} />}</strong>
      <small>{s.value == null ? s.note ?? 'No trade documents what this needs.' : s.total > s.n ? `${s.n} of ${plural(s.total, 'trade')}` : plural(s.n, 'trade')}</small>
    </button>
  );
}

export function Export({ rows, name }: { rows: () => Record<string, unknown>[]; name: string }) {
  const [state, setState] = useState<'idle' | 'done'>('idle');
  const save = (format: 'csv' | 'json') => {
    const data = rows();
    const cell = (v: unknown) => { const s = v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v); return /[",\n]|^[=+\-@]/.test(s) && !/^[-+]?\d+(\.\d+)?$/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const text = format === 'json' ? JSON.stringify(data, null, 2) : [Object.keys(data[0] ?? {}).join(','), ...data.map((r) => Object.values(r).map(cell).join(','))].join('\n');
    const url = URL.createObjectURL(new Blob([text], { type: format === 'json' ? 'application/json' : 'text/csv' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: `${name}.${format}` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    setState('done');
    setTimeout(() => setState('idle'), 1800);
  };
  return <span className="export"><I name={state === 'done' ? 'check' : 'save'} size={14} />{state === 'done' ? 'Saved' : 'Save as'} <button type="button" onClick={() => save('csv')}>CSV</button><button type="button" onClick={() => save('json')}>JSON</button></span>;
}

/* ───────────────────────────── one extracted record, wherever it appears ───────────────────────────── */
const NOTE_KIND: Record<string, string> = { definition: 'Definition', criteria: 'What he looks for', trigger: 'Trigger', stop: 'Stop', sizing: 'Size', management: 'Managing', failure_sign: 'Failure sign', exception: 'Exception', tip: 'Tip', rule: 'Rule', warning: 'Warning', lesson: 'Lesson', opinion: 'Opinion', rant: 'Rant', reflection: 'Looking back', experience: 'His experience', advice: 'Advice', action: 'What he did', reentry: 'Getting back in', rationale: 'Reasoning', quotation: 'Quoting someone', observation: 'Observation', leadership: 'Leadership', rotation: 'Rotation', strength: 'Strength', weakness: 'Weakness', emerging_theme: 'New theme' };
const MENTION: Record<string, string> = { chart_comment: 'On the chart', leadership: 'Leader', upside_view: 'Upside he sees', warning: 'Warning', news: 'News', performance: 'Price move', market_example: 'Example', other: 'Mention' };
const TENSE: Record<string, string> = { contemporaneous: 'written at the time', retrospective: 'looking back', forecast: 'a forecast', general: '' };
export const STANCE: Record<string, string> = { bullish: 'Bullish', bearish: 'Bearish', neutral: 'Neutral', mixed: 'Mixed', unknown: 'No clear view' };
const CLASSIFIED: Record<string, string> = { executed: 'Trade', retrospective: 'Trade told later', watchlist: 'On his watch list', hypothetical: 'A teaching example', planned: 'A plan, not a trade', recommendation: 'Advice to readers', ambiguous: 'Unclear whether he traded', unnamed: 'A trade in a stock he does not name', other: 'Other' };

export function kindOf(r: Rec): string {
  if (r.type === 'note') return r.domain === 'aggregate_claim' ? 'His own claim' : NOTE_KIND[r.kind ?? ''] ?? 'Note';
  if (r.type === 'mention') return MENTION[r.kind ?? ''] ?? 'Mention';
  if (r.type === 'market_note') return r.tense === 'forecast' ? 'Forecast' : 'Market';
  return CLASSIFIED[r.classification ?? ''] ?? 'Report';
}
export function sayOf(r: Rec): string { return r.statement ?? r.what ?? r.headline; }

export function RecordCard({ r, topics = true, stocks = true, quiet }: { r: Rec; topics?: boolean; stocks?: boolean; quiet?: boolean }) {
  const { openRecord } = useApp();
  const main = r.cites.find((c) => !c.field) ?? r.cites[0];
  const said = sayOf(r);
  const same = sameWords(said, main?.quote);
  const d = r.detail ?? {};
  const key = (c: Cite) => c.quote.trim().toLowerCase(), more = main ? [...new Map(r.cites.filter((c) => !c.field && key(c) !== key(main)).map((c) => [key(c), c])).values()] : [];
  const often = r.times ?? (r.also ? r.also.length + 1 : 1);
  const lines: [string, ReactNode][] = [];
  if (r.type === 'market_note') {
    if (r.assessment) lines.push(['His view', r.assessment]);
    if (r.exposure_text) lines.push(['Exposure', r.exposure_text]);
    if (r.forecast) lines.push(['Expects', r.trigger_text ? `${r.forecast}, if ${r.trigger_text}` : r.forecast]);
    if (r.later) lines.push(['He later adds', r.later]);
  }
  if (r.qualifiers) lines.push(['Only if', r.qualifiers]);
  if (r.exceptions) lines.push(['Except', r.exceptions]);
  if (d.situation) lines.push(['Situation', d.situation]);
  if (d.inputs?.length) lines.push(['What he saw', d.inputs.join(', ')]);
  if (d.alternatives) lines.push(['Not chosen', d.alternatives]);
  if (d.action) lines.push(['He did', d.action]);
  if (d.rationale) lines.push(['Because', d.rationale]);
  if (d.invalidation) lines.push(['Would change his mind', d.invalidation]);
  if (d.consequence) lines.push(['What followed', d.consequence]);
  if (d.signals?.length) lines.push(['Signals', d.signals.join(', ')]);
  if (r.context && !quiet) lines.push(['Context', r.context]);
  if (r.upside_text) lines.push(['Upside he names', r.upside_text]);
  if (r.level_text) lines.push(['Levels', r.level_text]);
  return (
    <article className="record">
      <div className="record-top">
        <span className="kind">{kindOf(r)}</span>
        {r.stance && r.stance !== 'unknown' && <span className={`stance ${r.stance}`}>{STANCE[r.stance]}</span>}
        {r.tense && TENSE[r.tense] && <span>{TENSE[r.tense]}</span>}
        {r.speaker === 'other' && <span>said by {r.speaker_name || 'someone else'}</span>}
        {d.admits_mistake && <span>a mistake he admits</span>}
        {often > 1 && <span>{often} times</span>}
        <button type="button" className="icon" aria-label="How this was read, and corrections" title="How this was read, and corrections" onClick={() => openRecord(r.id)}><I name="pencil" size={13} /></button>
      </div>
      {main && <Quote cite={main} size="m" other={r.speaker === 'other'} />}
      {more.slice(0, 2).map((c) => <Quote key={c.id} cite={c} size="s" other={r.speaker === 'other'} />)}
      {more.length > 2 && <button type="button" className="linkish small" onClick={() => openRecord(r.id)}>{plural(more.length - 2, 'more passage')}</button>}
      {!same && <p className="said">{said}</p>}
      {lines.length > 0 && <dl className="lines">{lines.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
      {r.ambiguity && <p className="doubt">Unclear: {r.ambiguity}</p>}
      {((topics && r.topics.length > 0) || (stocks && r.stocks.length > 0)) && (
        <div className="tags">
          {stocks && r.stocks.map((s) => <Go key={s.id} to={`/stocks/${s.id}`} className="ticker">{s.symbol || s.name}</Go>)}
          {topics && r.topics.slice(0, 6).map((t) => <TopicTag key={t.id} t={t} />)}
        </div>
      )}
    </article>
  );
}
/** A dashed tag is our label for what he describes. A filled one is his own word. */
export const TopicTag = ({ t }: { t: { id: string; name: string; kind: string; basis?: string } }) => <Go to={topicPath(t)} className={`tag${t.basis === 'classified' ? ' ours' : ''}`} title={t.basis === 'classified' ? 'Our label for what he describes. He does not use this word here.' : undefined}>{t.name}</Go>;
