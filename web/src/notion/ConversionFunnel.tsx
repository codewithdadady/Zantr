import { useState, useId, type CSSProperties, type ReactNode } from 'react';
import { KIT, mix, ink, Plate, NUM, Head, Segmented } from './kit';

/**
 * Conversion Funnel: each stage is a column on a tick ruler, joined by
 * ribbons that show who dropped off. Hover or focus a stage to read its
 * conversion, step by step or against the top of the funnel.
 */

export interface FunnelStage {
  label: string;
  value: number;
}

export interface ConversionFunnelProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour. Recolours the glow, columns and ribbons. */
  accent?: string;
  /** Title of the widget. */
  title?: string;
  /** Stages from the top of the funnel down. Two to six read best. */
  stages?: FunnelStage[];
  /** Conversion against the previous stage ('step') or the first stage ('overall'). */
  mode?: 'step' | 'overall';
  /** Called when the user switches mode. */
  onModeChange?: (mode: 'step' | 'overall') => void;
  /** What is being counted, e.g. 'files'. */
  noun?: string;
  className?: string;
}

const SAMPLE: FunnelStage[] = [
  { label: 'Visited', value: 48210 },
  { label: 'Signed up', value: 12480 },
  { label: 'Activated', value: 6920 },
  { label: 'Subscribed', value: 2140 },
];
const MODES = ['Each step', 'Of all'] as const;
const ICONS = {
  funnel: 'M227.81,66.76l-.08.09L160,139.17v55.49A16,16,0,0,1,152.87,208l-32,21.34A16,16,0,0,1,96,216V139.17L28.27,66.85l-.08-.09A16,16,0,0,1,40,40H216a16,16,0,0,1,11.84,26.76Z' /* funnel · fill */,
};
const W = 520, H = 168, BAR = 0.38;
const fmt = (n: number) => Math.round(n).toLocaleString('en-US');

export default function ConversionFunnel({
  theme = 'dark',
  accent = '#ff3f73',
  title = 'Trial funnel',
  stages = SAMPLE,
  mode: modeProp = 'step',
  onModeChange,
  noun = '',
  className,
}: ConversionFunnelProps) {
  const k = KIT[theme];
  const uid = useId().replace(/:/g, '');
  const [active, setActive] = useState<number | null>(null);
  const [mode, setMode] = useState(modeProp);
  const [prevMode, setPrevMode] = useState(modeProp);
  if (prevMode !== modeProp) {
    setPrevMode(modeProp);
    setMode(modeProp);
  }

  if (stages.length === 0) {
    return (
      <Plate theme={theme} hue={accent} glow={0.08}  className={className}>
        <Head theme={theme} hue={accent} icon={ICONS.funnel} title={title} />
        <div style={{ marginTop: 18, color: k.fg3, fontSize: 13 }}>Nothing to show yet.</div>
      </Plate>
    );
  }

  const top = Math.max(stages[0].value, 1);
  const n = stages.length;
  const colW = W / n, bw = colW * BAR;
  const y = (v: number) => H - Math.min(1, v / top) * (H - 6);
  const pct = (i: number) => {
    const base = mode === 'step' && i > 0 ? stages[i - 1].value : top;
    return base > 0 ? (stages[i].value / base) * 100 : 0;
  };
  const last = stages[n - 1];
  const end = (last.value / top) * 100;
  const stroke = theme === 'dark' ? accent : ink(accent, theme);
  const choose = (label: (typeof MODES)[number]) => {
    const m = label === 'Each step' ? 'step' : 'overall';
    setMode(m);
    onModeChange?.(m);
  };

  let hero = `${end.toFixed(end < 10 ? 2 : 1)}%`;
  let unit = 'reach the last step';
  let line = `${fmt(last.value)} of ${fmt(top)} ${noun}`;
  if (active !== null) {
    const s = stages[active];
    hero = active === 0 ? '100%' : `${pct(active).toFixed(1)}%`;
    unit = active === 0 ? 'the starting point' : mode === 'step' ? `of ${stages[active - 1].label}` : `of ${stages[0].label}`;
    line = active === 0 ? `${fmt(s.value)} ${noun}` : `${fmt(s.value)} of them · ${fmt(stages[active - 1].value - s.value)} left out at this step`;
  }

  return (
    <Plate theme={theme} hue={accent} glow={active === null ? 0.2 : 0.32}  className={className}>
      <style>{`@keyframes ow-cf-grow{from{transform:scaleY(0)}}
@keyframes ow-cf-fade{from{opacity:0}}
.ow-cf-col:focus-visible{outline:2px solid ${mix(accent, 70)};outline-offset:2px}`}</style>
      <Head theme={theme} hue={accent} icon={ICONS.funnel} title={title} right={<Segmented theme={theme} options={MODES} value={mode === 'step' ? 'Each step' : 'Of all'} onChange={choose} label="Conversion mode" />} />

      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginTop: 20, flexWrap: 'wrap' }}>
        <span style={{ ...NUM, fontSize: 52 }}>{hero}</span>
        <span style={{ fontSize: 15, fontWeight: 500, color: k.fg2 }}>{unit}</span>
      </div>
      <div style={{ fontSize: 13, color: k.fg2, marginTop: 8, minHeight: 18, fontVariantNumeric: 'tabular-nums' }}>{line}</div>

      <svg viewBox={`0 0 ${W} ${H}`} aria-hidden="true" style={{ width: '100%', height: 'auto', display: 'block', marginTop: 22, overflow: 'visible' }} onPointerLeave={() => setActive(null)}>
        <defs>
          <pattern id={`${uid}-t`} width="8" height="6" patternUnits="userSpaceOnUse">
            <rect width="8" height="2" rx="1" fill={k.tick} />
          </pattern>
          <linearGradient id={`${uid}-r`} x1="0" x2="1">
            <stop offset="0" stopColor={accent} stopOpacity={theme === 'dark' ? 0.3 : 0.22} />
            <stop offset="1" stopColor={accent} stopOpacity="0.06" />
          </linearGradient>
          <linearGradient id={`${uid}-b`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor={accent} />
            <stop offset="1" stopColor={mix(accent, theme === 'dark' ? 55 : 70, k.lo)} />
          </linearGradient>
        </defs>
        {stages.slice(0, -1).map((s, i) => {
          const x1 = i * colW + colW / 2 + bw / 2, x2 = (i + 1) * colW + colW / 2 - bw / 2;
          const next = stages[i + 1];
          const dim = active !== null && active !== i + 1 && active !== i;
          return (
            <path
              key={`r${i}`}
              d={`M${x1},${y(s.value)} C${(x1 + x2) / 2},${y(s.value)} ${(x1 + x2) / 2},${y(next.value)} ${x2},${y(next.value)} L${x2},${H} L${x1},${H} Z`}
              fill={`url(#${uid}-r)`}
              opacity={dim ? 0.3 : 1}
              style={{ transition: 'opacity .25s', animation: `ow-cf-fade .8s ${0.25 + i * 0.08}s ease both` }}
            />
          );
        })}
        {stages.map((s, i) => {
          const x = i * colW + colW / 2 - bw / 2;
          const on = active === null || active === i;
          return (
            <g key={`c${i}`} onPointerEnter={() => setActive(i)}>
              <rect x={i * colW} y={0} width={colW} height={H} fill="transparent" />
              <rect x={x} y={0} width={bw} height={y(s.value)} fill={`url(#${uid}-t)`} />
              <rect
                x={x} y={y(s.value)} width={bw} height={H - y(s.value)} rx={10} fill={`url(#${uid}-b)`}
                opacity={on ? 1 : 0.45}
                style={{ transformOrigin: `0 ${H}px`, transformBox: 'view-box', animation: `ow-cf-grow .9s ${i * 0.08}s cubic-bezier(.2,.8,.2,1) both`, transition: 'opacity .25s' }}
              />
            </g>
          );
        })}
      </svg>

      <div style={{ display: 'grid', gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))`, marginTop: 14 }}>
        {stages.map((s, i) => {
          const on = active === null || active === i;
          return (
            <button
              key={`l${i}`}
              type="button"
              className="ow-cf-col"
              onPointerEnter={() => setActive(i)}
              onPointerLeave={() => setActive(null)}
              onFocus={() => setActive(i)}
              onBlur={() => setActive(null)}
              aria-label={`${s.label}: ${fmt(s.value)}, ${i === 0 ? '100%' : `${pct(i).toFixed(1)}%`}`}
              data-ow-hover="off"
              style={{ all: 'unset', boxSizing: 'border-box', textAlign: 'center', padding: '2px 4px', borderRadius: 10, cursor: 'default', opacity: on ? 1 : 0.45, transition: 'opacity .25s', minWidth: 0 }}
            >
              <div style={{ fontSize: 12, lineHeight: 1.25, color: k.fg2, minHeight: 30, display: 'grid', alignItems: 'end' }}>{s.label}</div>
              <div style={{ fontSize: 15, fontWeight: 600, marginTop: 5, fontVariantNumeric: 'tabular-nums', color: k.fg }}>{fmt(s.value)}</div>
              <div style={{ fontSize: 12, fontWeight: 600, marginTop: 3, fontVariantNumeric: 'tabular-nums', color: i === 0 ? k.fg3 : stroke }}>
                {i === 0 ? '100%' : `${pct(i).toFixed(1)}%`}
              </div>
            </button>
          );
        })}
      </div>
    </Plate>
  );
}
