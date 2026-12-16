import { Oscillator, type Level } from '../charts/Oscillator';
import { MarketBand, MonthBand, type Month, type Dot, type Reading } from '../charts/MarketBand';
import { BarList } from '../charts/basic';
import { Choice, Find, Load, NoneHere, Page, Pager, Pick, RecordCard, Section, STANCE, Switch } from '../kit/ui';
import { get, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { topicPath } from '../lib/format';
import { Go, useGo, useParam, useParams2 } from '../lib/period';
import type { Paged, Rec, Topic } from '../lib/types';

interface Data extends Paged<Rec> { readings: Reading[]; trades: Dot[]; oscillator: Level[]; months: Month[]; topics: Topic[]; counts: Record<string, number>; tenses: Record<string, number> }

export function Market() {
  const names = ['tense', 'stance', 'regime', 'topic', 'cash', 'q'];
  const { values, clear, any } = useParams2(names);
  const [q, setQ] = useParam('q'), [tense, setTense] = useParam('tense'), [stance, setStance] = useParam('stance'), [regime, setRegime] = useParam('regime'), [topic, setTopic] = useParam('topic'), [cash, setCash] = useParam('cash'), [order, setOrder] = useParam('order', 'desc'), [page, setPage] = useParam('page', '1');
  const data = useApi<Data>('/market', { ...values, cash: cash === '1', order, limit: 20, offset: (Number(page) - 1) * 20 }, { period: true });
  const go = useGo(), { openCite, state } = useApp();
  const read = async (id: string) => { const r = await get<Rec>(`/records/${id}`); if (r.cites[0]) openCite(r.cites[0]); };
  return (
    <Page area="Market" title="What he saw in the market" intro="His reading of the market at the time he wrote it, beside the share of money he says was invested and the trades he opened. What he said later, and what he only expected, is marked as such.">
      <Load q={data} lines={10}>{(d) => {
        const regimes = d.topics.filter((t) => t.kind === 'regime'), topics = d.topics.filter((t) => t.kind === 'market_topic');
        return <>
          {d.months.length > 0 && <div className="plate" style={{ marginBottom: 28 }}><MonthBand months={d.months} trades={d.trades} onMonth={(m) => go(`/market?from=${m.slice(0, 4)}&to=${m.slice(0, 4)}`)} /></div>}
          {d.readings.length > 0 && <div className="plate" style={{ marginBottom: 28 }}><MarketBand readings={d.readings} trades={d.trades} gaps={state?.gaps} onRead={(id) => void read(id)} onTrade={(id) => go(`/trades/${id}`)} /></div>}
          {d.oscillator.length > 1 && <Section title="His oscillator" note="The level of his short-term trading oscillator each time he printed it. He reads high levels as overbought and low ones as oversold."><Oscillator rows={d.oscillator} onRead={(o) => go(`/archive/${o.issue_id}?p=${o.passage_id}&a=${o.a}&b=${o.b}`)} /></Section>}
          <div className="cols wide-left">
            <Section title="In order of time">
              <div className="filters"><Find value={q} onChange={setQ} placeholder="Words in his market notes" /><Pick label="View" value={stance || undefined} onChange={setStance} options={Object.entries(d.counts).map(([id, n]) => ({ id, name: STANCE[id], n }))} /><Pick label="Market" value={regime || undefined} onChange={setRegime} options={regimes.map((t) => ({ id: t.id, name: t.name, n: t.records }))} /><Pick label="About" value={topic || undefined} onChange={setTopic} options={topics.map((t) => ({ id: t.id, name: t.name, n: t.records }))} /><Switch label="Advises cash" on={cash === '1'} onChange={(v) => setCash(v ? '1' : null)} />{any && <button type="button" className="btn" onClick={clear}>Clear</button>}</div>
              <div className="filters"><Choice label="When it was said" value={tense} onChange={setTense} options={[{ id: '', name: 'All' }, { id: 'contemporaneous', name: 'At the time', n: d.tenses.contemporaneous ?? 0 }, { id: 'forecast', name: 'Forecasts', n: d.tenses.forecast ?? 0 }, { id: 'retrospective', name: 'Looking back', n: d.tenses.retrospective ?? 0 }]} /><Choice label="Order" value={order} onChange={setOrder} options={[{ id: 'desc', name: 'Newest first' }, { id: 'asc', name: 'Oldest first' }]} /></div>
              {d.total ? <div className="records">{d.items.map((r) => <RecordCard key={r.id} r={r} />)}</div> : <NoneHere what="market notes" clear={any ? clear : undefined} />}
              <Pager total={d.total} offset={d.offset} limit={d.limit} what="note" onChange={(n) => setPage(String(n))} />
            </Section>
            <div>
              {regimes.length > 0 && <Section title="Kinds of market"><BarList rows={regimes.map((t) => ({ id: t.id, name: t.name, value: t.issues, note: t.trades ? `${t.trades} trades opened in it: ${t.wins} won, ${t.losses} lost` : undefined }))} onPick={(id) => go(topicPath({ id, kind: 'regime' }))} /><p className="soft">Issues that describe the market this way. <Go to="/performance?by=regime">Results by market</Go></p></Section>}
              {topics.length > 0 && <Section title="What he watches"><BarList rows={topics.map((t) => ({ id: t.id, name: t.name, value: t.issues }))} onPick={(id) => go(topicPath({ id, kind: 'market_topic' }))} /></Section>}
            </div>
          </div>
        </>;
      }}</Load>
    </Page>
  );
}
