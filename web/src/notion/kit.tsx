/**
 * The shared toolkit behind the widgets taken from the Notion library. It was repeated inside every widget there and
 * lives here once. Changes for this site: the ink and win/loss colours, plates that follow the site's theme, and a
 * useTween that respects "reduce motion".
 */
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';

export type Theme = 'dark' | 'light';

export const KIT = {
  dark: {
    hi: '#1c1d1a', lo: '#11120f', fg: '#f1efe7', fg2: '#b0b1a4', fg3: '#85877a',
    hair: 'rgba(255,255,255,0.08)', tick: 'rgba(255,255,255,0.14)', well: 'rgba(255,255,255,0.055)', sel: 'rgba(255,255,255,0.12)',
    rim: 'inset 0 1px 0 rgba(255,255,255,0.09), inset 0 0 0 1px rgba(255,255,255,0.05)',
    drop: '0 34px 60px -44px rgba(0,0,0,0.85)', grain: 0.05, up: '#19b08c', down: '#f0622f',
  },
  light: {
    hi: '#fffefb', lo: '#f8f6f0', fg: '#1d2117', fg2: '#55594b', fg3: '#74776a',
    hair: 'rgba(29,33,23,0.10)', tick: 'rgba(29,33,23,0.15)', well: 'rgba(29,33,23,0.05)', sel: '#ffffff',
    rim: 'inset 0 1px 0 rgba(255,255,255,0.9), inset 0 0 0 1px rgba(29,33,23,0.09)',
    drop: '0 24px 44px -36px rgba(60,50,20,0.4)', grain: 0, up: '#0b8768', down: '#d4440f',
  },
} as const;

export const FONT = {
  display: "var(--font-num)",
  text: "var(--font-ui)",
  mono: "var(--font-mono)",
};

export const GRAIN = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='200'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 0 .9 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")`;

/** Mix a colour into another (transparent by default), in OKLab. */
export const mix = (c: string, pct: number, base = 'transparent') => `color-mix(in oklab, ${c} ${pct}%, ${base})`;
/** The hue as a readable text or icon colour on the plate. */
export const ink = (c: string, theme: Theme) => (theme === 'dark' ? c : mix(c, 72, '#000'));

export const NUM: CSSProperties = { fontFamily: FONT.display, fontWeight: 600, letterSpacing: '-0.045em', lineHeight: 0.92, fontVariantNumeric: 'tabular-nums' };
export const LABEL: CSSProperties = { fontSize: 11, fontWeight: 500, letterSpacing: '0.1em', textTransform: 'uppercase' };

export function Plate({ theme, hue, glow = 0.22, maxWidth, radius = 28, padding = '22px 22px 24px', className, style, children }: {
  theme: Theme; hue: string; glow?: number; maxWidth?: number; radius?: number; padding?: string | number;
  className?: string; style?: CSSProperties; children: ReactNode;
}) {
  const k = KIT[theme];
  return (
    <div className={className ? `ow-plate ${className}` : 'ow-plate'} data-ow-theme={theme} style={{
      position: 'relative', isolation: 'isolate', overflow: 'hidden', boxSizing: 'border-box', width: '100%', maxWidth,
      borderRadius: radius, padding, color: k.fg, fontFamily: FONT.text, fontSize: 14, lineHeight: 1.4,
      backgroundColor: k.lo, backgroundImage: `linear-gradient(180deg, ${k.hi}, ${k.lo})`, boxShadow: `${k.rim}, ${k.drop}`, ...style,
    }}>
      {glow > 0 && <div aria-hidden style={{ position: 'absolute', inset: 0, zIndex: -1, pointerEvents: 'none', opacity: glow * (theme === 'dark' ? 0.7 : 0.4), transition: 'opacity 0.7s cubic-bezier(0.2, 0.7, 0.2, 1)', backgroundImage: `radial-gradient(130% 78% at 50% 120%, ${hue} 0%, ${mix(hue, 34)} 46%, transparent 74%)` }} />}
      {k.grain > 0 && <div aria-hidden style={{ position: 'absolute', inset: 0, zIndex: -1, pointerEvents: 'none', opacity: k.grain, backgroundImage: GRAIN, backgroundSize: '200px' }} />}
      {children}
    </div>
  );
}

export function Icon({ d, size = 20, color = 'currentColor' }: { d: string; size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 256 256" fill={color} aria-hidden="true" style={{ flex: 'none', display: 'block' }}>
      <path d={d} />
    </svg>
  );
}

export function Head({ theme, hue, icon, title, right }: { theme: Theme; hue: string; icon: string; title: ReactNode; right?: ReactNode }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', columnGap: 9, rowGap: 10, minHeight: 26 }}>
      <Icon d={icon} color={ink(hue, theme)} />
      <span style={{ fontWeight: 600, fontSize: 15, letterSpacing: '-0.01em', minWidth: 0 }}>{title}</span>
      {right != null && <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8, color: KIT[theme].fg2, flex: 'none' }}>{right}</div>}
    </div>
  );
}

export function Segmented<T extends string>({ theme, options, value, onChange, label }: { theme: Theme; options: readonly T[]; value: T; onChange: (v: T) => void; label: string }) {
  const k = KIT[theme];
  return (
    <div role="radiogroup" aria-label={label} style={{ display: 'inline-flex', padding: 3, gap: 2, borderRadius: 999, backgroundColor: k.well, boxShadow: `inset 0 0 0 1px ${k.hair}` }}>
      {options.map((o) => {
        const on = o === value;
        return (
          <button key={o} type="button" role="radio" aria-checked={on} onClick={() => onChange(o)} style={{
            height: 26, padding: '0 11px', border: 0, borderRadius: 999, cursor: 'pointer', font: 'inherit', fontSize: 12, fontWeight: 600,
            color: on ? k.fg : k.fg2, backgroundColor: on ? k.sel : 'transparent',
            boxShadow: on ? (theme === 'dark' ? 'inset 0 1px 0 rgba(255,255,255,0.08)' : '0 1px 2px rgba(20,18,10,0.14)') : 'none',
            transition: 'color 0.2s, background-color 0.2s',
          }}>{o}</button>
        );
      })}
    </div>
  );
}

export function Track({ theme, hue, value, marker, height = 10 }: { theme: Theme; hue: string; value: number; marker?: number; height?: number }) {
  const k = KIT[theme];
  const clamp = (v: number) => Math.max(0, Math.min(1, v));
  return (
    <div style={{ position: 'relative', height, borderRadius: 99, backgroundImage: `repeating-linear-gradient(90deg, ${k.tick} 0 2px, transparent 2px 6px)` }}>
      <div style={{ position: 'absolute', top: 0, bottom: 0, left: 0, width: `${clamp(value) * 100}%`, borderRadius: 99, backgroundImage: `linear-gradient(90deg, ${mix(hue, 62, k.lo)}, ${hue})`, transition: 'width 0.8s cubic-bezier(0.2, 0.8, 0.2, 1)' }} />
      {marker != null && <div style={{ position: 'absolute', top: -5, bottom: -5, width: 2, borderRadius: 2, backgroundColor: k.fg, left: `calc(${clamp(marker) * 100}% - 1px)`, transition: 'left 0.8s cubic-bezier(0.2, 0.8, 0.2, 1)' }} />}
    </div>
  );
}

export function Chip({ theme, hue, children }: { theme: Theme; hue: string; children: ReactNode }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, height: 26, padding: '0 10px', borderRadius: 999, fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap', color: ink(hue, theme), backgroundColor: mix(hue, theme === 'dark' ? 14 : 12), boxShadow: `inset 0 0 0 1px ${mix(hue, 24)}` }}>{children}</span>
  );
}

export const still = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Counts to a number. Jumps straight there when motion is reduced. */
export function useTween(target: number, ms = 800, from = 0) {
  const [v, setV] = useState(() => (still() ? target : from));
  const cur = useRef(from);
  useEffect(() => {
    if (still()) { cur.current = target; setV(target); return; }
    const a = cur.current, t0 = performance.now();
    let raf = 0;
    const step = (t: number) => {
      const p = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - p, 3);
      cur.current = a + (target - a) * e;
      setV(cur.current);
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}
