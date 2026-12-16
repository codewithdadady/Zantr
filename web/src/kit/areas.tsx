import { useState } from 'react';
import { useApi } from '../lib/api';
import { day, num, plural } from '../lib/format';
import { Go } from '../lib/period';
import { Choice, Load, Section } from './ui';

interface Area { id: string; date: string | null; symbol: string; company_id: string | null; name: string | null; low: number | null; high: number | null; gain: number | null; percent: number | null; reached: number | null; worked_out: number | null; share: number | null; short: number; closed: number; span: string; issue_id: string; passage_id: string; quote: string }
interface Report { total: number; stocks: number; up: number; down: number; years: { year: string; results: number; up: number; down: number; announced: number }[]; items: Area[] }

const usd = (v: number) => `${v < 0 ? '−' : '+'}$${num(Math.abs(v))}`;
/** How far a pick had run from the price he named, in his own figures. */
function Moved({ a }: { a: Area }) {
  const v = a.gain ?? a.worked_out;
  return <><b className={(v ?? a.percent ?? 0) < 0 ? 'loss' : 'win'}>{v !== null ? usd(v) : `${(a.percent ?? 0) < 0 ? '−' : '+'}${num(Math.abs(a.percent ?? 0))}%`}</b>{a.share !== null && v !== null && <small>{num(a.share)}%</small>}{a.worked_out !== null && <small title="He gives both prices; the difference is worked out here">worked out</small>}</>;
}

/** His "technical buy areas": from 2013 on he reports moves from them far more often than trades. */
export function Areas({ company }: { company?: string }) {
  const [sort, setSort] = useState('new'), [n, setN] = useState(company ? 8 : 12);
  const q = useApi<Report>('/areas', { company, sort, limit: n }, { period: !company });
  if (company && q.data && !q.data.total) return null;
  return (
    <Section title={company ? 'From his buy areas' : 'How far his picks ran from his buy areas'} note="In later years he rarely writes down a purchase. He names the price above which a stock is a buy, and later reports how far it has moved from there. These are his own figures, in dollars a share. They do not prove that he bought." right={<Choice label="Order" value={sort} onChange={setSort} options={[{ id: 'new', name: 'Newest' }, { id: 'old', name: 'Oldest' }, { id: 'dollars', name: 'Largest' }]} />}>
      <Load q={q} lines={5}>{(d) => !d.total ? <p className="soft">He reports no move from a buy area in these years.</p> : <>
        {!company && <>
          <p>{plural(d.total, 'report')} on {plural(d.stocks, 'stock')}: {num(d.up)} times the stock had moved his way, {num(d.down)} times against him. He mostly names the ones that worked, so <b>this is not a success rate</b>.</p>
          <ol className="yearbars wide" aria-label="Reports by year">{d.years.map((y) => <li key={y.year} title={`${y.year}: ${plural(y.results, 'report')}, and ${plural(y.announced, 'buy area')} named without a result`}><i style={{ height: `${(100 * y.results) / Math.max(1, ...d.years.map((v) => v.results))}%` }} /><span>{y.year.slice(2)}</span></li>)}</ol>
        </>}
        <div className="table-wrap"><table className="trades areas"><thead><tr><th>Issue</th>{!company && <th>Stock</th>}<th className="n">Moved</th><th className="n">Buy area</th><th>In his words</th></tr></thead><tbody>{d.items.map((a) => <tr key={a.id}>
          <td><Go to={`/archive/${a.issue_id}?p=${a.passage_id}`} className="cite">{day(a.date)}</Go></td>
          {!company && <td>{a.company_id ? <Go to={`/stocks/${a.company_id}`} className="ticker">{a.symbol}</Go> : <span className="ticker">{a.symbol}</span>}{a.name && <small>{a.name}</small>}</td>}
          <td className="n"><Moved a={a} />{a.short === 1 && <small>sold short</small>}{a.closed === 1 && <small>closed or reduced</small>}</td>
          <td className="n">{a.low === null ? <span className="soft">not stated</span> : `$${num(a.low)}${a.high ? `–${num(a.high)}` : ''}`}</td>
          <td className="words">{a.quote}</td></tr>)}</tbody></table></div>
        {d.total > d.items.length && <button type="button" className="btn ghost" onClick={() => setN(Math.min(200, n + 40))}>Show more</button>}
      </>}</Load>
    </Section>
  );
}
