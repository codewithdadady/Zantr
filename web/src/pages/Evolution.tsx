import { useRef } from 'react';
import { Heat } from '../charts/basic';
import { Choice, Empty, Load, NoneHere, OutcomeMark, Page, Pick, Quote, Section, STANCE, StatTile, TopicTag } from '../kit/ui';
import { useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { num, pct, plural, topicPath } from '../lib/format';
import { Go, useParam } from '../lib/period';
import type { Cite, Counts, Rec, Stat } from '../lib/types';
import { useYears } from './Topics';

interface Year { year: string; issues: number; unread?: number; months?: number; trades?: number; win?: number; loss?: number; breakeven?: number; unknown?: number; ideas?: number; stances?: Record<string, number>; stocks?: { id: string; symbol: string; n: number }[]; topics?: { id: string; name: string; kind: string; n: number }[]; quote?: Rec | null; cash_issues?: number; headline?: string | null }
interface Line { years: Year[]; heat: { id: string; name: string; kind: string; years: Record<string, number> }[]; heat_by: 'records' | 'wording' }

export function Evolution() {
  const [tab, setTab] = useParam('tab', 'years');
  return (
    <Page area="Years and change" title={tab === 'years' ? 'Year after year' : 'Then and now'} intro={tab === 'years' ? 'What he traded, how he saw the market and what was on his mind, one year at a time. Hatched years are missing from the archive.' : 'Two periods side by side. A difference can be a change of mind, or only a different market. This says which one the evidence supports.'}
      actions={<Choice label="Show" value={tab} onChange={setTab} options={[{ id: 'years', name: 'The years' }, { id: 'compare', name: 'Compare two periods' }]} />}>
      {tab === 'years' ? <Years /> : <Compare />}
    </Page>
  );
}

function Years() {
  const q = useApi<Line>('/timeline', undefined, { period: true });
  const strip = useRef<HTMLDivElement>(null);
  const by = (n: number) => strip.current?.scrollBy({ left: n * 620, behavior: 'smooth' });
  return (
    <Load q={q} lines={12}>{(d) => {
      if (!d.years.length) return <NoneHere what="years" />;
      const years = d.years.map((y) => Number(y.year)), empty = new Set(d.years.filter((y) => !y.issues).map((y) => Number(y.year))), issues = Object.fromEntries(d.years.map((y) => [y.year, y.issues]));
      return <>
        <div className="strip-tools"><button type="button" className="btn" onClick={() => by(-1)}>Earlier</button><button type="button" className="btn" onClick={() => by(1)}>Later</button></div>
        <div className="strip" ref={strip} tabIndex={0} aria-label="Years">{d.years.map((y) => !y.issues ? <div key={y.year} className="year gap"><h2>{y.year}</h2><p>No issue from this year is in the archive.</p></div> : (
          <article key={y.year} className="year">
            <h2><Go to={`/archive?from=${y.year}&to=${y.year}`}>{y.year}</Go></h2>
            {y.headline ? <p className="year-headline"><Go to={`/study/${y.year}`}>{y.headline}</Go></p> : null}
            <p className="soft">{plural(y.issues, 'issue')} from {plural(y.months ?? 0, 'month')}</p>
            <div className="stance-bar" role="img" aria-label={Object.entries(y.stances ?? {}).map(([k, n]) => `${STANCE[k]}: ${n} issues`).join(', ') || 'No market view stated'}>{Object.entries(y.stances ?? {}).filter(([k]) => k !== 'unknown').sort().map(([k, n]) => <i key={k} className={k} style={{ flexGrow: n }} title={`${STANCE[k]}: ${plural(n, 'issue')}`} />)}</div>
            {y.trades ? <p className="row small"><Go to={`/trades?from=${y.year}&to=${y.year}`}>{plural(y.trades, 'trade')}</Go>{(['win', 'loss', 'breakeven', 'unknown'] as const).map((o) => !!y[o] && <span key={o}><OutcomeMark outcome={o} label={false} /> {y[o]}</span>)}</p> : <p className="soft small">{(y.unread ?? 0) >= y.issues ? 'Not read for meaning yet.' : 'No trade is documented.'}</p>}
            {y.quote?.cites[0] && <Quote cite={y.quote.cites[0]} size="s" />}
            {!!y.stocks?.length && <p className="tags">{y.stocks.map((s) => <Go key={s.id} to={`/stocks/${s.id}`} className="ticker">{s.symbol}</Go>)}</p>}
            {!!y.topics?.length && <p className="tags">{y.topics.slice(0, 4).map((t) => <TopicTag key={t.id} t={t} />)}</p>}
            {!!y.cash_issues && <p className="soft small">Advises cash in {plural(y.cash_issues, 'note')}.</p>}
          </article>))}</div>
        <Section title="What was on his mind" note={d.heat_by === 'wording' ? 'Topics down, years across. So far this counts where he uses the words. What he says about them is not read yet.' : 'Topics down, years across. Click a cell to read what he wrote that year.'}><Heat rows={d.heat} years={years} empty={empty} issues={issues} to={(id) => topicPath({ id, kind: id.split(':')[0] })} /></Section>
      </>;
    }}</Load>
  );
}

interface Profile { start: string; end: string; issues: number; words: number; months: number; months_in_period: number | null; counts: Counts; stats: Record<string, Stat>; stance: Record<string, number>; exposure: { n: number; median: number | null } }
interface TopicRow { id: string; name: string; kind: string; a: number; b: number; share_a: number | null; share_b: number | null; verdict: string; why: string; own_words: string | null; quote_a?: Cite | null; quote_b?: Cite | null }
interface Both { a: Profile; b: Profile; topics: TopicRow[]; own_words: Record<string, Rec>; note: string }
const VERDICT: Record<string, string> = { documented: 'He says so himself', apparent: 'Apparent pattern', similar: 'No clear difference', insufficient: 'Too little to tell' };

function Compare() {
  const { state } = useApp(), { years, empty } = useYears();
  const full = years.filter((y) => !empty.has(y)), pick = (want: number, other: number) => String(full.includes(want) ? want : other);
  const [a1, setA1] = useParam('a', pick(2005, full[0])), [a2, setA2] = useParam('a2', a1), [b1, setB1] = useParam('b', pick(2020, full[full.length - 1])), [b2, setB2] = useParam('b2', b1);
  const q = useApi<Both>('/evolution', { a_start: a1, a_end: Number(a2) < Number(a1) ? a1 : a2, b_start: b1, b_end: Number(b2) < Number(b1) ? b1 : b2 }, { enabled: full.length > 1 });
  if (state && full.length < 2) return <Empty title="Nothing to compare yet">Two different years are needed, and the archive has {plural(full.length, 'year')} so far.</Empty>;
  const options = years.map((y) => ({ id: String(y), name: `${y}${empty.has(y) ? ' (no issues)' : ''}` })), span = (x: string, y: string) => (x === y ? x : `${x} to ${y}`);
  const A = span(a1, a2), B = span(b1, b2);
  return (
    <>
      <div className="filters periods"><b>First period</b><Pick label="from" value={a1} all={null} options={options} onChange={(v) => { setA1(v); }} /><Pick label="to" value={a2} all={null} options={options} onChange={setA2} /><b>Second period</b><Pick label="from" value={b1} all={null} options={options} onChange={(v) => { setB1(v); }} /><Pick label="to" value={b2} all={null} options={options} onChange={setB2} /></div>
      <Load q={q} lines={12}>{(d) => {
        const side = (p: Profile, name: string) => <div className="paper period"><h2>{name}</h2><p className="soft">{plural(p.issues, 'issue')}, {num(p.words)} words{p.months_in_period ? `, from ${p.months} of ${p.months_in_period} months` : ''}</p>
          <div className="stats two">{['win_rate', 'expectancy_pct', 'average_win_pct', 'average_loss_pct', 'median_holding', 'average_initial_risk'].map((k) => <StatTile key={k} s={p.stats[k]} />)}</div>
          <p className="row small">{Object.entries(p.stance).map(([k, n]) => <span key={k} className={`stance ${k}`}>{STANCE[k]} {n}</span>)}</p><p className="soft small">{p.exposure.n ? `Typical share invested, when he states it: ${num(p.exposure.median)}% (${plural(p.exposure.n, 'reading')})` : 'He does not state how much was invested.'}</p></div>;
        return <>
          <div className="cols">{side(d.a, A)}{side(d.b, B)}</div>
          {Object.keys(d.own_words).length > 0 && <Section title="Where he says he changed">{Object.values(d.own_words).map((r) => <Quote key={r.id} cite={r.cites[0]} />)}</Section>}
          <Section title="What he writes about" note={d.note}>
            <div className="dumbbells"><div className="dumb-head"><span>Share of issues that discuss it</span><span className="dumb-scale"><i>0%</i><i>25%</i><i>50%</i><i>75%</i><i>100%</i></span><span>What the evidence supports</span></div>{d.topics.slice(0, 24).map((t) => { const x = t.share_a ?? 0, y = t.share_b ?? 0; return (
              <details key={t.id} className="dumb"><summary><Go to={topicPath(t)}>{t.name}</Go><span className="dumb-track" role="img" aria-label={`${A}: ${pct(x, { digits: 0 })}, ${B}: ${pct(y, { digits: 0 })}`}><i style={{ left: `${Math.min(x, y)}%`, width: `${Math.abs(x - y)}%` }} /><b className="a" style={{ left: `${x}%` }} title={`${A}: ${pct(x, { digits: 0 })}`} /><b className="b" style={{ left: `${y}%` }} title={`${B}: ${pct(y, { digits: 0 })}`} /></span><span className={`verdict-tag ${t.verdict}`}>{VERDICT[t.verdict]}</span></summary>
                <div><p className="soft">{t.why} {t.a} of {d.a.issues} issues in {A}, {t.b} of {d.b.issues} in {B}.</p><div className="cols"><div><h3>{A}</h3>{t.quote_a ? <Quote cite={t.quote_a} size="s" /> : <p className="soft">No passage in this period.</p>}</div><div><h3>{B}</h3>{t.quote_b ? <Quote cite={t.quote_b} size="s" /> : <p className="soft">No passage in this period.</p>}</div></div></div></details>); })}</div>
            <div className="legend"><span><i className="sw dot-a" />{A}</span><span><i className="sw dot-b" />{B}</span></div>
          </Section>
        </>;
      }}</Load>
    </>
  );
}
