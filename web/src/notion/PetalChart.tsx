import { useState, useEffect, useRef, useId, type CSSProperties, type ReactNode } from 'react';
import { KIT, FONT, mix, Plate, NUM, LABEL, Head, useTween } from './kit';

/**
 * Petal Chart: a soft radial bar chart. Each petal grows from the centre
 * in proportion to its value, inside a full-length track ringed by a
 * ruler. Hover or arrow through the petals to read them.
 */

export interface Petal {
  /** Category name. */
  label: string;
  /** Value for the category. */
  value: number;
}

export interface PetalChartProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour. Recolours the glow and petals. */
  accent?: string;
  /** Title of the widget. */
  title?: string;
  /** What is being counted, shown after the total. */
  unit?: string;
  /** Period shown in the header. */
  period?: string;
  /** Categories, clockwise from the top. Omit to show sample data. */
  petals?: Petal[];
  /** Called when a petal is clicked, or Enter is pressed on it. */
  onOpen?: (petal: Petal) => void;
  /** Called when the focused petal changes. */
  onSelect?: (petal: Petal | null) => void;
  className?: string;
}

const SAMPLE: Petal[] = [
  { label: 'Anticipation', value: 5 },
  { label: 'Happiness', value: 12 },
  { label: 'Awe', value: 10 },
  { label: 'Admiration', value: 5 },
  { label: 'Surprise', value: 12 },
  { label: 'Sadness', value: 6 },
  { label: 'Fear', value: 4 },
  { label: 'Anger', value: 2 },
];

const ICONS = { flower: 'M245.83,121.63a15.53,15.53,0,0,0-9.52-7.33,73.55,73.55,0,0,0-22.17-2.22c4-19.85,1-35.55-2-44.86a16.17,16.17,0,0,0-18.8-10.88,85.53,85.53,0,0,0-28.55,12.12,94.58,94.58,0,0,0-27.11-33.25,16.05,16.05,0,0,0-19.26,0A94.58,94.58,0,0,0,91.26,68.46,85.53,85.53,0,0,0,62.71,56.34,16.14,16.14,0,0,0,43.92,67.22c-3,9.31-6,25-2.06,44.86a73.55,73.55,0,0,0-22.17,2.22,15.53,15.53,0,0,0-9.52,7.33,16,16,0,0,0-1.6,12.26c3.39,12.58,13.8,36.49,45.33,55.33S113.13,208,128.05,208s42.67,0,74-18.78c31.53-18.84,41.94-42.75,45.33-55.33A16,16,0,0,0,245.83,121.63ZM62.1,175.49C35.47,159.57,26.82,140.05,24,129.7a59.61,59.61,0,0,1,22.5-1.17,129.08,129.08,0,0,0,9.15,19.41,142.28,142.28,0,0,0,34,39.56A114.92,114.92,0,0,1,62.1,175.49ZM128,190.4c-9.33-6.94-32-28.23-32-71.23C96,76.7,118.38,55.24,128,48c9.62,7.26,32,28.72,32,71.19C160,162.17,137.33,183.46,128,190.4Zm104-60.68c-2.77,10.24-11.4,29.81-38.09,45.77a114.92,114.92,0,0,1-27.55,12,142.28,142.28,0,0,0,34-39.56,129.08,129.08,0,0,0,9.15-19.41A59.69,59.69,0,0,1,232,129.71Z' /* flower-lotus · fill */ };
const S = 280, C = S / 2, R0 = 22, R1 = 132, ROUND = 6, GAP = 11;

/** A ring sector whose straight edges sit GAP/2 inside the radial lines, so gaps stay the same width all the way in. */
function sector(a0: number, a1: number, r0: number, r1: number) {
  const d = GAP / 2;
  const pt = (a: number, off: number, r: number) => {
    const t = Math.sqrt(Math.max(0, r * r - off * off));
    return `${(C + t * Math.cos(a) - off * Math.sin(a)).toFixed(2)},${(C + t * Math.sin(a) + off * Math.cos(a)).toFixed(2)}`;
  };
  const large = a1 - a0 > Math.PI ? 1 : 0;
  return `M${pt(a0, d, r0)} L${pt(a0, d, r1)} A${r1},${r1} 0 ${large} 1 ${pt(a1, -d, r1)} L${pt(a1, -d, r0)} A${r0},${r0} 0 ${large} 0 ${pt(a0, d, r0)} Z`;
}

/** Long names break into two lines at the space nearest the middle. */
function halves(label: string): string[] {
  if (label.length <= 11 || !label.includes(' ')) return [label];
  const spaces = [...label.matchAll(/ /g)].map((m) => m.index);
  const at = spaces.reduce((a, b) => (Math.abs(b - label.length / 2) < Math.abs(a - label.length / 2) ? b : a));
  return [label.slice(0, at), label.slice(at + 1)];
}

export default function PetalChart({
  theme = 'dark',
  accent = '#ff3f73',
  title = 'Emotions',
  unit = 'moments',
  period = 'This month',
  petals = SAMPLE,
  onSelect,
  onOpen,
  className,
}: PetalChartProps) {
  const k = KIT[theme];
  const [hover, setHoverState] = useState<number | null>(null);
  const gid = `ow-pc-${useId().replace(/:/g, '')}`;
  const n = petals.length;
  const max = Math.max(0, ...petals.map((p) => p.value)) || 1;
  const total = petals.reduce((a, p) => a + Math.max(0, p.value), 0);
  const shown = useTween(total, 900);
  const setHover = (i: number | null) => {
    setHoverState(i);
    onSelect?.(i == null ? null : petals[i]);
  };

  if (!n) {
    return (
      <Plate theme={theme} hue={accent} glow={0.08}  className={className}>
        <Head theme={theme} hue={accent} icon={ICONS.flower} title={title} />
        <div style={{ marginTop: 18, fontSize: 13, color: k.fg3 }}>Nothing to show yet.</div>
      </Plate>
    );
  }

  const span = (2 * Math.PI) / n;
  const inset = ROUND / 2;
  const covered = theme === 'dark' ? '#11120f' : '#ffffff';
  const hp = hover != null ? petals[hover] : null;

  return (
    <Plate theme={theme} hue={accent} glow={hover != null ? 0.32 : 0.22}  className={className}>
      <style>{`@keyframes ow-pc-grow{from{transform:scale(.2);opacity:0}}
@media (prefers-reduced-motion: reduce){.ow-pc-petal{animation:none!important}}
.ow-pc-chart:focus-visible{outline:2px solid ${mix(accent, 70)};outline-offset:4px;border-radius:50%}`}</style>
      <Head theme={theme} hue={accent} icon={ICONS.flower} title={title} right={<span style={{ ...LABEL, whiteSpace: 'nowrap' }}>{period}</span>} />

      <div
        className="ow-pc-chart"
        tabIndex={0}
        role="img"
        aria-label={`${title}: ${petals.map((p) => `${p.label} ${p.value}`).join(', ')}. Use the arrow keys to focus a petal.`}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); setHover(hover == null ? 0 : (hover + 1) % n); }
          if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); setHover(hover == null ? n - 1 : (hover + n - 1) % n); }
          if (e.key === 'Escape') setHover(null);
          if (e.key === 'Enter' && hover != null) onOpen?.(petals[hover]);
        }}
        onBlur={() => setHover(null)}
        style={{ marginTop: 10, outline: 'none' }}
      >
        <svg viewBox={`-6 -6 ${S + 12} ${S + 12}`} style={{ width: '100%', display: 'block', overflow: 'visible' }} onPointerLeave={() => setHover(null)}>
          <defs>
            <radialGradient id={gid} gradientUnits="userSpaceOnUse" cx={C} cy={C} r={R1}>
              <stop offset="0.15" stopColor={mix(accent, theme === 'dark' ? 40 : 55, k.lo)} />
              <stop offset="1" stopColor={accent} />
            </radialGradient>
          </defs>
          {petals.map((_, i) => {
            const a0 = -Math.PI / 2 - span / 2 + i * span, a1 = a0 + span;
            return <path key={`t${i}`} d={sector(a0, a1, R0 + inset, R1 - inset)} fill={k.well} stroke={k.well} strokeWidth={ROUND} strokeLinejoin="round" opacity={hover != null && hover !== i ? 0.6 : 1} style={{ transition: 'opacity .2s' }} />;
          })}
          {[0.25, 0.5, 0.75, 1].map((f) => (
            <circle key={f} cx={C} cy={C} r={R0 + (R1 - R0) * f - (f === 1 ? inset : 0)} fill="none" stroke={k.tick} strokeWidth="1.2" strokeDasharray="1.2 5" />
          ))}
          {petals.map((p, i) => {
            const a0 = -Math.PI / 2 - span / 2 + i * span, a1 = a0 + span;
            const r = R0 + (R1 - R0) * (0.25 + 0.75 * (Math.max(0, p.value) / max));
            const mid = (a0 + a1) / 2;
            const on = hover === i;
            const dim = hover != null && !on;
            // A label sits inside its petal when all of it fits there, otherwise just beyond the tip. `reach` is how far its
            // text box extends along the petal's own direction, so a label never lies across an edge.
            const words = halves(p.label), wide = Math.max(18, ...words.map((w) => w.length * 4.9)), high = 15 + words.length * 10;
            const reach = (Math.abs(Math.cos(mid)) * wide + Math.abs(Math.sin(mid)) * high) / 2;
            const within = r - R0 - 2 * reach - 8, beyond = R1 + 6 - r - 2 * reach - 5;
            const isCovered = within >= 0 || within >= beyond, lr = isCovered ? r - reach - 6 : r + reach + 5;
            const tx = C + lr * Math.cos(mid), ty = C + lr * Math.sin(mid) - high / 2;
            return (
              <g key={`${p.label}-${i}`} onClick={() => onOpen?.(p)} onPointerEnter={() => setHover(i)} style={{ cursor: 'pointer', transform: on ? `translate(${Math.cos(mid) * 5}px, ${Math.sin(mid) * 5}px)` : 'none', transition: 'transform .25s cubic-bezier(.3,1.4,.5,1)' }}>
                <path d={sector(a0, a1, R0 + inset, R1 - inset)} fill="transparent" />
                <path
                  className="ow-pc-petal"
                  d={sector(a0, a1, R0 + inset, Math.max(R0 + inset + 2, r - inset))}
                  fill={`url(#${gid})`}
                  stroke={`url(#${gid})`}
                  strokeWidth={ROUND}
                  strokeLinejoin="round"
                  opacity={dim ? 0.38 : 1}
                  style={{ transformOrigin: `${C}px ${C}px`, animation: `ow-pc-grow .8s ${i * 0.05}s cubic-bezier(.3,1.3,.5,1) both`, transition: 'opacity .2s', filter: on ? `drop-shadow(0 6px 14px ${mix(accent, 55)})` : 'none' }}
                />
                <text x={tx} y={ty + 12} textAnchor="middle" fontSize="15" fontWeight="600" fill={isCovered ? covered : k.fg} style={{ fontFamily: FONT.display, fontVariantNumeric: 'tabular-nums', pointerEvents: 'none' }}>{p.value.toLocaleString('en-US')}</text>
                <text x={tx} y={ty + 24} textAnchor="middle" fontSize="9" fontWeight="500" fill={isCovered ? covered : k.fg2} style={{ fontFamily: FONT.text, pointerEvents: 'none' }}>{words.map((h, n) => <tspan key={n} x={tx} dy={n ? 10 : 0}>{h}</tspan>)}</text>
              </g>
            );
          })}
        </svg>
      </div>

      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'center', gap: 8, marginTop: 14, minHeight: 40 }}>
        {hp ? (
          <>
            <span style={{ ...NUM, fontSize: 40 }}>{hp.value.toLocaleString('en-US')}</span>
            <span style={{ fontSize: 14, color: k.fg2, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{hp.label}</span>
          </>
        ) : (
          <>
            <span style={{ ...NUM, fontSize: 40 }}>{Math.round(shown).toLocaleString('en-US')}</span>
            <span style={{ fontSize: 14, color: k.fg2 }}>{unit}</span>
          </>
        )}
      </div>
    </Plate>
  );
}
