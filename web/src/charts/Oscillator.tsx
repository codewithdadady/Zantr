import { useMemo, useState } from 'react';
import { day, plural } from '../lib/format';
import { Tip, useSize } from './base';

export interface Level { date: string; value: number; issue_id: string; passage_id: string; a: number; b: number }
const H = 210, TOP = 12, LOW = 26, LEFT = 40;
/** The level of his short-term oscillator, each time he reports it. A stretch without bars is a stretch without a report. */
export function Oscillator({ rows, onRead }: { rows: Level[]; onRead: (r: Level) => void }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  const g = useMemo(() => {
    const t = rows.map((r) => Date.parse(r.date)), a = t[0], b = Math.max(t[t.length - 1], a + 86400000 * 30), most = Math.max(60, ...rows.map((r) => Math.abs(r.value)));
    const x = (v: number) => LEFT + ((v - a) / (b - a)) * Math.max(1, w - LEFT - 8), y = (v: number) => TOP + ((most - v) / (2 * most)) * (H - TOP - LOW);
    const first = new Date(a).getUTCFullYear(), last = new Date(b).getUTCFullYear(), step = Math.max(1, Math.ceil((last - first) / Math.max(2, w / 70)));
    return { xs: t.map(x), y, most, years: Array.from({ length: last - first + 1 }, (_, i) => first + i).filter((v) => (v - first) % step === 0 && Date.UTC(v, 0, 1) >= a).map((v) => ({ v, x: x(Date.UTC(v, 0, 1)) })) };
  }, [rows, w]);
  const near = (px: number) => { let best = 0; for (let i = 1; i < g.xs.length; i++) if (Math.abs(g.xs[i] - px) < Math.abs(g.xs[best] - px)) best = i; return best; };
  const r = at == null ? null : rows[at];
  return (
    <div ref={ref} className="chart" tabIndex={0} role="group" aria-label={`Level of his oscillator, ${plural(rows.length, 'report')}. Use the arrow keys to move and Enter to read the sentence.`}
      onKeyDown={(e) => { if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); setAt((v) => Math.max(0, Math.min(rows.length - 1, (v ?? -1) + (e.key === 'ArrowRight' ? 1 : -1)))); } if (e.key === 'Enter' && r) onRead(r); }}>
      {w > 0 && <svg width={w} height={H} onMouseMove={(e) => setAt(near(e.clientX - e.currentTarget.getBoundingClientRect().left))} onMouseLeave={() => setAt(null)} onClick={() => r && onRead(r)} style={{ cursor: 'pointer' }}>
        {[-100, -50, 0, 50, 100].filter((v) => Math.abs(v) <= g.most).map((v) => <g key={v}><line x1={LEFT} x2={w} y1={g.y(v)} y2={g.y(v)} stroke={v === 0 ? 'var(--ink-3)' : 'var(--hair)'} /><text x={LEFT - 8} y={g.y(v) + 4} textAnchor="end">{v > 0 ? `+${v}` : v}</text></g>)}
        {g.years.map((v) => <text key={v.v} x={v.x} y={H - 6}>{v.v}</text>)}
        {rows.map((v, i) => <line key={v.issue_id} x1={g.xs[i]} x2={g.xs[i]} y1={g.y(0)} y2={g.y(v.value)} stroke={v.value >= 0 ? 'var(--bull)' : 'var(--bear)'} strokeWidth={i === at ? 3 : rows.length > 400 ? 1 : 2} opacity={at == null || i === at ? 1 : 0.45} />)}
      </svg>}
      {r && at != null && <Tip x={g.xs[at]} y={0} width={w}><b>{r.value > 0 ? '+' : ''}{r.value}</b> {day(r.date)}</Tip>}
    </div>
  );
}
