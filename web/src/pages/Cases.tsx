import { useRef, useState, type PointerEvent } from 'react';
import { Choice, Find, Layer, Load, NoneHere, OutcomeMark, Page, Pager, Pick, Rise, Section, Value } from '../kit/ui';
import { tradeDates } from '../kit/trades';
import { useApi } from '../lib/api';
import { day, num, plural } from '../lib/format';
import { Go, useParam, usePeriod } from '../lib/period';
import type { Paged, Precision, Trade } from '../lib/types';
import { CaseList, type CaseLine } from '../kit/written';

interface CaseRow extends Trade { labels: string[]; score: number; score_parts: Record<string, number>; answered: string[] }
const KINDS: [string, string][] = [['', 'All'], ['winners', 'Winners'], ['losers', 'Losers'], ['breakeven', 'Breakeven'], ['stopped', 'Stopped out'], ['scaled', 'Bought or sold in parts'], ['early', 'Sold early'], ['open', 'Result unknown']];

export function Cases() {
  const [tab, setTab] = useParam('tab', 'cases');
  return (
    <Page area="Cases and charts" title={tab === 'charts' ? 'Charts he printed' : tab === 'decide' ? 'Decide before he does' : 'Cases worth studying'} intro={INTRO[tab] ?? INTRO.cases}
      actions={<Choice label="Show" value={tab} onChange={setTab} options={[{ id: 'cases', name: 'Case studies' }, { id: 'decide', name: 'Decide yourself' }, { id: 'charts', name: 'His charts' }]} />}>
      {tab === 'charts' ? <Charts /> : tab === 'decide' ? <Decide /> : <List />}
    </Page>
  );
}

const INTRO: Record<string, string> = {
  cases: 'Trades with enough documentation to follow from the first look to the last sale. Good documentation decides the order, not the size of the gain.',
  decide: 'Trades that worked, trades that failed, waits in cash and mistakes he admits. You see what he knew, decide for yourself, and only then read what he did.',
  charts: 'Every chart as it stood in the newsletter, with the marks he drew. Nothing is redrawn or cleaned up.',
};

function Decide() {
  const q = useApi<{ items: CaseLine[] }>('/study/cases'), period = usePeriod();
  const inside = (c: CaseLine) => (!period.from || c.decision.slice(0, 4) >= period.from) && (!period.to || c.decision.slice(0, 4) <= period.to);
  return <Load q={q} lines={8}>{(d) => d.items.some(inside) ? <CaseList cases={d.items.filter(inside)} /> : d.items.length ? <NoneHere what="cases" hint="These cases come from other years. Widen the period at the top." /> : <NoneHere what="cases" hint="These cases are written texts. They appear once their files are in the data folder." />}</Load>;
}

function List() {
  const [kind, setKind] = useParam('kind'), [page, setPage] = useParam('page', '1');
  const q = useApi<Paged<CaseRow> & { kinds: Record<string, number>; how: string }>('/cases', { kind, limit: 24, offset: (Number(page) - 1) * 24 }, { period: true });
  return (
    <Load q={q} lines={8}>{(d) => <>
      <div className="filters"><Choice label="Kind of case" value={kind} onChange={setKind} options={KINDS.filter(([k]) => !k || d.kinds[k]).map(([id, name]) => ({ id, name, n: id ? d.kinds[id] : undefined }))} /></div>
      {!d.total ? <NoneHere what="cases" clear={kind ? () => setKind(null) : undefined} hint="A case needs a few documented steps and reasons. Trades with less are in the trade list." /> : <div className="cases">{d.items.map((c, n) => (
        <Rise key={c.id} delay={(n % 3) * 80}><Go to={`/trades/${c.id}?view=case`} className="case">
          <span className="case-top"><OutcomeMark outcome={c.outcome} /><Value m={c.return} unit="percent" /></span>
          <span className="case-name">{c.symbol}</span><span className="soft">{tradeDates(c)}</span>
          <span className="case-setup">{c.setups[0]?.name ?? 'No setup stated'}{c.market[0] ? `, in a ${c.market[0].name.toLowerCase()}` : ''}</span>
          <span className="case-labels">{c.labels.map((l) => <i key={l}>{l}</i>)}</span>
          <small title={Object.entries(c.score_parts).filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`).join(', ')}>{plural(c.answered.length, 'question')} answered by him{c.r.value != null ? `, ${num(c.r.value, 1)}R` : ''}</small>
        </Go></Rise>
      ))}</div>}
      <Pager total={d.total} offset={d.offset} limit={d.limit} what="case" onChange={(n) => { setPage(String(n)); window.scrollTo({ top: 0 }); }} />
      <p className="soft">{d.how}</p>
    </>}</Load>
  );
}

interface Print { id: string; issue_id: string; width: number; height: number; date: string | null; date_precision: Precision; page: number; caption: string | null; symbol: string | null; company_id: string | null; company: string | null }
function Charts() {
  const [symbol, setSymbol] = useParam('symbol'), [q, setQ] = useParam('q'), [page, setPage] = useParam('page', '1'), [view, setView] = useParam('view', 'wall');
  const limit = view === 'table' ? 9 : 24;
  const data = useApi<Paged<Print> & { symbols: string[]; rebuilt: number }>('/charts', { symbol, q, limit, offset: (Number(page) - 1) * limit }, { period: true });
  const [open, setOpen] = useState<Print | null>(null);
  return (
    <>
      <div className="filters"><Find value={q} onChange={setQ} placeholder="Words in the caption" /><Pick label="Stock" value={symbol || undefined} onChange={setSymbol} options={(data.data?.symbols ?? []).map((s) => ({ id: s, name: s }))} /><span style={{ marginLeft: 'auto' }}><Choice label="View" value={view} onChange={setView} options={[{ id: 'wall', name: 'Wall' }, { id: 'table', name: 'On the table' }]} /></span></div>
      <Load q={data}>{(d) => !d.total ? <NoneHere what="charts" clear={symbol || q ? () => { setSymbol(null); setQ(null); } : undefined} /> : <>
        {view === 'table' ? <Table prints={d.items} onOpen={setOpen} /> : <div className="prints wall">{d.items.map((p) => <button type="button" key={p.id} onClick={() => setOpen(p)}><img src={`/api/charts/${p.id}.png?w=480`} alt={p.caption ?? 'Chart'} loading="lazy" style={{ aspectRatio: `${p.width} / ${p.height}` }} /><small>{p.symbol && <b className="ticker">{p.symbol}</b>} {day(p.date, p.date_precision)}</small></button>)}</div>}
        <Pager total={d.total} offset={d.offset} limit={d.limit} what="chart" onChange={(n) => setPage(String(n))} />
        {d.rebuilt > 0 && <p className="soft">{plural(d.rebuilt, 'trade')} also {d.rebuilt === 1 ? 'has' : 'have'} a chart rebuilt from price history. Those are on the pages of the trades.</p>}
      </>}</Load>
      <Layer wide open={!!open} onClose={() => setOpen(null)} title={open?.caption ?? (open?.symbol || 'Chart')}>{open && <><img className="cite-chart" src={`/api/charts/${open.id}.png?w=2400`} alt={open.caption ?? 'Chart'} /><div className="row"><span className="soft">Printed on {day(open.date, open.date_precision)}, page {open.page}</span><Go to={`/archive/${open.issue_id}`} className="btn solid" onClick={() => setOpen(null)}>Open the issue</Go>{open.company_id && <Go to={`/stocks/${open.company_id}`} className="btn" onClick={() => setOpen(null)}>All about {open.symbol}</Go>}</div></>}</Layer>
    </>
  );
}

/** Prints lying on a table, to be pushed around and compared. After the Collage section. */
function Table({ prints, onOpen }: { prints: Print[]; onOpen: (p: Print) => void }) {
  const [at, setAt] = useState<Record<string, [number, number, number]>>({});
  const top = useRef(1), drag = useRef<{ id: string; x: number; y: number; from: [number, number]; moved: boolean } | null>(null);
  const home = (n: number): [number, number] => [(n % 3) * 33.3 + (n % 2 ? 2 : 0.5), 18 + Math.floor(n / 3) * 250 + (n % 3) * 22];
  const move = (e: PointerEvent, p: Print, n: number) => { const d = drag.current; if (!d || d.id !== p.id) return; const dx = e.clientX - d.x, dy = e.clientY - d.y; if (Math.abs(dx) + Math.abs(dy) > 5) d.moved = true; setAt((o) => ({ ...o, [p.id]: [d.from[0] + dx, d.from[1] + dy, o[p.id]?.[2] ?? n] })); };
  return (
    <div className="tabletop" style={{ height: Math.ceil(prints.length / 3) * 250 + 40 }}>
      {prints.map((p, n) => { const [x, y] = home(n), m = at[p.id] ?? [0, 0, 0]; return (
        <div key={p.id} className="print" tabIndex={0} role="button" aria-label={`${p.caption ?? p.symbol ?? 'Chart'}, ${day(p.date)}. Enter opens it, arrow keys move it.`} style={{ left: `${x}%`, top: y, zIndex: m[2], transform: `translate(${m[0]}px, ${m[1]}px) rotate(${((n * 37) % 7) - 3}deg)` }}
          onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); drag.current = { id: p.id, x: e.clientX, y: e.clientY, from: [m[0], m[1]], moved: false }; setAt((o) => ({ ...o, [p.id]: [m[0], m[1], ++top.current] })); }} onPointerMove={(e) => move(e, p, n)} onPointerUp={() => { if (drag.current && !drag.current.moved) onOpen(p); drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
          onKeyDown={(e) => { if (e.key === 'Enter') onOpen(p); const by = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[e.key]; if (by) { e.preventDefault(); setAt((o) => ({ ...o, [p.id]: [m[0] + by[0], m[1] + by[1], ++top.current] })); } }}>
          <img src={`/api/charts/${p.id}.png?w=480`} alt="" draggable={false} /><small>{p.symbol && <b>{p.symbol}</b>} {day(p.date, p.date_precision)}</small>
        </div>); })}
    </div>
  );
}
export { Section };
