import { useParams } from 'react-router-dom';
import { useState } from 'react';
import { BarList, YearDots } from '../charts/basic';
import { TradeLine } from '../kit/trades';
import { Basis, Choice, CiteChip, Empty, Fold, I, Load, NoneHere, Page, Pager, Quote, RecordCard, Rise, Section, StatTile, Switch, TopicTag } from '../kit/ui';
import { useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, KINDS, plural, topicPath } from '../lib/format';
import { Go, useGo, useParam, usePeriod } from '../lib/period';
import { useTheme } from '../lib/theme';
import type { Counts, Outcome, Paged, Principle, Rec, Stat, TermRef, Topic, Trade } from '../lib/types';
import PetalChart from '../notion/PetalChart';

export interface TopicList { items: Topic[]; not_found: { id: string; name: string; kind: string }[]; issues: number }

export function useYears() {
  const { state } = useApp();
  const first = Number(state?.first?.slice(0, 4) ?? 0), last = Number(state?.last?.slice(0, 4) ?? 0);
  const years = first ? Array.from({ length: last - first + 1 }, (_, i) => first + i) : [];
  const dated = new Set(Object.keys(state?.months ?? {}).map((m) => Number(m.slice(0, 4))));
  return { years, empty: new Set(years.filter((y) => !dated.has(y))) };
}

/** One topic as an index entry: how often, when, and the passage that says most. */
export function TopicEntry({ t }: { t: Topic }) {
  const { years, empty } = useYears();
  return (
    <article className="topic">
      <div className="topic-head"><h3><Go to={topicPath(t)}>{t.name}</Go></h3><span>{t.issues ? plural(t.issues, 'issue') : `named in ${plural(t.wording, 'issue')}`}{t.trades ? `, ${plural(t.trades, 'trade')}` : ''}</span></div>
      {t.lead && <Quote cite={t.lead} size="s" />}
      <YearDots years={years} empty={empty} on={new Set(Object.keys(t.years))} />
    </article>
  );
}

export function Method() {
  const [kind, setKind] = useParam('kind', 'setup');
  const q = useApi<TopicList>('/topics', { kind: 'setup,method,indicator' }, { period: true });
  const theme = useTheme(), go = useGo(), period = usePeriod();
  return (
    <Page area="Method and setups" title="How he works" intro="His method put together from what he wrote: what he looks for, when he buys, where the stop goes, how much he risks and what tells him he is wrong. Where he says nothing, this says so.">
      <Load q={q} lines={10}>{(d) => {
        const of = (k: string) => d.items.filter((t) => t.kind === k), shown = of(kind), setups = of('setup').filter((s) => s.wording || s.issues).sort((a, b) => Math.max(b.wording, b.issues) - Math.max(a.wording, a.issues));
        if (!d.items.length) return <NoneHere what="methods" />;
        return <>
          {setups.length > 2 && kind === 'setup' && <div className="cols wide-right" style={{ marginBottom: 26 }}>
            <PetalChart theme={theme} accent={theme === 'dark' ? '#c9ccb8' : '#3b4330'} title="Setups by how often he names them" unit="times named, once per issue" period={period.label} petals={setups.slice(0, 8).map((s) => ({ label: s.name, value: Math.max(s.wording, s.issues) }))} onOpen={(p) => { const s = setups.find((x) => x.name === p.label); if (s) go(topicPath(s)); }} />
            <div><h3 style={{ marginBottom: 10 }}>His method, step by step</h3><ol className="path">{[['method:stock-selection', 'Choosing a stock'], ['method:entries', 'Buying'], ['method:stop-losses', 'The first stop'], ['method:position-sizing', 'How much'], ['method:adding-to-winners', 'Adding'], ['method:profit-taking', 'Taking profits'], ['method:exits', 'Getting out'], ['cash:sitting-in-cash', 'Doing nothing']].map(([id, name]) => { const t = d.items.find((x) => x.id === id); const path = id.startsWith('cash') ? '/cash' : t ? topicPath(t) : null; return <li key={id}>{path ? <Go to={path}>{name}<small>{t ? plural(t.issues || t.wording, 'issue') : ''}</small></Go> : <span>{name}<small>not found</small></span>}</li>; })}</ol></div>
          </div>}
          <div className="filters"><Choice label="Kind" value={kind} onChange={setKind} options={[{ id: 'setup', name: 'Setups and patterns', n: of('setup').length }, { id: 'method', name: 'Rules of the trade', n: of('method').length }, { id: 'indicator', name: 'Indicators', n: of('indicator').length }]} /></div>
          <div className="topics">{shown.map((t, n) => <Rise key={t.id} delay={(n % 2) * 70}><TopicEntry t={t} /></Rise>)}</div>
          <NotFound rows={d.not_found.filter((t) => t.kind === kind)} />
        </>;
      }}</Load>
    </Page>
  );
}
const NotFound = ({ rows }: { rows: { id: string; name: string }[] }) => rows.length ? <Fold title="Searched for, and not found" count={rows.length}><p className="soft">These are common terms in this kind of trading. The archive was searched for them, and he does not use them{''} in the issues shown. They are not part of his method here.</p><p>{rows.map((r) => r.name).join(', ')}</p></Fold> : null;

/* ───────────────────────────── psychology ───────────────────────────── */
export function Mind() {
  const q = useApi<TopicList>('/topics', { kind: 'psychology' }, { period: true });
  const [personal, setPersonal] = useParam('personal'), [mistake, setMistake] = useParam('mistake'), [kind, setKind] = useParam('kind'), [page, setPage] = useParam('page', '1');
  const notes = useApi<Paged<Rec> & { facets: { kinds: Record<string, number> } }>('/notes', { domain: 'psychology', personal: personal === '1', mistake: mistake === '1', kind, limit: 20, offset: (Number(page) - 1) * 20 }, { period: true });
  const go = useGo();
  return (
    <Page area="Psychology" title="How Dan Zanger Thinks Like a Trader" intro="Patience, fear, losses, winning streaks and his own mistakes, in the words he used at the time and with what was going on around them. One remark is a remark, not a law of the mind.">
      <Load q={q} lines={8}>{(d) => !d.items.length ? <NoneHere what="remarks on psychology" /> : <div className="cols wide-left">
        <div className="topics one">{d.items.filter((t) => t.records).map((t, n) => <Rise key={t.id} delay={n * 50}><TopicEntry t={t} /></Rise>)}</div>
        <div className="stack"><h3>What occupies him most</h3><BarList rows={d.items.filter((t) => t.issues).slice(0, 12).map((t) => ({ id: t.id, name: t.name, value: t.issues }))} onPick={(id) => go(topicPath({ id, kind: 'psychology' }))} /><p className="soft">Number of issues that discuss it.</p></div>
      </div>}</Load>
      <Section title="Everything he wrote about it" right={<><Switch label="His own experience" on={personal === '1'} onChange={(v) => setPersonal(v ? '1' : null)} /><Switch label="Mistakes he admits" on={mistake === '1'} onChange={(v) => setMistake(v ? '1' : null)} /></>}>
        <Load q={notes}>{(d) => <>
          <div className="filters"><Choice label="Kind" value={kind} onChange={setKind} options={[{ id: '', name: 'All' }, ...Object.entries(d.facets.kinds).map(([id, n]) => ({ id, name: cap(id.replace('_', ' ')), n }))]} /></div>
          {d.total ? <div className="records two">{d.items.map((r) => <RecordCard key={r.id} r={r} />)}</div> : <NoneHere what="remarks" clear={personal || mistake || kind ? () => { setPersonal(null); setMistake(null); setKind(null); } : undefined} />}
          <Pager total={d.total} offset={d.offset} limit={d.limit} what="remark" onChange={(n) => setPage(String(n))} />
        </>}</Load>
      </Section>
    </Page>
  );
}

/* ───────────────────────────── one topic, of any kind ───────────────────────────── */
interface Block { kind: string; text: string; cites: string[] }
interface TopicData extends Topic {
  groups: { kind: string; label: string; total: number; items: Rec[] }[]; market: Rec[]; ideas: Rec[]; missing: string[]; performance?: { counts: Counts; stats: Record<string, Stat> }; examples?: Record<Outcome, Trade[]>; linked_trades?: Trade[]; rules: Principle[]; related: (TermRef & { n: number })[];
  summary?: { blocks: Block[]; evidence: { key: string; passage_id: string; issue_id: string; date: string | null; page: number }[]; model: string; stale: boolean; created_at: string }; charts: { id: string; issue_id: string; date: string; caption: string | null; symbol: string | null }[]; study: Record<string, number>;
}
const AREA: Record<string, [string, string]> = { setup: ['/method', 'Method and setups'], method: ['/method?kind=method', 'Method and setups'], indicator: ['/method?kind=indicator', 'Method and setups'], psychology: ['/mind', 'Psychology'], cash: ['/cash', 'Cash and survival'], regime: ['/market', 'Market'], market_topic: ['/market', 'Market'], lesson: ['/lessons?tab=library', 'Lessons and rules'], sector: ['/stocks?tab=sectors', 'Stocks and sectors'], industry: ['/stocks?tab=sectors', 'Stocks and sectors'], theme: ['/stocks?tab=sectors', 'Stocks and sectors'], decision: ['/decisions', 'Decisions'] };

export function TopicPage() {
  const { id } = useParams();
  const q = useApi<TopicData>(`/topics/${id}`, undefined, { period: true });
  const { years, empty } = useYears();
  const go = useGo();
  return (
    <Load q={q} lines={12}>{(d) => {
      const [to, label] = AREA[d.kind] ?? ['/method', 'Method'];
      const trades = d.examples ? (['win', 'loss', 'breakeven', 'unknown'] as const).flatMap((o) => d.examples![o]) : d.linked_trades ?? [];
      const nothing = !d.groups.length && !d.market.length && !d.ideas.length && !trades.length;
      return (
        <Page area={label} back={{ to, label }} facts={[KINDS[d.kind], d.issues ? plural(d.issues, 'issue') : `named in ${plural(d.wording, 'issue')}`, d.first && `${day(d.first)} to ${day(d.last)}`]} title={d.name}
          actions={<>{Object.values(d.study).some(Boolean) && <Go to={`/learn/session?topic=${encodeURIComponent(d.id)}`} className="btn solid">Practise this<I name="arrow" size={14} /></Go>}<Go to={`/search?term=${encodeURIComponent(d.id)}`} className="btn">All passages</Go><Go to={`/graph?type=term&id=${encodeURIComponent(d.id)}`} className="btn">Connections</Go></>}>
          <p className="topic-years"><YearDots years={years} empty={empty} on={new Set(Object.keys(d.years))} /><span className="soft">Filled: he writes about it that year. Hatched: the archive has no issue from that year.</span></p>
          {!!d.summary?.blocks.length && <Summary s={d.summary} />}
          <div className="cols wide-left">
            <div>
              {d.groups.map((g) => <Group key={g.kind} g={g} />)}
              {nothing && <Empty title="Only named in passing">The words appear in {plural(d.wording, 'issue')}, but no passage explains them. The button “All passages” shows where.</Empty>}
              {d.market.length > 0 && <Section title="Market notes about it">{d.market.slice(0, 5).map((r) => <RecordCard key={r.id} r={r} />)}{d.market.length > 5 && <Fold title="More of them" count={d.market.length - 5}>{d.market.slice(5).map((r) => <RecordCard key={r.id} r={r} />)}</Fold>}</Section>}
              {d.missing.length > 0 && d.groups.length > 0 && <p className="notice"><b aria-hidden>?</b><span>The archive does not tell: {d.missing.map((x) => x.charAt(0).toLowerCase() + x.slice(1)).join(', ')}. This is left open and not filled in from other books.</span></p>}
            </div>
            <div>
              {d.performance && d.performance.counts.episodes > 0 && <Section title="In his trades" note={`${plural(d.performance.counts.episodes, 'documented trade')}. Small numbers prove little.`}><div className="stats two">{Object.values(d.performance.stats).map((s) => <StatTile key={s.key} s={s} />)}</div></Section>}
              {d.examples && (['win', 'loss', 'breakeven', 'unknown'] as const).map((o) => d.examples![o].length > 0 && <Section key={o} title={{ win: 'Where it worked', loss: 'Where it failed', breakeven: 'Where nothing came of it', unknown: 'Result not documented' }[o]}>{d.examples![o].slice(0, 6).map((t) => <TradeLine key={t.id} t={t} by={d.kind === 'setup' ? 'market' : 'setup'} />)}</Section>)}
              {!!d.linked_trades?.length && <Section title="Trades he ties it to">{d.linked_trades.map((t) => <TradeLine key={t.id} t={t} />)}</Section>}
              {d.ideas.length > 0 && <Section title="Ideas, not trades" note="Stocks he named with it. He does not say he bought them."><Fold title="Show them" count={d.ideas.length}>{d.ideas.map((r) => <RecordCard key={r.id} r={r} topics={false} />)}</Fold></Section>}
              {d.rules.length > 0 && <Section title="Rules that come back"><ol className="rules">{d.rules.map((r) => <li key={r.id}><Go to={`/lessons/rule/${r.id}`}><span className="rule-text">{r.basis === 'his_words' ? <mark>{r.statement}</mark> : r.statement}</span><small>{plural(r.issues, 'issue')}</small></Go></li>)}</ol></Section>}
              {d.charts.length > 0 && <Section title="Charts he printed"><div className="prints">{d.charts.map((c) => <Go key={c.id} to={`/archive/${c.issue_id}`}><img src={`/api/charts/${c.id}.png?w=480`} alt={c.caption ?? 'Chart'} loading="lazy" /><small>{c.symbol} {day(c.date)}</small></Go>)}</div></Section>}
              {d.related.length > 0 && <Section title="Often discussed together"><div className="tags">{d.related.map((t) => <TopicTag key={t.id} t={t} />)}</div></Section>}
              {trades.length > 3 && d.kind === 'setup' && <button type="button" className="btn" onClick={() => go(`/compare?setup=${encodeURIComponent(d.id)}`)}>Compare its winners and losers</button>}
            </div>
          </div>
        </Page>
      );
    }}</Load>
  );
}

function Group({ g }: { g: TopicData['groups'][number] }) {
  const [all, setAll] = useState(false);
  const shown = all ? g.items : g.items.slice(0, 4);
  return <Section title={g.label} note={g.total > g.items.length ? `${plural(g.total, 'statement')}, ${g.items.length} in different words` : undefined}>{shown.map((r) => <div key={r.id}><RecordCard r={r} />{!!r.also?.length && <p className="also">Word for word again in {r.also.slice(0, 6).map((a) => <Go key={a.record_id} to={`/archive/${a.issue_id}?p=${a.passage_id ?? ''}`}>{day(a.date)}</Go>)}{r.also.length > 6 && ` and ${r.also.length - 6} more`}</p>}</div>)}{g.items.length > 4 && !all && <button type="button" className="btn" onClick={() => setAll(true)}>Show all {g.items.length}</button>}</Section>;
}

function Summary({ s }: { s: NonNullable<TopicData['summary']> }) {
  const at = (k: string) => s.evidence.find((e) => e.key === k);
  return (
    <div className="paper summary">
      <div className="row"><Basis type="synthesised" /><span className="soft">written by {s.model} on {day(s.created_at.slice(0, 10))} from {plural(s.evidence.length, 'passage')}{s.stale ? '. The evidence has changed since, so read it with care' : ''}</span></div>
      {s.blocks.map((b, i) => <div key={i} className={`block ${b.kind}`}>{b.kind === 'quote' ? <Quote text={b.text} size="s" chip={false} /> : <p>{b.text}</p>}<span>{b.cites.map((c) => { const e = at(c); return e && <Go key={c} to={`/archive/${e.issue_id}?p=${e.passage_id}`} className="cite">{day(e.date)}</Go>; })}</span></div>)}
    </div>
  );
}
export { CiteChip };
