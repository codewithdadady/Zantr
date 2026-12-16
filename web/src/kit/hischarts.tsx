import { useState } from 'react';
import { post } from '../lib/api';
import { useApp } from '../lib/app';
import { day, num, plural } from '../lib/format';
import { Go } from '../lib/period';
import { Layer } from './ui';

export interface Shown { id: string; symbol: string; is_index: number; company_id: string | null; drawn_on: string | null; issue_id?: string; date?: string | null; passage_id?: string | null }
const INDEX: Record<string, string> = { OTC: 'NASDAQ', OTCD: 'NASDAQ', COMP: 'NASDAQ', SPX: 'S&P 500', SPY: 'S&P 500', DJIA: 'Dow Jones', NDX: 'NASDAQ 100', QQQ: 'NASDAQ 100', QQQQ: 'NASDAQ 100', RUT: 'Russell 2000', IWM: 'Russell 2000', OSC: 'His oscillator', MC: 'His oscillator', SOX: 'Semiconductors', VIX: 'Volatility index', TRAN: 'Transports', SHANG: 'Shanghai', BTK: 'Biotechnology' };
const label = (c: Shown) => (c.is_index ? INDEX[c.symbol] ?? c.symbol : c.symbol);

/** The charts he printed. The letters only link to them, so they come from his website, one by one, once the reader has said yes. */
export function HisCharts({ charts, dated, limit = 60, offer = true }: { charts: Shown[]; dated?: boolean; limit?: number; offer?: boolean }) {
  const { state, refresh } = useApp();
  const [open, setOpen] = useState<Shown | null>(null), [ask, setAsk] = useState(false), [gone, setGone] = useState<Set<string>>(new Set()), [all, setAll] = useState(false);
  const on = !!state?.his_charts, shown = all ? charts : charts.slice(0, limit);
  const turn = async (v: boolean) => { await post(`/his-charts?on=${v}`, {}); setAsk(false); refresh(); };
  if (!charts.length) return null;
  return (
    <>
      <div className={on ? 'his' : 'his names'}>
        {shown.map((c) => {
          const name = label(c), when = dated ? day(c.date ?? c.drawn_on) : null;
          if (!on || gone.has(c.id)) return c.company_id && !dated ? <Go key={c.id} to={`/stocks/${c.company_id}`} className="ticker" title={gone.has(c.id) ? 'This chart cannot be opened on his website now' : `His chart of ${name}`}>{name}</Go> : dated && c.issue_id ? <Go key={c.id} to={`/archive/${c.issue_id}`} className="tag">{when}</Go> : <span key={c.id} className="tag still">{name}</span>;
          return <figure key={c.id}><button type="button" onClick={() => setOpen(c)} aria-label={`Open his chart of ${name}${c.drawn_on ? `, ${day(c.drawn_on)}` : ''}`}><img src={`/api/shown/${c.id}/picture`} alt={`His chart of ${name}`} loading="lazy" onError={() => setGone((g) => new Set(g).add(c.id))} /></button><figcaption><b>{name}</b>{when && <span>{when}</span>}</figcaption></figure>;
        })}
        {charts.length > shown.length && <button type="button" className="btn" onClick={() => setAll(true)}>Show all {num(charts.length)}</button>}
        {!on && offer && <button type="button" className="btn ghost" onClick={() => setAsk(true)}>{charts.length === 1 ? 'See his chart' : 'See his charts'}</button>}
      </div>
      <Layer open={ask} onClose={() => setAsk(false)} title="His charts are on his website">
        <p>The letters in your folder only link to their charts. The pictures are on chartpattern.com.</p>
        <p>This site can open each chart there when you open a letter, and keep it on this computer. His website then sees that somebody asked for that chart, as it would if you opened the letter in a browser. Your notes and everything else stay here.</p>
        <div className="filters"><button type="button" className="btn solid" onClick={() => void turn(true)}>Show his charts</button><button type="button" className="btn" onClick={() => setAsk(false)}>Not now</button></div>
      </Layer>
      <Layer wide open={!!open} onClose={() => setOpen(null)} title={open ? label(open) : ''}>{open && <><img src={`/api/shown/${open.id}/picture`} alt={`His chart of ${label(open)}`} className="cite-chart" /><p className="soft">His own chart and markings{open.drawn_on ? `, ${day(open.drawn_on)}` : ''}. {open.company_id && <Go to={`/stocks/${open.company_id}`} onClick={() => setOpen(null)}>Everything about {open.symbol}</Go>} {open.issue_id && <Go to={`/archive/${open.issue_id}`} onClick={() => setOpen(null)}>Open the letter</Go>}</p></>}</Layer>
    </>
  );
}
export const chartCount = (n: number) => plural(n, 'chart');
