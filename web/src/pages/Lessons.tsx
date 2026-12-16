import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { YearDots } from '../charts/basic';
import { TradeLine } from '../kit/trades';
import { Basis, Choice, CiteChip, Find, Fold, Load, NoneHere, OutcomeMark, Page, Pager, Pick, Quote, RecordCard, Rise, Section } from '../kit/ui';
import { useApi } from '../lib/api';
import { cap, day, KINDS, plural, sameWords, topicPath, words } from '../lib/format';
import { Go, useGo, useParam } from '../lib/period';
import type { Cite, Outcome, Paged, Precision, Principle, Rec, Topic, Trade } from '../lib/types';
import { TopicEntry, useYears } from './Topics';

export function Lessons() {
  const [tab, setTab] = useParam('tab', 'rules');
  return (
    <Page area="Lessons and rules" title={tab === 'rules' ? 'Rules he keeps coming back to' : tab === 'rants' ? 'When he raises his voice' : 'Everything he teaches'} intro={tab === 'rules' ? 'Ideas he repeats, gathered into one rule each, with every time he said it. How often is a count. How important is a judgement, and its reason is shown.' : tab === 'rants' ? 'Warnings, strong opinions and rants in full. The original issue is one click away, because the tone lives in the context.' : 'Tips, warnings, lessons and opinions, sorted onto shelves. Nothing is left out for being small.'}
      actions={<Choice label="Show" value={tab} onChange={setTab} options={[{ id: 'rules', name: 'Rules' }, { id: 'library', name: 'Library' }, { id: 'rants', name: 'Rants and warnings' }]} />}>
      {tab === 'rules' ? <Rules /> : tab === 'rants' ? <Notes fixed={{ kind: 'rant,warning,opinion' }} /> : <Library />}
    </Page>
  );
}

const SORTS = [{ id: 'recurrence', name: 'How often' }, { id: 'support', name: 'Best supported' }, { id: 'importance', name: 'Most important' }, { id: 'longest', name: 'Most years' }, { id: 'oldest', name: 'Earliest' }];
function Rules() {
  const [sort, setSort] = useParam('sort', 'recurrence'), [topic, setTopic] = useParam('topic'), [q, setQ] = useParam('q'), [page, setPage] = useParam('page', '1');
  const data = useApi<Paged<Principle> & { topics: { id: string; name: string; n: number }[]; how: Record<string, string> }>('/principles', { sort, topic, q, limit: 30, offset: (Number(page) - 1) * 30 }, { period: true });
  const { years, empty } = useYears();
  return (
    <Load q={data} lines={10}>{(d) => <>
      <div className="filters"><Find value={q} onChange={setQ} placeholder="Words in the rule" /><Pick label="Topic" value={topic || undefined} onChange={setTopic} options={d.topics.map((t) => ({ id: t.id, name: t.name, n: t.n }))} /><span style={{ marginLeft: 'auto' }}><Choice label="Sort by" value={sort} onChange={setSort} options={SORTS} /></span></div>
      {!d.total ? <NoneHere what="rules" clear={topic || q ? () => { setTopic(null); setQ(null); } : undefined} hint="A rule needs the same idea in at least two issues." /> : <ol className="rulebook">{d.items.map((r, n) => (
        <Rise key={r.id} delay={Math.min(n, 5) * 45}><li>
          <span className="rule-no">{d.offset + n + 1}</span>
          <div><Go to={`/lessons/rule/${r.id}`} className="rule-title">{r.basis === 'his_words' ? <mark>{r.statement}</mark> : r.statement}</Go><div className="row small">{r.topic && r.topic_id && <Go to={topicPath({ id: r.topic_id, kind: r.topic_id.split(':')[0] })} className="tag">{r.topic}</Go>}<span>{plural(r.issues, 'issue')}</span>{r.trades > 0 && <span>{plural(r.trades, 'trade')} as examples</span>}{(r.relations.contradicts ?? 0) > 0 && <span>contradicted {r.relations.contradicts === 1 ? 'once' : `${r.relations.contradicts} times`}</span>}{(r.relations.exception ?? 0) > 0 && <span>{plural(r.relations.exception, 'exception')}</span>}<span title={r.importance_reason ?? undefined}>{{ core: 'Core to his method', useful: 'Useful', minor: 'Minor' }[r.importance]}</span></div></div>
          <YearDots years={years} empty={empty} on={new Set(r.years)} />
        </li></Rise>
      ))}</ol>}
      <Pager total={d.total} offset={d.offset} limit={d.limit} what="rule" onChange={(n) => setPage(String(n))} />
      <p className="soft">{d.how[sort] ?? d.how.recurrence} {d.how.warning}</p>
    </>}</Load>
  );
}

function Library() {
  const q = useApi<{ items: Topic[]; empty: { id: string; name: string }[] }>('/lessons', undefined, { period: true });
  return <>
    <Load q={q} lines={10}>{(d) => !d.items.length ? <NoneHere what="lessons" /> : <><div className="topics">{d.items.map((t, n) => <Rise key={t.id} delay={(n % 2) * 70}><TopicEntry t={t} /></Rise>)}</div>{d.empty.length > 0 && <Fold title="Shelves that are still empty" count={d.empty.length}><p className="soft">{d.empty.map((e) => e.name).join(', ')}</p></Fold>}</>}</Load>
    <Section title="Search the library"><Notes fixed={{ domain: 'methodology,psychology,cash,lesson,decision,other' }} /></Section>
  </>;
}

/** Any notes, with the filters that make sense for them. */
export function Notes({ fixed }: { fixed: Record<string, string> }) {
  const [q, setQ] = useParam('q'), [kind, setKind] = useParam('kind'), [who, setWho] = useParam('speaker'), [sort, setSort] = useParam('sort', 'importance'), [page, setPage] = useParam('page', '1');
  const data = useApi<Paged<Rec> & { facets: { kinds: Record<string, number> } }>('/notes', { ...fixed, ...(kind ? { kind } : {}), q, speaker: who, sort, limit: 24, offset: (Number(page) - 1) * 24 }, { period: true });
  return (
    <Load q={data}>{(d) => <>
      <div className="filters"><Find value={q} onChange={setQ} placeholder="Words in what he wrote" /><Pick label="Kind" value={kind || undefined} onChange={setKind} options={Object.entries(d.facets.kinds).map(([id, n]) => ({ id, name: cap(words(id)), n }))} /><Pick label="Said by" value={who || undefined} onChange={setWho} options={[{ id: 'dan', name: 'him' }, { id: 'other', name: 'others he quotes' }]} /><span style={{ marginLeft: 'auto' }}><Choice label="Sort by" value={sort} onChange={setSort} options={[{ id: 'importance', name: 'Important first' }, { id: 'recurrence', name: 'Most repeated' }, { id: 'newest', name: 'Newest' }, { id: 'oldest', name: 'Oldest' }]} /></span></div>
      {d.total ? <div className="records two">{d.items.map((r) => <RecordCard key={r.id} r={r} />)}</div> : <NoneHere what="entries" clear={q || kind || who ? () => { setQ(null); setKind(null); setWho(null); } : undefined} />}
      <Pager total={d.total} offset={d.offset} limit={d.limit} what="entry" onChange={(n) => setPage(String(n))} />
    </>}</Load>
  );
}

interface RuleData extends Principle { members: (Rec & { relation: string })[]; repeat_issues: { issue_id: string; published_on: string | null; passage_id: string }[]; trade_examples: Trade[]; wording: { quote: string; date: string | null; record_id: string; changed: boolean }[] }
const RELATION: [string, string][] = [['supports', 'Every time he says it'], ['variation', 'With a twist'], ['exception', 'Exceptions'], ['contradicts', 'Where he says the opposite']];
export function Rule() {
  const { id } = useParams();
  const q = useApi<RuleData>(`/principles/${id}`);
  const { years, empty } = useYears();
  return (
    <Load q={q} lines={10}>{(r) => (
      <Page area="Lessons and rules" back={{ to: '/lessons', label: 'Rules' }} facts={[plural(r.issues, 'issue'), `${day(r.first)} to ${day(r.last)}`, r.topic]} title={<span className="rule-page">{r.basis === 'his_words' ? <mark>{r.statement}</mark> : r.statement}</span>}
        intro={<span className="row"><Basis type={r.basis} />{r.basis === 'his_words' ? 'His clearest version of it.' : 'One sentence for what the passages below have in common.'}</span>} actions={<><Go to={`/graph?type=principle&id=${r.id}`} className="btn">Connections</Go>{r.topic_id && <Go to={`/learn/session?topic=${encodeURIComponent(r.topic_id)}`} className="btn solid">Practise the topic</Go>}</>}>
        <p className="topic-years"><YearDots years={years} empty={empty} on={new Set(r.years)} /><span className="soft">{cap({ core: 'core to his method', useful: 'useful', minor: 'a minor point' }[r.importance] ?? r.importance)}{r.importance_reason ? `: ${r.importance_reason}` : ''}</span></p>
        <div className="cols wide-left">
          <div>
            {r.wording.length > 1 && <Section title="How the wording changed"><ol className="wording">{r.wording.slice(0, 12).map((w) => <li key={w.record_id}><time>{day(w.date)}</time><Quote text={w.quote} size="s" chip={false} /></li>)}</ol></Section>}
            {RELATION.map(([k, title]) => { const rows = r.members.filter((m) => m.relation === k); return rows.length > 0 && <Section key={k} title={title} note={k === 'supports' && r.repeats ? `The same paragraph was also printed in ${plural(r.repeats, 'more issue')}.` : undefined}><Times rows={rows} /></Section>; })}
          </div>
          <div>
            <Section title="Trades as examples" note="Documented trades in stocks he named when he said it.">{r.trade_examples.map((t) => <TradeLine key={t.id} t={t} />)}{!r.trade_examples.length && <p className="soft">He named no stock he traded when he said it.</p>}</Section>
            <Section title="How it was counted"><p className="soft">{plural(r.issues, 'issue')} say it{r.repeats ? `, ${r.repeats} of them by reprinting the same paragraph` : ''}. One issue counts once, and copies of an issue count as one. {r.made_by === 'rule' ? 'The passages were grouped by shared topic and similar wording.' : 'The passages were grouped by AI from entries that had already been checked against the page.'} Saying something often shows he believed it. It does not prove that it works.</p></Section>
          </div>
        </div>
      </Page>
    )}</Load>
  );
}
function Times({ rows }: { rows: Rec[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 6);
  return <><ol className="times">{shown.map((m) => <li key={m.id}>{m.cites[0] ? <CiteChip cite={m.cites[0]} short /> : day(m.date)}<div><Quote cite={m.cites[0]} size="s" chip={false} />{m.context && <p className="soft">{m.context}</p>}</div></li>)}</ol>{rows.length > 6 && !all && <button type="button" className="btn" onClick={() => setAll(true)}>Show all {rows.length}</button>}</>;
}

/* ───────────────────────────── decisions ───────────────────────────── */
interface Why { id: string; question: string; label: string; answer: string; basis: string; symbol: string; classification: string; date: string | null; date_precision?: Precision; trade_id: string | null; outcome: Outcome | null; cite: Cite | null; report_id: string; others: { symbol: string; trade_id: string | null; outcome: Outcome | null }[] }
export function Decisions() {
  const [question, setQuestion] = useParam('question'), [symbol, setSymbol] = useParam('symbol'), [basis, setBasis] = useParam('basis'), [q, setQ] = useParam('q'), [page, setPage] = useParam('page', '1'), [tab, setTab] = useParam('tab', 'trades');
  const data = useApi<Paged<Why> & { questions: { id: string; label: string; n: number }[] }>('/decisions', { question, symbol, basis, q, limit: 24, offset: (Number(page) - 1) * 24 }, { period: true, enabled: tab === 'trades' });
  const go = useGo();
  return (
    <Page area="Decisions" title="Why he did it" intro="His stated reasons, one decision at a time. Where he gave none, none is guessed. An interpretation is always marked as one." actions={<Choice label="Show" value={tab} onChange={setTab} options={[{ id: 'trades', name: 'In his trades' }, { id: 'general', name: 'His way of deciding' }]} />}>
      {tab === 'general' ? <Notes fixed={{ domain: 'decision' }} /> : <Load q={data} lines={10}>{(d) => (
        <div className="cols wide-right ask-why">
          <nav className="questions" aria-label="Questions"><button type="button" aria-current={!question || undefined} onClick={() => setQuestion(null)}>All questions</button>{d.questions.map((x) => <button key={x.id} type="button" disabled={!x.n} aria-current={question === x.id || undefined} onClick={() => setQuestion(x.id)}>{x.label}<small>{x.n || 'silent'}</small></button>)}</nav>
          <div>
            <div className="filters"><Find value={q} onChange={setQ} placeholder="Words in the reason" /><Find value={symbol} onChange={(v) => setSymbol(v.toUpperCase())} placeholder="Symbol" /><Pick label="Kind of statement" value={basis || undefined} onChange={setBasis} options={[{ id: 'reported', name: 'stated by him' }, { id: 'paraphrase', name: 'in other words' }, { id: 'interpretation', name: 'interpretation' }]} /></div>
            {!d.total ? <NoneHere what="reasons" clear={question || symbol || basis || q ? () => { setQuestion(null); setSymbol(null); setBasis(null); setQ(null); } : undefined} /> : <div className="whys">{d.items.map((w) => (
              <article key={w.id}><div className="record-top"><span className="kind">{w.label}</span>{w.trade_id ? <button type="button" className="linkish ticker" onClick={() => go(`/trades/${w.trade_id}`)}>{w.symbol}</button> : <span className="ticker">{w.symbol}</span>}{w.others.map((o) => (o.trade_id ? <button key={o.symbol} type="button" className="linkish ticker" onClick={() => go(`/trades/${o.trade_id}`)}>{o.symbol}</button> : <span key={o.symbol} className="ticker">{o.symbol}</span>))}{w.outcome ? <OutcomeMark outcome={w.outcome} /> : <span>an idea, not a trade</span>}</div>{!sameWords(w.answer, w.cite?.quote) && <p className="said">{w.answer}</p>}{w.cite && <Quote cite={w.cite} size="s" />}<Basis type={w.basis} /></article>
            ))}</div>}
            <Pager total={d.total} offset={d.offset} limit={d.limit} what="reason" onChange={(n) => setPage(String(n))} />
          </div>
        </div>
      )}</Load>}
    </Page>
  );
}
export { KINDS };
