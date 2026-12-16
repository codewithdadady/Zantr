import { useState, type CSSProperties, type ReactNode } from 'react';
import { KIT, mix, ink, Plate, NUM, Icon, Head, Segmented, Track, type Theme } from './kit';

/**
 * Leaderboard 3D: a lit podium for the top three over a short ranked list.
 * Switch the period and the podium rises again; your own row stays pinned
 * and highlighted.
 */

export type LeaderPeriod = 'week' | 'month' | 'all';

export interface Player {
  id: string;
  name: string;
  /** Scores for this week, this month and all time, in that order. */
  scores: [number, number, number];
  /** Image URL for the avatar. Initials show when omitted. */
  avatar?: string;
  /** Marks the viewer's own row: it is highlighted and pinned under the list. */
  me?: boolean;
}

export interface Leaderboard3DProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour. Recolours the podium, glow, bars and your row. */
  accent?: string;
  /** Title of the widget. */
  title?: string;
  /** Everyone on the board, in any order. Omit to show sample data. */
  players?: Player[];
  /** Period shown first. */
  period?: LeaderPeriod;
  /** Unit after scores, e.g. 'pts' or 'XP'. */
  unit?: string;
  /** Called when the user switches period. */
  onPeriodChange?: (period: LeaderPeriod) => void;
  /** Called when a name is opened. */
  onOpen?: (player: Player) => void;
  className?: string;
}

const SAMPLE: Player[] = [
  { id: 'a', name: 'Maya Chen', scores: [2840, 11200, 98400] },
  { id: 'b', name: 'Leo Park', scores: [3120, 9800, 87100] },
  { id: 'c', name: 'Noor Haddad', scores: [2210, 12650, 79300] },
  { id: 'd', name: 'Sam Rivera', scores: [1980, 8400, 102300] },
  { id: 'e', name: 'You', scores: [1720, 7900, 54200], me: true },
  { id: 'f', name: 'Ivy Okafor', scores: [1540, 8900, 61000] },
  { id: 'g', name: 'Theo Brandt', scores: [1310, 6100, 48800] },
];
const PERIODS: { id: LeaderPeriod; label: string; long: string }[] = [
  { id: 'week', label: 'Charts', long: 'in letters that print its chart' },
  { id: 'month', label: 'Written about', long: 'in letters that discuss it' },
  { id: 'all', label: 'Trades', long: 'in documented trades' },
];
const LABELS = ['Charts', 'Written about', 'Trades'] as const;
/** Avatar shades: the hue lightened toward the plate's text colour (dark) or white (light), never greyed, so warm hues stay clean instead of turning brown. */
const AVATAR_RAMP = { dark: [100, 80, 62, 48], light: [60, 46, 34, 24] } as const;

const ICONS = {
  trophy: 'M232,64H208V48a8,8,0,0,0-8-8H56a8,8,0,0,0-8,8V64H24A16,16,0,0,0,8,80V96a40,40,0,0,0,40,40h3.65A80.13,80.13,0,0,0,120,191.61V216H96a8,8,0,0,0,0,16h64a8,8,0,0,0,0-16H136V191.58c31.94-3.23,58.44-25.64,68.08-55.58H208a40,40,0,0,0,40-40V80A16,16,0,0,0,232,64ZM48,120A24,24,0,0,1,24,96V80H48v32q0,4,.39,8ZM232,96a24,24,0,0,1-24,24h-.5a81.81,81.81,0,0,0,.5-8.9V80h24Z' /* trophy · fill */,
  crown: 'M248,80a28,28,0,1,0-51.12,15.77l-26.79,33L146,73.4a28,28,0,1,0-36.06,0L85.91,128.74l-26.79-33a28,28,0,1,0-26.6,12L47,194.63A16,16,0,0,0,62.78,208H193.22A16,16,0,0,0,209,194.63l14.47-86.85A28,28,0,0,0,248,80ZM128,40a12,12,0,1,1-12,12A12,12,0,0,1,128,40ZM24,80A12,12,0,1,1,36,92,12,12,0,0,1,24,80ZM220,92a12,12,0,1,1,12-12A12,12,0,0,1,220,92Z' /* crown · fill */,
};

export default function Leaderboard3D({
  theme = 'dark',
  accent = '#8b5cff',
  title = 'Top creators',
  players = SAMPLE,
  period = 'week',
  unit = 'pts',
  onPeriodChange,
  onOpen,
  className,
}: Leaderboard3DProps) {
  const k = KIT[theme];
  const [p, setP] = useState<LeaderPeriod>(period);
  const [prev, setPrev] = useState(period);
  if (prev !== period) { setPrev(period); setP(period); }
  const pi = Math.max(0, PERIODS.findIndex((x) => x.id === p));
  const ranked = players.map((pl, i) => ({ pl, i })).sort((a, b) => b.pl.scores[pi] - a.pl.scores[pi] || a.i - b.i).map((x) => x.pl);
  const top = ranked.slice(0, 3);
  const podium = [top[1], top[0], top[2]].filter((x): x is Player => !!x);
  const max = Math.max(1, ranked[0]?.scores[pi] ?? 1);
  const meRank = ranked.findIndex((x) => x.me);
  const me = meRank >= 0 ? ranked[meRank] : null;
  const list = ranked.slice(3, 6);
  const pinned = me && meRank >= 6 ? me : null;
  const fmt = (n: number) => Math.round(n).toLocaleString('en-US');
  const first = (n: string) => n.trim().split(/\s+/)[0];
  const setPeriod = (label: (typeof LABELS)[number]) => {
    const next = PERIODS.find((x) => x.label === label)!.id;
    setP(next);
    onPeriodChange?.(next);
  };
  const sc = `.ow-plate[data-ow-theme=${theme}] `;

  const row = (pl: Player, rank: number) => (
    <button type="button" onClick={() => onOpen?.(pl)} key={pl.id} className="ow-lb-row" style={{ width: '100%', border: 0, font: 'inherit', color: 'inherit', textAlign: 'left', display: 'grid', gridTemplateColumns: '22px 30px minmax(0, 1fr) auto auto', alignItems: 'center', columnGap: 10, minHeight: 46, padding: '0 10px', borderRadius: 14, backgroundColor: pl.me ? mix(accent, theme === 'dark' ? 13 : 10) : 'transparent', boxShadow: pl.me ? `inset 0 0 0 1px ${mix(accent, 26)}` : 'none' }}>
      <span style={{ fontSize: 12, fontWeight: 600, color: pl.me ? ink(accent, theme) : k.fg3, fontVariantNumeric: 'tabular-nums' }}>{rank + 1}</span>
      <Avatar theme={theme} hue={accent} name={pl.name} src={pl.avatar} size={30} tint={rank} />
      <span style={{ fontSize: 13.5, fontWeight: pl.me ? 600 : 500, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{pl.name}</span>
      <span className="ow-lb-trk" style={{ width: 84 }}><Track theme={theme} hue={pl.me ? accent : k.fg3} value={pl.scores[pi] / max} height={6} /></span>
      <span style={{ minWidth: 56, textAlign: 'right', fontSize: 13, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{fmt(pl.scores[pi])}</span>
    </button>
  );

  return (
    <Plate theme={theme} hue={accent} glow={me && meRank < 3 ? 0.42 : 0.22}  className={className} style={{ containerType: 'inline-size' }}>
      <style>{`@keyframes ow-lb-rise{from{opacity:0;transform:translateY(64px)}}@keyframes ow-lb-bob{50%{transform:translateY(-3px) rotate(-5deg)}}
.ow-lb-col{animation:ow-lb-rise .7s cubic-bezier(.3,1.25,.5,1) both}.ow-lb-crown{animation:ow-lb-bob 2.6s ease-in-out infinite}
@media (prefers-reduced-motion: reduce){.ow-lb-col,.ow-lb-crown{animation:none}}
@container (max-width: 380px){.ow-lb-trk{display:none}}
.ow-lb-row{transition:background-color .2s}@media (hover:hover){${sc}.ow-lb-row:hover{background-color:${theme === 'dark' ? 'rgba(255,255,255,0.04)' : 'rgba(20,18,10,0.035)'}}}`}</style>
      <Head theme={theme} hue={accent} icon={ICONS.trophy} title={title} right={<Segmented theme={theme} label="What to count" options={LABELS} value={PERIODS[pi].label as (typeof LABELS)[number]} onChange={setPeriod} />} />

      {ranked.length === 0 ? (
        <div style={{ padding: '56px 0 40px', textAlign: 'center', color: k.fg3, fontSize: 13 }}>No stock is named in this period.</div>
      ) : (
        <>
          <div style={{ display: 'flex', alignItems: 'baseline', flexWrap: 'wrap', columnGap: 10, rowGap: 4, marginTop: 18 }}>
            <span style={{ ...NUM, fontSize: 52 }}>{me ? `#${meRank + 1}` : fmt(ranked[0].scores[pi])}</span>
            <span style={{ fontSize: 14, fontWeight: 500, color: k.fg2 }}>
              {me
                ? meRank === 0
                  ? `you lead ${PERIODS[pi].long}${ranked[1] ? ` by ${fmt(me.scores[pi] - ranked[1].scores[pi])} ${unit}` : ''}`
                  : `${fmt(me.scores[pi])} ${unit} · ${fmt(ranked[meRank - 1].scores[pi] - me.scores[pi])} behind ${first(ranked[meRank - 1].name)}`
                : `${unit} · ${first(ranked[0].name)} leads ${PERIODS[pi].long}`}
            </span>
          </div>

          <div aria-label={`Top three ${PERIODS[pi].long}`} role="list" style={{ position: 'relative', height: 252, marginTop: 4, overflow: 'hidden' }}>
            <div aria-hidden style={{ position: 'absolute', left: '50%', bottom: -18, width: '86%', height: 70, transform: 'translateX(-50%)', borderRadius: '50%', backgroundImage: `radial-gradient(closest-side, ${mix(accent, theme === 'dark' ? 50 : 34)}, transparent)` }} />
            <div style={{ position: 'absolute', left: 0, right: 0, bottom: 12, display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: 10 }}>
              {podium.map((pl) => {
                const rank = top.indexOf(pl);
                const tone = [100, 66, 46][rank];
                const face = mix(accent, tone, theme === 'dark' ? '#26262a' : '#ffffff');
                return (
                  <div role="listitem" key={`${pl.id}-${p}`} onClick={() => onOpen?.(pl)} className="ow-lb-col" aria-label={`${rank + 1}. ${pl.name}, ${fmt(pl.scores[pi])} ${unit}`} style={{ display: 'grid', justifyItems: 'center', cursor: 'pointer', width: '30%', maxWidth: 124, animationDelay: `${(2 - rank) * 90}ms` }}>
                    <div style={{ position: 'relative', marginBottom: 6 }}>
                      {rank === 0 && <span className="ow-lb-crown" style={{ position: 'absolute', left: '50%', top: -20, marginLeft: -10, display: 'flex', color: ink(accent, theme) }}><Icon d={ICONS.crown} size={20} /></span>}
                      <Avatar theme={theme} hue={accent} name={pl.name} src={pl.avatar} size={rank === 0 ? 50 : 40} tint={rank} ring={`0 0 0 2.5px ${k.hi}, 0 0 0 4.5px ${mix(accent, tone)}`} />
                    </div>
                    <span style={{ fontSize: 12.5, fontWeight: 600, maxWidth: '100%', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', color: pl.me ? ink(accent, theme) : k.fg }}>{pl.me ? 'You' : first(pl.name)}</span>
                    <span style={{ fontSize: 11.5, color: k.fg3, fontVariantNumeric: 'tabular-nums', marginBottom: 8 }}>{fmt(pl.scores[pi])}</span>
                    <span aria-hidden style={{ display: 'block', width: '100%', height: 14, borderRadius: '5px 5px 0 0', backgroundColor: mix(face, 70, '#ffffff'), transform: 'perspective(140px) rotateX(56deg)', transformOrigin: '50% 100%' }} />
                    <span aria-hidden style={{ display: 'grid', justifyItems: 'center', alignContent: 'start', width: '100%', height: [96, 68, 50][rank], paddingTop: 10, boxSizing: 'border-box', borderRadius: '0 0 5px 5px', backgroundColor: face, backgroundImage: `linear-gradient(180deg, ${face}, ${mix(accent, tone * 0.35, k.lo)})`, boxShadow: rank === 0 ? `0 0 44px -10px ${mix(accent, 85)}` : 'none' }}>
                      <span style={{ ...NUM, fontSize: rank === 0 ? 30 : 24, color: rank === 0 ? (theme === 'dark' ? mix(accent, 14, '#050505') : '#ffffff') : theme === 'dark' ? 'rgba(255,255,255,0.88)' : ink(accent, theme) }}>{rank + 1}</span>
                    </span>
                  </div>
                );
              })}
            </div>
            <div aria-hidden style={{ position: 'absolute', left: 0, right: 0, bottom: 0, height: 8, backgroundImage: `repeating-linear-gradient(90deg, ${k.tick} 0 2px, transparent 2px 6px)` }} />
          </div>

          {(list.length > 0 || pinned) && (
            <div role="list" style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 2, marginTop: 14 }}>
              {list.map((pl) => <div role="listitem" key={pl.id}>{row(pl, ranked.indexOf(pl))}</div>)}
              {pinned && (
                <>
                  <div aria-hidden style={{ height: 10, margin: '0 10px', backgroundImage: `radial-gradient(circle, ${k.fg3} 1px, transparent 1.5px)`, backgroundSize: '8px 10px', backgroundPosition: 'center', backgroundRepeat: 'repeat-x', opacity: 0.6 }} />
                  <div role="listitem">{row(pinned, meRank)}</div>
                </>
              )}
            </div>
          )}
        </>
      )}
    </Plate>
  );
}

function Avatar({ theme, hue, name, src, size, tint = 0, ring }: { theme: Theme; hue: string; name: string; src?: string; size: number; tint?: number; ring?: string }) {
  const initials = size < 36 ? '' : name.slice(0, 5);      // the ticker stands beside a small avatar anyway
  return (
    <span aria-hidden style={{ width: size, height: size, flex: 'none', display: 'grid', placeItems: 'center', overflow: 'hidden', borderRadius: 999, fontFamily: 'var(--font-mono)', fontSize: Math.round(size * (initials.length > 3 ? 0.25 : 0.32)), fontWeight: 700, letterSpacing: '0.02em', color: mix(hue, theme === 'dark' ? 18 : 62, theme === 'dark' ? '#050505' : '#000'), backgroundColor: mix(hue, AVATAR_RAMP[theme][tint % 4], theme === 'dark' ? '#f3f2ee' : '#ffffff'), boxShadow: ring }}>
      {src ? <img src={src} alt="" width={size} height={size} style={{ display: 'block', width: '100%', height: '100%', objectFit: 'cover' }} /> : initials}
    </span>
  );
}
