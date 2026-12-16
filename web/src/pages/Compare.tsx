import { Strips } from '../charts/basic';
import { PriceChart } from '../charts/PriceChart';
import { Find, Load, NoneHere, OutcomeMark, Page, Section, Value } from '../kit/ui';
import { useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { day, eventName, pct, plural } from '../lib/format';
import { Go, useParam, useParams2 } from '../lib/period';
import type { Trade } from '../lib/types';
import { Bias } from './Performance';
import type { Detail } from './TradePage';
import { TRADE_FILTERS, TradeFilters, type Facets } from './Trades';
import { useState } from 'react';

interface Side { n: number; missing: number; count: number; percent: number | null; ids: string[] }
interface Nums { n: number; missing: number; median: number | null; mean: number | null; points: { id: string; value: number }[] }
type Feature = { key: string; label: string; type: 'shares'; rows: { id: string; name: string; win: Side; loss: Side }[]; known: Record<'win' | 'loss', number> } | { key: string; label: string; type: 'numbers'; unit: string; win: Nums; loss: Nums } | { key: string; label: string; type: 'share'; basis: string; win: Side; loss: Side };
interface Data { counts: Record<'win' | 'loss' | 'unknown' | 'breakeven', number>; features: Feature[]; trades: Record<'win' | 'loss', Trade[]>; note: string }

export function Compare() {
  const skip = TRADE_FILTERS.filter((f) => f !== 'outcome');
  const { values, clear, any } = useParams2(skip);
  const q = useApi<Data>('/compare', values, { period: true });
  const facets = useApi<{ facets: Facets }>('/trades', { ...values, limit: 1 }, { period: true });
  const { openDrill } = useApp();
  const pick = (title: string, ids: string[]) => openDrill({ title, ids });
  return (
    <Page area="Winners and losers" title="Winners beside losers" intro="The same questions put to both groups. Look for what differs before the result was known.">
      <TradeFilters facets={facets.data?.facets} skip={['outcome', 'state']} />
      <Load q={q} lines={10}>{(d) => !d.counts.win && !d.counts.loss ? <NoneHere what="finished trades" clear={any ? clear : undefined} /> : <>
        <div className="versus"><div><b>{d.counts.win}</b><OutcomeMark outcome="win" /></div><div><b>{d.counts.loss}</b><OutcomeMark outcome="loss" /></div><p>{d.note} {d.counts.unknown ? `${plural(d.counts.unknown, 'trade')} with an unknown result ${d.counts.unknown === 1 ? 'is' : 'are'} left out.` : ''}</p></div>
        <div className="cols">{d.features.filter((f) => f.type === 'numbers').map((f) => f.type === 'numbers' && <Section key={f.key} title={f.label} note={`Known for ${f.win.n} of ${d.counts.win} winners and ${f.loss.n} of ${d.counts.loss} losers. The bar marks the middle value.`}><Strips win={f.win.points} loss={f.loss.points} unit={f.unit} onPick={pick} /></Section>)}</div>
        <Section title="What he did with them" note="Share of each group where the newsletters mention it."><div className="mirror">{d.features.filter((f) => f.type === 'share').map((f) => f.type === 'share' && <Mirror key={f.key} name={f.label} sub={f.basis === 'all trades' ? undefined : `among ${f.basis}`} win={f.win} loss={f.loss} onPick={pick} />)}</div></Section>
        <div className="cols three">{d.features.filter((f) => f.type === 'shares').map((f) => f.type === 'shares' && <Section key={f.key} title={f.label} note={`Stated for ${f.known.win} winners and ${f.known.loss} losers.`}><div className="mirror slim">{f.rows.slice(0, 8).map((r) => <Mirror key={r.id} name={r.name} win={r.win} loss={r.loss} onPick={pick} />)}{!f.rows.length && <p className="soft">Not stated for any of them.</p>}</div></Section>)}</div>
        <SideBySide trades={d.trades} />
        <Bias />
      </>}</Load>
    </Page>
  );
}

function Mirror({ name, sub, win, loss, onPick }: { name: string; sub?: string; win: Side; loss: Side; onPick: (t: string, ids: string[]) => void }) {
  return (
    <div className="mirror-row"><span>{name}{sub && <small>{sub}</small>}</span>
      <button type="button" className="l" onClick={() => onPick(`${name}: winners`, win.ids)} title={`${win.count} of ${win.n} winners`}><em>{win.percent == null ? '–' : pct(win.percent, { digits: 0 })}</em><i><b style={{ width: `${win.percent ?? 0}%`, background: 'var(--win)' }} /></i></button>
      <button type="button" className="r" onClick={() => onPick(`${name}: losers`, loss.ids)} title={`${loss.count} of ${loss.n} losers`}><i><b style={{ width: `${loss.percent ?? 0}%`, background: 'var(--loss)' }} /></i><em>{loss.percent == null ? '–' : pct(loss.percent, { digits: 0 })}</em></button>
    </div>
  );
}

function SideBySide({ trades }: { trades: Record<'win' | 'loss', Trade[]> }) {
  const [a, setA] = useParam('a'), [b, setB] = useParam('b');
  const told = (t: Trade) => ({ full: 4, usable: 2, thin: 0 }[t.quality]) + (t.r.value != null ? 2 : 0) + (t.setups.length ? 1 : 0), best = (l: Trade[]) => [...l].sort((x, y) => told(y) - told(x));
  const win = best(trades.win), first = win.find((t) => trades.loss.some((x) => x.setups[0] && t.setups.some((s) => s.id === x.setups[0].id))) ?? win[0];
  const left = a || first?.id || '', right = b || best(trades.loss).find((t) => t.setups[0] && first?.setups.some((s) => s.id === t.setups[0].id))?.id || trades.loss[0]?.id || '';
  return <Section title="Two cases side by side" note="Choose any two trades. At first you see the best documented winner and loser with the same setup."><div className="cols"><Case id={left} onPick={setA} all={[...trades.win, ...trades.loss]} /><Case id={right} onPick={setB} all={[...trades.loss, ...trades.win]} /></div></Section>;
}

function Case({ id, onPick, all }: { id: string; onPick: (v: string) => void; all: Trade[] }) {
  const q = useApi<Detail>(`/trades/${id}`, undefined, { enabled: !!id });
  const [find, setFind] = useState('');
  const options = all.filter((t) => !find || t.symbol.includes(find.toUpperCase()));
  if (!id) return <p className="soft">No trade to show.</p>;
  return (
    <div className="stack">
      <div className="filters"><Find value={find} onChange={setFind} placeholder="Find a symbol" /><span className="pick on"><label htmlFor={`case-${id}`}>Trade</label><select id={`case-${id}`} value={id} onChange={(e) => onPick(e.target.value)}>{!options.some((t) => t.id === id) && <option value={id}>{q.data?.symbol ?? 'chosen trade'}</option>}{options.map((t) => <option key={t.id} value={t.id}>{t.symbol}, {day(t.entry_date ?? t.first_seen_on)} ({t.outcome})</option>)}</select></span></div>
      <Load q={q} lines={8}>{(d) => (
        <div className="stack">
          <div className="row"><Go to={`/trades/${d.id}`} className="case-name">{d.symbol}</Go><OutcomeMark outcome={d.outcome} /><Value m={d.metrics.return_pct} unit="percent" /><Value m={d.metrics.r_multiple} unit="R" /></div>
          <div className="plate">{d.chart.available ? <PriceChart bars={d.chart.bars} markers={d.chart.markers} direction={d.direction} hold={[d.entry_date, d.exit_date]} height={300} /> : <p className="soft">{d.chart.reason}</p>}</div>
          <dl className="lines case-lines">
            <div><dt>Setup</dt><dd>{d.terms.filter((t) => t.kind === 'setup').map((t) => t.name).join(', ') || 'not stated'}</dd></div><div><dt>Market at entry</dt><dd>{[...new Set(d.terms.filter((t) => t.basis === 'market_context').map((t) => t.name))].join(', ') || 'not stated'}</dd></div>
            <div><dt>First stop</dt><dd>{d.metrics.initial_risk_pct.value == null ? 'not stated' : `${pct(d.metrics.initial_risk_pct.value)} away`}</dd></div><div><dt>Days held</dt><dd>{d.metrics.holding_days.value ?? 'not known'}</dd></div>
            {d.reasons.filter((r) => ['entry', 'exit', 'went_wrong', 'went_right', 'his_lesson'].includes(r.question) && r.answers.length).map((r) => <div key={r.question}><dt>{r.label}</dt><dd>{r.answers[0].answer}</dd></div>)}
            <div><dt>Steps</dt><dd>{d.events.filter((e) => e.executed === 'yes' || e.type === 'stop_move').map((e) => `${eventName(e.type, d.direction)}${e.price_text ? ` ${e.price_text}` : ''}`).join(', ') || 'none dated'}</dd></div>
          </dl>
        </div>
      )}</Load>
    </div>
  );
}
