import { useApp } from '../lib/app';
import { CLASSES, day, num, STATE } from '../lib/format';
import { Go, useGo } from '../lib/period';
import type { Trade } from '../lib/types';
import { OutcomeMark, Value } from './ui';

export const tradeDates = (t: Pick<Trade, 'entry_date' | 'entry_precision' | 'exit_date' | 'exit_precision' | 'first_seen_on'>) =>
  `${t.entry_date ? day(t.entry_date, t.entry_precision) : t.first_seen_on ? `first named ${day(t.first_seen_on)}` : 'no date'}${t.exit_date ? ` to ${day(t.exit_date, t.exit_precision)}` : ''}`;

const COLUMNS: [string, string, string][] = [['symbol', 'Stock', ''], ['entry', 'Bought', ''], ['exit', 'Sold', ''], ['', 'Setup', 'wide'], ['', 'Market at entry', 'wide'], ['holding', 'Days', 'n'], ['return', 'Return', 'n'], ['r', 'R', 'n'], ['', 'Result', '']];

export function TradeTable({ items, sort, order, onSort, compact }: { items: Trade[]; sort?: string; order?: string; onSort?: (key: string) => void; compact?: boolean }) {
  const go = useGo();
  const { openDrill } = useApp();
  const shown = compact ? COLUMNS.filter((c) => c[2] !== 'wide') : COLUMNS;
  return (
    <>
    <div className="only-narrow">{items.map((t) => <TradeLine key={t.id} t={t} onClick={() => openDrill(null)} />)}</div>
    <div className="table-wrap only-wide">
      <table className="trades">
        <thead><tr>{shown.map(([key, name, cls]) => (
          <th key={name} className={cls} aria-sort={key && sort === key ? (order === 'asc' ? 'ascending' : 'descending') : undefined}>{key && onSort ? <button type="button" onClick={() => onSort(key)}>{name}{sort === key && <span aria-hidden>{order === 'asc' ? ' ↑' : ' ↓'}</span>}</button> : name}</th>
        ))}</tr></thead>
        <tbody>
          {items.map((t) => (
            <tr key={t.id} onClick={(e) => { if (!(e.target as HTMLElement).closest('a')) { openDrill(null); go(`/trades/${t.id}`); } }}>
              <td><Go to={`/trades/${t.id}`} onClick={() => openDrill(null)} className="ticker">{t.symbol}</Go>{t.direction === 'short' && <small> short</small>}{t.classification === 'retrospective' && <small title={CLASSES.retrospective}> told later</small>}</td>
              <td>{t.entry_date ? day(t.entry_date, t.entry_precision) : t.first_seen_on && t.state !== 'unknown' ? <span className="value none" title="The purchase itself is not in the newsletters. This is the first issue that mentions the position.">before {day(t.first_seen_on)}</span> : <span className="value none">not known</span>}</td>
              <td>{t.exit_date ? day(t.exit_date, t.exit_precision) : <span className="value none" title={STATE[t.state]}>{t.state === 'closed' ? 'not known' : t.state === 'partially_exited' ? 'partly sold' : 'open when last named'}</span>}</td>
              {!compact && <td className="wide">{t.setups.map((s) => s.name).join(', ') || <span className="value none">not stated</span>}</td>}
              {!compact && <td className="wide">{[...new Set(t.market.map((s) => s.name))].join(', ') || <span className="value none">not stated</span>}</td>}
              <td className="n">{t.holding_days == null ? <span className="value none">{'–'}</span> : num(t.holding_days)}</td>
              <td className="n"><Value m={t.return} unit="percent" /></td>
              <td className="n"><Value m={t.r} unit="R" /></td>
              <td><OutcomeMark outcome={t.outcome} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  );
}

/** `by` says what stands beside the symbol: the setup, or on a page about one setup the market he bought in. */
export function TradeLine({ t, by = 'setup', onClick }: { t: Trade; by?: 'setup' | 'market'; onClick?: () => void }) {
  return (
    <Go to={`/trades/${t.id}`} className="trade-line" onClick={onClick}>
      <span className="ticker">{t.symbol}</span>
      <span className="trade-line-mid">{(by === 'market' ? t.market[0]?.name ?? 'Market not stated' : t.setups[0]?.name) ?? (t.direction === 'short' ? 'Short' : 'No setup stated')}<small>{tradeDates(t)}</small></span>
      <Value m={t.return} unit="percent" />
      <OutcomeMark outcome={t.outcome} label={false} />
    </Go>
  );
}

export const tradeRows = (items: Trade[]) => items.map((t) => ({
  symbol: t.symbol, company: t.company, direction: t.direction, kind: t.classification, state: t.state, outcome: t.outcome, outcome_basis: t.outcome_basis, entry_date: t.entry_date, entry_precision: t.entry_precision, exit_date: t.exit_date, exit_precision: t.exit_precision,
  return_pct: t.return.value, return_low: t.return.low, return_high: t.return.high, return_source: t.return.inputs, return_missing_because: t.return.reason, r_multiple: t.r.value, r_missing_because: t.r.reason, holding_days: t.holding_days,
  setups: t.setups.map((s) => s.name).join('; '), sectors: t.sectors.map((s) => s.name).join('; '), market_at_entry: t.market.map((s) => s.name).join('; '), documentation: t.quality, open_questions: t.gaps.join('; '), id: t.id,
}));
