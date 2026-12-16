import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { TradeLine } from '../kit/trades';
import { EmptyArchive, Fold, I, Load, OutcomeMark, Page, Pick, Quote } from '../kit/ui';
import { post, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, pct, plural, rr } from '../lib/format';
import { Go } from '../lib/period';
import type { Breakdown, Cite, Counts, Outcome, Precision, Stat } from '../lib/types';
import { StatTile } from '../kit/ui';
import { useYears } from './Topics';

interface Evidence { key: string; passage_id: string; issue_id: string; date: string | null; precision: Precision; page: number; section: string | null; text: string; scanned: boolean; period: number }
interface LossRow { id: string; symbol: string; company: string | null; direction: string; entry: string | null; exit: string | null; first_seen: string | null; outcome: Outcome; return_pct: number | null; r: number | null; why: string | null }
interface Calculated { key: string; title: string; text: string; view: 'trades' | 'groups' | 'stats'; data: { rows?: LossRow[] } & Partial<Breakdown> & { counts?: Counts; stats?: Record<string, Stat> } }
interface Found { plan: { question: string; periods: [string, string][]; compare: boolean; symbols: string[]; terms: string[]; asked?: string[]; wants: string[]; follow_up: boolean }; evidence: Evidence[]; calculated: Calculated[]; coverage: { start: string; end: string; issues: number }[]; unheard?: string[]; limits?: { start: string | null; end: string | null; symbol: string | null; term: { id: string; name: string } | null; outside: boolean } }
interface Block { kind: string; text: string; cites: string[]; start?: number; end?: number }
interface Answer { blocks: Block[]; removed: Record<string, number>; follow_ups: string[]; model: string }
interface Turn { id: string; question: string; found: Found; answer: Answer | null; state: 'thinking' | 'done' | 'off' | 'failed'; note?: string }

const SAMPLES = ['When does he prefer sitting in cash, and what makes him start trading again?', 'What does he look for before entering a breakout?', 'Show me all documented losing trades and what went wrong.', 'What is his approach to stop losses and how does he adjust them?', 'Which market environments produced his best documented trade results?', 'How does he add to winning positions?', 'What are his most important lessons about overtrading?', 'Compare his trading philosophy in 2005 versus 2020.'];
const LABEL: Record<string, [string, string]> = { finding: ['', ''], quote: ['“', 'His words'], pattern: ['≈', 'Across several issues'], inference: ['◇', 'Interpretation'], disagreement: ['⇄', 'The sources disagree'], gap: ['?', 'Not in the archive'] };

export function Ask() {
  const { id } = useParams(), nav = useNavigate();
  const { state, toast } = useApp();
  const { years } = useYears();
  const [turns, setTurns] = useState<Turn[]>([]), [text, setText] = useState(''), [busy, setBusy] = useState(false), [from, setFrom] = useState(''), [to, setTo] = useState(''), [symbol, setSymbol] = useState(''), [term, setTerm] = useState('');
  const stocks = useApi<{ items: { id: string; symbol: string }[]; in_text: { symbol: string }[] }>('/stocks', { limit: 200 }), topics = useApi<{ items: { id: string; name: string; kind: string }[] }>('/topics', { kind: 'setup,method,indicator,psychology,cash,regime,market_topic,sector' });
  const symbols = [...new Set([...(stocks.data?.items ?? []), ...(stocks.data?.in_text ?? [])].map((s) => s.symbol).filter(Boolean))].sort();
  const threads = useApi<{ items: { id: string; title: string; updated_at: string; questions: number }[] }>('/ask/threads', undefined, { fresh: true });
  const saved = useApi<{ id: string; messages: { id: string; role: string; body: { text?: string; found?: Found; answer?: Answer | null } }[] }>(`/ask/threads/${id}`, undefined, { enabled: !!id, fresh: true });
  const bottom = useRef<HTMLDivElement>(null), mine = useRef<string | null>(null);
  const ai = state?.ai.answering;

  useEffect(() => { if (!id) { setTurns([]); mine.current = null; } }, [id]);
  useEffect(() => {
    if (!saved.data || saved.data.id !== id || mine.current === id) return;
    const out: Turn[] = [];
    let question = '';
    for (const m of saved.data.messages) if (m.role === 'reader') question = m.body.text!; else out.push({ id: m.id, question, found: m.body.found!, answer: m.body.answer ?? null, state: m.body.answer ? 'done' : 'off', note: m.body.answer ? undefined : 'No written answer was saved for this question.' });
    setTurns(out);
  }, [saved.data, id]);

  const put = (turn: string, change: Partial<Turn>) => setTurns((l) => l.map((t) => (t.id === turn ? { ...t, ...change } : t)));
  const write = async (turn: string) => {
    put(turn, { state: 'thinking', note: undefined });
    try { put(turn, { answer: await post<Answer>(`/ask/${turn}/compose`), state: 'done' }); } catch (e) { put(turn, { state: 'failed', note: (e as Error).message }); }
  };
  const ask = async (question: string) => {
    if (question.trim().length < 3 || busy) return;
    setBusy(true);
    try {
      const r = await post<{ thread_id: string; message_id: string; found: Found; ai: { ready: boolean; reason: string | null } }>('/ask', { question, thread_id: id, filters: { start: from || null, end: to || null, symbol: symbol || null, term: term || null } });
      setText('');
      mine.current = r.thread_id;
      setTurns((l) => [...(id ? l : []), { id: r.message_id, question, found: r.found, answer: null, state: r.ai.ready ? 'thinking' : 'off', note: r.ai.reason ?? undefined }]);
      if (r.thread_id !== id) nav(`/ask/${r.thread_id}`);
      void threads.refetch();
      setTimeout(() => bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
      if (r.ai.ready) void write(r.message_id);
    } catch (e) { toast('error', 'The question could not be asked', (e as Error).message); }
    setBusy(false);
  };
  if (state && !state.issues) return <Page area="Ask the archive" title="Ask Dan Zanger Archive" intro="Questions are answered from the newsletters only, with a link to every passage used."><EmptyArchive what="newsletters to search" /></Page>;
  const composer = (
    <form className="brackets composer" onSubmit={(e) => { e.preventDefault(); void ask(text); }}><i /><i /><i /><i />
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} placeholder={turns.length ? 'Ask a follow-up' : 'What do you want to know from the newsletters?'} aria-label="Your question" onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void ask(text); } }} maxLength={1200} />
      <div className="row"><Pick label="From" value={from || undefined} all="first year" options={years.map((y) => ({ id: String(y), name: String(y) }))} onChange={(v) => setFrom(v ?? '')} /><Pick label="to" value={to || undefined} all="last year" options={years.map((y) => ({ id: String(y), name: String(y) }))} onChange={(v) => setTo(v ?? '')} />{symbols.length > 0 && <Pick label="Stock" value={symbol || undefined} options={symbols.map((s) => ({ id: s, name: s }))} onChange={(v) => setSymbol(v ?? '')} />}{!!topics.data?.items.length && <Pick label="Topic" value={term || undefined} options={[...topics.data.items].sort((a, b) => a.name.localeCompare(b.name)).map((t) => ({ id: t.id, name: t.name }))} onChange={(v) => setTerm(v ?? '')} />}<button type="submit" className="btn solid" disabled={busy || text.trim().length < 3} style={{ marginLeft: 'auto' }}>{busy ? 'Searching' : 'Ask'}</button></div>
    </form>
  );
  return (
    <Page area="Ask the archive" title="Ask Dan Zanger Archive" intro={turns.length ? undefined : 'This searches what he wrote. It does not speak for him. Counts come from the database, and every sentence has to carry its source.'} actions={turns.length > 0 && <Go to="/ask" className="btn">New question</Go>}>
      {!turns.length && composer}
      {ai && !ai.ready && <p className="notice"><b aria-hidden>!</b><span>{ai.reason} You still get the passages and the exact counts for every question. <Go to="/quality#setup">How to switch it on</Go></span></p>}
      {id && !turns.length ? <Load q={saved}>{() => null}</Load> : null}
      {!turns.length && !id && <div className="cols wide-left">
        <div><h3>For example</h3><ul className="samples">{SAMPLES.map((s) => <li key={s}><button type="button" onClick={() => void ask(s)} disabled={busy}>{s}<I name="arrow" size={14} /></button></li>)}</ul></div>
        <div><h3>Earlier questions</h3>{threads.data?.items.length ? <ul className="samples">{threads.data.items.slice(0, 10).map((t) => <li key={t.id}><Go to={`/ask/${t.id}`}>{t.title}<small>{day(t.updated_at.slice(0, 10))}</small></Go></li>)}</ul> : <p className="soft">None yet. They are kept on this computer.</p>}<p className="soft" style={{ marginTop: 18 }}>Looking for exact words? <Go to="/search">Search the text yourself</Go>. That works without AI.</p></div>
      </div>}
      {turns.map((t, n) => <TurnView key={t.id} t={t} anchor={n === turns.length - 1 ? bottom : undefined} onAsk={(q) => void ask(q)} onRetry={() => void write(t.id)} ready={!!ai?.ready} />)}
      {turns.length > 0 && composer}
    </Page>
  );
}

/** What the reader narrowed the question to, in words. */
function limited(f: Found) {
  const l = f.limits, a = l?.start?.slice(0, 4), b = l?.end?.slice(0, 4);
  return l ? [a && b ? (a === b ? a : `${a} to ${b}`) : a ? `${a} and later` : b ? `up to ${b}` : null, l.symbol, l.term?.name].filter(Boolean).join(', ') : '';
}
const asCite = (e: Evidence, a?: number, b?: number): Cite => ({ id: e.key, record_id: '', field: null, quote: a != null ? e.text.slice(a, b) : e.text, char_start: a ?? null, char_end: b ?? null, matched: 'exact', role: 'supports', passage_id: e.passage_id, chart_id: null, page: e.page, printed: null, scanned: e.scanned ? 1 : 0, section: e.section, issue_id: e.issue_id, date: e.date, date_precision: e.precision, issue_title: null });

function TurnView({ t, anchor, onAsk, onRetry, ready }: { t: Turn; anchor?: React.RefObject<HTMLDivElement | null>; onAsk: (q: string) => void; onRetry: () => void; ready: boolean }) {
  const { openCite } = useApp();
  const f = t.found, evidence = (k: string) => f.evidence.find((e) => e.key === k), removed = Object.entries(t.answer?.removed ?? {});
  const used = new Set(t.answer?.blocks.flatMap((b) => b.cites) ?? []);
  const issues = new Set(f.evidence.map((e) => e.issue_id)).size;
  const chip = (k: string) => { const e = evidence(k); return e ? <button key={k} type="button" className="cite" onClick={() => openCite(asCite(e))}>{day(e.date, e.precision)}, p. {e.page}</button> : <a key={k} href={`#${t.id}${k}`} className="cite">table {k.slice(1)}</a>; };
  return (
    <article className="turn" ref={anchor}>
      <h2>{t.question}</h2>
      {limited(f) && <p className="soft small">Only {limited(f)}.</p>}
      <p className="soft small">{f.plan.follow_up ? 'Read as a follow-up. ' : ''}{f.evidence.length ? `${plural(f.evidence.length, 'passage')} from ${plural(issues, 'issue')}` : 'No passage found'}{f.calculated.length ? `, ${plural(f.calculated.length, 'calculation')} from the database` : ''}.{f.coverage.map((c) => ` ${c.start.slice(0, 4)}${c.end.slice(0, 4) !== c.start.slice(0, 4) ? ` to ${c.end.slice(0, 4)}` : ''}: ${plural(c.issues, 'issue')} in the archive.`).join('')}</p>
      {t.state === 'thinking' && <div className="thinking" role="status"><i /><i /><i /><span>Writing from the passages below. Each sentence is checked before you see it.</span></div>}
      {t.answer && t.answer.model && <div className="answer-blocks">{t.answer.blocks.map((b, i) => {
        const [glyph, label] = LABEL[b.kind] ?? LABEL.inference, e = b.kind === 'quote' ? evidence(b.cites[0]) : undefined;
        return <div key={i} className={`block ${b.kind}`}>{label && b.kind !== 'quote' && <span className="basis"><b aria-hidden>{glyph}</b>{label}</span>}{e ? <Quote cite={asCite(e, b.start, b.end)} size="m" /> : <p>{b.text} {b.cites.map(chip)}</p>}</div>;
      })}
        <p className="soft small">Written by {t.answer.model} from the passages shown here{removed.length ? `. ${plural(removed.reduce((a, [, n]) => a + n, 0), 'sentence')} ${removed.reduce((a, [, n]) => a + n, 0) === 1 ? 'was' : 'were'} taken out because ${removed.map(([why]) => ({ 'no valid source': 'no source supported them', 'quotation not on the page': 'the quotation is not on the page', 'number not in its source': 'a number is not in the source', malformed: 'they were unusable' }[why] ?? why)).join(', and ')}` : ''}.</p>
        {t.answer.follow_ups.length > 0 && <div className="tags">{t.answer.follow_ups.map((q) => <button type="button" key={q} className="tag" onClick={() => onAsk(q)}>{q}</button>)}</div>}</div>}
      {t.state === 'failed' && <p className="notice"><b aria-hidden>!</b><span>{t.note} <button type="button" className="linkish" onClick={onRetry}>Try again</button></span></p>}
      {t.state === 'off' && ready && <p><button type="button" className="btn" onClick={onRetry}>Write an answer from this evidence</button></p>}
      {f.calculated.map((c) => <div key={c.key} id={`${t.id}${c.key}`} className="paper calc"><h3>{c.title}</h3><p className="soft small">Calculated from the database. Trades he never published are not in it.</p><CalcView c={c} /></div>)}
      {f.evidence.length > 0 && <Fold title={t.answer ? 'The passages it was written from' : 'What he wrote about it'} count={f.evidence.length} open={!t.answer && t.state !== 'thinking'}><div className="evidence">{[...f.evidence].sort((a, b) => Number(used.has(b.key)) - Number(used.has(a.key))).map((e) => <div key={e.key} className={used.has(e.key) ? 'used' : ''}><button type="button" className="cite" onClick={() => openCite(asCite(e))}>{day(e.date, e.precision)}, p. {e.page}</button><p>{e.text}</p></div>)}</div></Fold>}
      {!!f.unheard?.length && f.evidence.length > 0 && !f.plan.terms.length && !f.plan.asked?.length && !f.plan.symbols.length && t.state !== 'done' && <p className="soft">{f.unheard.length === 1 ? 'This word appears' : 'These words appear'} nowhere in the archive: {f.unheard.join(', ')}.</p>}
      {f.limits?.outside && <div className="state"><strong>The question is about other years</strong><p>It asks about a time outside {limited(f)}. Choose more years, or ask about those.</p></div>}
      {!f.limits?.outside && !f.evidence.length && !f.calculated.length && <div className="state"><strong>The archive has nothing on this</strong><p>{f.unheard?.length ? `${f.unheard.length === 1 ? 'This word appears' : 'These words appear'} in no newsletter: ${f.unheard.join(', ')}.` : 'No passage deals with it.'} That is the answer. Nothing is filled in from elsewhere.</p></div>}
    </article>
  );
}

function CalcView({ c }: { c: Calculated }) {
  const [all, setAll] = useState(false);
  const d = c.data;
  if (c.view === 'trades' && d.rows) {
    const rows = d.rows as unknown as LossRow[];
    if (!rows.length) return <p>No documented trade fits.</p>;
    return <><div className="table-wrap"><table><thead><tr><th>Stock</th><th>Bought</th><th>Sold</th><th className="n">Return</th><th className="n">R</th><th>Result</th><th>What he says happened</th></tr></thead><tbody>{(all ? rows : rows.slice(0, 12)).map((r) => <tr key={r.id}><td><Go to={`/trades/${r.id}`} className="ticker">{r.symbol}</Go></td><td>{day(r.entry ?? r.first_seen)}</td><td>{r.exit ? day(r.exit) : <span className="value none">not known</span>}</td><td className="n">{pct(r.return_pct, { signed: true })}</td><td className="n">{rr(r.r)}</td><td><OutcomeMark outcome={r.outcome} /></td><td>{r.why ?? <span className="value none">not stated</span>}</td></tr>)}</tbody></table></div>{rows.length > 12 && !all && <button type="button" className="btn" onClick={() => setAll(true)}>Show all {rows.length}</button>}</>;
  }
  if (c.view === 'groups' && d.rows) return <><div className="table-wrap"><table><thead><tr><th>{cap(d.by === 'regime' ? 'market' : d.by ?? '')}</th><th className="n">Trades</th><th className="n">Win rate</th><th className="n">Average return</th><th className="n">Average R</th></tr></thead><tbody>{(d.rows as unknown as Breakdown['rows']).map((r) => <tr key={r.key}><td>{r.name}</td><td className="n">{r.trades}</td><td className="n">{pct(r.win_rate, { digits: 0 })} <small>of {r.decided}</small></td><td className="n">{pct(r.average_return, { signed: true })} <small>({r.with_return})</small></td><td className="n">{rr(r.average_r)} <small>({r.with_r})</small></td></tr>)}</tbody></table></div>{d.note && <p className="soft small">{d.note}</p>}</>;
  if (d.stats) return <div className="stats">{Object.values(d.stats).map((s) => <StatTile key={s.key} s={s} />)}</div>;
  return null;
}
export { TradeLine };
