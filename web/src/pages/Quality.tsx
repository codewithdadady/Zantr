import { useState } from 'react';
import { Choice, Empty, Find, Fold, I, Load, Page, Pager, Pick, Quote, RecordCard, Section } from '../kit/ui';
import { post, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, eventName, monthName, num, pct, plural, words } from '../lib/format';
import { Go, useParam } from '../lib/period';
import type { Integration, Paged, Precision, Rec, StageInfo } from '../lib/types';
import ConversionFunnel from '../notion/ConversionFunnel';
import LogStream, { type LogLine } from '../notion/LogStream';
import UsageMeters from '../notion/UsageMeters';
import { AddNewsletters, Readiness } from './Add';

interface Summary {
  files: { total: number; by_status: Record<string, number>; by_format: Record<string, number> }; issues: { copies: number; distinct_issues: number; first: string | null; last: string | null; pages: number; words: number; undated: number; imprecise: number; date_conflicts: number; by_status: Record<string, number>; by_method: Record<string, number>; pages_by_status: Record<string, number>; charts: Record<string, number> };
  calendar: { years: { year: number; months: (number | null)[]; year_only: number; total: number }[]; gaps: { from: string; to: string; months: number }[] }; reading: { passages: number; cited: number; routine: number; unclassified: number; unread: number; records: Record<string, number>; held: number; verification: Record<string, number>; failed_requests: { unit_id: string; error: string; attempts: number; publication_date: string | null }[] };
  trade_fields: { total: number; fields: { label: string; known: number }[] }; funnel: { label: string; value: number }[]; trade_funnel: { label: string; value: number }[]; integrations: Integration[]; free_space_gb: number; review_kinds: Record<string, number>; corrections: number; extractions: { calls: number; input_tokens: number; output_tokens: number; names: string | null }; overlaps: Record<string, number>;
  second_look: { compared: { letters: number; view: { same: number; one_sees_both_sides: number; opposite: number }; cash_level: { compared: number; same: number }; trades: { model_2000_2006: { mine: number; other: number; shared: number } } }; decided: { date: string; issue_id: string | null; symbol: string | null; what: string; why: string }[] } | null;
}
const STATUS: Record<string, string> = { processed: 'read', partial: 'partly read', failed: 'failed', unsupported: 'not a readable format', duplicate: 'exact copies', container: 'containers such as ZIP files', missing: 'gone from the folder', inventoried: 'waiting' };

export function Quality() {
  const { state } = useApp();
  const q = useApi<Summary>('/quality', undefined, { fresh: true });
  return (
    <Page area="Coverage and quality" facts={[state && plural(state.files, 'file'), state && plural(state.issues, 'issue')]} title="What is here, and what is missing" intro="Every file is accounted for. Gaps, failures and doubts are listed and never smoothed over.">
      <nav className="jump" aria-label="On this page">{[...(q.data?.files.total ? [['#coverage', 'Coverage'], ...(q.data?.second_look ? [['#checked', 'Read twice']] : []), ['#review', 'Open questions'], ['#files', 'Files']] : []), ['#run', 'Reading'], ['#changes', 'Your corrections'], ['#add', 'Add newsletters'], ['#setup', 'Setup']].map(([to, name]) => <a key={to} href={to}>{name}</a>)}</nav>
      {q.data?.files.total === 0 && <Setup />}
      <Load q={q} lines={12}>{(d) => d.files.total === 0 ? null : <>
        <Section id="coverage" title="Coverage">
          <div className="facts count-line"><div className="fact"><b>{num(d.files.total)}</b><span>files supplied</span></div><div className="fact"><b>{num(d.issues.distinct_issues)}</b><span>distinct issues</span></div><div className="fact"><b>{num(d.issues.pages)}</b><span>pages</span></div><div className="fact"><b>{num(d.issues.words)}</b><span>words</span></div><div className="fact"><b>{num(Object.values(d.reading.records).reduce((a, b) => a + b, 0))}</b><span>entries with proof</span></div><div className="fact"><b>{num(d.reading.held)}</b><span>entries held back</span></div></div>
          <div className="cols">
            <div><h3>Files</h3><dl className="lines">{Object.entries(d.files.by_status).map(([k, n]) => <div key={k}><dt>{num(n)}</dt><dd>{STATUS[k] ?? k}</dd></div>)}</dl></div>
            <div><h3>Pages and dates</h3><dl className="lines">{Object.entries(d.issues.pages_by_status).map(([k, n]) => <div key={k}><dt>{num(n)}</dt><dd>pages {({ ok: 'read well', low_confidence: 'from a poor scan', unreadable: 'unreadable', blank: 'blank' } as Record<string, string>)[k]}</dd></div>)}<div><dt>{num(d.issues.by_method.ocr ?? 0)}</dt><dd>issues read from scans</dd></div><div><dt>{num(d.issues.undated)}</dt><dd>issues without a date</dd></div><div><dt>{num(d.issues.date_conflicts)}</dt><dd>issues with two dates that disagree</dd></div><div><dt>{num(d.overlaps.pending ?? 0)}</dt><dd>pairs that share a lot of text, waiting for your decision</dd></div></dl></div>
          </div>
          <h3 style={{ marginTop: 26 }}>Issues per month</h3><Months c={d.calendar} />
          <div className="cols" style={{ marginTop: 30 }}><ConversionFunnel theme="dark" accent="#c9ccb8" title="Newsletters" noun="issues" stages={d.funnel} mode="overall" /><ConversionFunnel theme="dark" accent="#c9ccb8" title="Trades" noun="trades" stages={d.trade_funnel} mode="overall" /></div>
        </Section>
        <Section title="How much of the text was used" note="Each paragraph of every distinct issue, house text left out.">
          <Parts parts={[['used as proof', d.reading.cited, 'a'], ['nothing to record', d.reading.routine, 'b'], ['read, but not used anywhere', d.reading.unclassified, 'c'], ['not read for meaning yet', d.reading.unread, 'd']]} total={d.reading.passages} />
          {d.reading.unclassified > 0 && <p className="soft">“Read, but not used anywhere” is worth a look: something he said may have been missed. <Go to="/archive?status=extracted">Open the issues</Go></p>}
          {d.reading.failed_requests.length > 0 && <Fold title="Readings that failed" count={d.reading.failed_requests.length}>{d.reading.failed_requests.map((f) => <p key={f.unit_id}><Go to={`/archive/${f.unit_id.split(':')[0]}`}>{day(f.publication_date)}</Go>, {f.unit_id.split(':')[1]}: {f.error} <span className="soft">({plural(f.attempts, 'attempt')})</span></p>)}</Fold>}
        </Section>
        {d.second_look && <Twice s={d.second_look} />}
        {d.trade_fields.total > 0 && <Section title="What each trade documents" note="Click a line to switch between known and missing."><UsageMeters theme="dark" accent="#c9ccb8" title={plural(d.trade_fields.total, 'documented trade')} items={d.trade_fields.fields.map((f) => ({ label: f.label, used: f.known, limit: d.trade_fields.total }))} /></Section>}
        <Review kinds={d.review_kinds} />
        <Files statuses={d.files.by_status} />
      </>}</Load>
      <Runs />
      <Changes />
      {q.data?.files.total !== 0 && <Setup />}
    </Page>
  );
}
/** How two independent readings compared, and every place where the letter itself had to decide. */
function Twice({ s }: { s: NonNullable<Summary['second_look']> }) {
  const v = s.compared.view, t = s.compared.trades.model_2000_2006, c = s.compared.cash_level;
  return (
    <Section id="checked" title="Read twice, then compared" note="Different AI models read every letter independently of each other. Where they differed, the letter was opened again and decided. Two readers can still share a mistake, so the sources stay the last word.">
      <p style={{ marginBottom: 12 }}>How they saw his view of the market, in the {num(v.same + v.one_sees_both_sides + v.opposite)} letters in which both found one:</p>
      <Parts parts={[['the same view', v.same, 'a'], ['one reading saw both sides', v.one_sees_both_sides, 'b'], ['opposite views', v.opposite, 'd']]} total={v.same + v.one_sees_both_sides + v.opposite} />
      <div className="facts count-line" style={{ marginTop: 22 }}><div className="fact"><b>{num(s.compared.letters)}</b><span>letters read twice</span></div><div className="fact"><b>{num(c.same)} of {num(c.compared)}</b><span>stated cash levels identical</span></div><div className="fact"><b>{num(t.shared)} of {num(t.mine)}</b><span>model trades of 2000 to 2006 found by both</span></div><div className="fact"><b>{num(s.decided.length)}</b><span>places decided in the letter</span></div></div>
      <Fold title="Every place where the letter decided" count={s.decided.length}><div className="table-wrap"><table><thead><tr><th>Letter</th><th>Stock</th><th>What holds now</th><th>Why</th></tr></thead><tbody>{s.decided.map((x, n) => <tr key={n}><td>{x.issue_id ? <Go to={`/archive/${x.issue_id}`}>{day(x.date)}</Go> : day(x.date)}</td><td>{x.symbol && <span className="ticker">{x.symbol}</span>}</td><td>{x.what}</td><td>{x.why}</td></tr>)}</tbody></table></div></Fold>
    </Section>
  );
}
const Setup = () => <Section title="Add newsletters and set things up"><div className="cols wide-left"><AddNewsletters /><Readiness /></div><Cost /></Section>;

function Months({ c }: { c: Summary['calendar'] }) {
  const top = Math.max(1, ...c.years.flatMap((y) => y.months.map((m) => m ?? 0)));
  return <div className="months-wrap"><div className="months" role="img" aria-label={`Issues per month. ${plural(c.gaps.length, 'gap')}.`}><span />{['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'].map((m, i) => <span key={i}>{m}</span>)}<span />{c.years.map((y) => [<b key={y.year}>{y.year}</b>, ...y.months.map((n, i) => <i key={i} className={n === null ? 'out' : n === 0 ? 'gap' : ''} title={n === null ? undefined : `${monthName(`${y.year}-${String(i + 1).padStart(2, '0')}`)}: ${n ? plural(n, 'issue') : 'no issue'}`} style={n ? { backgroundColor: `color-mix(in oklab, var(--ink) ${Math.round(22 + 70 * (n / top))}%, var(--paper))` } : undefined}>{n || ''}</i>), <span key="t" className="sum">{y.total}</span>])}</div>{c.gaps.length > 0 && <p className="soft">No issues: {c.gaps.slice(0, 12).map((g) => (g.from === g.to ? monthName(g.from) : `${monthName(g.from)} to ${monthName(g.to)}`)).join(', ')}{c.gaps.length > 12 ? ` and ${c.gaps.length - 12} more` : ''}. If you have them, add them.</p>}</div>;
}
function Parts({ parts, total }: { parts: [string, number, string][]; total: number }) {
  return <><div className="parts" role="img" aria-label={parts.map(([n, v]) => `${n}: ${v}`).join(', ')}>{parts.filter(([, v]) => v).map(([n, v, c]) => <i key={n} className={c} style={{ flexGrow: v }} title={`${cap(n)}: ${num(v)}`}>{v / total > 0.09 ? pct((v / total) * 100, { digits: 0 }) : ''}</i>)}</div><div className="legend">{parts.filter(([, v]) => v).map(([n, v, c]) => <span key={n}><i className={`sw part-${c}`} />{cap(n)} ({num(v)})</span>)}</div></>;
}

/* ───────────────────────────── open questions ───────────────────────────── */
interface Question { id: string; kind: string; severity: string; message: string; subject_id: string; subject_type: string; detail: Record<string, unknown>; resolution: string | null; pair?: (Rec & { filename?: string; word_count?: number })[]; who?: { about: Rec | null; issue: string | null; choices: { id: string; symbol: string; name: string; from: string | null; to: string | null; record: Rec | null }[] }; record?: Rec | null; issue?: { id: string; date: string | null; date_precision: Precision; filename: string } | null; trade?: { id: string; symbol: string; direction: string } | null; events?: { type: string; price_text: string | null; date_text: string | null; event_date: string | null; record_id: string; date: string; issue_id: string }[] }
const ASK: Record<string, string> = { link: 'Same position?', duplicate: 'Same issue twice?', date: 'Dates', conflict: 'Prices disagree', anomaly: 'Looks wrong', quote: 'No proof found', unreadable: 'Unreadable', identity: 'Which company?', extraction_failed: 'Reading failed', correction_orphaned: 'A correction lost its place' };

function Review({ kinds }: { kinds: Record<string, number> }) {
  const [kind, setKind] = useParam('ask'), [page, setPage] = useState(1), [status, setStatus] = useState('open');
  const q = useApi<Paged<Question>>('/review', { kind, status, limit: 8, offset: (page - 1) * 8 }, { fresh: true });
  const total = Object.values(kinds).reduce((a, b) => a + b, 0);
  return (
    <Section id="review" title="Open questions" note={total ? 'The software was not sure, so it asks. Your answer is kept for every later run.' : 'Nothing is waiting for you.'} right={<Choice label="Show" value={status} onChange={(v) => { setStatus(v); setPage(1); }} options={[{ id: 'open', name: 'Open', n: total }, { id: 'resolved', name: 'Settled' }, { id: 'dismissed', name: 'Set aside' }]} />}>
      {Object.keys(kinds).length > 1 && status === 'open' && <div className="filters"><Choice label="Kind" value={kind} onChange={(v) => { setKind(v); setPage(1); }} options={[{ id: '', name: 'All' }, ...Object.entries(kinds).map(([id, n]) => ({ id, name: ASK[id] ?? id, n }))]} /></div>}
      <Load q={q} lines={4}>{(d) => <>{d.items.map((x) => <Ask1 key={x.id} x={x} />)}{!d.items.length && <p className="soft">None.</p>}<Pager total={d.total} offset={d.offset} limit={d.limit} what="question" onChange={setPage} /></>}</Load>
    </Section>
  );
}

/** Dates in a message are shown the way they are everywhere else. */
const said = (s: string) => s.replace(/\b(\d{4}-\d{2}-\d{2})\b(?![\w.-])/g, (d) => day(d));

const FirstQuote = ({ r }: { r: Rec }) => r.cites?.[0] ? <Quote cite={r.cites[0]} size="s" /> : null;

/** One question, answered in place and undone in place. After the Friend Requests component. */
function Ask1({ x }: { x: Question }) {
  const { toast, refresh, openRecord } = useApp();
  const [done, setDone] = useState<string | null>(null), [busy, setBusy] = useState(false), [date, setDate] = useState('');
  const send = async (action: string, text: string, choice?: string) => { setBusy(true); try { const r = await post<{ rebuild: string | null }>(`/review/${x.id}`, { action, choice }); setDone(action === 'reopen' ? null : text); if (action === 'reopen') refresh(); if (r.rebuild) toast('info', 'Recalculating', 'Trades and numbers follow your answer.'); } catch (e) { toast('error', 'Your answer was not saved', (e as Error).message); } setBusy(false); };
  const fixDate = async () => { setBusy(true); try { await post('/corrections', { target_type: 'issue', target_id: x.subject_id, field: 'publication_date', value: date, reason: 'Date entered by hand' }); setDone('Date saved'); refresh(); } catch (e) { toast('error', 'The date was not saved', (e as Error).message); } setBusy(false); };
  if (done) return <div className="question done"><span><I name="check" size={14} /> {done}</span><button type="button" className="linkish" onClick={() => void send('reopen', '')}>Undo</button></div>;
  const settled = x.resolution !== null;
  return (
    <div className={`question ${x.severity}`}>
      <div className="record-top"><span className="kind">{ASK[x.kind] ?? cap(x.kind)}</span><span>{{ high: 'matters most', medium: '', low: 'minor' }[x.severity]}</span>{settled && <span>{x.resolution}</span>}</div>
      <p className="said">{said(x.message)}</p>
      {x.kind === 'link' && x.pair && <div className="cols">{x.pair.map((r) => <div key={r.id}><p className="mono small">{day(r.date)}</p>{[...new Map((r.cites ?? []).map((c) => [c.quote.toLowerCase(), c])).values()].slice(0, 6).map((c) => <Quote key={c.id} cite={c} size="s" />)}</div>)}</div>}
      {x.kind === 'identity' && x.who && <div className="cols">
        {x.who.about && <div><p className="mono small">{day(x.who.about.date)}</p><FirstQuote r={x.who.about} /></div>}
        {x.who.choices.map((c) => <div key={c.id}><p className="mono small"><Go to={`/stocks/${c.id}`}>{[c.symbol, c.name].filter(Boolean).join(' ')}</Go>{c.from && `, ${c.from.slice(0, 4)}${c.to && c.to.slice(0, 4) !== c.from.slice(0, 4) ? ` to ${c.to.slice(0, 4)}` : ''}`}</p>{c.record && <FirstQuote r={c.record} />}{!settled && x.who!.choices.length > 1 && <button type="button" className="btn solid" style={{ marginTop: 10 }} disabled={busy} onClick={() => void send('company', x.who!.issue ? `It is ${c.name || c.symbol}` : 'One company', c.id)}>{x.who!.issue ? 'This one' : 'Same company'}</button>}</div>)}
      </div>}
      {x.kind === 'duplicate' && x.pair && <p className="row small">{x.pair.map((r) => <Go key={r.id} to={`/archive/${r.id}`} className="btn">{day(r.date)}, {r.filename}</Go>)}</p>}
      {x.record && <RecordCard r={x.record} quiet />}
      {!!x.events?.length && <table><tbody>{x.events.map((e) => <tr key={e.record_id}><td>{day(e.date)}</td><td>{eventName(e.type, x.trade?.direction ?? 'long')}</td><td>{[e.price_text, e.date_text].filter(Boolean).join(', ')}</td><td><button type="button" className="linkish" onClick={() => openRecord(e.record_id)}>Check or correct</button></td></tr>)}</tbody></table>}
      {!settled && <div className="row">
        {x.kind === 'link' && <><button type="button" className="btn solid" disabled={busy} onClick={() => void send('same', 'Same position')}>Same position</button><button type="button" className="btn" disabled={busy} onClick={() => void send('different', 'Two positions')}>Two positions</button></>}
        {x.kind === 'identity' && x.who?.choices.length === 1 && <button type="button" className="btn solid" disabled={busy} onClick={() => void send('company', 'One company', x.who!.choices[0].id)}>Same company</button>}
        {x.kind === 'identity' && x.who && !x.who.issue && <button type="button" className="btn" disabled={busy} onClick={() => void send('own_company', 'Kept apart')}>{x.who.choices.length > 1 ? 'None of these' : 'Two companies'}</button>}
        {x.kind === 'duplicate' && <><button type="button" className="btn solid" disabled={busy} onClick={() => void send('same_edition', 'One issue, counted once')}>Same issue</button><button type="button" className="btn" disabled={busy} onClick={() => void send('separate', 'Two separate issues')}>Two issues</button></>}
        {x.kind === 'date' && x.issue && <><Go to={`/archive/${x.issue.id}`} className="btn">Open it</Go><label className="row small">The right date<input type="date" className="field" value={date} onChange={(e) => setDate(e.target.value)} style={{ width: 170 }} /></label><button type="button" className="btn solid" disabled={busy || !date} onClick={() => void fixDate()}>Save the date</button></>}
        {x.trade && <Go to={`/trades/${x.trade.id}`} className="btn">Open the trade</Go>}{x.record && <button type="button" className="btn" onClick={() => openRecord(x.record!.id)}>Check or correct</button>}{x.issue && x.kind !== 'date' && <Go to={`/archive/${x.issue.id}`} className="btn">Open the issue</Go>}
        <button type="button" className="btn" disabled={busy} onClick={() => void send('dismiss', 'Set aside')}>Set aside</button>
      </div>}
      {settled && x.resolution !== 'no longer found by the latest run' && <button type="button" className="linkish" disabled={busy} onClick={() => void send('reopen', '')}>Open it again</button>}
    </div>
  );
}

/* ───────────────────────────── files ───────────────────────────── */
interface FileRow { id: string; path: string; filename: string; format: string; size_bytes: number; status: string; status_reason: string | null; sha256: string; duplicate_of: string | null; issues: { id: string; date: string | null; date_precision: Precision }[] }
function Files({ statuses }: { statuses: Record<string, number> }) {
  const [status, setStatus] = useState<string | null>(null), [find, setFind] = useState(''), [page, setPage] = useState(1);
  const q = useApi<Paged<FileRow>>('/files', { status, q: find, limit: 15, offset: (page - 1) * 15 });
  return (
    <Section id="files" title="Every file" note="Problems first. The fingerprint identifies a file even if it is renamed.">
      <div className="filters"><Find value={find} onChange={(v) => { setFind(v); setPage(1); }} placeholder="Part of the file name" /><Pick label="State" value={status ?? undefined} onChange={(v) => { setStatus(v); setPage(1); }} options={Object.entries(statuses).map(([id, n]) => ({ id, name: STATUS[id] ?? id, n }))} /></div>
      <Load q={q}>{(d) => <><div className="table-wrap"><table><thead><tr><th>File</th><th>State</th><th>Issue</th><th className="n">Size</th><th>Fingerprint</th></tr></thead><tbody>{d.items.map((f) => <tr key={f.id}><td className="break">{f.path}</td><td>{STATUS[f.status] ?? f.status}{f.status_reason && <small className="block">{f.status_reason}</small>}{f.duplicate_of && <small className="block">same as {f.duplicate_of}</small>}</td><td>{f.issues.map((i) => <Go key={i.id} to={`/archive/${i.id}`} className="block">{day(i.date, i.date_precision)}</Go>)}</td><td className="n">{f.size_bytes > 1e6 ? `${num(f.size_bytes / 1e6, 1)} MB` : `${num(Math.max(1, f.size_bytes / 1e3))} KB`}</td><td className="mono small">{f.sha256.slice(0, 10)}</td></tr>)}</tbody></table></div><Pager total={d.total} offset={d.offset} limit={d.limit} what="file" onChange={setPage} /></>}</Load>
    </Section>
  );
}

/* ───────────────────────────── runs, after the Deploy Pipeline and Log Stream components ───────────────────────────── */
interface RunRow { id: string; command: string; started_at: string; finished_at: string | null; status: string; counts: { stages?: Record<string, StageInfo> } }
/** Plain words for what a step counted. An empty name is left out. */
const COUNTED: Record<string, string> = {
  found: 'files found', new: 'new', ignored: '', status_container: '', status_failed: '', status_processed: '', status_partial: '', status_missing: 'gone from the folder', status_inventoried: 'to read', status_duplicate: 'exact copies', status_unsupported: 'in a format that cannot be read', files_read: 'files read', files_to_read: '', files_failed: 'failed',
  distinct_issues: 'distinct issues', issue_pairs_alike: 'pairs alike', repeated_passages: 'repeated passages', symbols_found: 'stocks', symbol_mentions: 'stock mentions', wording_tags: 'topic mentions',
  requests_done: 'readings done', requests_failed: 'readings failed', records_accepted: 'entries accepted', records_held: 'held back', figures_dropped: 'figures dropped without proof', records_superseded: '', malformed: 'unusable', input_tokens: 'tokens in', output_tokens: 'tokens out', issues_waiting: 'issues waiting',
  companies: 'stocks told apart', companies_unclear: '', trade_reports: 'reports', episodes: 'trades', ideas: 'ideas', link_candidates: 'doubtful links', outcome_win: '', outcome_loss: '', outcome_breakeven: '', outcome_unknown: '', with_return: 'with a return', with_r: 'with a result in R',
  principles: 'rules', connections: 'connections', flashcard_items: 'flashcards', quiz_items: 'quiz questions', scenario_items: 'decisions', chart_items: 'chart exercises', charts_linked: 'charts linked', statements_grouped: '', ai_groups: '', topic_summaries: 'summaries', summaries_out_of_date: '', passages_indexed: 'passages', records_indexed: 'entries', meaning_index: '',
  open_review_items: 'open questions', anomalies: 'things that look wrong', citations_broken: 'broken citations', corrections_without_record: 'corrections that lost their place',
};
const one = (s: string) => s.replace('copies', 'copy').replace('entries', 'entry').replace(/^([a-z]+ )?(file|pair|trade|idea|link|report|connection|passage|question|reading|issue|stock|mention|rule|card|flashcard|exercise|decision|chart|figure|thing|correction|citation)s\b/, '$1$2');
const seconds = (a: string, b?: string | null) => Math.max(0, Math.round((Date.parse(b ?? new Date().toISOString()) - Date.parse(a)) / 1000));
const spell = (s: number) => (s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`);
function Runs() {
  const { state, toast, refresh } = useApp();
  const running = state?.run?.status === 'running';
  const q = useApi<{ items: RunRow[]; stages: { key: string; label: string }[] }>('/runs', { limit: 12 }, { fresh: true, every: running ? 1500 : false });
  const [chosen, setChosen] = useState<string | null>(null);
  const id = chosen ?? q.data?.items[0]?.id;
  const log = useApi<{ items: { id: number; at: string; level: 'info' | 'warn' | 'error'; stage: string; message: string; context: Record<string, unknown> }[]; total: number }>(`/runs/${id}/log`, { limit: 200 }, { enabled: !!id, fresh: true, every: running ? 1500 : false });
  const start = async (kind: string, text: string) => { try { await post('/run', { kind }); toast('info', text, 'You can keep using the site.'); setChosen(null); refresh(); } catch (e) { toast('error', 'It did not start', (e as Error).message); } };
  const lines: LogLine[] = (log.data?.items ?? []).map((l) => ({ id: l.id, time: l.at.slice(11, 19), level: l.level, source: l.stage, message: l.message, context: Object.keys(l.context).length ? l.context : undefined }));
  return (
    <Section id="run" title="Reading and recalculating" note="A run picks up what is new and continues where the last one stopped." right={running ? <button type="button" className="btn" disabled={!state?.run?.started_here} title={state?.run?.started_here ? undefined : 'This run was started in a terminal. Stop it there.'} onClick={async () => { await post('/run/stop'); toast('info', 'Stopping after the current step', 'Everything finished so far is kept.'); }}>Stop</button> : <><button type="button" className="btn" onClick={() => void start('rebuild', 'Recalculating')}>Recalculate</button><button type="button" className="btn solid" onClick={() => void start('process', 'Reading has started')}>Read new files</button></>}>
      <Load q={q}>{(d) => { const r = d.items.find((x) => x.id === id); return !r ? <Empty title="No run yet">Add newsletters, then start reading.</Empty> : (
        <div className="cols wide-right">
          <div><p className="soft">{cap(r.command)}, {day(r.started_at.slice(0, 10))} at {r.started_at.slice(11, 16)} UTC, {({ done: 'finished', running: 'running', failed: 'failed', stopped: 'stopped' } as Record<string, string>)[r.status]}{r.finished_at ? ` after ${spell(seconds(r.started_at, r.finished_at))}` : ''}</p>
            <ol className="stages">{d.stages.map((s) => { const i = r.counts.stages?.[s.key], c = i?.counts ?? {}, done = Number(c.files_read ?? c.requests_done ?? 0), all = Number(c.files_to_read ?? c.requests ?? 0); return <li key={s.key} className={i?.status ?? 'waiting'}><i aria-hidden>{i?.status === 'done' ? <I name="check" size={11} /> : null}</i><div><b>{s.label}</b><small>{i ? Object.entries(c).filter(([k, v]) => v !== 0 && v !== '' && typeof v !== 'object' && COUNTED[k] !== '').slice(0, 5).map(([k, v]) => (typeof v === 'number' ? `${num(v)} ${v === 1 ? one(COUNTED[k] ?? words(k)) : COUNTED[k] ?? words(k)}` : `${words(k)}: ${v}`)).join(', ') || (i.status === 'running' ? 'working' : 'nothing new') : r.status === 'running' ? 'waiting' : 'not part of this run'}</small>{i?.status === 'running' && all > 0 && <span className="bar"><i style={{ width: `${(done / all) * 100}%` }} /></span>}{i?.error && <small className="bad">{i.error}</small>}</div><span className="mono small">{i ? spell(seconds(i.started_at, i.finished_at)) : ''}</span></li>; })}</ol>
            {d.items.length > 1 && <Pick label="Run" value={id} all={null} onChange={setChosen} options={d.items.map((x) => ({ id: x.id, name: `${day(x.started_at.slice(0, 10))} ${x.started_at.slice(11, 16)}, ${x.command}` }))} />}</div>
          <div className="log">{lines.length ? <LogStream theme="dark" accent="#c9ccb8" running={running && r.status === 'running'} lines={lines} maxLines={200} defaultLevels={['info', 'warn', 'error']} /> : <p className="soft">This run wrote no messages.</p>}{(log.data?.total ?? 0) > 200 && <p className="soft">The last 200 of {num(log.data!.total)} messages.</p>}</div>
        </div>); }}</Load>
    </Section>
  );
}

interface Correction { id: string; target_type: string; target_id: string; field: string; old_value: unknown; new_value: unknown; reason: string; created_at: string; undone_at: string | null; headline: string | null; type: string | null; issue_id: string | null; date: string | null }
interface Who { symbol: string; name: string; issue_id: string; same_symbol: string | null; same_name: string | null; decided_at: string; date: string | null }
function Changes() {
  const { toast, refresh, openRecord } = useApp();
  const [page, setPage] = useState(1);
  const q = useApi<Paged<Correction> & { companies: Who[]; left_out: { file_id: string; text_hash: string; title: string | null; published_on: string | null; path: string }[] }>('/corrections', { limit: 10, offset: (page - 1) * 10 }, { fresh: true });
  const undo = async (path: string, body?: object) => { try { await post(path, body); toast('success', 'Undone'); refresh(); } catch (e) { toast('error', 'Not undone', (e as Error).message); } };
  if (!q.data?.total && !q.data?.companies.length && !q.data?.left_out.length) return <Section id="changes" title="Your corrections" note="Open any entry with the pencil to correct it. The original reading always stays visible." ><p className="soft">None so far.</p></Section>;
  return <Section id="changes" title="Your corrections" note="They sit on top of the original reading, survive every later run and can be undone."><Load q={q}>{(d) => <>{d.total > 0 && <div className="table-wrap"><table><thead><tr><th>When</th><th>What</th><th>Before</th><th>Now</th><th>Why</th><th /></tr></thead><tbody>{d.items.map((c) => <tr key={c.id} className={c.undone_at ? 'undone' : ''}><td>{day(c.created_at.slice(0, 10))}</td><td>{c.target_type === 'record' ? <button type="button" className="linkish" onClick={() => openRecord(c.target_id)}>{c.headline ?? 'entry'}</button> : cap(words(c.target_type))}<small className="block">{words(c.field)}</small></td><td>{c.old_value == null ? 'not documented' : String(c.old_value)}</td><td>{c.new_value == null ? 'not documented' : String(c.new_value)}</td><td>{c.reason}</td><td>{c.undone_at ? 'undone' : <button type="button" className="btn" onClick={() => void undo(`/corrections/${c.id}/undo`)}>Undo</button>}</td></tr>)}</tbody></table></div>}{d.left_out.length > 0 && <><h3 style={{ marginTop: 26 }}>Left out, because they are not newsletters</h3><table><tbody>{d.left_out.map((l) => <tr key={`${l.file_id}${l.text_hash}`}><td>{l.title ?? 'Without a title'}{l.published_on && `, ${day(l.published_on)}`}<small className="block">{l.path}</small></td><td><button type="button" className="btn" onClick={() => void undo('/issues/take-back', { file_id: l.file_id, text_hash: l.text_hash })}>Take it back</button></td></tr>)}</tbody></table></>}{d.companies.length > 0 && <><h3 style={{ marginTop: 26 }}>Who is who</h3><table><tbody>{d.companies.map((w) => <tr key={`${w.symbol}${w.name}${w.issue_id}`}><td>{[w.symbol, w.name].filter(Boolean).join(' ')}{w.date && ` in the issue of ${day(w.date)}`} {w.same_symbol == null ? 'is a company of its own' : `is ${w.issue_id ? '' : 'the same company as '}${[w.same_symbol, w.same_name].filter(Boolean).join(' ')}`}</td><td><button type="button" className="btn" onClick={() => void undo('/stocks/forget', { symbol: w.symbol, name: w.name, issue_id: w.issue_id })}>Undo</button></td></tr>)}</tbody></table></>}<Pager total={d.total} offset={d.offset} limit={d.limit} what="correction" onChange={setPage} /></>}</Load></Section>;
}

function Cost() {
  const q = useApi<{ issues: number; requests: number; input_tokens: number; output_tokens: number; dollars: Record<string, number>; selected: string; measured_on: number }>('/estimate');
  return <div id="cost"><h3 style={{ marginTop: 26 }}>What AI reading would cost</h3><Load q={q} lines={2}>{(d) => !d.issues ? <p className="soft">No issue is waiting to be read for meaning.</p> : <><p>{plural(d.issues, 'issue')} waiting: about {num(d.input_tokens)} tokens in and {num(d.output_tokens)} out. At the normal prices of the Claude API; batches cost half. {d.measured_on ? `Based on what ${plural(d.measured_on, 'issue')} of this archive really took.` : 'Based on one dense test letter, so read a small sample first. After that the estimate rests on your own letters.'}</p><table className="mini"><tbody>{Object.entries(d.dollars).map(([m, v]) => <tr key={m}><td className="mono">{m}{m === d.selected ? ' (chosen)' : ''}</td><td className="n">${num(v, 2)}</td></tr>)}</tbody></table></>}</Load></div>;
}
