/**
 * Daily prices with his documented prices on top. Bars are drawn without colour, so that the only coloured things are
 * what he did: filled marks happened, hollow marks are plans and levels, dashed lines are levels he named.
 */
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { day, eventName, num, price } from '../lib/format';
import { ticks, useSize } from './base';

export type Bar = [date: string, open: number, high: number, low: number, close: number, volume: number | null];
export interface Marker { event: string; type: string; executed: string; date: string | null; published_on: string | null; printed: string | null; low: number; high: number; approximate: boolean }
export interface ChartData { available: boolean; reason?: string; bars: Bar[]; markers: Marker[]; matched: boolean | null; notes: string[]; splits: { date: string; kind: string; ratio: number; source: string }[]; source: string; adjustment: string; timeframe: string; symbol: string }

const ADJUSTED: Record<string, string> = { unadjusted: 'prices as printed at the time', split_adjusted: 'adjusted for splits', split_and_dividend_adjusted: 'adjusted for splits and dividends', unknown: 'adjustment not known' };
const DEALS = new Set(['entry', 'add', 'partial_exit', 'exit', 'stop_hit', 'reentry']);
const average = (bars: Bar[], n: number) => { let sum = 0; return bars.map((b, i) => { sum += b[4] - (i >= n ? bars[i - n][4] : 0); return i >= n - 1 ? sum / n : null; }); };

export interface Pick { id: string; label: string; value: number | null; tone: 'win' | 'loss' }

export function PriceChart({ bars, markers = [], direction = 'long', focus, onFocus, hold, height = 420, picks, onPick, active, cutoff, hideDates }: {
  bars: Bar[]; markers?: Marker[]; direction?: string; focus?: string | null; onFocus?: (event: string | null) => void; hold?: [string | null, string | null]; height?: number;
  picks?: Pick[]; onPick?: (id: string, value: number) => void; active?: string; cutoff?: string; hideDates?: boolean;
}) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [view, setView] = useState<[number, number]>([0, bars.length]);
  const [cross, setCross] = useState<{ i: number; y: number } | null>(null);
  const [lines, setLines] = useState<Record<number, boolean>>({});
  const drag = useRef<{ x: number; view: [number, number]; moved: boolean } | null>(null);
  useEffect(() => setView([0, bars.length]), [bars]);
  const index = useMemo(() => new Map(bars.map((b, i) => [b[0], i])), [bars]);
  const place = (d: string | null) => { if (!d) return null; if (index.has(d)) return index.get(d)!; const after = bars.findIndex((b) => b[0] >= d); return after < 0 ? (d > bars[bars.length - 1][0] ? bars.length - 1 : null) : after; };
  const averages = useMemo(() => ({ 21: average(bars, 21), 50: average(bars, 50) }) as Record<number, (number | null)[]>, [bars]);

  const [a, b] = view, count = Math.max(1, b - a), right = 58, volH = 46, axisH = 22, H = height - volH - axisH, plotW = Math.max(1, w - right);
  const seen = bars.slice(Math.floor(a), Math.ceil(b));
  const inView = markers.filter((m) => { const i = place(m.date ?? m.published_on); return i !== null && i >= a && i <= b; });
  const lows = [...seen.map((s) => s[3]), ...inView.map((m) => m.low), ...(picks ?? []).flatMap((p) => p.value ?? [])], highs = [...seen.map((s) => s[2]), ...inView.map((m) => m.high), ...(picks ?? []).flatMap((p) => p.value ?? [])];
  const pad = (Math.max(...highs) - Math.min(...lows)) * 0.07 || 1, lo = Math.max(0, Math.min(...lows) - pad), hi = Math.max(...highs) + pad;
  const x = (i: number) => ((i - a + 0.5) / count) * plotW, y = (v: number) => 10 + (1 - (v - lo) / (hi - lo)) * (H - 20), value = (py: number) => lo + (1 - (py - 10) / (H - 20)) * (hi - lo);
  const slot = plotW / count, body = Math.max(1, Math.min(9, slot * 0.62)), maxVol = Math.max(1, ...seen.map((s) => s[5] ?? 0));
  const step = ticks(hi - lo, 5)[1] ?? 1, levels: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v < hi; v += step) levels.push(v);

  const paths = useMemo(() => {
    let wick = '', up = '', down = '', vol = '';
    for (let i = Math.max(0, Math.floor(a)); i < Math.min(bars.length, Math.ceil(b)); i++) {
      const [, o, h, l, c, v] = bars[i], px = x(i), top = y(Math.max(o, c)), end = y(Math.min(o, c)), tall = Math.max(1, end - top);
      wick += `M${px},${y(h)}V${top}M${px},${top + tall}V${y(l)}`;
      const box = `M${px - body / 2},${top}h${body}v${tall}h${-body}Z`;
      if (c >= o) up += box; else down += box;
      if (v) vol += `M${px - body / 2},${H + volH}v${-(v / maxVol) * (volH - 6)}h${body}V${H + volH}Z`;
    }
    return { wick, up, down, vol };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bars, a, b, plotW, H, lo, hi]);

  const zoom = (by: number, at = (a + b) / 2) => { const size = Math.max(12, Math.min(bars.length, count * by)), left = Math.max(0, Math.min(bars.length - size, at - ((at - a) / count) * size)); setView([left, left + size]); };
  const pan = (by: number) => { const left = Math.max(0, Math.min(bars.length - count, a + by)); setView([left, left + count]); };
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => { if (!e.ctrlKey && !e.metaKey && Math.abs(e.deltaX) < Math.abs(e.deltaY)) return; e.preventDefault(); if (e.ctrlKey || e.metaKey) zoom(e.deltaY > 0 ? 1.12 : 0.89, a + (e.offsetX / plotW) * count); else pan((e.deltaX / plotW) * count); };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  });
  const local = (e: PointerEvent) => { const r = ref.current!.querySelector('svg')!.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top] as const; };
  const move = (e: PointerEvent) => {
    const [px, py] = local(e);
    if (drag.current) { const by = px - drag.current.x; if (Math.abs(by) > 4) drag.current.moved = true; if (drag.current.moved && !onPick) { const left = Math.max(0, Math.min(bars.length - count, drag.current.view[0] - (by / plotW) * count)); setView([left, left + count]); } }
    if (px <= plotW && py <= H + volH) setCross({ i: Math.max(0, Math.min(bars.length - 1, Math.floor(a + (px / plotW) * count))), y: py }); else setCross(null);
    if (onPick && active && drag.current && py < H) onPick(active, value(py));
  };
  const key = (e: KeyboardEvent) => {
    const i = cross?.i ?? bars.length - 1;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); const n = Math.max(0, Math.min(bars.length - 1, i + (e.key === 'ArrowLeft' ? -1 : 1))); setCross({ i: n, y: y(bars[n][4]) }); if (n < a || n >= b) pan(n < a ? n - a : n - b + 1); }
    if (e.key === '+' || e.key === '=') zoom(0.8, i);
    if (e.key === '-') zoom(1.25, i);
    if (onPick && active && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) { e.preventDefault(); const p = picks?.find((k) => k.id === active); onPick(active, (p?.value ?? bars[bars.length - 1][4]) * (e.key === 'ArrowUp' ? 1.005 : 0.995)); }
  };

  const stops = markers.filter((m) => m.type === 'initial_stop' || m.type === 'stop_move').map((m) => ({ ...m, i: place(m.date ?? m.published_on) })).filter((m) => m.i !== null).sort((p, q) => p.i! - q.i!);
  const ended = place(hold?.[1] ?? null), started = place(hold?.[0] ?? null);
  const shown = cross ? bars[cross.i] : bars[Math.min(bars.length - 1, Math.ceil(b) - 1)];
  const months: { i: number; text: string }[] = [];
  const gap = Math.max(1, Math.ceil(64 / Math.max(1, slot * 21)));
  let counted = 0;
  for (let i = Math.max(1, Math.floor(a)); i < Math.min(bars.length, b); i++) if (bars[i][0].slice(0, 7) !== bars[i - 1][0].slice(0, 7)) { if (counted % gap === 0) months.push({ i, text: day(bars[i][0], 'month') }); counted++; }
  const tone = (m: Marker) => (m.type === 'entry' || m.type === 'add' || m.type === 'reentry' ? 'var(--deal-in)' : m.type === 'stop_hit' || m.type.includes('stop') ? 'var(--loss)' : 'var(--deal-out)');

  // Labels of deals are spread out so that two on the same day stay readable.
  const tags: { m: Marker; px: number; py: number; ly: number; below: boolean }[] = [];
  for (const m of inView.filter((k) => DEALS.has(k.type) && k.executed === 'yes').sort((p, q) => (p.date ?? '').localeCompare(q.date ?? ''))) {
    const i = place(m.date ?? m.published_on)!, below = ['entry', 'add', 'reentry'].includes(m.type), px = x(i), py = y((m.low + m.high) / 2);
    let ly = below ? Math.max(py, y(bars[i][3])) + 26 : Math.min(py, y(bars[i][2])) - 16;
    while (tags.some((t) => Math.abs(t.px - px) < 96 && Math.abs(t.ly - ly) < 17)) ly += below ? 17 : -17;
    tags.push({ m, px, py, ly: Math.max(14, Math.min(H - 6, ly)), below });
  }
  /** The name of a price level stands in the middle of a long line, clear of the purchase and the sale at its ends. */
  const beside = (a: number, b: number) => (b - a > 190 ? { x: (a + b) / 2, textAnchor: 'middle' as const } : { x: a + 4 });
  return (
    <div className="price">
      <div className="price-bar">
        <span className="price-read">{!hideDates && <b>{day(shown[0])}</b>}<span>O {price(shown[1])}</span><span>H {price(shown[2])}</span><span>L {price(shown[3])}</span><span>C {price(shown[4])}</span>{shown[5] != null && <span>Vol {num(shown[5])}</span>}</span>
        <span className="price-tools">
          {[21, 50].map((n) => <button key={n} type="button" aria-pressed={!!lines[n]} onClick={() => setLines((l) => ({ ...l, [n]: !l[n] }))} title="Added by this site. He did not draw it.">{n}-day average</button>)}
          <button type="button" onClick={() => zoom(0.7)} aria-label="Zoom in">+</button><button type="button" onClick={() => zoom(1.43)} aria-label="Zoom out">{'−'}</button><button type="button" onClick={() => setView([0, bars.length])}>All</button>
        </span>
      </div>
      <div ref={ref} className="price-plot" tabIndex={0} onKeyDown={key} aria-label={`Daily price chart from ${bars[0][0]} to ${bars[bars.length - 1][0]}. Arrow keys move day by day, plus and minus zoom.`} role="application">
        {w > 0 && <svg width={w} height={height} onPointerDown={(e) => { drag.current = { x: local(e)[0], view, moved: false }; e.currentTarget.setPointerCapture(e.pointerId); move(e); }} onPointerMove={move} onPointerUp={() => { drag.current = null; }} onPointerLeave={() => { setCross(null); drag.current = null; }} style={{ cursor: onPick && active ? 'row-resize' : 'crosshair', touchAction: 'pan-y' }}>
          {levels.map((v) => <g key={v}><line x1={0} x2={plotW} y1={y(v)} y2={y(v)} className="grid" /><text x={plotW + 8} y={y(v) + 3.5}>{num(v, step < 1 ? 2 : 0)}</text></g>)}
          {months.map((m) => <text key={m.i} x={x(m.i)} y={height - 6}>{hideDates ? '' : m.text}</text>)}
          {started !== null && <rect x={x(started) - slot / 2} y={0} width={Math.max(2, x(ended ?? bars.length - 1) - x(started) + slot)} height={H + volH} className="held" />}
          <path d={paths.vol} className="volume" /><path d={paths.wick} className="wick" /><path d={paths.up} className="bar-up" /><path d={paths.down} className="bar-down" />
          {Object.entries(lines).filter(([, on]) => on).map(([n]) => <path key={n} d={averages[Number(n)].map((v, i) => (v === null || i < a - 1 || i > b ? '' : `${averages[Number(n)][i - 1] == null || i - 1 < a - 1 ? 'M' : 'L'}${x(i)},${y(v)}`)).join('')} className={`average n${n}`} />)}
          {inView.filter((m) => m.type === 'planned_entry' || m.type === 'target').map((m) => { const i = place(m.date ?? m.published_on)!, end = ended ?? bars.length - 1; return <g key={m.event} opacity={focus && focus !== m.event ? 0.35 : 1} onPointerEnter={() => onFocus?.(m.event)} onPointerLeave={() => onFocus?.(null)}><line x1={x(i)} x2={Math.max(x(i) + 40, x(end))} y1={y(m.high)} y2={y(m.high)} className={`level ${m.type}`} /><text {...beside(x(i), Math.max(x(i) + 40, x(end)))} y={y(m.high) - 5} className="level-name">{eventName(m.type, direction)} {m.printed}</text></g>; })}
          {stops.map((m, n) => { const end = stops[n + 1]?.i ?? ended ?? bars.length - 1; return <g key={m.event} opacity={focus && focus !== m.event ? 0.35 : 1} onPointerEnter={() => onFocus?.(m.event)} onPointerLeave={() => onFocus?.(null)}><line x1={x(m.i!)} x2={Math.max(x(m.i!) + 24, x(end!))} y1={y(m.low)} y2={y(m.low)} className="stop-line" />{stops[n + 1] && <line x1={x(end!)} x2={x(end!)} y1={y(m.low)} y2={y(stops[n + 1].low)} className="stop-line" />}<text {...beside(x(m.i!), Math.max(x(m.i!) + 24, x(end!)))} y={y(m.low) + 13} className="level-name">{eventName(m.type, direction)} {m.printed}</text></g>; })}
          {tags.map(({ m, px, py, ly, below }) => (
            <g key={m.event} opacity={focus && focus !== m.event ? 0.3 : 1} onPointerEnter={() => onFocus?.(m.event)} onPointerLeave={() => onFocus?.(null)} className="deal">
              <line x1={px} x2={px} y1={py} y2={ly + (below ? -12 : 4)} stroke={tone(m)} strokeWidth={1} />
              {m.low !== m.high ? <path d={`M${px - 6},${y(m.high)}h12M${px},${y(m.high)}V${y(m.low)}M${px - 6},${y(m.low)}h12`} stroke={tone(m)} strokeWidth={2} fill="none" /> : <path d={below ? `M${px},${py - 5}l6,10h-12Z` : `M${px},${py + 5}l6,-10h-12Z`} fill={m.date ? tone(m) : 'var(--plate)'} stroke={tone(m)} strokeWidth={1.5} />}
              <text x={Math.max(40, Math.min(plotW - 44, px))} y={ly} textAnchor="middle" className="deal-name">{eventName(m.type, direction)} {m.printed}{m.date ? '' : ' (day unknown)'}</text>
            </g>
          ))}
          {(picks ?? []).filter((p) => p.value !== null).map((p) => <g key={p.id}><line x1={0} x2={plotW} y1={y(p.value!)} y2={y(p.value!)} stroke={p.tone === 'win' ? 'var(--deal-in)' : 'var(--loss)'} strokeWidth={p.id === active ? 2 : 1.4} strokeDasharray="7 4" /><text x={6} y={y(p.value!) + ((picks ?? []).some((o) => o.id !== p.id && o.value !== null && o.value > p.value!) ? 14 : -6)} className="deal-name">{p.label} {price(p.value!)}</text></g>)}
          {cutoff && index.has(cutoff) && <g><line x1={x(index.get(cutoff)!) + slot / 2} x2={x(index.get(cutoff)!) + slot / 2} y1={0} y2={H + volH} className="cutoff" /><text x={x(index.get(cutoff)!) + slot / 2 + 5} y={12} className="level-name">what came later</text></g>}
          {cross && <g pointerEvents="none"><line x1={x(cross.i)} x2={x(cross.i)} y1={0} y2={H + volH} className="cross" />{cross.y < H && <><line x1={0} x2={plotW} y1={cross.y} y2={cross.y} className="cross" /><rect x={plotW + 2} y={cross.y - 9} width={right - 4} height={18} rx={4} className="cross-tag" /><text x={plotW + 8} y={cross.y + 4} className="cross-text">{price(value(cross.y))}</text></>}</g>}
        </svg>}
      </div>
    </div>
  );
}

export function ChartSource({ c }: { c: ChartData }) {
  return <p className="chart-source">Daily bars for {c.symbol} from {c.source}, {ADJUSTED[c.adjustment]}. {c.matched ? 'His purchase price fits that day’s range.' : ''} {c.splits.map((s) => `${s.ratio}-for-1 split on ${day(s.date)} (${s.source}).`).join(' ')} {c.notes.join(' ')}</p>;
}
