import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { PriceChart, type Bar } from '../charts/PriceChart';
import { Choice, Empty, EmptyArchive, I, Load, NoneHere, OutcomeMark, Page, Quote, Section, STANCE, Wrong } from '../kit/ui';
import { get, post, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, eventName, num, pct, plural, price, rr } from '../lib/format';
import { Go, useGo, useParam } from '../lib/period';
import { useTheme } from '../lib/theme';
import type { Cite, Outcome } from '../lib/types';
import GoalRings from '../notion/GoalRings';

type Kind = 'flashcard' | 'quiz' | 'scenario' | 'chart';
interface TopicRow { topic: string; kinds: Partial<Record<Kind, number>>; total: number; seen: number; due: number; known: number; hard: number }
interface Home { topics: TopicRow[]; totals: Record<Kind, { total: number; seen: number; due: number; known: number }>; days: { day: string; n: number; correct: number | null; graded: number }[]; missing: { kind: Kind; why: string }[]; hard: number }
const NAME: Record<Kind, string> = { flashcard: 'Flashcards', quiz: 'Quizzes', scenario: 'His decisions', chart: 'Chart reading' };
const ABOUT: Record<Kind, string> = { flashcard: 'A sentence with the key word missing, or a question about what he said.', quiz: 'Tell trades from ideas, name the setup, work out the risk.', scenario: 'A real moment before a real decision. What would you do?', chart: 'A chart that stops the day before he bought. Read it, then see what he did.' };
const KINDS = Object.keys(NAME) as Kind[];

export function Learn() {
  const q = useApi<Home>('/learn', undefined, { fresh: true }), cases = useApi<{ items: unknown[] }>('/study/cases');
  const { state } = useApp(), theme = useTheme(), go = useGo();
  if (state && !state.issues) return <Page area="Practice" title="Practise on the real thing"><EmptyArchive what="exercises" /></Page>;
  return (
    <Page area="Practice" title="Practise on the real thing" intro="Every exercise is made from his own words and documented trades. The answer stays hidden, and nothing dated after the question is shown before you reply.">
      <Load q={q} lines={10}>{(d) => {
        const all = KINDS.reduce((a, k) => a + d.totals[k].total, 0), due = KINDS.reduce((a, k) => a + d.totals[k].due, 0);
        if (!all) return <NoneHere what="exercises" hint="Exercises are made from trades, rules and charts. None of the issues read so far gives enough to ask about." />;
        return <>
          <div className="cols wide-left">
            <div className="modes">{KINDS.map((k) => { const t = d.totals[k], missing = d.missing.find((m) => m.kind === k); return <button key={k} type="button" disabled={!t.total} onClick={() => go(`/learn/session?kind=${k}`)}><b>{NAME[k]}</b><span>{missing ? missing.why : ABOUT[k]}</span><small>{t.total ? `${num(t.total)} ready${t.due ? `, ${t.due} due` : ''}` : 'none yet'}</small></button>; })}</div>
            <div className="stack">
              <GoalRings theme={theme} accent={theme === 'dark' ? '#c9ccb8' : '#3b4330'} title="Seen so far" goals={(['flashcard', 'quiz', 'scenario'] as const).map((k) => ({ label: { flashcard: 'Cards', quiz: 'Quizzes', scenario: 'Decisions' }[k], value: d.totals[k].seen, target: Math.max(1, d.totals[k].total) }))} />
              <div className="row"><button type="button" className="btn solid" onClick={() => go(due ? '/learn/session?mode=due' : '/learn/session')}>{due ? `Review ${plural(due, 'card')} due today` : 'Start a mixed round'}</button>{d.hard > 0 && <button type="button" className="btn" onClick={() => go('/learn/session?mode=hard')}>{plural(d.hard, 'hard one')} again</button>}{!!cases.data?.items.length && <Go to="/cases?tab=decide" className="btn">{plural(cases.data.items.length, 'whole case')} to think through</Go>}</div>
              {d.days.length > 0 && <p className="soft">{plural(d.days.reduce((a, x) => a + x.n, 0), 'reply', 'replies')} on {plural(d.days.length, 'day')}. Kept on this computer.</p>}
            </div>
          </div>
          <Section title="By topic" note="Pick what you want to understand better."><div className="table-wrap"><table><thead><tr><th>Topic</th>{KINDS.map((k) => <th key={k} className="n only-wide">{NAME[k]}</th>)}<th className="n only-narrow">Exercises</th><th className="n">Seen</th><th className="n">Known</th><th /></tr></thead><tbody>{d.topics.map((t) => <tr key={t.topic}><td>{t.topic}</td>{KINDS.map((k) => <td key={k} className="n only-wide">{t.kinds[k] ?? ''}</td>)}<td className="n only-narrow">{t.total}</td><td className="n">{t.seen || ''}</td><td className="n" title="Remembered for at least a week">{t.known || ''}</td><td className="n"><button type="button" className="linkish" onClick={() => go(`/learn/session?topic=${encodeURIComponent(t.topic)}`)}>{t.due ? `Review ${t.due}` : 'Practise'}</button></td></tr>)}</tbody></table></div></Section>
        </>;
      }}</Load>
    </Page>
  );
}

/* ───────────────────────────── one round ───────────────────────────── */
interface Item { id: string; kind: Kind; topic: string; topic_id: string | null; prompt: Record<string, unknown>; cutoff: string | null; state: { seen: number } | null }
interface Reveal { answer: Record<string, unknown>; correct: boolean | null; state: { interval_days: number; due_on: string } | null; cites: Record<string, Cite>; bars: Bar[] }

export function Session() {
  const { id } = useParams();
  const [q] = useSearchParams();
  const [queue, setQueue] = useState<Item[] | null>(null), [at, setAt] = useState(0), [left, setLeft] = useState(0), [error, setError] = useState(''), [score, setScore] = useState({ right: 0, marked: 0, done: 0 }), [seen] = useState<string[]>([]);
  const ids = q.get('ids'), kind = q.get('kind') ?? '', topic = q.get('topic') ?? '', mode = q.get('mode') ?? 'mixed';
  const load = useCallback(async () => {
    setError('');
    try {
      if (id || ids) { const items = await Promise.all((id ? [id] : ids!.split(',')).map((i) => get<Item>(`/learn/items/${i}`))); setQueue(items); setLeft(items.length); }
      else { const r = await get<{ items: Item[]; left: number }>('/learn/next', { kind, topic, mode, limit: 12, skip: seen.join(',') }); setQueue(r.items); setLeft(r.left); }
      setAt(0);
    } catch (e) { setError((e as Error).message); }
  }, [id, ids, kind, topic, mode, seen]);
  useEffect(() => { void load(); }, [load]);
  const item = queue?.[at];
  const next = (r: { correct: boolean | null }) => { if (item) seen.push(item.id); setScore((s) => ({ right: s.right + (r.correct ? 1 : 0), marked: s.marked + (r.correct === null ? 0 : 1), done: s.done + 1 })); if (queue && at + 1 < queue.length) setAt(at + 1); else if (id || ids) setQueue([]); else void load(); window.scrollTo({ top: 0 }); };
  return (
    <Page area="Practice" back={{ to: '/learn', label: 'Practice' }} facts={[item && NAME[item.kind], item?.topic, score.done > 0 && `${score.done} done${score.marked ? `, ${score.right} of ${score.marked} right` : ''}`]} title={item ? { flashcard: item.prompt.style === 'blank' ? 'What belongs here?' : 'Do you remember?', quiz: String(item.prompt.question ?? 'Question'), scenario: 'What would you do?', chart: 'Read this chart' }[item.kind] : 'Practice round'}>
      {error && <Wrong error={error} retry={() => void load()} />}
      {queue && !item && <Empty title={score.done ? 'That was all of them' : mode === 'due' ? 'Nothing is due today' : 'Nothing here to practise'} action={<div className="row"><Go to="/learn" className="btn solid">Back to practice</Go>{mode !== 'all' && !id && !ids && <Go to={`/learn/session?mode=all${kind ? `&kind=${kind}` : ''}${topic ? `&topic=${encodeURIComponent(topic)}` : ''}`} className="btn">Go through everything again</Go>}</div>}>{score.done ? `${plural(score.done, 'exercise')} done${score.marked ? `, ${score.right} of ${score.marked} marked right` : ''}. Cards you were unsure about come back sooner.` : 'Try another topic or kind.'}</Empty>}
      {item && <Exercise key={item.id} item={item} onNext={next} left={left - at - 1} />}
    </Page>
  );
}

function Exercise({ item, onNext, left }: { item: Item; onNext: (r: { correct: boolean | null }) => void; left: number }) {
  const [reveal, setReveal] = useState<Reveal | null>(null), [busy, setBusy] = useState(false), [given, setGiven] = useState<unknown>(null);
  const { toast } = useApp();
  const answer = async (response: unknown, grade?: number) => {
    setBusy(true);
    try { const r = await post<Reveal>(`/learn/items/${item.id}/answer`, { response, grade }); if (grade !== undefined && item.kind !== 'quiz') onNext({ correct: item.kind === 'flashcard' ? grade > 0 : null }); else { setGiven(response); setReveal(r); } } catch (e) { toast('error', 'Your reply was not saved', (e as Error).message); }
    setBusy(false);
  };
  const props = { item, reveal, busy, given, answer };
  return (
    <div className="exercise">
      {item.kind === 'flashcard' ? <Card {...props} /> : item.kind === 'quiz' ? <Quiz {...props} /> : item.kind === 'scenario' ? <Scenario {...props} /> : <ChartTask {...props} />}
      {reveal && item.kind === 'quiz' && <div className="row"><button type="button" className="btn solid" autoFocus onClick={() => onNext({ correct: reveal.correct })}>Next</button><span className="soft">{reveal.state && (reveal.state.interval_days < 1 ? 'Comes back today.' : `Comes back on ${day(reveal.state.due_on)}.`)}</span></div>}
      {reveal && item.kind !== 'quiz' && <Grade busy={busy} onGrade={(g) => void answer(given, g)} kind={item.kind} />}
      <p className="soft small">{left > 0 ? `${num(left)} more like this are waiting.` : 'This is the last one.'}</p>
    </div>
  );
}
interface P { item: Item; reveal: Reveal | null; busy: boolean; given: unknown; answer: (response: unknown, grade?: number) => Promise<void> }

function Grade({ onGrade, busy, kind }: { onGrade: (g: number) => void; busy: boolean; kind: Kind }) {
  const own = kind === 'flashcard';
  const options: [number, string, string][] = own ? [[0, 'Did not know', 'comes back today'], [1, 'Hard', 'tomorrow'], [2, 'Knew it', 'in a day or more'], [3, 'Easy', 'in several days']] : [[0, 'Show it again soon', 'comes back today'], [2, 'I learned something', 'later'], [3, 'That was clear', 'much later']];
  useEffect(() => { const key = (e: KeyboardEvent) => { const n = Number(e.key) - 1; if (!(e.target as HTMLElement).closest('input, textarea, dialog') && options[n]) onGrade(options[n][0]); }; window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key); });
  return <div className="grade"><h3>{own ? 'How well did you know it?' : 'What should happen with this one?'}</h3><div className="row">{options.map(([g, name, when], i) => <button key={g} type="button" className="btn" disabled={busy} onClick={() => onGrade(g)}><kbd>{i + 1}</kbd>{name}<small>{when}</small></button>)}</div></div>;
}
const Source = ({ a, cites }: { a: Record<string, unknown>; cites: Record<string, Cite> }) => { const c = cites[a.citation_id as string]; return c ? <div className="source"><h3>Where it comes from</h3><Quote cite={c} />{a.context ? <p className="soft">{a.context as string}</p> : null}{a.episode_id ? <Go to={`/trades/${a.episode_id}`} className="btn">See the whole trade</Go> : null}</div> : a.episode_id ? <Go to={`/trades/${a.episode_id}`} className="btn">See the whole trade</Go> : null; };

function Card({ item, reveal, busy, answer }: P) {
  const p = item.prompt as { style: string; text: string; published_on: string | null }, a = reveal?.answer as { answer: string; explanation: string; qualifiers: string | null; exceptions: string | null } | undefined;
  return (
    <div className={`flash${reveal ? ' turned' : ''}`}>
      <div className="flash-face paper">
        {p.style === 'blank' ? <p className="flash-text">{p.text.split('_____').map((t, i) => <span key={i}>{i > 0 && <b className={reveal ? 'filled' : ''}>{reveal ? a!.answer : '      '}</b>}{t}</span>)}</p> : <p className="flash-text">{p.text}</p>}
        {p.published_on && <small className="mono">{day(p.published_on)}</small>}
        {!reveal && <button type="button" className="btn solid" disabled={busy} autoFocus onClick={() => void answer(null)}>Show the answer</button>}
        {reveal && a && <div className="flash-back">{p.style !== 'blank' && <p className="said">{a.answer}</p>}{p.style === 'blank' && a.explanation && <p className="soft">{a.explanation}</p>}{a.qualifiers && <p className="soft">Only if: {a.qualifiers}</p>}{a.exceptions && <p className="soft">Except: {a.exceptions}</p>}<Source a={reveal.answer} cites={reveal.cites} /></div>}
      </div>
    </div>
  );
}

/** Options that unfold with a drawn check, after the Choice section. */
function Options({ options, given, right, busy, onPick }: { options: string[]; given: unknown; right?: string; busy: boolean; onPick: (o: string) => void }) {
  return <div className="options" role="radiogroup" aria-label="Your answer">{options.map((o, i) => <button key={o} type="button" role="radio" aria-checked={given === o} disabled={busy || given !== null} className={given !== null && right !== undefined ? (o === right ? 'right' : o === given ? 'wrong' : 'rest') : given === o ? 'chosen' : ''} onClick={() => onPick(o)}><kbd>{i + 1}</kbd><span>{o}</span><svg viewBox="0 0 24 24" aria-hidden><path d={given !== null && o === given && right !== undefined && o !== right ? 'M6 6L18 18M18 6L6 18' : 'M5 12.5L10 17.5L19 7'} /></svg></button>)}</div>;
}
function useDigits(options: string[], on: boolean, pick: (o: string) => void) {
  useEffect(() => { if (!on) return; const key = (e: KeyboardEvent) => { const o = options[Number(e.key) - 1]; if (o && !(e.target as HTMLElement).closest('input, textarea, dialog')) pick(o); }; window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key); });
}

function Quiz({ item, reveal, busy, given, answer }: P) {
  const p = item.prompt as { quote?: string; note?: string; situation?: string; dates?: string; published_on?: string | null; options: string[] }, a = reveal?.answer as { correct: string; explanation: string; quote?: string } | undefined;
  useDigits(p.options, !reveal && !busy, (o) => void answer(o));
  return (
    <>
      {p.quote && <div className="paper"><p className="flash-text small">{p.quote.includes('_____') ? p.quote.split('_____').map((t, i) => <span key={i}>{i > 0 && <b className={reveal ? 'filled' : ''}>{reveal ? a!.correct : '     '}</b>}{t}</span>) : <mark>{p.quote}</mark>}</p>{p.published_on && <small className="mono">{day(p.published_on)}</small>}</div>}
      {p.situation && <div className="paper"><p className="flash-text small">{cap(p.situation)}.</p>{p.dates && <small className="mono">{p.dates.replace(/\d{4}-\d{2}-\d{2}/g, (d) => day(d))}</small>}</div>}
      {p.note && <p className="soft">{p.note}</p>}
      <Options options={p.options} given={reveal ? given : null} right={a?.correct} busy={busy} onPick={(o) => void answer(o)} />
      {reveal && a && <div className={`told ${reveal.correct ? 'yes' : 'no'}`} role="status"><h2>{reveal.correct ? 'Right' : 'Not this time'}</h2><p>{a.explanation}</p><Source a={reveal.answer} cites={reveal.cites} /></div>}
    </>
  );
}

interface Known { type: string; date: string | null; price: string | null; executed: string }
function Scenario({ item, reveal, busy, given, answer }: P) {
  const p = item.prompt as unknown as { symbol: string; company: string | null; direction: string; cutoff: string; options: string[]; known: Known[]; market: { headline: string; published_on: string; what: string; assessment: string | null; stance: string }[]; ideas: { headline: string; published_on: string }[] };
  const a = reveal?.answer as unknown as { did: string; event: { type: string; date: string; price: string | null; rationale: string | null }; why: { answer: string; basis: string; citation_id: string | null }[]; later: { type: string; date: string | null; price: string | null }[]; outcome: Outcome; return_pct: number | null; r: number | null; note: string; episode_id: string } | undefined;
  useDigits(p.options, !reveal && !busy, (o) => void answer(o));
  return (
    <>
      <div className="cut"><span>It is</span><strong>{day(p.cutoff, 'day', true)}</strong><span>You know nothing that came later.</span></div>
      <div className="cols">
        <div className="paper stack"><h3>{p.symbol}{p.company && p.company !== p.symbol ? `, ${p.company}` : ''}</h3>{p.known.length ? <ul className="plan">{p.known.map((k, i) => <li key={i}><span>{eventName(k.type, p.direction)}{k.date ? `, ${day(k.date)}` : ''}</span><b>{k.price ?? 'no price'}</b></li>)}</ul> : <p className="soft">No position yet.</p>}{p.ideas.map((i, n) => <p key={n} className="soft">{day(i.published_on)}: {i.headline}</p>)}</div>
        <div className="paper stack"><h3>What he says about the market</h3>{p.market.length ? p.market.map((m, i) => <p key={i}><span className={`stance ${m.stance}`}>{STANCE[m.stance]}</span> <span className="mono small">{day(m.published_on)}</span><br />{m.what}{m.assessment ? ` ${m.assessment}` : ''}</p>) : <p className="soft">Nothing is in the archive from the weeks before.</p>}</div>
      </div>
      <Options options={p.options} given={given} busy={busy || !!reveal} onPick={(o) => void answer(o)} />
      {reveal && a && <div className="told" role="status"><h2>{given === a.did ? 'So did he' : 'He decided otherwise'}: {a.did.toLowerCase()}</h2><p>{eventName(a.event.type, p.direction)}{a.event.price ? ` ${a.event.price}` : ''} on {day(a.event.date, 'day', true)}{a.event.rationale ? `, ${a.event.rationale.replace(/^because /, 'because ')}` : ''}.</p>
        {a.why.length ? a.why.map((w, i) => <div key={i}><p className="said">{w.answer}</p></div>) : <p className="soft">He does not say why.</p>}
        <Source a={reveal.answer} cites={reveal.cites} />
        <div className="after"><h3>What happened afterwards</h3><ul className="plan">{a.later.map((l, i) => <li key={i}><span>{eventName(l.type, p.direction)}{l.date ? `, ${day(l.date)}` : ''}</span><b>{l.price ?? ''}</b></li>)}</ul><p className="row"><OutcomeMark outcome={a.outcome} />{a.return_pct != null && <span>{pct(a.return_pct, { signed: true })}</span>}{a.r != null && <span>{rr(a.r)}</span>}</p><p className="soft">{a.note}</p></div></div>}
    </>
  );
}

function ChartTask({ item, reveal, busy, given, answer }: P) {
  const p = item.prompt as unknown as { direction: string; cutoff: string; source: string; adjustment: string };
  const q = useApi<{ bars: Bar[] }>(`/learn/items/${item.id}/bars`);
  const [entry, setEntry] = useState<number | null>(null), [stop, setStop] = useState<number | null>(null), [active, setActive] = useState<'entry' | 'stop'>('entry'), [seen, setSeen] = useState('');
  const a = reveal?.answer as unknown as { symbol: string; company: string | null; entry: { date: string; price: number; printed: string }; stop: { price: number; printed: string } | null; setups: string[]; outcome: Outcome } | undefined;
  const mine = (given ?? { entry, stop, seen }) as { entry: number | null; stop: number | null; seen: string };
  const last = q.data?.bars[q.data.bars.length - 1]?.[4] ?? null;
  const markers = a ? [{ event: 'e', type: 'entry', executed: 'yes', date: a.entry.date, published_on: null, printed: a.entry.printed, low: a.entry.price, high: a.entry.price, approximate: false }, ...(a.stop ? [{ event: 's', type: 'initial_stop', executed: 'unknown', date: a.entry.date, published_on: null, printed: a.stop.printed, low: a.stop.price, high: a.stop.price, approximate: false }] : [])] : [];
  const gap = (x: number | null, y: number | undefined): ReactNode => (x == null || y == null ? 'not set' : `${price(x)}, ${pct(((x - y) / y) * 100, { signed: true })} from his`);
  return (
    <>
      <p className="soft">The chart ends on {day(p.cutoff, 'day', true)}. The stock stays unnamed until you reply, so that you read the chart and not your memory.{p.direction === 'short' ? ' He sold this one short.' : ''}</p>
      <div className={`plate wipe${reveal ? ' open' : ''}`}><Load q={q}>{(d) => <PriceChart bars={reveal ? reveal.bars : d.bars} markers={markers} direction={p.direction} cutoff={reveal ? d.bars[d.bars.length - 1][0] : undefined} picks={[{ id: 'entry', label: p.direction === 'short' ? 'You sell short' : 'You buy', value: mine.entry, tone: 'win' }, { id: 'stop', label: 'Your stop', value: mine.stop, tone: 'loss' }]} active={reveal ? undefined : active} onPick={reveal ? undefined : (id, v) => (id === 'entry' ? setEntry(v) : setStop(v))} height={440} />}</Load></div>
      {!reveal ? <div className="task">
        <div className="row"><Choice label="What to set" value={active} onChange={(v) => { setActive(v); if (v === 'stop' && stop === null && last) setStop(last * (p.direction === 'short' ? 1.05 : 0.95)); if (v === 'entry' && entry === null && last) setEntry(last); }} options={[{ id: 'entry', name: p.direction === 'short' ? 'Where you sell short' : 'Where you buy' }, { id: 'stop', name: 'Your first stop' }]} /><span className="soft">Drag on the chart, or use the up and down keys.</span></div>
        <label>What do you see? Pattern, volume, warning signs<textarea rows={2} value={seen} onChange={(e) => setSeen(e.target.value)} maxLength={2000} /></label>
        <button type="button" className="btn solid" disabled={busy || !q.data} onClick={() => void answer({ entry, stop, seen })}>Show what he did<I name="arrow" size={14} /></button>
      </div> : a && <div className="told" role="status"><h2>{a.symbol}{a.company && a.company !== a.symbol ? <small className="title-note">{a.company}</small> : null}</h2>
        <div className="table-wrap"><table><thead><tr><th /><th>He</th><th>You</th></tr></thead><tbody><tr><td>{p.direction === 'short' ? 'Sold short' : 'Bought'}</td><td>{a.entry.printed} on {day(a.entry.date)}</td><td>{gap(mine.entry, a.entry.price)}</td></tr><tr><td>First stop</td><td>{a.stop ? a.stop.printed : 'not documented'}</td><td>{a.stop ? gap(mine.stop, a.stop.price) : mine.stop ? price(mine.stop) : 'not set'}</td></tr><tr><td>What he calls it</td><td>{a.setups.join(', ') || 'he names no setup'}</td><td>{mine.seen || 'nothing written'}</td></tr><tr><td>Result</td><td><OutcomeMark outcome={a.outcome} /></td><td /></tr></tbody></table></div>
        <p className="soft">His choice is one possible answer. Prices come from {p.source}; they are not part of the newsletter.</p><Source a={reveal.answer} cites={reveal.cites} /></div>}
    </>
  );
}
export { cap, useParam };
