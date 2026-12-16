import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';

/** The width an element really has, so charts draw their text at true size instead of scaling it. */
export function useSize<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    setW(el.clientWidth);
    const seen = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return [ref, w];
}

/** Diagonal lines mean one thing everywhere: the archive does not say. */
export const Hatch = ({ id, color = 'var(--hatch)' }: { id: string; color?: string }) => (
  <pattern id={id} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="transparent" /><line x1="0" y1="0" x2="0" y2="6" stroke={color} strokeWidth="1.6" /></pattern>
);

export function Tip({ x, y, width, children }: { x: number; y: number; width: number; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useEffect(() => { setW(ref.current?.offsetWidth ?? 0); }, [children]);
  return <div ref={ref} className="tip" role="status" style={{ left: Math.max(0, Math.min(width - w, x - w / 2)), top: y }}>{children}</div>;
}

/** Round numbers between min and max, always including zero when it lies between them. */
export const ticks = (max: number, n = 4, min = 0): number[] => {
  const span = max - min;
  if (span <= 0) return [min];
  const raw = span / n, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 5, 10].map((k) => k * p).find((s) => s >= raw) ?? raw, s = min >= 0 && max <= 4 ? Math.max(1, step) : step;
  const first = Math.ceil(min / s - 1e-9), last = Math.floor(max / s + 1e-9);
  return Array.from({ length: last - first + 1 }, (_, i) => +((first + i) * s).toFixed(6));
};
export const TONE: Record<string, string> = { win: 'var(--win)', loss: 'var(--loss)', breakeven: 'var(--ink-3)', unknown: 'url(#unknown)' };
