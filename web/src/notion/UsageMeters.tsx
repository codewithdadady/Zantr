import { useState, type CSSProperties, type ReactNode } from 'react';
import { KIT, mix, ink, Plate, NUM, LABEL, Icon, Head, Track, Chip } from './kit';

/**
 * Usage Meters: plan limits at a glance. Each meter shows used against the
 * limit on a ruler track and flags itself when it gets close. Click a meter
 * to flip between used and remaining.
 */

export type UsageIcon = 'seats' | 'storage' | 'api' | 'bolt' | 'mail' | 'projects';

export interface UsageItem {
  /** Name of the limit, e.g. 'Seats'. */
  label: string;
  /** Amount used so far. */
  used: number;
  /** The plan limit. */
  limit: number;
  /** Unit after the numbers, e.g. 'GB'. */
  unit?: string;
  /** Icon shown before the label. */
  icon?: UsageIcon;
}

export interface UsageMetersProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour used while a meter is below the warning level. */
  accent?: string;
  /** Title of the widget. */
  title?: string;
  /** Meters to show. Omit to show sample data. */
  items?: UsageItem[];
  /** Short remark in the top corner. */
  note?: string;
  /** Called when a meter is clicked, after it flips. */
  onItemClick?: (item: UsageItem, index: number) => void;
  className?: string;
}

const SAMPLE: UsageItem[] = [
  { label: 'Seats', used: 18, limit: 25, icon: 'seats' },
  { label: 'Storage', used: 611, limit: 1000, unit: 'GB', icon: 'storage' },
  { label: 'API calls', used: 82450, limit: 100000, icon: 'api' },
];

const ICONS = {
  gauge: 'M240,152v24a16,16,0,0,1-16,16H115.93a4,4,0,0,1-3.24-6.35L174.27,101a8.21,8.21,0,0,0-1.37-11.3,8,8,0,0,0-11.37,1.61l-72,99.06A4,4,0,0,1,86.25,192H32a16,16,0,0,1-16-16V153.13c0-1.79,0-3.57.13-5.33a4,4,0,0,1,4-3.8H48a8,8,0,0,0,8-8.53A8.17,8.17,0,0,0,47.73,128H23.92a4,4,0,0,1-3.87-5c12-43.84,49.66-77.13,95.52-82.28a4,4,0,0,1,4.43,4V72a8,8,0,0,0,8.53,8A8.17,8.17,0,0,0,136,71.73V44.67a4,4,0,0,1,4.43-4A112.18,112.18,0,0,1,236.23,123a4,4,0,0,1-3.88,5H208.27a8.17,8.17,0,0,0-8.25,7.47,8,8,0,0,0,8,8.53h27.92a4,4,0,0,1,4,3.86C240,149.23,240,150.61,240,152Z' /* gauge · fill */,
  seats: 'M164.47,195.63a8,8,0,0,1-6.7,12.37H10.23a8,8,0,0,1-6.7-12.37,95.83,95.83,0,0,1,47.22-37.71,60,60,0,1,1,66.5,0A95.83,95.83,0,0,1,164.47,195.63Zm87.91-.15a95.87,95.87,0,0,0-47.13-37.56A60,60,0,0,0,144.7,54.59a4,4,0,0,0-1.33,6A75.83,75.83,0,0,1,147,150.53a4,4,0,0,0,1.07,5.53,112.32,112.32,0,0,1,29.85,30.83,23.92,23.92,0,0,1,3.65,16.47,4,4,0,0,0,3.95,4.64h60.3a8,8,0,0,0,7.73-5.93A8.22,8.22,0,0,0,252.38,195.48Z' /* users · fill */,
  storage: 'M208,40H48A16,16,0,0,0,32,56v48a16,16,0,0,0,16,16H208a16,16,0,0,0,16-16V56A16,16,0,0,0,208,40ZM180,92a12,12,0,1,1,12-12A12,12,0,0,1,180,92Z M208,136H48a16,16,0,0,0-16,16v48a16,16,0,0,0,16,16H208a16,16,0,0,0,16-16V152A16,16,0,0,0,208,136Zm-28,52a12,12,0,1,1,12-12A12,12,0,0,1,180,188Z' /* hard-drives · fill */,
  api: 'M216,40H40A16,16,0,0,0,24,56V200a16,16,0,0,0,16,16H216a16,16,0,0,0,16-16V56A16,16,0,0,0,216,40ZM88,155.84c.29,14.26.41,20.16,16,20.16a8,8,0,0,1,0,16c-31.27,0-31.72-22.43-32-35.84C71.71,141.9,71.59,136,56,136a8,8,0,0,1,0-16c15.59,0,15.71-5.9,16-20.16C72.28,86.43,72.73,64,104,64a8,8,0,0,1,0,16c-15.59,0-15.71,5.9-16,20.16-.17,8.31-.41,20.09-8,27.84C87.59,135.75,87.83,147.53,88,155.84ZM200,136c-15.59,0-15.71,5.9-16,20.16-.28,13.41-.73,35.84-32,35.84a8,8,0,0,1,0-16c15.59,0,15.71-5.9,16-20.16.17-8.31.41-20.09,8-27.84-7.6-7.75-7.84-19.53-8-27.84C167.71,85.9,167.59,80,152,80a8,8,0,0,1,0-16c31.27,0,31.72,22.43,32,35.84.29,14.26.41,20.16,16,20.16a8,8,0,0,1,0,16Z' /* brackets-curly · fill */,
  bolt: 'M213.85,125.46l-112,120a8,8,0,0,1-13.69-7l14.66-73.33L45.19,143.49a8,8,0,0,1-3-13l112-120a8,8,0,0,1,13.69,7L153.18,90.9l57.63,21.61a8,8,0,0,1,3,12.95Z' /* lightning · fill */,
  mail: 'M224,48H32a8,8,0,0,0-8,8V192a16,16,0,0,0,16,16H216a16,16,0,0,0,16-16V56A8,8,0,0,0,224,48Zm-8,144H40V74.19l82.59,75.71a8,8,0,0,0,10.82,0L216,74.19V192Z' /* envelope-simple · fill */,
  projects: 'M224,64H154.67L126.93,43.2a16.12,16.12,0,0,0-9.6-3.2H72A16,16,0,0,0,56,56V72H40A16,16,0,0,0,24,88V200a16,16,0,0,0,16,16H192.89A15.13,15.13,0,0,0,208,200.89V184h16.89A15.13,15.13,0,0,0,240,168.89V80A16,16,0,0,0,224,64Zm0,104H208V112a16,16,0,0,0-16-16H122.67L94.93,75.2a16.12,16.12,0,0,0-9.6-3.2H72V56h45.33L147.2,78.4A8,8,0,0,0,152,80h72Z' /* folders · fill */,
  warn: 'M240.26,186.1,152.81,34.23h0a28.74,28.74,0,0,0-49.62,0L15.74,186.1a27.45,27.45,0,0,0,0,27.71A28.31,28.31,0,0,0,40.55,228h174.9a28.31,28.31,0,0,0,24.79-14.19A27.45,27.45,0,0,0,240.26,186.1Zm-20.8,15.7a4.46,4.46,0,0,1-4,2.2H40.55a4.46,4.46,0,0,1-4-2.2,3.56,3.56,0,0,1,0-3.73L124,46.2a4.77,4.77,0,0,1,8,0l87.44,151.87A3.56,3.56,0,0,1,219.46,201.8ZM116,136V104a12,12,0,0,1,24,0v32a12,12,0,0,1-24,0Zm28,40a16,16,0,1,1-16-16A16,16,0,0,1,144,176Z' /* warning · bold */,
};

export default function UsageMeters({
  theme = 'dark',
  accent = '#4a7dff',
  title = 'Plan usage',
  items = SAMPLE,
  note,
  onItemClick,
  className,
}: UsageMetersProps) {
  const k = KIT[theme];
  const [flip, setFlip] = useState<Record<number, boolean>>({});
  const fmt = (v: number) => Math.round(v).toLocaleString('en-US');
  const rows = items.map((it) => {
    const unlimited = !(it.limit > 0);
    const pct = unlimited ? 0 : (Math.max(0, it.used) / it.limit) * 100;
    const state = 'ok' as 'ok' | 'near' | 'full';                  // more is better here, so nothing is ever "near its limit"
    return { it, unlimited, pct, state };
  });
  const near = rows.filter((r) => r.state === 'near').length;
  const full = rows.filter((r) => r.state === 'full').length;
  const hueOf = (s: 'ok' | 'near' | 'full') => (s === 'full' ? '#ff5a1f' : s === 'near' ? '#ffb224' : accent);
  const summary = note;
  const summaryHue = full ? '#ff5a1f' : near ? '#ffb224' : accent;

  return (
    <Plate theme={theme} hue={accent} glow={full ? 0.4 : near ? 0.3 : 0.18}  className={className}>
      <style>{`@keyframes ow-um-in{from{opacity:0;transform:translateY(4px)}}
.ow-um-row:focus-visible{outline:2px solid ${mix(accent, 70)};outline-offset:4px}`}</style>
      <Head theme={theme} hue={accent} icon={ICONS.gauge} title={title} right={items.length && summary ? <Chip theme={theme} hue={summaryHue}>{(full || near) ? <Icon d={ICONS.warn} size={12} /> : null}{summary}</Chip> : undefined} />

      {!items.length && <div style={{ marginTop: 18, fontSize: 13, color: k.fg3 }}>Nothing to measure yet.</div>}
      <div className="meters" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))', columnGap: 28, marginTop: 8 }}>
        {rows.map(({ it, unlimited, pct, state }, i) => {
          const hue = hueOf(state);
          const left = flip[i] && !unlimited;
          return (
            <button
              key={`${it.label}-${i}`}
              type="button"
              className="ow-um-row"
              aria-pressed={!!flip[i]}
              aria-label={`${it.label}: ${fmt(it.used)}${unlimited ? '' : ` of ${fmt(it.limit)}`}${it.unit ? ` ${it.unit}` : ''}. Click to show how many ${left ? 'state it' : 'do not'}.`}
              onClick={() => {
                setFlip((f) => ({ ...f, [i]: !f[i] }));
                onItemClick?.(it, i);
              }}
              style={{ display: 'block', width: '100%', padding: '13px 0 15px', border: 0, borderTop: `1px solid ${k.hair}`, borderRadius: 0, background: 'transparent', color: k.fg, font: 'inherit', textAlign: 'left', cursor: 'pointer' }}
            >
              <span style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: k.fg2 }}>
                                <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{it.label}</span>
                {state !== 'ok' && <span style={{ ...LABEL, fontSize: 10, marginLeft: 'auto', color: ink(hue, theme), whiteSpace: 'nowrap' }}>{state === 'full' ? 'Limit reached' : 'Near limit'}</span>}
              </span>
              <span key={left ? 'l' : 'u'} style={{ display: 'flex', alignItems: 'baseline', gap: 8, marginTop: 10, animation: 'ow-um-in .3s ease both' }}>
                {left ? (
                  <>
                    <span style={{ ...NUM, fontSize: 26 }}>{fmt(Math.max(0, it.limit - it.used))}</span>
                    <span style={{ fontSize: 14, color: k.fg3 }}>not documented</span>
                  </>
                ) : (
                  <>
                    <span style={{ ...NUM, fontSize: 26 }}>{fmt(it.used)}</span>
                    <span style={{ fontSize: 14, color: k.fg3, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {unlimited ? (it.unit ? `${it.unit} · unlimited` : 'unlimited') : `/ ${fmt(it.limit)}${it.unit ? ` ${it.unit}` : ''}`}
                    </span>
                  </>
                )}
                {!unlimited && <span style={{ marginLeft: 'auto', fontSize: 13, fontWeight: 600, fontVariantNumeric: 'tabular-nums', color: state === 'ok' ? k.fg2 : ink(hue, theme) }}>{Math.round(pct)}%</span>}
              </span>
              {!unlimited && (
                <span style={{ display: 'block', marginTop: 12 }}>
                  <Track theme={theme} hue={hue} value={pct / 100} height={8} />
                </span>
              )}
            </button>
          );
        })}
      </div>
    </Plate>
  );
}
