/** His market readings, the exposure he states and the trades he opened, on one time line. Position repeats what colour says. */
import { useMemo, useState } from 'react';
import { day, num, plural } from '../lib/format';
import { Hatch, Tip, useSize } from './base';

export interface Reading { id: string; date: string; stance: string; posture: string; low: number | null; high: number | null; text: string | null; cash: number; regimes: string[] }
export interface Dot { id: string; symbol: string; outcome: string; date: string }

export function MarketBand({ readings, trades, gaps = [], onRead, onTrade, height = 250 }: { readings: Reading[]; trades?: Dot[]; gaps?: { from: string; to: string; months: number }[]; onRead: (id: string) => void; onTrade?: (id: string) => void; height?: number }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  const t = (d: string) => Date.parse(d) / 864e5;
  const span = useMemo(() => { const all = [...readings.map((r) => t(r.date)), ...(trades ?? []).map((x) => t(x.date))]; return all.length ? [Math.min(...all), Math.max(...all) + 1] : [0, 1]; }, [readings, trades]);
  if (!readings.length) return null;
  const left = 74, x = (d: number) => left + ((d - span[0]) / (span[1] - span[0])) * (w - left - 8);
  const typical = readings.length > 1 ? Math.max(1.4, Math.min(16, (w - left) / readings.length - 1)) : 10;
  const mid = 44, expTop = 98, expH = height - expTop - 62, tradeY = height - 34, y = (v: number) => expTop + (1 - v / 100) * expH;
  const years: number[] = [];
  for (let yr = new Date(span[0] * 864e5).getUTCFullYear(); yr <= new Date(span[1] * 864e5).getUTCFullYear(); yr++) years.push(yr);
  const every = [1, 2, 5, 10].find((s) => ((w - left) / years.length) * s >= 40) ?? 10;
  const r = at !== null ? readings[at] : null;
  return (
    <div className="chart" ref={ref}>
      {w > 0 && <svg width={w} height={height} role="img" aria-label={`${plural(readings.length, 'market reading')}. ${readings.filter((k) => k.stance === 'bullish').length} bullish, ${readings.filter((k) => k.stance === 'bearish').length} bearish. Exposure is stated in ${readings.filter((k) => k.low !== null).length}.`}
        onPointerMove={(e) => { const px = e.clientX - ref.current!.getBoundingClientRect().left; let best = 0; readings.forEach((k, i) => { if (Math.abs(x(t(k.date)) - px) < Math.abs(x(t(readings[best].date)) - px)) best = i; }); setAt(best); }} onPointerLeave={() => setAt(null)} onClick={(e) => { if (at !== null && !(e.target as Element).closest('.trade-dot')) onRead(readings[at].id); }} style={{ cursor: 'pointer' }}>
        <defs><Hatch id="nosay" /></defs>
        {gaps.filter((g) => g.months >= 3).map((g) => { const a = Math.max(left, x(t(`${g.from}-01`))), b = Math.min(w, x(t(`${g.to}-28`))); return b - a > 3 && <g key={g.from}><rect x={a} y={10} width={b - a} height={height - 32} fill="var(--wash)" />{b - a > 76 && <text x={(a + b) / 2} y={expTop + expH / 2 + 4} textAnchor="middle" className="gap-name">no issues</text>}</g>; })}
        <text x={0} y={mid - 17}>Bullish</text><text x={0} y={mid + 25}>Bearish</text><line x1={left} x2={w} y1={mid} y2={mid} className="axis" />
        {readings.map((k, i) => { const px = x(t(k.date)), up = k.stance === 'bullish', down = k.stance === 'bearish'; return <rect key={k.id} x={px - typical / 2} width={typical} y={up ? mid - 30 : down ? mid + 2 : mid - 3} height={up || down ? 28 : 6} rx={Math.min(2, typical / 3)} fill={up ? 'var(--bull)' : down ? 'var(--bear)' : 'var(--ink-3)'} opacity={at === null || at === i ? 1 : 0.55} />; })}
        <text x={0} y={y(100) + 4}>100%</text><text x={0} y={y(50) + 4}>invested</text><text x={0} y={y(0) + 4}>0%</text>
        {[0, 50, 100].map((v) => <line key={v} x1={left} x2={w} y1={y(v)} y2={y(v)} className="grid" />)}
        {readings.map((k) => { const px = x(t(k.date)); return k.low === null ? <rect key={k.id} x={px - typical / 2} y={y(100)} width={typical} height={expH} fill="url(#nosay)" /> : <rect key={k.id} x={px - typical / 2} y={y(k.high ?? k.low)} width={typical} height={Math.max(2.5, y(0) - y(k.high ?? k.low))} rx={Math.min(2, typical / 3)} fill="var(--ink)" opacity={0.75} />; })}
        {trades && <><text x={0} y={tradeY + 4}>Trades</text>{trades.map((d) => <path key={d.id} className="trade-dot" onClick={() => onTrade?.(d.id)} d={d.outcome === 'win' ? `M${x(t(d.date))},${tradeY - 5}l5,9h-10Z` : d.outcome === 'loss' ? `M${x(t(d.date))},${tradeY + 5}l5,-9h-10Z` : `M${x(t(d.date)) - 3.5},${tradeY}a3.5,3.5 0 1,0 7,0a3.5,3.5 0 1,0 -7,0`} fill={d.outcome === 'win' ? 'var(--win)' : d.outcome === 'loss' ? 'var(--loss)' : 'none'} stroke={d.outcome === 'unknown' || d.outcome === 'breakeven' ? 'var(--ink-2)' : 'var(--paper)'} strokeWidth={1}><title>{d.symbol}, {day(d.date)}</title></path>)}</>}
        {years.filter((yr) => (yr - years[0]) % every === 0).map((yr) => { const px = Math.max(left, x(Date.UTC(yr, 0, 1) / 864e5)); return px < w - 26 && <text key={yr} x={px} y={height - 6}>{yr}</text>; })}
        {r && <line x1={x(t(r.date))} x2={x(t(r.date))} y1={8} y2={height - 20} className="cross" />}
      </svg>}
      {r && <Tip x={x(t(r.date))} y={expTop - 16} width={w}><b>{day(r.date)}</b><span>{r.regimes.join(', ') || (r.stance === 'unknown' ? 'No clear view' : r.stance)}</span><span>{r.low === null ? 'Exposure not stated' : `${num(r.low)}${r.high !== null && r.high !== r.low ? ` to ${num(r.high)}` : ''}% invested (${r.text})`}</span></Tip>}
      <div className="legend"><span><i className="sw bull" />Bullish, above the line</span><span><i className="sw bear" />Bearish, below it</span><span><i className="sw ink" />Share invested</span><span><i className="sw hatch" />Exposure not stated</span></div>
    </div>
  );
}

export interface Month { month: string; n: number; bull: number; bear: number; stated: number; low: number | null; high: number | null; cash: number }
/** A long period, one bar per month. The height says which share of that month's readings was bullish or bearish; a click opens that year, reading by reading. */
export function MonthBand({ months, trades, onMonth, height = 250 }: { months: Month[]; trades?: Dot[]; onMonth: (m: string) => void; height?: number }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  if (!months.length) return null;
  const nr = (m: string) => Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7)) - 1, first = nr(months[0].month), total = nr(months[months.length - 1].month) - first + 1;
  const left = 74, step = Math.max(0.5, (w - left - 8) / total), x = (m: string) => left + (nr(m) - first) * step, bar = Math.max(1, step - (step > 4 ? 1.5 : 0.3));
  const mid = 48, reach = 36, expTop = 102, expH = height - expTop - 62, tradeY = height - 34, y = (v: number) => expTop + (1 - v / 100) * expH;
  const years = Array.from({ length: Math.ceil(total / 12) + 1 }, (_, i) => Math.floor(first / 12) + i), every = [1, 2, 5, 10].find((s) => ((w - left) / years.length) * s >= 40) ?? 10;
  const m = at === null ? null : months[at], share = (v: number, n: number) => `${Math.round((100 * v) / n)}%`;
  const near = (px: number) => { let best = 0; for (let i = 1; i < months.length; i++) if (Math.abs(x(months[i].month) + step / 2 - px) < Math.abs(x(months[best].month) + step / 2 - px)) best = i; return best; };
  return (
    <div className="chart" ref={ref} tabIndex={0} role="group" aria-label={`His market readings in ${plural(months.length, 'month')}. Use the arrow keys to move and Enter to open that year.`} onKeyDown={(e) => { if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); setAt((v) => Math.max(0, Math.min(months.length - 1, (v ?? -1) + (e.key === 'ArrowRight' ? 1 : -1)))); } if (e.key === 'Enter' && m) onMonth(m.month); }}>
      {w > 0 && <svg width={w} height={height} onPointerMove={(e) => setAt(near(e.clientX - ref.current!.getBoundingClientRect().left))} onPointerLeave={() => setAt(null)} onClick={() => m && onMonth(m.month)} style={{ cursor: 'pointer' }}>
        <defs><Hatch id="nosay-m" /></defs>
        <text x={0} y={mid - 17}>Bullish</text><text x={0} y={mid + 25}>Bearish</text><line x1={left} x2={w} y1={mid} y2={mid} className="axis" />
        <text x={0} y={y(100) + 4}>100%</text><text x={0} y={y(50) + 4}>invested</text><text x={0} y={y(0) + 4}>0%</text>
        {[0, 50, 100].map((v) => <line key={v} x1={left} x2={w} y1={y(v)} y2={y(v)} className="grid" />)}
        {months.map((k, i) => <g key={k.month} opacity={at === null || at === i ? 1 : 0.6}>
          <rect x={x(k.month)} width={bar} y={mid - (k.bull / k.n) * reach} height={(k.bull / k.n) * reach} fill="var(--bull)" /><rect x={x(k.month)} width={bar} y={mid} height={(k.bear / k.n) * reach} fill="var(--bear)" />
          {k.low === null ? <rect x={x(k.month)} width={bar} y={y(100)} height={expH} fill="url(#nosay-m)" opacity={0.7} /> : <rect x={x(k.month)} width={Math.max(2, bar)} y={y(k.high ?? k.low)} height={Math.max(2.5, y(0) - y(k.high ?? k.low))} fill="var(--ink)" opacity={0.75} />}
        </g>)}
        {trades && <><text x={0} y={tradeY + 4}>Trades</text>{trades.filter((d) => d.date).map((d) => <circle key={d.id} cx={x(d.date.slice(0, 7)) + step / 2} cy={tradeY + (d.outcome === 'win' ? -5 : d.outcome === 'loss' ? 5 : 0)} r={2} fill={d.outcome === 'win' ? 'var(--win)' : d.outcome === 'loss' ? 'var(--loss)' : 'var(--ink-3)'} />)}</>}
        {years.filter((v) => v % every === 0 && v * 12 >= first && v * 12 < first + total).map((v) => <text key={v} x={left + (v * 12 - first) * step} y={height - 6}>{v}</text>)}
        {m && <line x1={x(m.month) + step / 2} x2={x(m.month) + step / 2} y1={8} y2={height - 20} className="cross" />}
      </svg>}
      {m && <Tip x={x(m.month) + step / 2} y={expTop - 16} width={w}><b>{day(`${m.month}-01`, 'month')}</b><span>{share(m.bull, m.n)} of {plural(m.n, 'reading')} bullish, {share(m.bear, m.n)} bearish</span><span>{m.low === null ? 'Exposure not stated' : `About ${num(Math.round(m.low))}% invested, as he says in ${plural(m.stated, 'reading')}`}</span></Tip>}
      <div className="legend"><span><i className="sw bull" />Share of bullish readings</span><span><i className="sw bear" />Share of bearish readings</span><span><i className="sw ink" />Share invested</span><span><i className="sw hatch" />Exposure not stated</span></div>
    </div>
  );
}
