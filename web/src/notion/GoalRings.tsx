import { useState, useEffect, useRef, type CSSProperties, type ReactNode } from 'react';
import { KIT, mix, ink, Plate, NUM, LABEL, Icon, Head, useTween } from './kit';

/**
 * Goal Rings: up to three goals as concentric rings of tick marks, each a
 * shade of one hue. Ticks light up as you get closer, and the plate glows
 * brighter as the month's goals fill in. Hover or tap a goal to focus it.
 */

export interface Goal {
  label: string;
  value: number;
  target: number;
  /** '$' shows compact money ($82.4k), '%' a percentage, any other text is added after the number. */
  unit?: string;
}

export interface GoalRingsProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour. The three rings are shades of it. */
  accent?: string;
  /** Title of the widget. */
  title?: string;
  /** One to three goals, outer ring first. */
  goals?: Goal[];
  /** Length of the tick marks in px. */
  thickness?: number;
  /** Called when the user focuses a goal (null when focus is cleared). */
  onFocusChange?: (index: number | null) => void;
  className?: string;
}

const SAMPLE: Goal[] = [
  { label: 'Revenue', value: 82400, target: 100000, unit: '$' },
  { label: 'New users', value: 1920, target: 3000 },
  { label: 'Retention', value: 91, target: 100, unit: '%' },
];
const ICONS = {
  target: 'M221.87,83.16A104.1,104.1,0,1,1,195.67,49l22.67-22.68a8,8,0,0,1,11.32,11.32L167.6,99.71h0l-37.71,37.71-23.95,23.95a40,40,0,0,0,62-35.67,8,8,0,1,1,16-.9,56,56,0,1,1-95.5,42.79h0a56,56,0,0,1,73.13-84.43L184.3,60.39a87.88,87.88,0,1,0,23.13,29.67,8,8,0,0,1,14.44-6.9Z' /* target · fill */,
  check: 'M232.49,80.49l-128,128a12,12,0,0,1-17,0l-56-56a12,12,0,1,1,17-17L96,183,215.51,63.51a12,12,0,0,1,17,17Z' /* check · bold */,
};
const SIZE = 156, TICKS = 48, SHADES = [100, 66, 40];

function format(g: Goal, v: number) {
  if (g.unit === '$') return '$' + (Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(v >= 100000 ? 0 : 1)}k` : Math.round(v).toLocaleString('en-US'));
  if (g.unit === '%') return `${v}%`;
  return v.toLocaleString('en-US') + (g.unit ? ` ${g.unit}` : '');
}

export default function GoalRings({
  theme = 'dark',
  accent = '#ffb224',
  title = 'Monthly goals',
  goals = SAMPLE,
  thickness = 10,
  onFocusChange,
  className,
}: GoalRingsProps) {
  const k = KIT[theme];
  const list = goals.slice(0, 3);
  const [focus, setFocusState] = useState<number | null>(null);
  const [pinned, setPinned] = useState<number | null>(null);
  const [drawn, setDrawn] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setDrawn(true));
    return () => cancelAnimationFrame(id);
  }, []);
  const setFocus = (i: number | null) => {
    setFocusState(i);
    onFocusChange?.(i ?? pinned);
  };

  const base = theme === 'dark' ? accent : ink(accent, theme);
  const shade = (i: number) => (i === 0 ? base : mix(base, SHADES[i], k.lo));
  const pct = (g: Goal) => (g.target > 0 ? Math.max(0, g.value / g.target) : 0);
  const shownIdx = focus ?? pinned ?? 0;
  const avg = list.length ? list.reduce((s, g) => s + Math.min(1, pct(g)), 0) / list.length : 0;
  const met = list.filter((g) => pct(g) >= 1).length;
  const center = useTween(list.length ? Math.round(pct(list[shownIdx]) * 100) : 0, 700);
  const c = SIZE / 2;
  const r0 = c - thickness / 2 - 2;

  return (
    <Plate theme={theme} hue={accent} glow={0.1 + avg * 0.32} maxWidth={360} className={className}>
      <style>{`.ow-gr-row:focus-visible{outline:2px solid ${mix(accent, 70)};outline-offset:1px}`}</style>
      <Head theme={theme} hue={accent} icon={ICONS.target} title={title} right={list.length ? <span style={LABEL}>{met} of {list.length} met</span> : null} />

      {list.length === 0 ? (
        <div style={{ marginTop: 18, fontSize: 13, color: k.fg3 }}>No goals yet. Pass `goals` to draw the rings.</div>
      ) : (
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, marginTop: 18 }}>
          <div style={{ position: 'relative', width: SIZE, height: SIZE, flex: 'none' }}>
            <svg width={SIZE} height={SIZE} viewBox={`0 0 ${SIZE} ${SIZE}`} aria-hidden="true">
              {list.map((g, i) => {
                const r = r0 - i * (thickness + 6);
                const lit = Math.round(Math.min(1, pct(g)) * TICKS);
                const dim = (focus ?? pinned) !== null && (focus ?? pinned) !== i;
                const w = i === 0 ? 2.6 : i === 1 ? 2.2 : 1.9;
                return (
                  <g key={i} opacity={dim ? 0.28 : 1} style={{ transition: 'opacity .25s' }} onPointerEnter={() => setFocus(i)} onPointerLeave={() => setFocus(null)}>
                    {Array.from({ length: TICKS }, (_, j) => {
                      const a = (j / TICKS) * Math.PI * 2 - Math.PI / 2;
                      const on = j < lit;
                      const x1 = c + Math.cos(a) * (r - thickness / 2), y1 = c + Math.sin(a) * (r - thickness / 2);
                      const x2 = c + Math.cos(a) * (r + thickness / 2), y2 = c + Math.sin(a) * (r + thickness / 2);
                      return (
                        <g key={j}>
                          <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={k.tick} strokeWidth={w} strokeLinecap="round" />
                          {on && (
                            <line
                              x1={x1} y1={y1} x2={x2} y2={y2} stroke={shade(i)} strokeWidth={w} strokeLinecap="round"
                              style={{ opacity: drawn ? 1 : 0, transition: `opacity .25s ${i * 120 + j * 14}ms` }}
                            />
                          )}
                        </g>
                      );
                    })}
                  </g>
                );
              })}
            </svg>
            <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', textAlign: 'center', pointerEvents: 'none' }}>
              <div>
                <div style={{ ...NUM, fontSize: 26 }}>{Math.round(center)}%</div>
                <div style={{ ...LABEL, fontSize: 9, letterSpacing: '0.08em', color: k.fg3, marginTop: 4, maxWidth: 58, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{list[shownIdx].label}</div>
              </div>
            </div>
          </div>

          <div style={{ display: 'grid', gap: 4, minWidth: 0, flex: 1 }}>
            {list.map((g, i) => {
              const on = (focus ?? pinned) === i;
              const dim = (focus ?? pinned) !== null && !on;
              const done = pct(g) >= 1;
              return (
                <button
                  key={i}
                  type="button"
                  className="ow-gr-row"
                  aria-pressed={pinned === i}
                  onPointerEnter={() => setFocus(i)}
                  onPointerLeave={() => setFocus(null)}
                  onFocus={() => setFocus(i)}
                  onBlur={() => setFocus(null)}
                  onClick={() => setPinned((p) => (p === i ? null : i))}
                  style={{
                    all: 'unset', boxSizing: 'border-box', cursor: 'pointer', padding: '7px 10px', borderRadius: 14,
                    backgroundColor: on ? k.well : 'transparent', opacity: dim ? 0.45 : 1, transition: 'opacity .2s, background-color .2s', minWidth: 0,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 12, color: k.fg2 }}>
                    <span style={{ width: 8, height: 8, borderRadius: 3, flex: 'none', backgroundColor: shade(i) }} />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{g.label}</span>
                    {done && <span style={{ marginLeft: 'auto', color: base }}><Icon d={ICONS.check} size={14} /></span>}
                  </div>
                  <div style={{ fontSize: 15, fontWeight: 600, marginTop: 3, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', color: k.fg }}>
                    {format(g, g.value)}
                    <span style={{ color: k.fg3, fontWeight: 500, fontSize: 12 }}> / {format(g, g.target)}</span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </Plate>
  );
}
