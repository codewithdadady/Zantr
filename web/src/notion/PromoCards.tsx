import { useState, useRef, type CSSProperties, type ReactNode } from 'react';
import { KIT, mix, ink, Plate, Icon } from './kit';

/**
 * Promo Cards: announcement cards stacked as small lit plates, the newest
 * glowing brightest. Swipe a card sideways to dismiss it (it springs back
 * if you let go early), or use its close button.
 */

export interface Promo {
  /** Unique id, passed back in callbacks. */
  id: string;
  /** Headline. */
  title: string;
  /** Supporting line, optional. */
  body?: string;
  /** Button label, optional. */
  cta?: string;
  /** Icon: a preset name or an SVG path on a 256×256 grid (any Phosphor path). */
  icon?: 'live' | 'sparkle' | 'templates' | 'release' | string;
  /** Glow colour for this card. Defaults to `accent`. */
  hue?: string;
  /** Show a pulsing live dot on the button. */
  live?: boolean;
}

export interface PromoCardsProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour. Recolours the glow, icons and buttons. */
  accent?: string;
  /** Cards, most important first. Omit to show samples. */
  promos?: Promo[];
  /** Offer to bring dismissed cards back once all are gone. Handy for demos. */
  restorable?: boolean;
  /** Called when a card is dismissed. */
  onDismiss?: (promo: Promo) => void;
  /** Called when a card's button is pressed. */
  onAction?: (promo: Promo) => void;
  className?: string;
}

const SAMPLE: Promo[] = [
  { id: 'live', title: 'Live workshop starting', body: 'Join 1,200 makers building a dashboard from scratch in 45 minutes.', cta: 'Join now', icon: 'live', live: true },
  { id: 'ai', title: 'Smart suggestions ready', body: 'We found 3 layout tweaks that could lift conversion by about 8%.', cta: 'Review', icon: 'sparkle' },
  { id: 'tpl', title: '3 new templates', icon: 'templates' },
  { id: 'ver', title: 'Version 2.4 released', cta: 'View changelog', icon: 'release' },
];
const ICONS = { live: 'M168,128a40,40,0,1,1-40-40A40,40,0,0,1,168,128Zm40,0a79.74,79.74,0,0,0-20.37-53.33,8,8,0,1,0-11.92,10.67,64,64,0,0,1,0,85.33,8,8,0,0,0,11.92,10.67A79.79,79.79,0,0,0,208,128ZM80.29,85.34A8,8,0,1,0,68.37,74.67a79.94,79.94,0,0,0,0,106.67,8,8,0,0,0,11.92-10.67,63.95,63.95,0,0,1,0-85.33Zm158.28-4A119.48,119.48,0,0,0,213.71,44a8,8,0,1,0-11.42,11.2,103.9,103.9,0,0,1,0,145.56A8,8,0,1,0,213.71,212,120.12,120.12,0,0,0,238.57,81.29ZM32.17,168.48A103.9,103.9,0,0,1,53.71,55.22,8,8,0,1,0,42.29,44a119.87,119.87,0,0,0,0,168,8,8,0,1,0,11.42-11.2A103.61,103.61,0,0,1,32.17,168.48Z' /* broadcast · fill */, sparkle: 'M208,144a15.78,15.78,0,0,1-10.42,14.94L146,178l-19,51.62a15.92,15.92,0,0,1-29.88,0L78,178l-51.62-19a15.92,15.92,0,0,1,0-29.88L78,110l19-51.62a15.92,15.92,0,0,1,29.88,0L146,110l51.62,19A15.78,15.78,0,0,1,208,144ZM152,48h16V64a8,8,0,0,0,16,0V48h16a8,8,0,0,0,0-16H184V16a8,8,0,0,0-16,0V32H152a8,8,0,0,0,0,16Zm88,32h-8V72a8,8,0,0,0-16,0v8h-8a8,8,0,0,0,0,16h8v8a8,8,0,0,0,16,0V96h8a8,8,0,0,0,0-16Z' /* sparkle · fill */, templates: 'M120,56v48a16,16,0,0,1-16,16H56a16,16,0,0,1-16-16V56A16,16,0,0,1,56,40h48A16,16,0,0,1,120,56Zm80-16H152a16,16,0,0,0-16,16v48a16,16,0,0,0,16,16h48a16,16,0,0,0,16-16V56A16,16,0,0,0,200,40Zm-96,96H56a16,16,0,0,0-16,16v48a16,16,0,0,0,16,16h48a16,16,0,0,0,16-16V152A16,16,0,0,0,104,136Zm96,0H152a16,16,0,0,0-16,16v48a16,16,0,0,0,16,16h48a16,16,0,0,0,16-16V152A16,16,0,0,0,200,136Z' /* squares-four · fill */, release: 'M101.85,191.14C97.34,201,82.29,224,40,224a8,8,0,0,1-8-8c0-42.29,23-57.34,32.86-61.85a8,8,0,0,1,6.64,14.56c-6.43,2.93-20.62,12.36-23.12,38.91,26.55-2.5,36-16.69,38.91-23.12a8,8,0,1,1,14.56,6.64Zm122-144a16,16,0,0,0-15-15c-12.58-.75-44.73.4-71.4,27.07h0L88,108.7A8,8,0,0,1,76.67,97.39l26.56-26.57A4,4,0,0,0,100.41,64H74.35A15.9,15.9,0,0,0,63,68.68L28.7,103a16,16,0,0,0,9.07,27.16l38.47,5.37,44.21,44.21,5.37,38.49a15.94,15.94,0,0,0,10.78,12.92,16.11,16.11,0,0,0,5.1.83A15.91,15.91,0,0,0,153,227.3L187.32,193A16,16,0,0,0,192,181.65V155.59a4,4,0,0,0-6.83-2.82l-26.57,26.56a8,8,0,0,1-11.71-.42,8.2,8.2,0,0,1,.6-11.1l49.27-49.27h0C223.45,91.86,224.6,59.71,223.85,47.12Z' /* rocket-launch · fill */, x: 'M208.49,191.51a12,12,0,0,1-17,17L128,145,64.49,208.49a12,12,0,0,1-17-17L111,128,47.51,64.49a12,12,0,0,1,17-17L128,111l63.51-63.52a12,12,0,0,1,17,17L145,128Z' /* x · bold */, done: 'M128,24A104,104,0,1,0,232,128,104.11,104.11,0,0,0,128,24Zm45.66,85.66-56,56a8,8,0,0,1-11.32,0l-24-24a8,8,0,0,1,11.32-11.32L112,148.69l50.34-50.35a8,8,0,0,1,11.32,11.32Z' /* check-circle · fill */ };

export default function PromoCards({
  theme = 'dark',
  accent = '#ffb224',
  promos = SAMPLE,
  restorable = true,
  onDismiss,
  onAction,
  className,
}: PromoCardsProps) {
  const k = KIT[theme];
  const [list, setList] = useState(promos);
  const key = JSON.stringify(promos);
  const [prevKey, setPrevKey] = useState(key);
  if (prevKey !== key) {
    setPrevKey(key);
    setList(promos);
  }
  const [drag, setDrag] = useState<{ id: string; dx: number } | null>(null);
  const [flying, setFlying] = useState<Record<string, number>>({});
  const start = useRef(0);

  const dismiss = (p: Promo, dir = 0) => {
    if (flying[p.id]) return;
    setFlying((f) => ({ ...f, [p.id]: dir || 0.001 }));
    window.setTimeout(() => {
      setList((l) => l.filter((x) => x.id !== p.id));
      setFlying((f) => { const n = { ...f }; delete n[p.id]; return n; });
    }, 280);
    onDismiss?.(p);
  };
  const end = (p: Promo) => {
    const dx = drag?.dx ?? 0;
    setDrag(null);
    if (Math.abs(dx) > 110) dismiss(p, Math.sign(dx));
  };
  const iconOf = (p: Promo) => (p.icon && p.icon in ICONS ? ICONS[p.icon as keyof typeof ICONS] : p.icon && p.icon.length > 20 ? p.icon : ICONS.sparkle);

  if (!list.length) {
    return (
      <Plate theme={theme} hue={accent} glow={0.08} maxWidth={560} radius={24} padding="18px 20px" className={className}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 11, fontSize: 14 }}>
          <Icon d={ICONS.done} size={20} color={ink(accent, theme)} />
          <span style={{ fontWeight: 600 }}>Nothing waiting for you</span>
          {restorable && promos.length > 0 && (
            <button type="button" className="ow-pc2-btn" onClick={() => setList(promos)} style={{ marginLeft: 'auto', height: 28, padding: '0 11px', border: 0, borderRadius: 999, font: 'inherit', fontSize: 12, fontWeight: 600, cursor: 'pointer', color: k.fg, backgroundColor: k.well, boxShadow: `inset 0 0 0 1px ${k.hair}` }}>Show again</button>
          )}
        </div>
      </Plate>
    );
  }

  return (
    <div className={className} role="list" aria-label="What to do next" style={{ display: 'grid', gap: 10, width: '100%' }}>
      <style>{`@keyframes ow-pc2-pulse{0%{box-shadow:0 0 0 0 var(--ow-pc2-h)}70%{box-shadow:0 0 0 7px transparent}100%{box-shadow:0 0 0 0 transparent}}
@media (prefers-reduced-motion: reduce){.ow-pc2-live{animation:none!important}}
.ow-pc2-btn:focus-visible,.ow-pc2-card:focus-visible{outline:2px solid ${mix(accent, 70)};outline-offset:3px}`}</style>
      {list.map((p, i) => {
        const hue = p.hue ?? accent;
        const isDrag = drag?.id === p.id;
        const fly = flying[p.id];
        const swiped = !!fly && Math.abs(fly) >= 1;
        const dx = swiped ? fly * 180 : isDrag ? drag!.dx : 0;
        const solidBg = theme === 'dark' ? hue : ink(hue, theme);
        const solidText = theme === 'dark' ? mix(hue, 18, '#050505') : '#ffffff';
        return (
          <div
            key={p.id}
            role="listitem"
            tabIndex={0}
            className="ow-pc2-card"
            aria-label={`${p.title}. Press Delete to dismiss.`}
            onKeyDown={(e) => { if ((e.key === 'Delete' || e.key === 'Backspace') && e.target === e.currentTarget) { e.preventDefault(); dismiss(p); } }}
            onPointerDown={(e) => {
              if ((e.target as HTMLElement).closest('button')) return;
              try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* not supported */ }
              start.current = e.clientX;
              setDrag({ id: p.id, dx: 0 });
            }}
            onPointerMove={(e) => isDrag && setDrag({ id: p.id, dx: e.clientX - start.current })}
            onPointerUp={() => isDrag && end(p)}
            onPointerCancel={() => setDrag(null)}
            style={{
              borderRadius: 24, outline: 'none', touchAction: 'pan-y', cursor: isDrag ? 'grabbing' : 'default',
              transform: fly && !swiped ? 'scale(.96) translateY(-4px)' : `translateX(${dx}px) rotate(${dx / 45}deg)`, opacity: fly ? 0 : 1 - Math.min(0.6, Math.abs(dx) / 420),
              transition: isDrag ? 'none' : 'transform .38s cubic-bezier(.2,1.3,.4,1), opacity .3s',
            }}
          >
            <Plate theme={theme} hue={hue} glow={i === 0 ? 0.5 : 0.18} radius={24} padding="18px 16px 18px 18px">
              <div style={{ display: 'flex', gap: 14, alignItems: p.body ? 'flex-start' : 'center' }}>
                <span style={{ display: 'grid', placeItems: 'center', width: 40, height: 40, flex: 'none', borderRadius: 999, color: ink(hue, theme), backgroundColor: mix(hue, theme === 'dark' ? 16 : 13), boxShadow: i === 0 ? `0 0 18px -4px ${mix(hue, 60)}` : 'none' }}>
                  <Icon d={iconOf(p)} size={20} />
                </span>
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ fontSize: 16, fontWeight: 600, letterSpacing: '-0.01em', paddingRight: 8 }}>{p.title}</div>
                  {p.body && <div style={{ fontSize: 13.5, color: k.fg2, marginTop: 4, lineHeight: 1.45 }}>{p.body}</div>}
                  {p.cta && (
                    <button type="button" className="ow-pc2-btn" onClick={() => onAction?.(p)} style={{ display: 'inline-flex', alignItems: 'center', gap: 8, height: 32, padding: '0 14px', marginTop: 12, border: 0, borderRadius: 999, font: 'inherit', fontSize: 13, fontWeight: 600, cursor: 'pointer', color: i === 0 ? solidText : k.fg, backgroundColor: i === 0 ? solidBg : k.well, boxShadow: i === 0 ? 'none' : `inset 0 0 0 1px ${k.hair}` }}>
                      {p.live && <span className="ow-pc2-live" style={{ width: 7, height: 7, borderRadius: 99, backgroundColor: i === 0 ? solidText : hue, ['--ow-pc2-h' as string]: mix(i === 0 ? solidText : hue, 55), animation: 'ow-pc2-pulse 1.8s ease-out infinite' } as CSSProperties} />}
                      {p.cta}
                    </button>
                  )}
                </div>
                <button type="button" className="ow-pc2-btn" onClick={() => dismiss(p)} aria-label={`Dismiss ${p.title}`} style={{ display: 'grid', placeItems: 'center', width: 28, height: 28, margin: '-4px 0', flex: 'none', border: 0, borderRadius: 999, background: 'transparent', color: k.fg3, cursor: 'pointer' }}>
                  <Icon d={ICONS.x} size={11} />
                </button>
              </div>
            </Plate>
          </div>
        );
      })}
    </div>
  );
}
