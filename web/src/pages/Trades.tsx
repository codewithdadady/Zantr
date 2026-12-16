import { TradeTable, tradeRows } from '../kit/trades';
import { Choice, Export, Find, Load, NoneHere, OutcomeMark, Page, Pager, Pick, RecordCard, Switch } from '../kit/ui';
import { get, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { ACCOUNT, CLASSES, num, OUTCOME, plural, QUALITY, STATE } from '../lib/format';
import { Go, useParam, useParams2, usePeriod } from '../lib/period';
import type { Counts, Paged, Rec, Trade } from '../lib/types';
import { useState } from 'react';

export type Facets = Record<string, { id: string; name: string; n: number }[]>;
export interface TradeList extends Paged<Trade> { facets: Facets; counts: Counts; filters: Record<string, unknown> }
export const TRADE_FILTERS = ['symbol', 'setup', 'sector', 'regime', 'outcome', 'state', 'direction', 'quality', 'holding', 'classification', 'account', 'date_basis', 'approximate'];
const name = (f: string, o: { id: string; name: string; n: number }) => ({ ...o, name: f === 'outcome' ? OUTCOME[o.id as 'win'] : f === 'state' ? STATE[o.id] : f === 'quality' ? QUALITY[o.id] : f === 'classification' ? CLASSES[o.id] : f === 'account' ? ACCOUNT[o.id] : f === 'direction' ? { long: 'Long', short: 'Short', unknown: 'Not stated' }[o.id]! : o.name });

/** The same filters on the list, the statistics and the comparison, so a view can be carried from one to the next. */
export function TradeFilters({ facets, skip = [], basis }: { facets?: Facets; skip?: string[]; basis?: boolean }) {
  const { clear, any } = useParams2(TRADE_FILTERS);
  const [symbol, setSymbol] = useParam('symbol');
  const one = (f: string, label: string) => !skip.includes(f) && <FilterPick key={f} f={f} label={label} options={(facets?.[f] ?? []).map((o) => name(f, o))} />;
  const [by, setBy] = useParam('date_basis', 'entry'), [approx, setApprox] = useParam('approximate');
  return (
    <div className="filters">
      <Find value={symbol} onChange={(v) => setSymbol(v.toUpperCase())} placeholder="Symbol" />
      {one('outcome', 'Result')}{one('account', 'Whose')}{one('setup', 'Setup')}{one('regime', 'Market')}{one('sector', 'Sector')}{one('holding', 'Held')}{one('state', 'State')}{one('direction', 'Side')}{one('quality', 'Documentation')}
      {basis && <><Pick label="Years count by" value={by} all={null} onChange={(v) => setBy(v)} options={[{ id: 'entry', name: 'purchase' }, { id: 'exit', name: 'sale' }, { id: 'first_report', name: 'first mention' }]} /><Switch label="Include “around” prices" on={approx === '1'} onChange={(v) => setApprox(v ? '1' : null)} hint="Results that rest on a price he only gave roughly" /></>}
      {any && <button type="button" className="btn" onClick={clear}>Clear</button>}
    </div>
  );
}
function FilterPick({ f, label, options }: { f: string; label: string; options: { id: string; name: string; n: number }[] }) {
  const [v, set] = useParam(f);
  return options.length || v ? <Pick label={label} value={v || undefined} onChange={set} options={options} /> : null;
}

export function Trades() {
  const [kind, setKind] = useParam('kind', 'trades');
  return (
    <Page area="Trades" title="Every documented trade" intro="One line is one position, however many issues report on it. A stock he only liked is an idea, and ideas never count as trades." actions={<Choice label="Show" value={kind} onChange={setKind} options={[{ id: 'trades', name: 'Trades' }, { id: 'ideas', name: 'Ideas' }]} />}>
      {kind === 'ideas' ? <Ideas /> : <List />}
    </Page>
  );
}

function List() {
  const { values, clear, any } = useParams2(TRADE_FILTERS);
  const [sort, setSort] = useParam('sort', 'entry'), [order, setOrder] = useParam('order', 'desc'), [page, setPage] = useParam('page', '1');
  const { from, to } = usePeriod(), { toast } = useApp();
  const [all, setAll] = useState<Trade[] | null>(null);
  const params = { ...values, sort, order };
  const q = useApi<TradeList>('/trades', { ...params, limit: 50, offset: (Number(page) - 1) * 50 }, { period: true });
  const gather = async (total: number) => { const rows: Trade[] = []; try { for (let o = 0; o < total; o += 200) rows.push(...(await get<TradeList>('/trades', { start: from, end: to, ...params, limit: 200, offset: o })).items); setAll(rows); } catch (e) { toast('error', 'The list could not be prepared', (e as Error).message); } };
  return (
    <>
      <TradeFilters facets={q.data?.facets} />
      <Load q={q}>{(d) => !d.total ? <NoneHere what="trades" clear={any ? clear : undefined} /> : <>
        <div className="sumline"><span>{plural(d.total, 'trade')}</span>{(['win', 'loss', 'breakeven', 'unknown'] as const).map((o) => { const n = { win: d.counts.wins, loss: d.counts.losses, breakeven: d.counts.breakevens, unknown: d.counts.outcome_unknown }[o]; return n > 0 && <span key={o}><OutcomeMark outcome={o} label={false} /> {num(n)} {OUTCOME[o].toLowerCase()}</span>; })}<span style={{ marginLeft: 'auto' }}>{all && all.length === d.total ? <Export name="zanger-trades" rows={() => tradeRows(all)} /> : <button type="button" className="btn" onClick={() => void gather(d.total)}>Export this list</button>}</span></div>
        <TradeTable items={d.items} sort={sort} order={order} onSort={(k) => { if (k === sort) setOrder(order === 'asc' ? 'desc' : 'asc'); else { setSort(k); } }} />
        <Pager total={d.total} offset={d.offset} limit={d.limit} what="trade" onChange={(n) => setPage(String(n))} />
      </>}</Load>
    </>
  );
}

interface Idea extends Rec { levels: { type: string; price_text: string | null }[]; later_trade: string | null }
function Ideas() {
  const [cls, setCls] = useParam('classification'), [symbol, setSymbol] = useParam('symbol'), [page, setPage] = useParam('page', '1');
  const q = useApi<Paged<Idea> & { kinds: Record<string, number> }>('/ideas', { classification: cls, symbol, limit: 25, offset: (Number(page) - 1) * 25 }, { period: true });
  return (
    <>
      <div className="filters"><Find value={symbol} onChange={(v) => setSymbol(v.toUpperCase())} placeholder="Symbol" /><Pick label="Kind" value={cls || undefined} onChange={setCls} options={Object.entries(q.data?.kinds ?? {}).map(([id, n]) => ({ id, name: CLASSES[id], n }))} /></div>
      <Load q={q}>{(d) => !d.total ? <NoneHere what="ideas" clear={cls || symbol ? () => { setCls(null); setSymbol(null); } : undefined} /> : <>
        <div className="records">{d.items.map((r) => <div key={r.id}><RecordCard r={r} />{r.later_trade && <p className="soft after">A trade in this stock followed. <Go to={`/trades/${r.later_trade}`}>Open it</Go>. That the idea led to it is likely, not proven.</p>}</div>)}</div>
        <Pager total={d.total} offset={d.offset} limit={d.limit} what="idea" onChange={(n) => setPage(String(n))} />
      </>}</Load>
    </>
  );
}
