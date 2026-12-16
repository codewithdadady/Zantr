import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { day, num, pct, plural, unit as withUnit } from '../lib/format';
import { useGo } from '../lib/period';
import { Hatch, ticks, Tip, TONE, useSize } from './base';

const ORDER = ['win', 'loss', 'breakeven', 'unknown', 'other'] as const;
const NAMES: Record<string, string> = { win: 'Win', loss: 'Loss', breakeven: 'Breakeven', unknown: 'Result unknown', other: 'Result unknown or breakeven' };
export const Legend = ({ keys }: { keys: string[] }) => <div className="legend">{keys.map((k) => <span key={k}><i className={`sw ${k}`} aria-hidden />{NAMES[k] ?? k}</span>)}</div>;

/** Trades per year, one stack per year. Years without any issue are hatched, because silence is not inactivity. */
export function YearColumns({ data, years, empty, height = 190, onPick }: { data: Record<string, Record<string, number>>; years: number[]; empty: Set<number>; height?: number; onPick?: (year: number) => void }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const id = useId().replace(/:/g, '');
  const [at, setAt] = useState<number | null>(null);
  const total = (y: number) => Object.values(data[y] ?? {}).reduce((a, b) => a + b, 0);
  const max = Math.max(1, ...years.map(total)), left = 28, bottom = 22, H = height - bottom, slot = (w - left) / Math.max(1, years.length), bar = Math.min(24, slot * 0.64);
  const t = ticks(max, 3), keys = ORDER.filter((k) => years.some((y) => data[y]?.[k]));
  const every = [1, 2, 5, 10].find((s) => slot * s >= 34) ?? 10;
  return (
    <div className="chart" ref={ref}>
      {w > 0 && <svg width={w} height={height} role="img" aria-label={`Trades per year: ${years.map((y) => `${y} ${total(y)}`).join(', ')}`} onPointerLeave={() => setAt(null)}>
        <defs><Hatch id={id} /><Hatch id="unknown" color="var(--ink-3)" /></defs>
        {t.map((v) => <g key={v}><line x1={left} x2={w} y1={H - (v / max) * (H - 8)} y2={H - (v / max) * (H - 8)} className="grid" /><text x={left - 7} y={H - (v / max) * (H - 8) + 3.5} textAnchor="end">{v}</text></g>)}
        {years.map((y, i) => {
          const px = left + i * slot + (slot - bar) / 2;
          let top = H;
          return (
            <g key={y} opacity={at !== null && at !== i ? 0.5 : 1} onPointerEnter={() => setAt(i)} onClick={() => onPick?.(y)} style={{ cursor: onPick ? 'pointer' : undefined }}>
              <rect x={left + i * slot} y={0} width={slot} height={height} fill="transparent" />
              {empty.has(y) && <rect x={left + i * slot + 1} y={4} width={slot - 2} height={H - 5} fill={`url(#${id})`} />}
              {keys.map((k) => { const v = data[y]?.[k] ?? 0; if (!v) return null; const h = (v / max) * (H - 8); top -= h; return <rect key={k} x={px} y={top} width={bar} height={Math.max(1, h - 2)} rx={Math.min(3, h / 3)} fill={k === 'other' ? TONE.unknown : TONE[k]} />; })}
              {i % every === 0 && <text x={left + i * slot + slot / 2} y={height - 6} textAnchor="middle">{slot < 30 ? `’${String(y).slice(2)}` : y}</text>}
            </g>
          );
        })}
      </svg>}
      {at !== null && <Tip x={left + at * slot + slot / 2} y={-6} width={w}><b>{years[at]}</b>{empty.has(years[at]) ? <span>No issue in the archive</span> : total(years[at]) ? keys.filter((k) => data[years[at]]?.[k]).map((k) => <span key={k}><i className={`sw ${k}`} />{data[years[at]][k]} {NAMES[k].toLowerCase()}</span>) : <span>No documented trade</span>}</Tip>}
      {keys.length > 1 && <Legend keys={[...keys]} />}
    </div>
  );
}

/** Ranked bars. One colour, because the length already says everything. */
export function BarList({ rows, onPick, unit = '', max: top }: { rows: { id: string; name: ReactNode; value: number; note?: ReactNode }[]; onPick?: (id: string) => void; unit?: string; max?: number }) {
  const max = top ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <ol className="barlist">{rows.map((r) => {
      const inner = <><span className="barlist-name">{r.name}</span><span className="barlist-bar"><i style={{ width: `${(r.value / max) * 100}%` }} /></span><span className="barlist-value">{num(r.value)}{unit}</span>{r.note && <small>{r.note}</small>}</>;
      return <li key={r.id}>{onPick ? <button type="button" onClick={() => onPick(r.id)}>{inner}</button> : <div>{inner}</div>}</li>;
    })}</ol>
  );
}

/** How long trades were held. Wins and losses share each bar, because a long holding time alone says nothing. */
export function HeldBars({ bins, onPick }: { bins: { label: string; count: number; ids: string[]; outcomes: Record<string, number> }[]; onPick: (title: string, ids: string[]) => void }) {
  const max = Math.max(1, ...bins.map((b) => b.count)), keys = ORDER.filter((k) => bins.some((b) => b.outcomes[k]));
  return (
    <div>
      <ol className="barlist">{bins.map((b) => {
        const said = keys.filter((k) => b.outcomes[k]).map((k) => `${NAMES[k]} ${b.outcomes[k]}`).join(', ');
        const inner = <><span className="barlist-name">{b.label.replace(/^(\d+)-(\d+)/, '$1 to $2')}</span><span className="barlist-bar split" title={said}>{keys.map((k) => b.outcomes[k] > 0 && <i key={k} style={{ width: `${(b.outcomes[k] / max) * 100}%`, background: k === 'breakeven' ? 'var(--ink-3)' : TONE[k] }} />)}</span><span className="barlist-value">{num(b.count)}</span></>;
        return <li key={b.label}>{b.count ? <button type="button" aria-label={`${b.label}: ${plural(b.count, 'trade')}. ${said}`} onClick={() => onPick(`Held ${b.label.toLowerCase()}`, b.ids)}>{inner}</button> : <div>{inner}</div>}</li>;
      })}</ol>
      {keys.length > 1 && <Legend keys={[...keys]} />}
    </div>
  );
}

/** How results are spread. Each bar opens the trades inside it. */
export function Histogram({ bins, unit, onPick, height = 200 }: { bins: { from: number | null; to: number | null; count: number; ids: string[] }[]; unit: 'percent' | 'R'; onPick: (title: string, ids: string[]) => void; height?: number }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  const max = Math.max(1, ...bins.map((b) => b.count)), left = 26, bottom = 34, H = height - bottom, slot = (w - left) / bins.length;
  const u = unit === 'R' ? 'R' : '%';
  const name = (b: (typeof bins)[number]) => (b.from == null ? `below ${num(b.to)}${u}` : b.to == null ? `${num(b.from)}${u} or more` : `${num(b.from)} to ${num(b.to)}${u}`);
  return (
    <div className="chart" ref={ref}>
      {w > 0 && <svg width={w} height={height} role="group" aria-label={`Results by size: ${bins.map((b) => `${name(b)}: ${b.count}`).join(', ')}`} onPointerLeave={() => setAt(null)}>
        {ticks(max, 3).map((v) => <g key={v}><line x1={left} x2={w} y1={H - (v / max) * (H - 18)} y2={H - (v / max) * (H - 18)} className="grid" /><text x={left - 7} y={H - (v / max) * (H - 18) + 3.5} textAnchor="end">{v}</text></g>)}
        {bins.map((b, i) => {
          const h = (b.count / max) * (H - 18), loss = b.to != null && b.to <= 0, bw = Math.min(54, slot - 3);
          return (
            <g key={i} tabIndex={b.count ? 0 : -1} role="button" aria-label={`${name(b)}: ${plural(b.count, 'trade')}`} onPointerEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)} onClick={() => b.count && onPick(`Results ${name(b)}`, b.ids)} onKeyDown={(e) => { if (e.key === 'Enter' && b.count) onPick(`Results ${name(b)}`, b.ids); }} style={{ cursor: b.count ? 'pointer' : 'default' }}>
              <rect x={left + i * slot} y={0} width={slot} height={height} fill="transparent" />
              {b.count > 0 && <><rect x={left + i * slot + (slot - bw) / 2} y={H - h} width={bw} height={h} rx={4} fill={loss ? 'var(--loss)' : 'var(--win)'} opacity={at !== null && at !== i ? 0.45 : 1} /><rect x={left + i * slot + (slot - bw) / 2} y={H - Math.min(4, h)} width={bw} height={Math.min(4, h)} fill={loss ? 'var(--loss)' : 'var(--win)'} opacity={at !== null && at !== i ? 0.45 : 1} /><text x={left + i * slot + slot / 2} y={H - h - 6} textAnchor="middle" className="strong">{b.count}</text></>}
              {i > 0 && <text x={left + i * slot} y={H + 15} textAnchor="middle">{num(b.from)}{w > 560 ? u : ''}</text>}
            </g>
          );
        })}
        <line x1={left} x2={w} y1={H} y2={H} className="axis" />
        <text x={left + (w - left) / 2} y={height - 3} textAnchor="middle">{unit === 'R' ? 'Result in R' : 'Result in percent'}</text>
      </svg>}
    </div>
  );
}

/** Topics down, years across. Darker means more issues. A hatched cell is a year without issues. */
export function Heat({ rows, years, empty, issues, to }: { rows: { id: string; name: string; years: Record<string, number> }[]; years: number[]; empty: Set<number>; issues: Record<string, number>; to: (id: string) => string }) {
  const [at, setAt] = useState<[number, number] | null>(null);
  const go = useGo();
  const grid = useRef<HTMLDivElement>(null);
  const share = (r: number, y: number) => { const n = rows[r].years[years[y]] ?? 0; return issues[years[y]] ? n / issues[years[y]] : 0; };
  const top = Math.max(0.05, ...rows.flatMap((_, r) => years.map((_, y) => share(r, y))));
  const open = (r: number, y: number) => go(`${to(rows[r].id)}?from=${years[y]}&to=${years[y]}`);
  const key = (e: KeyboardEvent) => {
    const [r, y] = at ?? [0, 0];
    const next = { ArrowRight: [r, y + 1], ArrowLeft: [r, y - 1], ArrowDown: [r + 1, y], ArrowUp: [r - 1, y] }[e.key];
    if (next) { e.preventDefault(); setAt([Math.max(0, Math.min(rows.length - 1, next[0])), Math.max(0, Math.min(years.length - 1, next[1]))]); }
    if (e.key === 'Enter' && at) open(...at);
  };
  return (
    <div className="heat-wrap">
      <div className="heat" ref={grid} tabIndex={0} role="grid" aria-label="How often each topic comes up, by year. Use the arrow keys." onKeyDown={key} onBlur={() => setAt(null)} onPointerLeave={() => setAt(null)} style={{ gridTemplateColumns: `minmax(120px, 190px) repeat(${years.length}, minmax(15px, 1fr))` }}>
        <span />{years.map((y, i) => <span key={y} className={`heat-year${at?.[1] === i ? ' on' : ''}`}>{years.length > 12 && i % 2 ? '' : <><b className="only-wide">{y}</b><b className="only-narrow">{String(y).slice(2)}</b></>}</span>)}
        {rows.map((row, r) => [
          <button type="button" key={row.id} className={`heat-name${at?.[0] === r ? ' on' : ''}`} onClick={() => go(to(row.id))}>{row.name}</button>,
          ...years.map((y, i) => <i key={`${row.id}${y}`} role="gridcell" aria-label={`${row.name}, ${y}: ${empty.has(y) ? 'no issues' : plural(row.years[y] ?? 0, 'issue')}`} className={`cell${empty.has(y) ? ' gap' : ''}${at && at[0] === r && at[1] === i ? ' on' : ''}`} style={empty.has(y) || !row.years[y] ? undefined : { backgroundColor: `color-mix(in oklab, var(--ink) ${Math.round(14 + 78 * (share(r, i) / top))}%, var(--paper))` }} onPointerEnter={() => setAt([r, i])} onClick={() => open(r, i)} />),
        ])}
      </div>
      <p className="heat-read" aria-live="polite">{at ? <><b>{rows[at[0]].name}, {years[at[1]]}</b> {empty.has(years[at[1]]) ? 'The archive has no issue from this year.' : `${rows[at[0]].years[years[at[1]]] ?? 0} of ${plural(issues[years[at[1]]] ?? 0, 'issue')} (${pct(share(...at) * 100, { digits: 0 })})`}</> : 'Shade shows the share of a year’s issues that discuss the topic, so years with many issues do not look busier.'}</p>
    </div>
  );
}

/** Results of single trades as dots, with the middle one marked. Used to set winners beside losers. */
export function Strips({ win, loss, unit, onPick }: { win: { id: string; value: number }[]; loss: { id: string; value: number }[]; unit: string; onPick: (title: string, ids: string[]) => void }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const all = [...win, ...loss].map((p) => p.value);
  const [at, setAt] = useState<{ x: number; y: number; v: number } | null>(null);
  if (!all.length) return <p className="soft">No trade documents this.</p>;
  const lo = Math.min(0, ...all), hi = Math.max(...all, lo + 1), left = 54, x = (v: number) => left + 8 + ((v - lo) / (hi - lo)) * (w - left - 22);
  const mid = (p: { value: number }[]) => (p.length ? (p.length % 2 ? p[(p.length - 1) / 2].value : (p[p.length / 2 - 1].value + p[p.length / 2].value) / 2) : null);
  return (
    <div className="chart" ref={ref}>
      {w > 0 && <svg width={w} height={104} role="img" aria-label={`Winners, middle value ${withUnit(mid(win), unit)}. Losers, middle value ${withUnit(mid(loss), unit)}.`}>
        {([['win', win, 24], ['loss', loss, 60]] as const).map(([k, pts, y]) => <g key={k}>
          <text x={0} y={y + 4} className="strong">{k === 'win' ? 'Winners' : 'Losers'}</text><line x1={left} x2={w} y1={y} y2={y} className="grid" />
          {pts.map((p) => <circle key={p.id} cx={x(p.value)} cy={y} r={4.5} fill={TONE[k]} stroke="var(--paper)" strokeWidth={1.5} opacity={0.85} onPointerEnter={() => setAt({ x: x(p.value), y, v: p.value })} onPointerLeave={() => setAt(null)} onClick={() => onPick(`${k === 'win' ? 'Winner' : 'Loser'}: ${withUnit(p.value, unit)}`, [p.id])} style={{ cursor: 'pointer' }} />)}
          {mid(pts) != null && <g><line x1={x(mid(pts)!)} x2={x(mid(pts)!)} y1={y - 13} y2={y + 13} stroke="var(--ink)" strokeWidth={2} /><text x={x(mid(pts)!)} y={y - 15} textAnchor="middle" className="strong">{withUnit(mid(pts), unit)}</text></g>}
        </g>)}
        {ticks(hi, 5, lo).map((v) => <text key={v} x={x(v)} y={98} textAnchor="middle">{num(v, v % 1 ? 1 : 0)}</text>)}
      </svg>}
      {at && <Tip x={at.x} y={at.y - 42} width={w}><b>{withUnit(at.v, unit)}</b></Tip>}
    </div>
  );
}

/** Adds up results trade by trade. Adapted from Revenue Pulse: drag or use the arrow keys to read any point. */
export function Running({ points, unit }: { points: { date: string; symbol: string; value: number; total: number; id: string }[]; unit: 'R' | 'percent' }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  const go = useGo();
  if (points.length < 2) return <p className="soft">At least two measured trades with known exit dates are needed.</p>;
  const H = 190, left = 44, totals = [0, ...points.map((p) => p.total)], lo = Math.min(...totals), hi = Math.max(...totals, lo + 1);
  const x = (i: number) => left + (i / points.length) * (w - left - 10), y = (v: number) => 12 + (1 - (v - lo) / (hi - lo)) * (H - 40);
  const i = at ?? points.length - 1, p = points[i];
  const line = totals.map((v, n) => `${n ? 'L' : 'M'}${x(n)},${y(v)}`).join('');
  return (
    <div className="chart" ref={ref} tabIndex={0} role="slider" aria-label="Running total of documented results" aria-valuemin={1} aria-valuemax={points.length} aria-valuenow={i + 1} aria-valuetext={`${p.symbol}, ${withUnit(p.total, unit, true)}`}
      onKeyDown={(e) => { const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (by) { e.preventDefault(); setAt(Math.max(0, Math.min(points.length - 1, i + by))); } if (e.key === 'Enter') go(`/trades/${p.id}`); }} onBlur={() => setAt(null)}>
      <div className="readout"><strong>{withUnit(p.total, unit, true)}</strong><span>after {p.symbol} ({withUnit(p.value, unit, true)}), {plural(i + 1, 'trade')}, {day(p.date)}</span></div>
      {w > 0 && <svg width={w} height={H} onPointerMove={(e) => setAt(Math.max(0, Math.min(points.length - 1, Math.round(((e.clientX - ref.current!.getBoundingClientRect().left - left) / (w - left - 10)) * points.length) - 1)))} onPointerLeave={() => setAt(null)} onClick={() => go(`/trades/${p.id}`)} style={{ cursor: 'crosshair' }}>
        {ticks(hi, 3, lo).map((v) => <g key={v}><line x1={left} x2={w} y1={y(v)} y2={y(v)} className="grid" /><text x={left - 8} y={y(v) + 3.5} textAnchor="end">{num(v)}</text></g>)}
        <path d={`${line}L${x(points.length)},${y(0)}L${x(0)},${y(0)}Z`} fill="var(--ink)" opacity={0.07} /><path d={line} fill="none" stroke="var(--ink)" strokeWidth={2} strokeLinejoin="round" />
        <line x1={x(i + 1)} x2={x(i + 1)} y1={8} y2={H - 24} className="cross" /><circle cx={x(i + 1)} cy={y(p.total)} r={5} fill={p.value >= 0 ? 'var(--win)' : 'var(--loss)'} stroke="var(--paper)" strokeWidth={2} />
        <text x={left} y={H - 6}>{points[0].date.slice(0, 4)}</text><text x={w - 8} y={H - 6} textAnchor="end">{points[points.length - 1].date.slice(0, 4)}</text>
      </svg>}
    </div>
  );
}

/** How fast the gains add up when the biggest winner goes first. */
export function Pareto({ curve, onPick }: { curve: { id: string; symbol: string; value: number; running: number }[]; onPick: (title: string, ids: string[]) => void }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  if (!curve.length) return <p className="soft">No measured winner.</p>;
  const H = 170, left = 40, n = curve.length, x = (i: number) => left + (i / n) * (w - left - 8), y = (v: number) => 10 + (1 - v / 100) * (H - 38);
  return (
    <div className="chart" ref={ref}>
      {w > 0 && <svg width={w} height={H} role="img" aria-label={`The largest winner brought ${pct(curve[0].running, { digits: 0 })} of all gains.`} onPointerMove={(e) => setAt(Math.max(0, Math.min(n - 1, Math.floor(((e.clientX - ref.current!.getBoundingClientRect().left - left) / (w - left - 8)) * n))))} onPointerLeave={() => setAt(null)} onClick={() => at !== null && onPick(`The ${at + 1} largest measured winners`, curve.slice(0, at + 1).map((c) => c.id))} style={{ cursor: 'pointer' }}>
        {[0, 50, 100].map((v) => <g key={v}><line x1={left} x2={w} y1={y(v)} y2={y(v)} className="grid" /><text x={left - 8} y={y(v) + 3.5} textAnchor="end">{v}%</text></g>)}
        <line x1={x(0)} y1={y(0)} x2={x(n)} y2={y(100)} className="even" />
        <path d={`M${x(0)},${y(0)}${curve.map((c, i) => `L${x(i + 1)},${y(c.running)}`).join('')}`} fill="none" stroke="var(--win)" strokeWidth={2} strokeLinejoin="round" />
        {at !== null && <><line x1={x(at + 1)} x2={x(at + 1)} y1={8} y2={y(0)} className="cross" /><circle cx={x(at + 1)} cy={y(curve[at].running)} r={5} fill="var(--win)" stroke="var(--paper)" strokeWidth={2} /></>}
        <text x={left} y={H - 8}>largest winner first</text><text x={w - 8} y={H - 8} textAnchor="end">{plural(n, 'winner')}</text>
      </svg>}
      {at !== null && <Tip x={x(at + 1)} y={y(curve[at].running) - 52} width={w}><b>{pct(curve[at].running, { digits: 0 })} of gains</b><span>from the {at ? `${at + 1} largest winners` : 'largest winner'}</span></Tip>}
    </div>
  );
}

/** A row of years: filled where something appears, hatched where the archive is silent. */
export function YearDots({ years, on, empty }: { years: number[]; on: Set<string>; empty: Set<number> }) {
  return <span className="yeardots" role="img" aria-label={`Appears in ${[...on].join(', ')}`}>{years.map((y) => <i key={y} title={`${y}${empty.has(y) ? ': no issues in the archive' : on.has(String(y)) ? '' : ': not mentioned'}`} className={empty.has(y) ? 'gap' : on.has(String(y)) ? 'on' : ''} />)}</span>;
}
