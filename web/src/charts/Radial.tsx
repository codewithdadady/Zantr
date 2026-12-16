/** One thing in the middle and what it connects to around it, grouped by kind. Solid lines are documented, dashed ones are inferred. */
import { useMemo, useState } from 'react';
import { day } from '../lib/format';
import type { Cite } from '../lib/types';
import { useSize } from './base';

export interface GNode { type: string; id: string; key: string; label: string; date: string | null; kind: string | null; degree: number }
export interface GLink { from: string; to: string; rel: string; label: string; basis: 'documented' | 'derived' | 'inferred'; weight: number; cite?: Cite | null }
export const GROUP: Record<string, string> = { episode: 'Trades', term: 'Topics', issue: 'Issues', company: 'Stocks', principle: 'Rules', note: 'What he wrote', market_note: 'Market notes', mention: 'Mentions', trade_report: 'Ideas', chart: 'Charts' };

export function Radial({ centre, nodes, links, onOpen, onLink, picked }: { centre: string; nodes: GNode[]; links: GLink[]; onOpen: (n: GNode) => void; onLink: (l: GLink, n: GNode) => void; picked: string | null }) {
  const [ref, w] = useSize<HTMLDivElement>();
  const [over, setOver] = useState<string | null>(null);
  const wide = w > 640, around = nodes.length - 1, H = wide ? Math.max(500, Math.min(760, 220 + around * 13)) : Math.max(430, w * 1.1), cx = w / 2, cy = H / 2, R = Math.min(w * (wide ? 0.27 : 0.34), H * 0.38);
  const layout = useMemo(() => {
    const others = nodes.filter((n) => n.key !== centre), kinds = [...new Set(others.map((n) => n.type))].sort((a, b) => Object.keys(GROUP).indexOf(a) - Object.keys(GROUP).indexOf(b));
    const gap = kinds.length > 1 ? 0.12 : 0, room = Math.PI * 2 - gap * kinds.length;
    const size = (k: string) => Math.max(2, others.filter((n) => n.type === k).length), total = kinds.reduce((s, k) => s + size(k), 0);
    let angle = -Math.PI / 2;
    return kinds.map((k) => { const members = others.filter((n) => n.type === k), span = (size(k) / total) * room, g = { kind: k, from: angle, to: angle + span, members: members.map((n, i) => ({ n, a: angle + ((i + 0.5) / members.length) * span })) }; angle += span + gap; return g; });
  }, [nodes, centre]);
  /** Labels stand beside the circle, at least 16 pixels apart, joined to their dot by a short line. */
  const labels = useMemo(() => {
    const out: Record<string, { x: number; y: number; right: boolean }> = {};
    for (const right of [true, false]) {
      const side = layout.flatMap((g) => g.members).filter((m) => Math.cos(m.a) >= 0 === right).map((m) => ({ key: m.n.key, y: cy + Math.sin(m.a) * (R + 16) })).sort((p, q) => p.y - q.y);
      for (let i = 1; i < side.length; i++) side[i].y = Math.max(side[i].y, side[i - 1].y + 16);
      const over = side.length ? side[side.length - 1].y - (H - 10) : 0;
      if (over > 0) { side[side.length - 1].y -= over; for (let i = side.length - 2; i >= 0; i--) side[i].y = Math.min(side[i].y, side[i + 1].y - 16); }
      for (const l of side) { const dy = l.y - cy, reach = Math.sqrt(Math.max(0, (R + 24) ** 2 - dy * dy)); out[l.key] = { x: cx + (right ? 1 : -1) * Math.max(reach, 30), y: l.y, right }; }
    }
    return out;
  }, [layout, R, cx, cy, H]);
  const middle = nodes.find((n) => n.key === centre);
  const link = (key: string) => links.find((l) => (l.from === centre && l.to === key) || (l.to === centre && l.from === key));
  const short = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s);
  return (
    <div className="radial" ref={ref}>
      {w > 0 && middle && <svg width={w} height={H} role="group" aria-label={`Connections of ${middle.label}`}>
        {layout.map((g) => { const r = R - 34, m = (g.from + g.to) / 2, at = (a: number) => `${cx + Math.cos(a) * r},${cy + Math.sin(a) * r}`; return <path key={g.kind} d={`M${at(g.from)}A${r},${r} 0 ${g.to - g.from > Math.PI ? 1 : 0} 1 ${at(g.to)}`} className="arc" data-middle={m} />; })}
        {layout.flatMap((g) => g.members).map(({ n, a }) => { const l = link(n.key), on = over === n.key || picked === n.key; return l && <line key={n.key} x1={cx + Math.cos(a) * 46} y1={cy + Math.sin(a) * 46} x2={cx + Math.cos(a) * R} y2={cy + Math.sin(a) * R} className={`edge ${l.basis}${on ? ' on' : ''}`} strokeWidth={Math.min(4, 1 + Math.log2(l.weight))} />; })}
        {wide && layout.map((g) => { const m = (g.from + g.to) / 2; return <text key={g.kind} x={cx + Math.cos(m) * (R - 58)} y={cy + Math.sin(m) * (R - 58) + 4} textAnchor="middle" className="arc-name">{GROUP[g.kind]}</text>; })}
        {layout.flatMap((g) => g.members).map(({ n, a }) => {
          const px = cx + Math.cos(a) * R, py = cy + Math.sin(a) * R, l = link(n.key), on = over === n.key || picked === n.key, at = labels[n.key];
          return (
            <g key={n.key} tabIndex={0} role="button" aria-label={`${GROUP[n.type]}: ${n.label}${n.date ? `, ${day(n.date)}` : ''}. ${l?.label}.`} className={`node ${n.type}${on ? ' on' : ''}${n.kind === 'win' || n.kind === 'loss' ? ` ${n.kind}` : ''}`} onPointerEnter={() => setOver(n.key)} onPointerLeave={() => setOver(null)} onFocus={() => setOver(n.key)} onBlur={() => setOver(null)} onClick={() => l && onLink(l, n)} onDoubleClick={() => onOpen(n)} onKeyDown={(e) => { if (e.key === 'Enter') onOpen(n); if (e.key === ' ') { e.preventDefault(); if (l) onLink(l, n); } }}>
              {wide && at && <line x1={px} y1={py} x2={at.x - (at.right ? 4 : -4)} y2={at.y} className="lead" />}
              <circle cx={px} cy={py} r={14} fill="transparent" /><circle cx={px} cy={py} r={4.5 + Math.min(5, Math.log2(1 + n.degree) / 1.6)} className="dot" />
              {at && (wide ? <text x={at.x} y={at.y + 4} textAnchor={at.right ? 'start' : 'end'}>{short(n.label, Math.max(12, Math.floor((w / 2 - Math.abs(at.x - cx) - 34) / 6.4)))}{n.date ? ` ${n.date.slice(0, 4)}` : ''}</text> : on && <text x={cx} y={H - 4} textAnchor="middle">{short(n.label, 34)}</text>)}
            </g>
          );
        })}
        <g className="centre"><circle cx={cx} cy={cy} r={44} /><foreignObject x={cx - 40} y={cy - 34} width={80} height={68}><div>{short(middle.label, 40)}</div></foreignObject></g>
      </svg>}
    </div>
  );
}
