import { useState, useEffect, useRef, useMemo, useId, type CSSProperties, type ReactNode } from 'react';
import { KIT, FONT, mix, ink, Plate, Icon, Head } from './kit';

/**
 * Log Stream: a live tail of structured logs with level filters and
 * counts, search with highlights, pause with a “new lines” pill, auto-scroll
 * that steps aside when you scroll up, and click-to-expand context.
 */

export type LogLevel = 'debug' | 'info' | 'warn' | 'error';

export interface LogLine {
  /** Unique id. */
  id: string | number;
  /** Time shown at the start of the line, e.g. '14:02:11.384'. */
  time: string;
  level: LogLevel;
  /** Service or logger name, e.g. 'api'. */
  source: string;
  message: string;
  /** Extra fields shown when the line is expanded. */
  context?: Record<string, unknown>;
}

export interface LogStreamProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour. Recolours sources, info lines, highlights and glow. */
  accent?: string;
  /** Your log lines, oldest first. Passing this turns the simulation off. */
  lines?: LogLine[];
  /** Simulated lines per second. */
  rate?: number;
  /** Levels shown first. */
  defaultLevels?: LogLevel[];
  /** Most lines kept in view (older ones drop off). */
  maxLines?: number;
  /** Called when the user pauses or resumes. */
  onPauseChange?: (paused: boolean) => void;
  /** False once the run has ended: nothing new can arrive, so there is nothing to pause. */
  running?: boolean;
  className?: string;
}

const LEVELS: LogLevel[] = ['debug', 'info', 'warn', 'error'];
const SRC = ['api', 'worker', 'auth', 'billing', 'llm'];
const MSG: [LogLevel, string][] = [
  ['info', 'GET /v1/chat 200 in {ms}ms'],
  ['info', 'POST /v1/embed 200 in {ms}ms'],
  ['debug', 'cache hit key=user:{id}:prefs'],
  ['info', 'job sync-usage completed ({n} rows)'],
  ['warn', 'slow query on usage_daily ({ms}ms)'],
  ['debug', 'token bucket refill tenant={id}'],
  ['error', 'upstream timeout model=large after 30000ms'],
  ['warn', 'retrying webhook delivery attempt={n}'],
  ['info', 'deploy v2.8.{n} healthy on 3/3 pods'],
];
const AMBER = '#ffb224';
const ICONS = {
  logs: 'M32,64a8,8,0,0,1,8-8H216a8,8,0,0,1,0,16H40A8,8,0,0,1,32,64Zm8,72h72a8,8,0,0,0,0-16H40a8,8,0,0,0,0,16Zm88,48H40a8,8,0,0,0,0,16h88a8,8,0,0,0,0-16Zm109.66,2.34L217.36,166A40,40,0,1,0,206,177.36l20.3,20.3a8,8,0,0,0,11.32-11.32Z' /* list-magnifying-glass · fill */,
  search: 'M232.49,215.51,185,168a92.12,92.12,0,1,0-17,17l47.53,47.54a12,12,0,0,0,17-17ZM44,112a68,68,0,1,1,68,68A68.07,68.07,0,0,1,44,112Z' /* magnifying-glass · bold */,
  pause: 'M216,48V208a16,16,0,0,1-16,16H160a16,16,0,0,1-16-16V48a16,16,0,0,1,16-16h40A16,16,0,0,1,216,48ZM96,32H56A16,16,0,0,0,40,48V208a16,16,0,0,0,16,16H96a16,16,0,0,0,16-16V48A16,16,0,0,0,96,32Z' /* pause · fill */,
  play: 'M240,128a15.74,15.74,0,0,1-7.6,13.51L88.32,229.65a16,16,0,0,1-16.2.3A15.86,15.86,0,0,1,64,216.13V39.87a15.86,15.86,0,0,1,8.12-13.82,16,16,0,0,1,16.2.3L232.4,114.49A15.74,15.74,0,0,1,240,128Z' /* play · fill */,
  down: 'M208.49,152.49l-72,72a12,12,0,0,1-17,0l-72-72a12,12,0,0,1,17-17L116,187V40a12,12,0,0,1,24,0V187l51.51-51.52a12,12,0,0,1,17,17Z' /* arrow-down · bold */,
  caret: 'M184.49,136.49l-80,80a12,12,0,0,1-17-17L159,128,87.51,56.49a12,12,0,1,1,17-17l80,80A12,12,0,0,1,184.49,136.49Z' /* caret-right · bold */,
};

export default function LogStream({
  theme = 'dark',
  accent = '#2cc4ea',
  lines: linesProp,
  rate = 3,
  defaultLevels = ['info', 'warn', 'error'],
  maxLines = 200,
  onPauseChange,
  running = true,
  className,
}: LogStreamProps) {
  const k = KIT[theme];
  const real = linesProp != null;
  const seq = useRef(0);
  const make = (): LogLine => {
    const [level, tpl] = MSG[Math.floor(Math.random() * MSG.length)];
    const ms = Math.round(20 + Math.random() * (level === 'warn' ? 2000 : 400));
    const message = tpl.replace('{ms}', String(ms)).replace('{id}', Math.random().toString(36).slice(2, 7)).replace('{n}', String(1 + Math.floor(Math.random() * 9)));
    const d = new Date();
    seq.current += 1;
    return { id: seq.current, time: `${d.toTimeString().slice(0, 8)}.${String(d.getMilliseconds()).padStart(3, '0')}`, level, source: SRC[Math.floor(Math.random() * SRC.length)], message, context: { trace_id: Math.random().toString(16).slice(2, 14), region: 'eu-west-1', duration_ms: ms, pod: `api-${Math.floor(Math.random() * 3)}` } };
  };
  const [sim, setSim] = useState<LogLine[]>(() => Array.from({ length: 16 }, make));
  const [levels, setLevels] = useState<LogLevel[]>(defaultLevels);
  const [prevLv, setPrevLv] = useState(JSON.stringify(defaultLevels));
  if (prevLv !== JSON.stringify(defaultLevels)) { setPrevLv(JSON.stringify(defaultLevels)); setLevels(defaultLevels); }
  const [q, setQ] = useState('');
  const [paused, setPaused] = useState(false);
  const [frozen, setFrozen] = useState(0);
  const [stick, setStick] = useState(true);
  const [open, setOpen] = useState<string | number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const uid = useId().replace(/:/g, '');

  useEffect(() => {
    if (real) return;
    const id = window.setInterval(() => { const l = make(); setSim((x) => [...x, l].slice(-Math.max(400, maxLines * 2))); }, 1000 / Math.max(0.2, rate));
    return () => window.clearInterval(id);
  }, [real, rate, maxLines]);

  const all = real ? linesProp : sim;
  const visibleAll = (paused ? all.slice(0, frozen) : all).slice(-maxLines);
  const fresh = paused ? Math.max(0, all.length - frozen) : 0;
  const ql = q.trim().toLowerCase();
  const shown = useMemo(() => visibleAll.filter((l) => levels.includes(l.level) && (!ql || `${l.source} ${l.message}`.toLowerCase().includes(ql))), [visibleAll, levels, ql]);
  useEffect(() => {
    if (stick && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [shown.length, stick, shown[shown.length - 1]?.id]);

  const counts = (lv: LogLevel) => visibleAll.filter((l) => l.level === lv).length;
  const setPause = (p: boolean) => {
    setPaused(p);
    if (p) setFrozen(all.length); else setStick(true);
    onPauseChange?.(p);
  };
  const color = (lv: LogLevel) => (lv === 'error' ? ink(k.down, theme) : lv === 'warn' ? ink(AMBER, theme) : lv === 'info' ? ink(accent, theme) : k.fg3);
  const hl = (s: string) => {
    if (!ql) return s;
    const i = s.toLowerCase().indexOf(ql);
    return i < 0 ? s : <>{s.slice(0, i)}<mark style={{ backgroundColor: mix(accent, theme === 'dark' ? 32 : 26), color: 'inherit', borderRadius: 3 }}>{s.slice(i, i + ql.length)}</mark>{s.slice(i + ql.length)}</>;
  };
  const errs = counts('error');
  const glow = paused ? 0.1 : errs > 0 && levels.includes('error') ? 0.28 : 0.22;
  const codeBg = theme === 'dark' ? '#0b0b0c' : '#fbfaf7';

  return (
    <Plate theme={theme} hue={accent} glow={glow} maxWidth={600} className={className}>
      <style>{`@keyframes ow-ls-in{from{opacity:0}}@keyframes ow-ls-dot{50%{opacity:.35}}
.ow-ls-in{animation:ow-ls-in .35s ease both}.ow-ls-dot{animation:ow-ls-dot 1.6s ease-in-out infinite}
@media (prefers-reduced-motion: reduce){.ow-ls-in,.ow-ls-dot{animation:none}}
.ow-ls-f:focus-visible,.ow-ls-row:focus-visible{outline:2px solid ${mix(accent, 70)};outline-offset:-2px}
.ow-plate[data-ow-theme=${theme}] .ow-ls-row{transition:background-color .15s}
@media (hover:hover){.ow-plate[data-ow-theme=${theme}] .ow-ls-row:hover{background-color:${k.well}!important}}
.ow-ls-search:focus-within{box-shadow:inset 0 0 0 1.5px ${mix(accent, 70)}!important}
.ow-plate[data-ow-theme=${theme}] .ow-ls-q::placeholder{color:${k.fg3}}`}</style>
      <Head theme={theme} hue={accent} icon={ICONS.logs} title="Messages of this run" right={running &&
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 12, fontWeight: 600, color: paused ? ink(AMBER, theme) : k.fg2 }}>
          <span aria-hidden className={paused ? undefined : 'ow-ls-dot'} style={{ width: 7, height: 7, borderRadius: 99, backgroundColor: paused ? AMBER : accent }} />
          {paused ? 'Paused' : real ? 'Live' : `Live · ${rate}/s`}
        </span>
      } />

      <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
        <label htmlFor={`${uid}-q`} className="ow-ls-search" style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 1, minWidth: 0, height: 38, padding: '0 12px', borderRadius: 14, backgroundColor: k.well, boxShadow: `inset 0 0 0 1px ${k.hair}`, color: k.fg3, cursor: 'text' }}>
          <Icon d={ICONS.search} size={14} />
          <input id={`${uid}-q`} className="ow-ls-q" data-ow-hover="off" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter lines" aria-label="Filter lines" spellCheck={false} style={{ flex: 1, minWidth: 0, height: '100%', padding: 0, border: 0, outline: 'none', backgroundColor: 'transparent', color: k.fg, fontFamily: FONT.mono, fontSize: 12 }} />
        </label>
        {running && <button type="button" className="ow-ls-f" aria-pressed={paused} onClick={() => setPause(!paused)} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 38, padding: '0 14px', flex: 'none', border: 0, borderRadius: 14, font: 'inherit', fontSize: 13, fontWeight: 600, color: paused ? (theme === 'dark' ? mix(accent, 18, '#050505') : '#ffffff') : k.fg, backgroundColor: paused ? (theme === 'dark' ? accent : ink(accent, theme)) : k.well, boxShadow: paused ? 'none' : `inset 0 0 0 1px ${k.hair}` }}>
          <Icon d={paused ? ICONS.play : ICONS.pause} size={13} />{paused ? 'Resume' : 'Pause'}
        </button>}
      </div>

      <div role="group" aria-label="Levels" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 10 }}>
        {LEVELS.map((lv) => {
          const on = levels.includes(lv);
          return (
            <button key={lv} type="button" className="ow-ls-f" aria-pressed={on} onClick={() => setLevels((s) => (s.includes(lv) ? s.filter((x) => x !== lv) : [...s, lv]))} style={{ display: 'inline-flex', alignItems: 'center', gap: 7, height: 28, padding: '0 11px 0 10px', border: 0, borderRadius: 999, font: 'inherit', fontSize: 12, fontWeight: 600, color: on ? k.fg : k.fg3, backgroundColor: on ? k.well : 'transparent', boxShadow: `inset 0 0 0 1px ${k.hair}` }}>
              <span aria-hidden style={{ width: 3, height: 12, borderRadius: 2, backgroundColor: on ? color(lv) : k.tick }} />
              {lv[0].toUpperCase() + lv.slice(1)}
              <span style={{ fontWeight: 500, color: k.fg3, fontVariantNumeric: 'tabular-nums' }}>{counts(lv)}</span>
            </button>
          );
        })}
      </div>

      <div style={{ position: 'relative', marginTop: 12, borderRadius: 20, overflow: 'hidden', backgroundColor: codeBg, boxShadow: `inset 0 0 0 1px ${k.hair}` }}>
        <div
          ref={box}
          onScroll={(e) => { const el = e.currentTarget; const atEnd = el.scrollHeight - el.scrollTop - el.clientHeight < 10; if (atEnd !== stick) setStick(atEnd); }}
          style={{ height: 264, overflowY: 'auto', overflowX: 'hidden', padding: '8px 0', fontFamily: FONT.mono, fontSize: 11.5, lineHeight: 1.6, scrollbarWidth: 'thin' }}
        >
          {shown.map((l) => {
            const isOpen = open === l.id;
            return (
              <div key={l.id} className="ow-ls-in">
                <div
                  role="button"
                  tabIndex={0}
                  className="ow-ls-row"
                  data-ow-hover="off"
                  aria-expanded={isOpen}
                  onClick={() => setOpen(isOpen ? null : l.id)}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(isOpen ? null : l.id); } }}
                  style={{ display: 'grid', gridTemplateColumns: 'auto 3px minmax(0, 1fr)', alignItems: 'center', columnGap: 10, padding: '2px 14px', cursor: 'pointer', backgroundColor: isOpen ? k.well : l.level === 'error' ? mix(k.down, theme === 'dark' ? 8 : 6) : 'transparent' }}
                >
                  <span className="ow-ls-time" style={{ color: k.fg3, fontVariantNumeric: 'tabular-nums' }}>{l.time}</span>
                  <span aria-label={l.level} style={{ height: 13, borderRadius: 2, backgroundColor: color(l.level) }} />
                  <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', color: l.level === 'debug' ? k.fg2 : k.fg }}>
                    <span style={{ color: ink(accent, theme) }}>{hl(l.source)}</span>{'  '}{hl(l.message)}
                  </span>
                </div>
                {isOpen && (
                  <pre style={{ margin: '4px 14px 8px', padding: '9px 12px', borderRadius: 14, backgroundColor: k.well, boxShadow: `inset 0 0 0 1px ${k.hair}`, fontFamily: FONT.mono, fontSize: 11, lineHeight: 1.55, color: k.fg2, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                    {JSON.stringify({ level: l.level, source: l.source, ...(l.context ?? {}) }, null, 2)}
                  </pre>
                )}
              </div>
            );
          })}
          {shown.length === 0 && <div style={{ padding: '96px 16px', textAlign: 'center', fontFamily: FONT.text, fontSize: 13, color: k.fg3 }}>{visibleAll.length ? 'No lines match these filters' : 'Waiting for logs…'}</div>}
        </div>
        {(fresh > 0 || !stick) && (
          <button type="button" className="ow-ls-f ow-ls-in" onClick={() => { if (paused) setPause(false); else setStick(true); }} style={{ position: 'absolute', left: '50%', bottom: 12, transform: 'translateX(-50%)', display: 'inline-flex', alignItems: 'center', gap: 6, height: 30, padding: '0 13px', border: 0, borderRadius: 999, whiteSpace: 'nowrap', font: 'inherit', fontSize: 12, fontWeight: 600, color: theme === 'dark' ? mix(accent, 18, '#050505') : '#ffffff', backgroundColor: theme === 'dark' ? accent : ink(accent, theme), boxShadow: '0 10px 24px -10px rgba(0,0,0,0.6)' }}>
            <Icon d={ICONS.down} size={12} />{fresh > 0 ? `${fresh} new line${fresh === 1 ? '' : 's'}` : 'Jump to latest'}
          </button>
        )}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, marginTop: 10, fontSize: 12, color: k.fg3, fontVariantNumeric: 'tabular-nums' }}>
        <span>{shown.length} of {visibleAll.length} lines</span>
        <span>{errs} error{errs === 1 ? '' : 's'}</span>
      </div>
    </Plate>
  );
}
