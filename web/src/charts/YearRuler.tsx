/**
 * The site's main control, adapted from the Rotation Ruler. Each tick is a month and its height is the number of issues
 * in it, so the ruler shows how full the archive is while it filters. Hatched stretches hold no issue at all.
 */
import { useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { monthName, plural } from '../lib/format';
import { usePeriod, useSetPeriod } from '../lib/period';
import type { AppState } from '../lib/types';
import { Hatch, useSize } from './base';

export function YearRuler({ state }: { state: AppState }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const { from, to, active, label } = usePeriod();
  const set = useSetPeriod();
  const first = Number(state.first!.slice(0, 4)), last = Number(state.last!.slice(0, 4)), n = last - first + 1;
  const [draft, setDraft] = useState<[number, number] | null>(null);
  const [hover, setHover] = useState<number | null>(null);
  const drag = useRef<{ mode: 'left' | 'right' | 'move' | 'new'; at: number; start: [number, number]; moved: boolean; range?: [number, number] } | null>(null);
  const clamp = (y: number) => Math.max(first, Math.min(last, y));
  const now: [number, number] = draft ?? [clamp(Number(from ?? first)), clamp(Number(to ?? last))];
  const whole = now[0] === first && now[1] === last;
  const H = 46, x = (y: number) => ((y - first) / n) * w;
  const perYear = useMemo(() => { const out: Record<number, number> = {}; for (const [m, c] of Object.entries(state.months)) out[Number(m.slice(0, 4))] = (out[Number(m.slice(0, 4))] ?? 0) + c; return out; }, [state.months]);
  const most = Math.max(1, ...Object.values(state.months));
  const step = [1, 2, 5, 10].find((s) => (w / n) * s >= 38) ?? 10;

  const commit = ([a, b]: [number, number]) => { if (a === first && b === last) set(); else set(String(a), String(b)); };
  const yearAt = (e: PointerEvent) => clamp(first + Math.floor(((e.clientX - ref.current!.getBoundingClientRect().left) / w) * n));
  const down = (e: PointerEvent<SVGSVGElement>) => {
    if (e.button) return;
    const px = e.clientX - ref.current!.getBoundingClientRect().left, at = yearAt(e);
    const mode = !whole && Math.abs(px - x(now[0])) < 10 ? 'left' : !whole && Math.abs(px - x(now[1] + 1)) < 10 ? 'right' : !whole && at >= now[0] && at <= now[1] && now[1] > now[0] ? 'move' : 'new';
    drag.current = { mode, at, start: now, moved: false };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current, at = yearAt(e);
    setHover(at);
    if (!d) return;
    if (at !== d.at) d.moved = true;
    const [a, b] = d.start;
    const by = Math.max(first - a, Math.min(last - b, at - d.at));
    d.range = d.mode === 'left' ? [Math.min(at, b), b] : d.mode === 'right' ? [a, Math.max(at, a)] : d.mode === 'move' ? [a + by, b + by] : [Math.min(d.at, at), Math.max(d.at, at)];
    setDraft(d.range);
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    if (!d.moved) { if (now[0] === d.at && now[1] === d.at && active && d.mode === 'new') set(); else commit(d.mode === 'new' || d.mode === 'move' ? [d.at, d.at] : now); } else if (d.range) commit(d.range);
    setDraft(null);
  };
  const key = (side: 0 | 1) => (e: KeyboardEvent) => {
    const by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageUp: 5, PageDown: -5 }[e.key];
    if (e.key === 'Escape') { set(); return; }
    if (!by && e.key !== 'Home' && e.key !== 'End') return;
    e.preventDefault();
    const v = e.key === 'Home' ? first : e.key === 'End' ? last : clamp(now[side] + by!);
    commit(side ? [now[0], Math.max(v, now[0])] : [Math.min(v, now[1]), now[1]]);
  };
  const issues = Array.from({ length: now[1] - now[0] + 1 }, (_, i) => perYear[now[0] + i] ?? 0).reduce((a, b) => a + b, 0);
  return (
    <div className="ruler">
      <div className="ruler-text"><strong>{draft ? (now[0] === now[1] ? now[0] : `${now[0]}–${now[1]}`) : label}</strong><span>{hover && !draft ? `${hover}: ${perYear[hover] ? plural(perYear[hover], 'issue') : 'no issue in the archive'}` : `${plural(issues, 'issue')}${whole && state.undated ? `, and ${state.undated} without a date` : ''}`}</span>{active && <button type="button" onClick={() => set()}>Show all years</button>}</div>
      <div ref={ref} className="ruler-track">
        {w > 0 && (
          <svg width={w} height={H + 16} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null; setDraft(null); }} onPointerLeave={() => setHover(null)} role="group" aria-label="Choose the years to study">
            <defs><Hatch id="gap" /></defs>
            <rect x={x(now[0])} y={0} width={x(now[1] + 1) - x(now[0])} height={H} rx={7} className="ruler-window" data-whole={whole || undefined} />
            {state.gaps.map((g) => { const at = (ym: string, end: number) => ((Number(ym.slice(0, 4)) - first + (Number(ym.slice(5, 7)) - 1 + end) / 12) / n) * w; return g.months >= 2 && <rect key={g.from} x={at(g.from, 0)} y={6} width={at(g.to, 1) - at(g.from, 0)} height={H - 8} fill="url(#gap)"><title>No issue from {monthName(g.from)} to {monthName(g.to)}</title></rect>; })}
            {Object.entries(state.months).map(([m, c]) => { const y = Number(m.slice(0, 4)), px = x(y) + ((Number(m.slice(5, 7)) - 0.5) / 12) * (w / n), h = 6 + (H - 16) * Math.sqrt(c / most); return <line key={m} x1={px} x2={px} y1={H - 2} y2={H - 2 - h} className={y >= now[0] && y <= now[1] ? 'on' : ''} strokeWidth={Math.min(2, Math.max(0.8, w / n / 22))} />; })}
            <line x1={0} x2={w} y1={H} y2={H} className="base" />
            {Array.from({ length: n }, (_, i) => first + i).map((y) => <g key={y}><line x1={x(y)} x2={x(y)} y1={H} y2={H + ((y - first) % step ? 3 : 6)} className="base" />{(y - first) % step === 0 && x(y) < w - 26 && <text x={x(y) + 3} y={H + 14} className={y >= now[0] && y <= now[1] ? 'on' : ''}>{y}</text>}</g>)}
            {hover && !drag.current && <rect x={x(hover)} y={0} width={w / n} height={H} className="ruler-hover" />}
            {([0, 1] as const).map((side) => <g key={side} role="slider" tabIndex={0} aria-label={side ? 'Last year' : 'First year'} aria-valuemin={first} aria-valuemax={last} aria-valuenow={now[side]} onKeyDown={key(side)} className="ruler-handle" transform={`translate(${x(now[side] + side)},0)`}><rect x={side ? -7 : 0} y={0} width={7} height={H} rx={3} /><path d={`M${side ? -3.5 : 3.5},${H / 2 - 5}v10`} /></g>)}
          </svg>
        )}
      </div>
    </div>
  );
}
