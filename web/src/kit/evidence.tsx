/** What opens from any quotation, record or number: the newsletter page, how a record was read, and the trades behind a figure. */
import { useState } from 'react';
import { post, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, eventName, INPUTS, plural, weekday, words } from '../lib/format';
import { Go, useGo } from '../lib/period';
import type { Cite, Paged, Precision, Rec, Trade } from '../lib/types';
import { TradeTable } from './trades';
import { Basis, Empty, Fold, I, kindOf, Layer, Load, Pager, Quote } from './ui';

interface Passage { id: string; text: string; ordinal: number; issue_id: string; page_id: string; bbox: [number, number, number, number] | null; page: number; width: number | null; height: number | null; scanned: number; date: string | null; date_precision: Precision; title: string | null; filename: string; has_picture: number; around: { id: string; text: string; kind: string; ordinal: number }[] }

export const Stamp = ({ date, precision = 'day' }: { date: string | null; precision?: Precision }) => <span className="stamp" aria-label={day(date, precision, true)}>{date && precision === 'day' && <small>{weekday(date)}</small>}{day(date, precision)}</span>;

/** The quoted words, marked inside their paragraph. */
export function Marked({ text, from, to }: { text: string; from: number | null; to: number | null }) {
  if (from == null || to == null) return <>{text}</>;
  return <>{text.slice(0, from)}<mark>{text.slice(from, to)}</mark>{text.slice(to)}</>;
}

function CiteView({ cite }: { cite: Cite }) {
  const { openCite, openRecord, toast } = useApp();
  const go = useGo();
  const q = useApi<Passage>(`/passages/${cite.passage_id}`, undefined, { enabled: !!cite.passage_id });
  const copy = async () => {
    const line = `“${cite.quote}” Dan Zanger newsletter, ${day(cite.date, cite.date_precision, true)}${cite.page ? `, page ${cite.page}` : ''}.`;
    try { await navigator.clipboard.writeText(line); toast('success', 'Citation copied'); } catch { toast('error', 'The clipboard is not available', 'Select the text and copy it by hand.'); }
  };
  const address = `/archive/${cite.issue_id}?p=${cite.passage_id ?? ''}${cite.char_start != null ? `&a=${cite.char_start}&b=${cite.char_end}` : ''}`;
  return (
    <>
      <div className="cite-head"><Stamp date={cite.date} precision={cite.date_precision} /><div><strong>Page {cite.page ?? '?'}</strong>{cite.section && <span>{cite.section}</span>}{cite.scanned ? <span>Read from a scan, so single letters can be wrong.</span> : null}{cite.matched === 'close' && <span>The wording was matched closely, not letter for letter.</span>}</div></div>
      {cite.chart_id && !cite.passage_id ? <img className="cite-chart" src={`/api/charts/${cite.chart_id}.png?w=1000`} alt={`Chart printed in the issue of ${day(cite.date, cite.date_precision)}`} /> : (
        <Load q={q} lines={6}>{(p) => (
          <>
            <div className="context">
              {p.around.map((a) => <p key={a.id} className={`${a.kind}${a.id === p.id ? ' here' : ''}`}>{a.id === p.id ? <Marked text={a.text} from={cite.char_start} to={cite.char_end} /> : a.text}</p>)}
            </div>
            {!!p.has_picture && p.bbox && p.width && p.height && (
              <button type="button" className="snippet" onClick={() => { openCite(null); go(address); }} title="Open this page" style={{ aspectRatio: `${p.width} / ${Math.min(p.height, (p.bbox[3] - p.bbox[1]) + 120)}` }}>
                <img src={`/api/pages/${p.page_id}.webp?w=1100`} alt={`Page ${p.page} of the original`} style={{ top: `${(-Math.max(0, p.bbox[1] - 60) / Math.min(p.height, (p.bbox[3] - p.bbox[1]) + 120)) * 100}%` }} />
              </button>
            )}
          </>
        )}</Load>
      )}
      <div className="row end">
        <button type="button" className="btn" onClick={() => void copy()}><I name="copy" size={14} />Copy citation</button>
        <button type="button" className="btn" onClick={() => { openCite(null); openRecord(cite.record_id); }}>How it was read</button>
        <button type="button" className="btn solid" onClick={() => { openCite(null); go(address); }}>Open the issue<I name="arrow" size={14} /></button>
      </div>
    </>
  );
}

/* ───────────────────────────── a record, its history, and corrections ───────────────────────────── */
interface Full extends Rec { raw: Record<string, unknown>; pass: string; model: string | null; provider: string | null; prompt_version: string | null; created_at: string; events: (Record<string, unknown> & { record_id: string; type: string; price_text: string | null; date_text: string | null; quantity_text: string | null; executed: string; status?: string; held_reason?: string | null })[];
  trades: { id: string; symbol: string; entry_date: string | null; first_seen_on: string | null }[]; corrections: { id: string; field: string; old_value: string; new_value: string; reason: string; created_at: string; undone_at: string | null }[]; rules: { id: string; statement: string; relation: string }[] }
const PROOF: Record<string, string> = { unverified: 'Not checked by a person', quote_matched: 'Quotation found on the page', person_verified: 'Checked by you', disputed: 'Disputed' };
const PLAIN: Record<string, string> = { symbol_text: 'Symbol', company_text: 'Company', reported_state: 'State he reports', reported_outcome: 'Result he reports', return_text: 'Return, in his words', profit_text: 'Profit, in his words', fees_text: 'Fees, in his words', capital_text: 'Capital, in his words', risk_text: 'Risk, in his words', date_text: 'Date, in his words', event_date: 'Date (2005-03-13)', date_precision: 'How exact the date is', price_text: 'Price, in his words', price_kind: 'What the price is', quantity_text: 'Size, in his words', quantity_unit: 'Unit of the size', executed: 'Did it happen?', level_text: 'Levels', upside_text: 'Upside', exposure_text: 'Exposure, in his words', exposure_move: 'Change of exposure', advises_cash: 'Advises cash (0 or 1)', trigger_text: 'Condition', what: 'What was happening' };

function RecordView({ id }: { id: string }) {
  const { openCite, openRecord, toast, refresh } = useApp();
  const q = useApi<Full>(`/records/${id}`, undefined, { fresh: true });
  const fields = useApi<{ fields: Record<string, Record<string, string[]>> }>('/corrections/fields');
  const [field, setField] = useState(''), [value, setValue] = useState(''), [reason, setReason] = useState(''), [busy, setBusy] = useState(false);
  const send = async (path: string, body: unknown, done: string) => {
    setBusy(true);
    try { await post(path, body); toast('success', done, 'Everything that depends on it is being recalculated.'); setField(''); setValue(''); setReason(''); await q.refetch(); refresh(); }
    catch (e) { toast('error', 'Nothing was changed', (e as Error).message); }
    setBusy(false);
  };
  return (
    <Load q={q}>{(r) => {
      const own = { ...fields.data?.fields[r.type], headline: [], ambiguity: [] } as Record<string, string[]>;
      const now = (f: string) => { const v = (r as unknown as Record<string, unknown>)[f] ?? r.events.find((e) => e.record_id === r.id)?.[f]; return v == null || v === '' ? null : String(v); };
      return (
        <>
          <div className="record-top"><span className="kind">{kindOf(r)}</span><Basis type={r.evidence_type} /><span>{PROOF[r.verification]}</span>{r.status !== 'active' && <span>{r.status === 'held' ? `Held back: ${r.held_reason}` : cap(r.status)}</span>}</div>
          <p className="said">{r.headline}</p>
          {r.cites.map((c) => <Quote key={c.id} cite={c} size="s" />)}
          {r.events.length > 0 && r.type === 'trade_report' && <div className="mini-events">{r.events.map((e) => <button type="button" key={e.record_id} onClick={() => openRecord(e.record_id)}><b>{eventName(e.type, r.direction ?? 'long')}</b><span>{[e.price_text, e.quantity_text, e.date_text].filter(Boolean).join(', ') || 'no details'}</span>{e.status === 'held' && <i>held back</i>}<I name="pencil" size={12} /></button>)}</div>}
          <dl className="lines">
            <div><dt>Read by</dt><dd>{r.model ? `${r.model}${r.pass ? `, ${r.pass} pass` : ''}` : 'a person'}</dd></div>
            {r.confidence != null && <div><dt>Its own confidence</dt><dd>{Math.round(r.confidence * 100)}%. This is the reader's guess about itself, not proof.</dd></div>}
            {r.trades.length > 0 && <div><dt>Used in</dt><dd>{r.trades.map((t) => <Go key={t.id} to={`/trades/${t.id}`} onClick={() => openRecord(null)}>{t.symbol}, {day(t.entry_date ?? t.first_seen_on)}</Go>)}</dd></div>}
            {r.rules.length > 0 && <div><dt>Part of the rule</dt><dd>{r.rules.map((p) => <Go key={p.id} to={`/lessons/rule/${p.id}`} onClick={() => openRecord(null)}>{p.statement}</Go>)}</dd></div>}
          </dl>
          <div className="row">
            {r.cites[0] && <button type="button" className="btn" onClick={() => { openRecord(null); openCite(r.cites[0]); }}>See the page</button>}
            {r.verification !== 'person_verified' && <button type="button" className="btn" disabled={busy} onClick={() => void send('/corrections', { target_type: 'record', target_id: r.id, field: 'verification', value: 'person_verified', reason: 'Checked against the page' }, 'Marked as checked')}><I name="check" size={14} />This is right</button>}
            {r.status === 'active' && <button type="button" className="btn" disabled={busy} onClick={() => void send('/corrections', { target_type: 'record', target_id: r.id, field: 'status', value: 'rejected', reason: reason.trim() || 'Not supported by the page' }, 'Record taken out')}>Take it out</button>}
          </div>
          <Fold title="Correct a field">
            <form className="correct" onSubmit={(e) => { e.preventDefault(); void send('/corrections', { target_type: 'record', target_id: r.id, field, value: value === '' ? null : /^(advises_cash)$/.test(field) ? Number(value) : value, reason }, 'Corrected'); }}>
              <label>Field<select required value={field} onChange={(e) => { setField(e.target.value); setValue(now(e.target.value) ?? ''); }}><option value="">Choose a field</option>{Object.keys(own).filter((f) => !['status', 'verification'].includes(f)).sort().map((f) => <option key={f} value={f}>{PLAIN[f] ?? cap(words(f))}</option>)}</select></label>
              {field && <label>New value{own[field]?.length ? <select value={value} onChange={(e) => setValue(e.target.value)}>{own[field].map((v) => <option key={v} value={v}>{words(v)}</option>)}</select> : <input value={value} onChange={(e) => setValue(e.target.value)} placeholder="Leave empty if it is not documented" />}<small>Now: {now(field) ?? 'not documented'}</small></label>}
              <label>Why<input required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: the page says 45 1/8" /></label>
              <button type="submit" className="btn solid" disabled={busy || !field || !reason.trim()}>{busy ? 'Saving' : 'Save the correction'}</button>
              <small>The newsletter and the first reading stay as they are. A correction is kept apart, can be undone, and survives reading the issue again.</small>
            </form>
          </Fold>
          {r.corrections.length > 0 && <Fold title="Changes so far" count={r.corrections.length} open>{r.corrections.map((c) => <div key={c.id} className={`change${c.undone_at ? ' undone' : ''}`}><b>{PLAIN[c.field] ?? cap(words(c.field))}</b><span>{JSON.parse(c.old_value) ?? 'not documented'} {'→'} {JSON.parse(c.new_value) ?? 'not documented'}</span><small>{c.reason}, {day(c.created_at.slice(0, 10))}</small>{c.undone_at ? <i>undone</i> : <button type="button" className="btn" disabled={busy} onClick={() => void send(`/corrections/${c.id}/undo`, {}, 'Undone')}>Undo</button>}</div>)}</Fold>}
          <Fold title="As it was first read"><pre className="raw">{JSON.stringify(r.raw, null, 2)}</pre></Fold>
        </>
      );
    }}</Load>
  );
}

/* ───────────────────────────── the trades behind a number ───────────────────────────── */
function TradesOf({ ids }: { ids: string[] }) {
  const [page, setPage] = useState(1);
  const part = ids.slice((page - 1) * 12, page * 12);
  const q = useApi<Paged<Trade>>('/trades', { ids: part.join(','), limit: 12 }, { enabled: ids.length > 0 });
  if (!ids.length) return <Empty title="No trade qualifies" />;
  return <Load q={q}>{(d) => <><TradeTable items={part.map((i) => d.items.find((t) => t.id === i)).filter((t): t is Trade => !!t)} compact /><Pager total={ids.length} offset={(page - 1) * 12} limit={12} onChange={setPage} what="trade" /></>}</Load>;
}

export function Layers() {
  const { cite, openCite, record, openRecord, drill, openDrill } = useApp();
  return (
    <>
      <Layer side open={!!cite} onClose={() => openCite(null)} title="In the newsletter">{cite && <CiteView cite={cite} />}</Layer>
      <Layer side open={!!record} onClose={() => openRecord(null)} title="How this was read">{record && <RecordView key={record} id={record} />}</Layer>
      <Layer wide open={!!drill} onClose={() => openDrill(null)} title={drill?.title}>
        {drill && <div className="drill">
          {drill.definition && <p className="said">{drill.definition}</p>}
          {drill.note && <p className="soft">{drill.note}</p>}
          <h3>{plural(drill.ids.length, 'trade')} counted{drill.inputs && Object.keys(drill.inputs).length ? <small> {Object.entries(drill.inputs).map(([k, n]) => `${n} ${INPUTS[k] ?? k}`).join(', ')}</small> : null}</h3>
          <TradesOf key={drill.ids.join()} ids={drill.ids} />
          {!!drill.excluded?.length && <><h3>Left out, and why</h3>{drill.excluded.map((x) => <Fold key={x.reason} title={cap(x.reason)} count={x.n}><TradesOf ids={x.ids} /></Fold>)}</>}
        </div>}
      </Layer>
    </>
  );
}
