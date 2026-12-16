import { HisCharts, type Shown } from '../kit/hischarts';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { Stamp } from '../kit/evidence';
import { Choice, Find, Fold, I, kindOf, Layer, Load, NoneHere, OutcomeMark, Page, Pager, Pick, sayOf } from '../kit/ui';
import { post, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, num, plural, words } from '../lib/format';
import { Go, useGo, useParam, useParams2 } from '../lib/period';
import type { Cite, Outcome, Paged, Precision, Rec } from '../lib/types';

interface Card { id: string; title: string | null; gist: string | null; shown: number; date: string | null; date_precision: Precision; date_conflict: number; page_count: number; word_count: number; text_method: string; status: string; flags: string[]; format: string; filename: string; first_page: string | null; charts: number; records: Record<string, number>; opening: string | null; has_picture: boolean }
const FORMATS: Record<string, string> = { pdf: 'PDF', html: 'Web page', text: 'Text', email: 'E-mail', docx: 'Word', doc: 'Word', rtf: 'RTF', image: 'Picture' };
const READ: Record<string, string> = { parsed: 'text read, not yet read for meaning', extracted: 'read for meaning', partial: 'partly read for meaning', unreadable: 'unreadable', failed: 'reading failed', extracting: 'being read' };
const FLAGS: Record<string, string> = { date_unknown: 'No date could be found', date_imprecise: 'The date is not exact', date_conflict: 'Two dates disagree', date_order_assumed: 'Day and month could be the other way round', weekday_mismatch: 'The printed weekday does not fit the date', unreadable_pages: 'Some pages are unreadable', poor_scan: 'Poor scan: check numbers against the picture', pictures_missing: 'Some pictures were only linked and are missing' };

export function Archive() {
  const [q, setQ] = useParam('q'), [order, setOrder] = useParam('order', 'desc'), [page, setPage] = useParam('page', '1'), [view, setView] = useParam('view', 'sheets');
  const { values, clear, any } = useParams2(['q', 'format', 'method', 'status', 'dated', 'symbol', 'term']);
  const [format, setFormat] = useParam('format'), [method, setMethod] = useParam('method'), [status, setStatus] = useParam('status'), [dated, setDated] = useParam('dated');
  const limit = view === 'sheets' ? 24 : 50;
  const data = useApi<Paged<Card>>('/issues', { ...values, order, limit, offset: (Number(page) - 1) * limit }, { period: true });
  return (
    <Page area="Newsletters" facts={[data.data && plural(data.data.total, 'issue')]} title="The newsletters" intro="Every issue as it was sent, with the original page beside the text and everything that was read from it.">
      <div className="filters">
        <Find value={q} onChange={setQ} placeholder="Words, or a file name" />
        <Pick label="Format" value={format} onChange={setFormat} options={Object.entries(FORMATS).filter(([k]) => k !== 'doc').map(([id, name]) => ({ id, name }))} />
        <Pick label="Text" value={method} onChange={setMethod} options={[{ id: 'native', name: 'typed' }, { id: 'ocr', name: 'from a scan' }, { id: 'mixed', name: 'both' }]} />
        <Pick label="Reading" value={status} onChange={setStatus} options={['extracted', 'partial', 'parsed', 'unreadable'].map((id) => ({ id, name: READ[id] }))} />
        <Pick label="Date" value={dated} onChange={setDated} options={[{ id: 'no', name: 'missing' }, { id: 'conflict', name: 'in doubt' }]} />
        {any && <button type="button" className="btn" onClick={clear}>Clear</button>}
        <span style={{ marginLeft: 'auto' }} className="row"><Choice label="Order" value={order} onChange={setOrder} options={[{ id: 'desc', name: 'Newest first' }, { id: 'asc', name: 'Oldest first' }]} /><Choice label="View" value={view} onChange={setView} options={[{ id: 'sheets', name: 'Sheets' }, { id: 'list', name: 'List' }]} /></span>
      </div>
      <Load q={data}>{(d) => !d.total ? <NoneHere what="issues" clear={any ? clear : undefined} /> : <>
        {view === 'sheets' ? <div className="sheets">{d.items.map((c) => <Sheet key={c.id} c={c} />)}</div> : (
          <div className="table-wrap"><table><thead><tr><th>Date</th><th>File</th><th>Format</th><th className="n">Words</th><th className="n">Trades</th><th className="n">Notes</th><th className="n">Charts</th><th>State</th></tr></thead><tbody>{d.items.map((c) => <tr key={c.id}><td><Go to={`/archive/${c.id}`}>{day(c.date, c.date_precision)}</Go></td><td>{c.filename}</td><td>{FORMATS[c.format] ?? c.format}{c.text_method === 'ocr' && ', scan'}</td><td className="n">{num(c.word_count)}</td><td className="n">{num(c.records.trade_report ?? 0)}</td><td className="n">{num((c.records.note ?? 0) + (c.records.market_note ?? 0) + (c.records.mention ?? 0))}</td><td className="n">{num(c.charts)}</td><td>{READ[c.status]}</td></tr>)}</tbody></table></div>
        )}
        <Pager total={d.total} offset={d.offset} limit={d.limit} what="issue" onChange={(n) => { setPage(String(n)); window.scrollTo({ top: 0 }); }} />
      </>}</Load>
    </Page>
  );
}

/** A sheet that turns to its catalogue card, after the Herbarium section. */
function Sheet({ c }: { c: Card }) {
  const r = c.records, facts: [string, number][] = [['reports on trades', r.trade_report ?? 0], ['market notes', r.market_note ?? 0], ['lessons and rules', r.note ?? 0], ['stock mentions', r.mention ?? 0], ['charts', c.charts || c.shown]];
  return (
    <Go to={`/archive/${c.id}`} className="sheet" aria-label={`Issue of ${day(c.date, c.date_precision, true)}. ${facts.filter(([, n]) => n).map(([k, n]) => `${n} ${k}`).join(', ') || READ[c.status]}`}>
      <span className="sheet-turn" aria-hidden>
        <span className="sheet-front">{c.has_picture && c.first_page ? <img src={`/api/pages/${c.first_page}.webp?w=320`} alt="" loading="lazy" /> : <span className="typed">{c.opening ?? (c.status === 'unreadable' ? 'The saved page is empty.' : 'No text could be read.')}</span>}</span>
        <span className="sheet-back"><b>{FORMATS[c.format] ?? c.format}{c.text_method === 'ocr' ? ', read from a scan' : ''}</b>{facts.map(([k, n]) => <span key={k}><i>{n || '–'}</i>{k}</span>)}{c.flags[0] && <em>{FLAGS[c.flags[0]] ?? words(c.flags[0])}</em>}</span>
      </span>
      <span className="sheet-date">{day(c.date, c.date_precision)}</span>
      {c.gist && <span className="sheet-gist" title="A one-line summary by the AI, not his words">{c.gist}</span>}
    </Go>
  );
}

/* ───────────────────────────── reader ───────────────────────────── */
interface Passage { id: string; ordinal: number; kind: string; text: string; bbox: [number, number, number, number] | null; boilerplate: number; routine: number }
interface Chart { id: string; page_id: string; ordinal: number; width: number; height: number; caption: string | null; symbol: string | null; company_id: string | null }
interface PageData { id: string; file_id: string; number: number; width: number | null; height: number | null; text_method: string; ocr_confidence: number | null; status: string; note: string | null; passages: Passage[]; has_picture: boolean; charts: Chart[]; shown: Shown[] }
interface Issue { id: string; title: string | null; date: string | null; date_precision: Precision; date_basis: string | null; date_text: string | null; filename: string; format: string; file_id: string; page_count: number; word_count: number; text_method: string; status: string; flags: string[]; date_evidence: { notes?: string[] }; pages: PageData[]; records: Rec[]; has_picture: boolean;
  trades: { id: string; symbol: string; direction: string; outcome: Outcome; report_id: string }[]; previous: { id: string; date: string } | null; next: { id: string; date: string } | null; copies: { id: string; filename: string }[]; edition_group: string; files: { id: string; filename: string }[]; overlaps: { other: string; date: string | null; filename: string; similarity: number; decision: string }[]; review: { id: string; message: string }[]; held: { id: string; headline: string; held_reason: string }[]; reading: { pass: string; status: string; error: string | null }[] }
interface Spot { p: string; a: number | null; b: number | null }

const SHELVES: [string, string, (r: Rec) => boolean][] = [['trades', 'Trades he reports', (r) => r.type === 'trade_report' && ['executed', 'retrospective'].includes(r.classification!)], ['ideas', 'Ideas, not trades', (r) => r.type === 'trade_report' && !['executed', 'retrospective'].includes(r.classification!)], ['market', 'The market', (r) => r.type === 'market_note'], ['stocks', 'Stocks and sectors', (r) => r.type === 'mention' || r.domain === 'sector'],
  ['cash', 'Cash and survival', (r) => r.domain === 'cash'], ['mind', 'Psychology', (r) => r.domain === 'psychology'], ['method', 'Method and decisions', (r) => r.domain === 'methodology' || r.domain === 'decision'], ['lesson', 'Lessons', (r) => r.domain === 'lesson'], ['rest', 'Everything else', (r) => r.domain === 'aggregate_claim' || r.domain === 'other']];

export function Reader() {
  const { id } = useParams();
  const [search, setSearch] = useSearchParams();
  const go = useGo();
  const q = useApi<Issue>(`/issues/${id}`);
  const [view, setView] = useParam('view', 'both');
  const [leaf, setLeaf] = useState(1), [turn, setTurn] = useState<'next' | 'back' | null>(null);
  const [zoom, setZoom] = useState<Chart | null>(null);
  const d = q.data;
  const spot: Spot | null = useMemo(() => { const p = search.get('p'); return p ? { p, a: search.has('a') ? Number(search.get('a')) : null, b: search.has('b') ? Number(search.get('b')) : null } : null; }, [search]);
  const focus = (c: Cite | undefined) => { if (!c?.passage_id) return; setSearch((old) => { const n = new URLSearchParams(old); n.set('p', c.passage_id!); if (c.char_start != null) { n.set('a', String(c.char_start)); n.set('b', String(c.char_end)); } else { n.delete('a'); n.delete('b'); } return n; }, { replace: true }); };
  useEffect(() => { setLeaf(1); }, [id]);
  useEffect(() => {
    if (!d || !spot) return;
    const page = d.pages.find((p) => p.passages.some((x) => x.id === spot.p));
    if (page) setLeaf(page.number);
    document.getElementById(`p-${spot.p}`)?.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }, [d, spot]);
  const flip = (to: number) => { if (!d || to < 1 || to > d.pages.length || to === leaf) return; setTurn(to > leaf ? 'next' : 'back'); setLeaf(to); };
  useEffect(() => {
    const key = (e: globalThis.KeyboardEvent) => { if ((e.target as HTMLElement).closest('input, select, textarea, dialog, [role=slider]') || e.metaKey || e.ctrlKey) return; if (e.key === 'ArrowRight') flip(leaf + 1); if (e.key === 'ArrowLeft') flip(leaf - 1); if (e.key === 'j' && d?.next) go(`/archive/${d.next.id}`); if (e.key === 'k' && d?.previous) go(`/archive/${d.previous.id}`); };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  });
  return (
    <Load q={q} lines={12}>{(x) => {
      const page = x.pages.find((p) => p.number === leaf) ?? x.pages[0], here = page?.passages.find((p) => p.id === spot?.p);
      const picture = x.has_picture && view !== 'text', text = view !== 'picture' || !x.has_picture;
      return (
        <Page area="Newsletters" back={{ to: '/archive', label: 'Newsletters' }} facts={[x.files.length > 1 ? `${x.files[0].filename} to ${x.files[x.files.length - 1].filename}` : x.filename, `${FORMATS[x.format] ?? x.format}${x.text_method === 'ocr' ? ', scanned' : ''}`, plural(x.page_count, 'page'), READ[x.status]]} title={x.date ? day(x.date, x.date_precision, true) : 'Undated issue'}
          actions={<><button type="button" className="btn" disabled={!x.previous} onClick={() => x.previous && go(`/archive/${x.previous.id}`)} title={x.previous ? day(x.previous.date) : undefined}><I name="back" size={14} />Earlier</button><button type="button" className="btn" disabled={!x.next} onClick={() => x.next && go(`/archive/${x.next.id}`)} title={x.next ? day(x.next.date) : undefined}>Later<I name="arrow" size={14} /></button><a className="btn" href={`/api/files/${page?.file_id ?? x.file_id}`} target="_blank" rel="noreferrer">{x.format === 'pdf' || x.format === 'image' ? 'Open the original' : 'Download the original'}</a></>}>
          {(x.flags.length > 0 || x.review.length > 0 || x.copies.length > 0 || x.overlaps.some((o) => o.decision === 'pending' && o.similarity >= 0.5)) && <div className="notice"><b aria-hidden>!</b><div>{x.flags.map((f) => <p key={f}>{FLAGS[f] ?? cap(words(f))}.{f.startsWith('date') || f.startsWith('weekday') ? ` ${(x.date_evidence.notes ?? []).map((n) => `${cap(n)}.`).join(' ')}` : ''}</p>)}{x.copies.length > 0 && <p>The same issue was also supplied as {x.copies.map((c, i) => <span key={c.id}>{i > 0 && ', '}<Go to={`/archive/${c.id}`}>{c.filename}</Go></span>)}. It counts once{x.edition_group !== x.id && ', and what was read from it is shown there'}.</p>}{x.overlaps.filter((o) => o.decision === 'pending' && o.similarity >= 0.5).slice(0, 3).map((o) => <p key={o.other}>Shares {Math.round(o.similarity * 100)}% of its text with <Go to={`/archive/${o.other}`}>{o.filename}</Go>.</p>)}{x.review.length > 0 && <p><Go to="/quality#review">{plural(x.review.length, 'open question')} about this issue</Go></p>}</div></div>}
          {x.has_picture && <div className="filters"><Choice label="View" value={view} onChange={setView} options={[{ id: 'both', name: 'Picture and text' }, { id: 'picture', name: 'Picture' }, { id: 'text', name: 'Text' }]} /></div>}
          <div className={`reader${picture ? ' with-picture' : ''}${text ? ' with-text' : ''}`}>
            {picture && page && (
              <div className="leaf">
                <div className={`leaf-page${turn ? ` turn-${turn}` : ''}`} key={`${x.id}${page.number}`} style={{ aspectRatio: page.width && page.height ? `${page.width} / ${page.height}` : undefined }} onAnimationEnd={() => setTurn(null)}>
                  <img src={`/api/pages/${page.id}.webp?w=1100`} alt={`Page ${page.number} of the original`} />
                  {here?.bbox && page.width && page.height && <i className="spotlight" style={{ left: `${(here.bbox[0] / page.width) * 100}%`, top: `${(here.bbox[1] / page.height) * 100}%`, width: `${((here.bbox[2] - here.bbox[0]) / page.width) * 100}%`, height: `${((here.bbox[3] - here.bbox[1]) / page.height) * 100}%` }} />}
                </div>
                {x.pages.length > 1 && <div className="leaf-nav"><button type="button" className="icon" disabled={leaf <= 1} onClick={() => flip(leaf - 1)} aria-label="Previous page"><I name="back" /></button><span>Page {leaf} of {x.pages.length}</span><button type="button" className="icon" disabled={leaf >= x.pages.length} onClick={() => flip(leaf + 1)} aria-label="Next page"><I name="arrow" /></button></div>}
              </div>
            )}
            {text && <div className="letter">{x.pages.map((p) => <PageText key={p.id} p={p} many={x.pages.length > 1} spot={spot} records={x.records} onPick={focus} onChart={setZoom} onSeen={() => setLeaf(p.number)} />)}</div>}
            <Found x={x} spot={spot} onPick={focus} />
          </div>
          <Layer wide open={!!zoom} onClose={() => setZoom(null)} title={zoom?.caption ?? 'Chart'}>{zoom && <><img src={`/api/charts/${zoom.id}.png?w=2400`} alt={zoom.caption ?? 'Chart from this issue'} className="cite-chart" /><p className="soft">Exactly as printed on {day(x.date, x.date_precision)}. {zoom.company_id && <Go to={`/stocks/${zoom.company_id}`} onClick={() => setZoom(null)}>Everything about {zoom.symbol}</Go>}</p></>}</Layer>
        </Page>
      );
    }}</Load>
  );
}

function PageText({ p, many, spot, records, onPick, onChart, onSeen }: { p: PageData; many: boolean; spot: Spot | null; records: Rec[]; onPick: (c: Cite) => void; onChart: (c: Chart) => void; onSeen: () => void }) {
  const ref = useRef<HTMLElement>(null);
  const used = useMemo(() => { const out = new Map<string, { r: Rec; c: Cite }[]>(); for (const r of records) for (const c of r.cites) if (c.passage_id) out.set(c.passage_id, [...(out.get(c.passage_id) ?? []), { r, c }]); return out; }, [records]);
  useEffect(() => { if (!many || !ref.current) return; const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) onSeen(); }, { rootMargin: '-45% 0px -45%' }); seen.observe(ref.current); return () => seen.disconnect(); });
  const shown = p.passages.filter((x) => x.kind !== 'chart_label');
  return (
    <section ref={ref} className="letter-page" aria-label={`Page ${p.number}`}>
      {many && <p className="letter-no">Page {p.number}</p>}
      {p.status !== 'ok' && <p className="doubt">{p.status === 'blank' && !p.note ? 'This page is blank.' : p.note ? `${cap(p.note)}.` : cap(words(p.status))}</p>}
      {shown.map((x) => {
        const here = spot?.p === x.id, marks = used.get(x.id) ?? [], a = here && spot!.a != null ? spot!.a : null, b = here ? spot!.b : null;
        const body = a != null && b != null ? <>{x.text.slice(0, a)}<mark>{x.text.slice(a, b)}</mark>{x.text.slice(b)}</> : here ? <mark>{x.text}</mark> : x.text;
        const inner = x.kind === 'table' ? <table><tbody>{x.text.split('\n').map((row, i) => <tr key={i}>{row.split(' | ').map((cell, n) => <td key={n}>{cell}</td>)}</tr>)}</tbody></table> : x.kind === 'heading' ? <h3>{body}</h3> : <p>{body}</p>;
        return (
          <div key={x.id} id={`p-${x.id}`} className={`passage ${x.kind}${x.boilerplate ? ' house' : ''}${here ? ' here' : ''}${marks.length ? ' used' : ''}`} title={x.boilerplate ? 'Printed in many issues' : undefined}>
            {inner}
            {p.shown.some((c) => c.passage_id === x.id) && <HisCharts offer={p.shown[0].passage_id === x.id} charts={p.shown.filter((c) => c.passage_id === x.id)} />}
            {marks.length > 0 && <button type="button" className="margin" onClick={() => onPick(marks[0].c)} aria-label={`${plural(marks.length, 'entry', 'entries')} read from this passage: ${[...new Set(marks.map((m) => kindOf(m.r)))].join(', ')}`}>{[...new Set(marks.map((m) => kindOf(m.r)))].slice(0, 3).map((k) => <span key={k}>{k}</span>)}</button>}
          </div>
        );
      })}
      {p.charts.map((c) => <figure key={c.id} className="printed"><button type="button" onClick={() => onChart(c)}><img src={`/api/charts/${c.id}.png?w=1000`} alt={c.caption ?? 'Chart from this page'} loading="lazy" /></button>{c.caption && <figcaption>{c.caption}</figcaption>}</figure>)}
      {p.shown.some((c) => !c.passage_id) && <HisCharts charts={p.shown.filter((c) => !c.passage_id)} />}
      {!shown.length && !p.charts.length && p.status === 'ok' && <p className="soft">No text on this page.</p>}
    </section>
  );
}

function Found({ x, spot, onPick }: { x: Issue; spot: Spot | null; onPick: (c: Cite | undefined) => void }) {
  const { openRecord } = useApp();
  return (
    <aside className="found" aria-label="What was read from this issue">
      <h2>In this issue</h2>
      {x.trades.length > 0 && <div className="found-trades">{[...new Map(x.trades.map((t) => [t.id, t])).values()].map((t) => <Go key={t.id} to={`/trades/${t.id}`}><span className="ticker">{t.symbol}</span><OutcomeMark outcome={t.outcome} /><I name="arrow" size={13} /></Go>)}</div>}
      {SHELVES.map(([key, name, test]) => { const rows = x.records.filter(test); return rows.length > 0 && <Fold key={key} title={name} count={rows.length} open={rows.length <= 4 || rows.some((r) => r.cites.some((c) => c.passage_id === spot?.p))}>{rows.map((r) => <div key={r.id} className={`found-row${r.cites.some((c) => c.passage_id === spot?.p && (spot?.a == null || c.char_start === spot.a)) ? ' on' : ''}`}><button type="button" onClick={() => onPick(r.cites[0])}><b>{kindOf(r)}{r.symbol_text ? `, ${r.symbol_text}` : ''}</b><span>{r.type === 'trade_report' ? r.headline : sayOf(r)}</span></button><button type="button" className="icon" onClick={() => openRecord(r.id)} aria-label="How this was read, and corrections"><I name="pencil" size={12} /></button></div>)}</Fold>; })}
      {!x.records.length && <p className="soft">{x.status === 'parsed' ? 'This issue has not been read for meaning yet. The text can be searched all the same.' : 'Nothing was found to record here.'}</p>}
      {x.held.length > 0 && <Fold title="Held back" count={x.held.length}><p className="soft">These were read but could not be proven, so they count nowhere.</p>{x.held.map((h) => <div key={h.id} className="found-row"><button type="button" onClick={() => openRecord(h.id)}><b>{h.headline}</b><span>{cap(h.held_reason)}.</span></button></div>)}</Fold>}
      <LeaveOut x={x} />
    </aside>
  );
}

/** An invoice or a letter by somebody else ended up in the folder. */
function LeaveOut({ x }: { x: Issue }) {
  const { toast, refresh } = useApp(), go = useGo();
  const [busy, setBusy] = useState(false);
  const leave = async () => { setBusy(true); try { await post(`/issues/${x.id}/leave-out`); toast('success', 'Left out', 'It counts nowhere now. You can take it back under Coverage and quality.'); go('/archive'); window.setTimeout(refresh, 80); } catch (e) { setBusy(false); toast('error', 'Nothing was changed', (e as Error).message); } };
  return <p className="small" style={{ marginTop: 22 }}><button type="button" className="linkish" disabled={busy} onClick={() => void leave()}>This is not one of his newsletters, leave it out</button></p>;
}
