import { useState, useEffect, useRef, type CSSProperties, type ReactNode } from 'react';
import { KIT, mix, ink, Plate, NUM, LABEL, Icon, Head, Track, useTween } from './kit';

/**
 * Upload Queue: a real drop zone (drag files in or browse) feeding a queue
 * with per-file progress, cancel, retry and an overall total. Uploads are
 * simulated until you wire them to your backend.
 */

export type UploadStatus = 'uploading' | 'done' | 'failed' | 'canceled';

export interface UploadItem {
  /** Unique id. */
  id: string | number;
  /** File name, e.g. 'hero@2x.png'. */
  name: string;
  /** Size in bytes. */
  size: number;
  /** Progress from 0 to 100. */
  progress: number;
  /** Current state. */
  status: UploadStatus;
  /** Reason shown for a failed upload. */
  error?: string;
}

export interface UploadQueueProps {
  theme?: 'dark' | 'light';
  /** Any CSS colour. Recolours the glow, bars and drop zone. */
  accent?: string;
  /** Title of the widget. */
  title?: string;
  /** File types the picker offers, e.g. 'image/*,.pdf'. */
  accept?: string;
  /** Line under the drop zone. */
  hint?: string;
  /** Largest file in bytes; bigger files fail straight away. */
  maxSize?: number;
  /** Files in the queue. Omit to show samples. */
  items?: UploadItem[];
  /** Fake progress for new and retried files. Turn off and update `items` yourself for real uploads. */
  simulate?: boolean;
  /** Called with the real File objects the user drops or picks. */
  onFiles?: (files: File[]) => void;
  /** Called when the user cancels an upload. */
  onCancel?: (item: UploadItem) => void;
  /** Called when the user retries a failed upload. */
  onRetry?: (item: UploadItem) => void;
  /** Called when the user removes a finished or canceled row. */
  onRemove?: (item: UploadItem) => void;
  className?: string;
}

const SAMPLE: UploadItem[] = [
  { id: 's1', name: 'hero-render@2x.png', size: 8.9e6, progress: 46, status: 'uploading' },
  { id: 's2', name: 'brand-guidelines.pdf', size: 4.2e6, progress: 100, status: 'done' },
  { id: 's3', name: 'onboarding-flow.fig', size: 22.4e6, progress: 71, status: 'failed', error: 'Connection lost' },
];
const ICONS = { cloud: 'M247.93,124.52C246.11,77.54,207.07,40,160.06,40A88.1,88.1,0,0,0,81.29,88.67h0A87.48,87.48,0,0,0,72,127.73,8.18,8.18,0,0,1,64.57,136,8,8,0,0,1,56,128a103.66,103.66,0,0,1,5.34-32.92,4,4,0,0,0-4.75-5.18A64.09,64.09,0,0,0,8,152c0,35.19,29.75,64,65,64H160A88.09,88.09,0,0,0,247.93,124.52Zm-50.27,9.14a8,8,0,0,1-11.32,0L168,115.31V176a8,8,0,0,1-16,0V115.31l-18.34,18.35a8,8,0,0,1-11.32-11.32l32-32a8,8,0,0,1,11.32,0l32,32A8,8,0,0,1,197.66,133.66Z' /* cloud-arrow-up · fill */, upload: 'M224,144v64a8,8,0,0,1-8,8H40a8,8,0,0,1-8-8V144a8,8,0,0,1,16,0v56H208V144a8,8,0,0,1,16,0ZM88,80h32v64a8,8,0,0,0,16,0V80h32a8,8,0,0,0,5.66-13.66l-40-40a8,8,0,0,0-11.32,0l-40,40A8,8,0,0,0,88,80Z' /* upload-simple · fill */, x: 'M208.49,191.51a12,12,0,0,1-17,17L128,145,64.49,208.49a12,12,0,0,1-17-17L111,128,47.51,64.49a12,12,0,0,1,17-17L128,111l63.51-63.52a12,12,0,0,1,17,17L145,128Z' /* x · bold */, retry: 'M244,56v48a12,12,0,0,1-12,12H184a12,12,0,1,1,0-24H201.1l-19-17.38c-.13-.12-.26-.24-.38-.37A76,76,0,1,0,127,204h1a75.53,75.53,0,0,0,52.15-20.72,12,12,0,0,1,16.49,17.45A99.45,99.45,0,0,1,128,228h-1.37A100,100,0,1,1,198.51,57.06L220,76.72V56a12,12,0,0,1,24,0Z' /* arrow-clockwise · bold */, check: 'M128,24A104,104,0,1,0,232,128,104.11,104.11,0,0,0,128,24Zm45.66,85.66-56,56a8,8,0,0,1-11.32,0l-24-24a8,8,0,0,1,11.32-11.32L112,148.69l50.34-50.35a8,8,0,0,1,11.32,11.32Z' /* check-circle · fill */ };
const fmtSize = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);
const ext = (n: string) => (n.includes('.') ? n.split('.').pop()! : 'file').slice(0, 4).toUpperCase();

export default function UploadQueue({
  theme = 'dark',
  accent = '#2cc4ea',
  title = 'Upload assets',
  accept,
  hint = 'PNG, PDF, FIG or MP4 up to 50 MB',
  maxSize = 50e6,
  items = SAMPLE,
  simulate = true,
  onFiles,
  onCancel,
  onRetry,
  onRemove,
  className,
}: UploadQueueProps) {
  const k = KIT[theme];
  const [list, setList] = useState(items);
  const key = JSON.stringify(items);
  const [prevKey, setPrevKey] = useState(key);
  if (prevKey !== key) {
    setPrevKey(key);
    setList(items);
  }
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const seq = useRef(0);
  const uploadingCount = list.filter((i) => i.status === 'uploading').length;

  useEffect(() => {
    if (!simulate || !uploadingCount) return;
    const id = window.setInterval(() => {
      setList((l) => l.map((i) => {
        if (i.status !== 'uploading') return i;
        const step = Math.max(1.2, 9 - i.size / 4e6) * (0.6 + ((i.progress * 7) % 10) / 12);
        const p = Math.min(100, i.progress + step);
        return { ...i, progress: p, status: p >= 100 ? 'done' : 'uploading' };
      }));
    }, 220);
    return () => window.clearInterval(id);
  }, [simulate, uploadingCount]);

  const add = (files: File[]) => {
    if (!files.length) return;
    onFiles?.(files);
    if (!simulate) return;
    setList((l) => [
      ...files.map((f): UploadItem => {
        seq.current += 1;
        const big = f.size > maxSize;
        return { id: `u${seq.current}`, name: f.name, size: f.size, progress: 0, status: big ? 'failed' : 'uploading', error: big ? 'Too large' : undefined };
      }),
      ...l,
    ].slice(0, 6));
  };
  const patch = (id: UploadItem['id'], p: Partial<UploadItem>) => setList((l) => l.map((i) => (i.id === id ? { ...i, ...p } : i)));
  const live = list.filter((i) => i.status !== 'canceled');
  const totalBytes = live.reduce((a, i) => a + i.size, 0);
  const overall = totalBytes ? live.reduce((a, i) => a + i.size * (Math.min(100, i.progress) / 100), 0) / totalBytes : 0;
  const shown = useTween(overall * 100, 400);
  const done = list.filter((i) => i.status === 'done').length;
  const failed = list.filter((i) => i.status === 'failed').length;
  const iconBtn = (color: string): CSSProperties => ({ display: 'grid', placeItems: 'center', width: 30, height: 30, flex: 'none', border: 0, borderRadius: 999, cursor: 'pointer', color, backgroundColor: k.well, boxShadow: `inset 0 0 0 1px ${k.hair}` });

  return (
    <Plate theme={theme} hue={accent} glow={over ? 0.5 : uploadingCount ? 0.3 : 0.16} maxWidth={600} className={className} style={{ containerType: 'inline-size' }}>
      <style>{`@keyframes ow-uq-in{from{opacity:0;transform:translateY(-6px)}}
.ow-uq-btn:focus-visible,.ow-uq-drop:focus-visible{outline:2px solid ${mix(accent, 70)};outline-offset:2px}
@container (max-width: 340px){.ow-uq-ok{display:none!important}.ow-uq-ext{display:none!important}}`}</style>
      <Head theme={theme} hue={accent} icon={ICONS.cloud} title={title} right={list.length > 0 && <span style={{ ...LABEL, whiteSpace: 'nowrap' }}>{uploadingCount ? `${uploadingCount} uploading` : `${done} uploaded`}</span>} />

      {list.length > 0 && <><div style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginTop: 20, flexWrap: 'wrap' }}>
        <span style={{ ...NUM, fontSize: 52 }}>{Math.round(shown)}%</span>
        <span style={{ fontSize: 15, fontWeight: 500, color: k.fg2 }}>of {fmtSize(totalBytes)}{failed ? <> · <span style={{ color: k.down }}>{failed} failed</span></> : ''}</span>
      </div>
      <div style={{ marginTop: 14 }}><Track theme={theme} hue={accent} value={overall} height={8} /></div></>}

      <div
        className="ow-uq-drop"
        role="button"
        tabIndex={0}
        aria-label={`Upload files. ${hint}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); add([...e.dataTransfer.files]); }}
        onClick={() => input.current?.click()}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.current?.click(); } }}
        style={{
          marginTop: 18, padding: '20px 16px', borderRadius: 20, textAlign: 'center', cursor: 'pointer', outline: 'none',
          backgroundColor: over ? mix(accent, theme === 'dark' ? 12 : 10) : k.well,
          boxShadow: `inset 0 0 0 1.5px ${over ? accent : k.tick}`, transform: over ? 'scale(1.01)' : 'none', transition: 'background-color .2s, box-shadow .2s, transform .2s',
        }}
      >
        <input ref={input} type="file" multiple accept={accept} hidden onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = ''; }} />
        <span style={{ display: 'inline-grid', placeItems: 'center', width: 40, height: 40, borderRadius: 999, color: ink(accent, theme), backgroundColor: mix(accent, theme === 'dark' ? 16 : 13), transform: over ? 'translateY(-3px)' : 'none', transition: 'transform .2s' }}>
          <Icon d={ICONS.upload} size={19} />
        </span>
        <div style={{ fontSize: 14, marginTop: 10 }}>{over ? 'Release to upload' : <>Drop files here or <span style={{ color: ink(accent, theme), fontWeight: 600 }}>browse</span></>}</div>
        <div style={{ fontSize: 12, color: k.fg3, marginTop: 3 }}>{hint}</div>
      </div>

      <div role="list" aria-label="Upload queue" style={{ display: 'grid', gap: 12, marginTop: 16 }}>
        {list.map((i) => {
          const bad = i.status === 'failed';
          const off = i.status === 'canceled';
          return (
            <div key={i.id} role="listitem" style={{ display: 'flex', alignItems: 'center', gap: 12, opacity: off ? 0.45 : 1, animation: 'ow-uq-in .3s ease both' }}>
              <span className="ow-uq-ext" style={{ display: 'grid', placeItems: 'end center', width: 36, height: 40, paddingBottom: 6, boxSizing: 'border-box', flex: 'none', borderRadius: 8, fontSize: 9.5, fontWeight: 700, letterSpacing: '0.04em', color: bad ? k.down : ink(accent, theme), backgroundColor: k.well, boxShadow: `inset 0 0 0 1px ${k.hair}`, clipPath: 'polygon(0 0, 68% 0, 100% 24%, 100% 100%, 0 100%)' }}>{ext(i.name)}</span>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, fontSize: 13 }}>
                  <span style={{ minWidth: 0, fontWeight: 500, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{i.name}</span>
                  <span style={{ marginLeft: 'auto', flex: 'none', fontSize: 12, fontVariantNumeric: 'tabular-nums', color: bad ? k.down : k.fg3 }}>
                    {i.status === 'uploading' ? `${Math.floor(i.progress)}% · ${fmtSize(i.size)}` : i.status === 'done' ? fmtSize(i.size) : bad ? i.error ?? 'Upload failed' : 'Canceled'}
                  </span>
                </div>
                <div style={{ marginTop: 8 }}><Track theme={theme} hue={bad ? k.down : accent} value={Math.min(100, i.progress) / 100} height={5} /></div>
              </div>
              {i.status === 'done' && <span className="ow-uq-ok" style={{ display: 'flex', color: k.up }} aria-label="Uploaded"><Icon d={ICONS.check} size={18} /></span>}
              {i.status === 'uploading' && <button type="button" className="ow-uq-btn" aria-label={`Cancel ${i.name}`} onClick={() => { patch(i.id, { status: 'canceled' }); onCancel?.(i); }} style={iconBtn(k.fg2)}><Icon d={ICONS.x} size={11} /></button>}
              {bad && <button type="button" className="ow-uq-btn" aria-label={`Retry ${i.name}`} onClick={() => { if (i.size <= maxSize && simulate) patch(i.id, { status: 'uploading', progress: 0, error: undefined }); onRetry?.(i); }} style={iconBtn(k.down)}><Icon d={ICONS.retry} size={13} /></button>}
              {i.status !== 'uploading' && <button type="button" className="ow-uq-btn" aria-label={`Remove ${i.name}`} onClick={() => { setList((l) => l.filter((x) => x.id !== i.id)); onRemove?.(i); }} style={iconBtn(k.fg3)}><Icon d={ICONS.x} size={11} /></button>}
            </div>
          );
        })}
      </div>
    </Plate>
  );
}
