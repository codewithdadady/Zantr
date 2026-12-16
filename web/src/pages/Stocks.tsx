import { Areas } from '../kit/areas';
import { HisCharts, type Shown } from '../kit/hischarts';
import { useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import { TradeLine } from '../kit/trades';
import { Choice, Empty, Find, Fold, Load, NoneHere, OutcomeMark, Page, Pager, Pick, RecordCard, Section, Switch, TopicTag } from '../kit/ui';
import { post, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { day, num, pct, plural, topicPath } from '../lib/format';
import { Go, useGo, useParam } from '../lib/period';
import { useTheme } from '../lib/theme';
import type { Group, Paged, Rec, Topic, Trade } from '../lib/types';
import Leaderboard from '../notion/Leaderboard';

interface Row { id: string; symbol: string; name: string | null; identity: string; shown: number; issues: number; mentions: number; ideas: number; trades: number; wins: number; losses: number; unknown: number; best: number | null; first: string | null; last: string | null; sectors: { id: string; name: string }[]; charts: number }
export interface InText { symbol: string; issues: number; first: string | null; last: string | null }
interface Sector extends Topic { ideas: number; leadership: number; upside: number; stocks: { id: string; symbol: string; n: number }[]; result?: Group }

export function Stocks() {
  const [tab, setTab] = useParam('tab', 'stocks');
  return (
    <Page area="Stocks and sectors" title={tab === 'sectors' ? 'Sectors, themes and leaders' : 'The stocks he followed'} intro={tab === 'sectors' ? 'Which groups he saw leading, which ones he traded, and what came of it. Talking about a group is not trading it, so the two are counted apart.' : 'How often he named a stock, how often it was only an idea and how often he traded it are three different things, and stay in three columns.'} actions={<Choice label="Show" value={tab} onChange={setTab} options={[{ id: 'stocks', name: 'Stocks' }, { id: 'sectors', name: 'Sectors and themes' }]} />}>
      {tab === 'sectors' ? <Sectors /> : <List />}
    </Page>
  );
}

function List() {
  const [q, setQ] = useParam('q'), [sector, setSector] = useParam('sector'), [traded, setTraded] = useParam('traded'), [sort, setSort] = useParam('sort', 'shown'), [page, setPage] = useParam('page', '1');
  const data = useApi<Paged<Row> & { in_text: InText[] }>('/stocks', { q, sector, traded: traded === '1', sort, limit: 40, offset: (Number(page) - 1) * 40 }, { period: true });
  const all = useApi<Paged<Row>>('/stocks', { sort: 'shown', limit: 60 }, { period: true }), sectors = useApi<{ items: Sector[] }>('/sectors', undefined, { period: true });
  const theme = useTheme(), go = useGo();
  const players = useMemo(() => (all.data?.items ?? []).filter((r) => r.symbol).map((r) => ({ id: r.id, name: r.symbol, scores: [r.shown, r.issues, r.trades] as [number, number, number] })), [all.data]);
  return (
    <>
      <div className="cols board">
        <div>
          <div className="filters"><Find value={q} onChange={setQ} placeholder="Symbol or name" /><Pick label="Sector" value={sector || undefined} onChange={setSector} options={(sectors.data?.items ?? []).filter((s) => s.kind === 'sector' && s.stocks.length).map((s) => ({ id: s.id, name: s.name }))} /><Switch label="Only traded ones" on={traded === '1'} onChange={(v) => setTraded(v ? '1' : null)} /><Pick label="Sort by" value={sort} all={null} onChange={setSort} options={[{ id: 'shown', name: 'charts shown' }, { id: 'mentions', name: 'issues' }, { id: 'trades', name: 'trades' }, { id: 'best', name: 'best result' }, { id: 'first', name: 'first named' }, { id: 'last', name: 'last named' }, { id: 'symbol', name: 'symbol' }]} /></div>
          <Load q={data} lines={10}>{(d) => !d.total ? <><NoneHere what="his stocks" clear={q || sector || traded ? () => { setQ(null); setSector(null); setTraded(null); } : undefined} />{d.in_text.length > 0 && <InTextList rows={d.in_text} />}</> : <>
            <div className="table-wrap"><table className="trades"><thead><tr><th>Stock</th><th>Sector</th><th className="n" title="Letters in which he printed its chart">Charts</th><th className="n" title="Letters in which he writes about it">Issues</th><th className="n">Ideas</th><th className="n">Trades</th><th>Results</th><th className="n">Best</th><th>Named</th></tr></thead><tbody>{d.items.map((r) => <tr key={r.id} onClick={(e) => { if (!(e.target as HTMLElement).closest('a')) go(`/stocks/${r.id}`); }}><td><Go to={`/stocks/${r.id}`} className="ticker">{r.symbol || r.name}</Go>{r.symbol && r.name && <small className="block">{r.name}</small>}</td><td className="wide">{r.sectors[0]?.name ?? <span className="value none">not stated</span>}</td><td className="n">{r.shown || ''}</td><td className="n">{r.issues || ''}</td><td className="n">{r.ideas || ''}</td><td className="n">{r.trades || ''}</td><td><span className="marks">{r.wins > 0 && <span><OutcomeMark outcome="win" label={false} /> {r.wins}</span>}{r.losses > 0 && <span><OutcomeMark outcome="loss" label={false} /> {r.losses}</span>}{r.unknown > 0 && <span><OutcomeMark outcome="unknown" label={false} /> {r.unknown}</span>}</span></td><td className="n">{r.best == null ? '' : pct(r.best, { signed: true })}</td><td>{r.first ? `${r.first.slice(0, 4)}${r.last && r.last.slice(0, 4) !== r.first.slice(0, 4) ? `–${r.last.slice(0, 4)}` : ''}` : ''}</td></tr>)}</tbody></table></div>
            <Pager total={d.total} offset={d.offset} limit={d.limit} what="stock" onChange={(n) => setPage(String(n))} />
          </>}</Load>
        </div>
        {players.length > 2 && <Leaderboard theme={theme} accent={theme === 'dark' ? '#c9ccb8' : '#3b4330'} title="Shown most often" players={players} unit="letters" onOpen={(p) => go(`/stocks/${p.id}`)} />}
      </div>
      <Leaders />
    </>
  );
}

interface Year { year: string; letters: number; stocks: { id: string; symbol: string; name: string | null; n: number }[] }
/** Who led in which year, told by the charts he chose to print. */
function Leaders() {
  const q = useApi<{ years: Year[]; charts: number; stocks: number }>('/leaders', { top: 8 }, { period: true });
  return <Load q={q}>{(d) => d.years.length < 1 ? null : <Section title="The stocks he showed most, year by year" note={`Counted from ${num(d.charts)} charts of ${num(d.stocks)} stocks. The bar shows in how many of that year’s letters the chart appeared. Showing a stock is not buying it.`}>
    <div className="table-wrap"><table className="leaders"><tbody>{d.years.map((y) => <tr key={y.year}><th scope="row">{y.year}<small>{plural(y.letters, 'letter')}</small></th>{y.stocks.map((s) => <td key={s.id}><Go to={`/stocks/${s.id}`} className="ticker" title={`${s.name ?? s.symbol}: in ${s.n} of ${y.letters} letters`}>{s.symbol}</Go><i style={{ width: `${(100 * s.n) / Math.max(1, y.letters)}%` }} /><small>{s.n}</small></td>)}</tr>)}</tbody></table></div>
  </Section>}</Load>;
}

/** Before anything is read for meaning, only the naming itself is known. */
export const InTextList = ({ rows }: { rows: InText[] }) => <Section title="Symbols that stand in the text" note="Only that he names them is known so far, not what he says or whether he traded them."><div className="tags named">{rows.map((r) => <Go key={r.symbol} to={`/search?symbol=${r.symbol}`} className="ticker" title={`${day(r.first)} to ${day(r.last)}`}>{r.symbol}<small> {r.issues}</small></Go>)}</div></Section>;

function Sectors() {
  const q = useApi<{ items: Sector[]; leadership: Rec[]; years: string[] }>('/sectors', undefined, { period: true });
  const [kind, setKind] = useParam('kind', 'sector');
  return (
    <Load q={q} lines={10}>{(d) => {
      const rows = d.items.filter((t) => t.kind === kind), most = Math.max(1, ...d.items.flatMap((t) => Object.values(t.years)));
      return !d.items.length ? <NoneHere what="sectors" /> : <>
        <div className="filters"><Choice label="Kind" value={kind} onChange={setKind} options={(['sector', 'industry', 'theme'] as const).map((id) => ({ id, name: { sector: 'Sectors', industry: 'Industries', theme: 'Themes' }[id], n: d.items.filter((t) => t.kind === id).length }))} /></div>
        {!rows.length ? <Empty title="None named">The issues shown name none of these.</Empty> : <div className="table-wrap"><table className="sectors"><thead><tr><th>Name</th><th className="n">Issues</th><th className="n" title="Passages where he calls it leading or strong">Leading</th><th className="n">Ideas</th><th className="n">Trades</th><th className="n"><OutcomeMark outcome="win" /></th><th className="n"><OutcomeMark outcome="loss" /></th><th className="n">Average return</th><th>By year</th><th>Stocks</th></tr></thead><tbody>{rows.map((t) => <tr key={t.id}><td><Go to={topicPath(t)}>{t.name}</Go></td><td className="n">{t.issues || t.wording}</td><td className="n">{t.leadership || ''}</td><td className="n">{t.ideas || ''}</td><td className="n">{t.trades || ''}</td><td className="n">{t.wins || ''}</td><td className="n">{t.losses || ''}</td><td className="n">{t.result?.average_return == null ? <span className="value none">{'–'}</span> : <>{pct(t.result.average_return, { signed: true })}<small> ({t.result.with_return})</small></>}</td><td><span className="microbars" aria-hidden>{d.years.map((y) => <i key={y} title={`${y}: ${t.years[y] ?? 0}`} style={{ height: `${((t.years[y] ?? 0) / most) * 100}%` }} />)}</span></td><td><div className="tags">{t.stocks.slice(0, 4).map((s) => <Go key={s.id} to={`/stocks/${s.id}`} className="ticker">{s.symbol}</Go>)}</div></td></tr>)}</tbody></table></div>}
        <p className="soft">“Issues” counts issues that discuss it. “Leading” counts passages where he calls it strong or a leader. Ideas are stocks he named without saying he bought. An upside he expected is never counted as a gain.</p>
        {d.leadership.length > 0 && <Section title="What he said about leaders" note="Forecasts and opinions of the time."><div className="records two">{d.leadership.slice(0, 12).map((r) => <RecordCard key={r.id} r={r} />)}</div>{d.leadership.length > 12 && <Fold title="More" count={d.leadership.length - 12}>{d.leadership.slice(12).map((r) => <RecordCard key={r.id} r={r} />)}</Fold>}</Section>}
      </>;
    }}</Load>
  );
}

interface StockData { shown: Shown[]; id: string; symbol: string; name: string | null; exchange: string | null; identity: string; valid_from: string | null; valid_to: string | null; aliases: { alias: string; kind: string }[]; records: Rec[]; trades: Trade[]; same_symbol: { id: string; name: string | null; symbol: string; valid_from: string | null; valid_to: string | null }[]; series: { id: string; source: string; adjustment: string; first_date: string; last_date: string; bars: number }[]; actions: { date: string; kind: string; ratio: number | null; new_symbol: string | null; source: string }[]; sectors: { id: string; name: string; n: number }[]; setups: { id: string; name: string; n: number }[]; charts: { id: string; issue_id: string; date: string; caption: string | null }[]; wording: number }
/** For a company that changed its name or symbol. The answer is kept, and can be taken back under Coverage and quality. */
function SameAs({ d }: { d: StockData }) {
  const { toast, refresh } = useApp(), go = useGo();
  const [open, setOpen] = useState(false), [find, setFind] = useState('');
  const q = useApi<Paged<Row>>('/stocks', { q: find.trim(), limit: 6 }, { enabled: open && !!find.trim() });
  const join = async (other: Row) => { try { await post(`/stocks/${d.id}/same`, { other: other.id }); toast('success', 'Joined', 'Trades and numbers follow. You can undo it under Coverage and quality.'); refresh(); go(`/stocks?q=${other.symbol || other.name}`); } catch (e) { toast('error', 'Not joined', (e as Error).message); } };
  if (!open) return <button type="button" className="linkish" style={{ marginTop: 14 }} onClick={() => setOpen(true)}>This is the same company as another stock here</button>;
  return <div style={{ marginTop: 14 }}><Find value={find} onChange={setFind} placeholder="Symbol or name of the other one" />{find.trim() && q.data && <div className="tags" style={{ marginTop: 10 }}>{q.data.items.filter((r) => r.id !== d.id).map((r) => <button key={r.id} type="button" className="btn" onClick={() => void join(r)}>{[r.symbol, r.name].filter(Boolean).join(' ')}</button>)}{!q.data.items.some((r) => r.id !== d.id) && <span className="soft">No other stock found.</span>}</div>}</div>;
}

export function StockPage() {
  const { id } = useParams();
  const q = useApi<StockData>(`/stocks/${id}`);
  const [kind, setKind] = useParam('kind'), [order, setOrder] = useParam('order', 'asc');
  return (
    <Load q={q} lines={12}>{(d) => {
      const groups: Record<string, Rec[]> = { '': d.records, trades: d.records.filter((r) => r.type === 'trade_report' && ['executed', 'retrospective'].includes(r.classification!)), ideas: d.records.filter((r) => r.type === 'trade_report' && !['executed', 'retrospective'].includes(r.classification!)), words: d.records.filter((r) => r.type !== 'trade_report') };
      const rows = [...(groups[kind] ?? d.records)], shown = order === 'asc' ? rows : rows.reverse();
      return (
        <Page area="Stocks and sectors" back={{ to: '/stocks', label: 'Stocks' }} facts={[d.exchange, d.records[0]?.date && [...new Set([day(d.records[0].date), day(d.records[d.records.length - 1].date)])].join(' to '), d.same_symbol.length ? `${d.symbol} is printed in ${plural(d.wording, 'issue')}, for ${d.same_symbol.length + 1} stocks` : plural(d.wording, 'issue')]} title={<>{d.symbol || d.name}<small className="title-note">{d.symbol ? d.name ?? 'name not given in the archive' : 'symbol not given'}</small></>}
          actions={<><Go to={`/search?symbol=${d.symbol}`} className="btn">All passages</Go><Go to={`/graph?type=company&id=${d.id}`} className="btn">Connections</Go></>}>
          {d.same_symbol.length > 0 && <p className="notice"><b aria-hidden>!</b><span>The symbol {d.symbol} also stands for {d.same_symbol.map((s, i) => <span key={s.id}>{i > 0 && ', '}<Go to={`/stocks/${s.id}`}>{s.name ?? 'another company'}</Go>{s.valid_from ? ` (${s.valid_from.slice(0, 4)})` : ''}</span>)}. They are kept apart.</span></p>}
          <div className="facts count-line"><div className="fact"><b>{d.trades.length}</b><span>trades</span></div><div className="fact"><b>{d.trades.filter((t) => t.outcome === 'win').length}</b><span><OutcomeMark outcome="win" /></span></div><div className="fact"><b>{d.trades.filter((t) => t.outcome === 'loss').length}</b><span><OutcomeMark outcome="loss" /></span></div><div className="fact"><b>{groups.ideas.length}</b><span>ideas</span></div><div className="fact"><b>{groups.words.length}</b><span>remarks</span></div></div>
          <div className="cols wide-left">
            {d.shown.length > 0 && <Section title="Charts he printed" note={`In ${plural(new Set(d.shown.map((x) => x.issue_id)).size, 'letter')}, from ${day(d.shown[0].date)} to ${day(d.shown[d.shown.length - 1].date)}.`}><YearBars rows={d.shown} /><Fold title="Show them, newest first" count={d.shown.length}><HisCharts dated charts={[...d.shown].reverse()} limit={12} /></Fold></Section>}
            <Areas company={d.id} />
            <Section title="Everything he said, in order"><div className="filters"><Choice label="Show" value={kind} onChange={setKind} options={[{ id: '', name: 'All', n: d.records.length }, { id: 'trades', name: 'Trades', n: groups.trades.length }, { id: 'ideas', name: 'Ideas', n: groups.ideas.length }, { id: 'words', name: 'Remarks', n: groups.words.length }]} /><Choice label="Order" value={order} onChange={setOrder} options={[{ id: 'asc', name: 'Oldest first' }, { id: 'desc', name: 'Newest first' }]} /></div>{shown.length ? <div className="records">{shown.map((r) => <RecordCard key={r.id} r={r} stocks={false} />)}</div> : <p className="soft">Nothing of this kind.</p>}</Section>
            <div>
              {d.trades.length > 0 && <Section title="His trades">{d.trades.map((t) => <TradeLine key={t.id} t={t} />)}</Section>}
              {d.charts.length > 0 && <Section title="Charts he printed"><div className="prints">{d.charts.map((c) => <Go key={c.id} to={`/archive/${c.issue_id}`}><img src={`/api/charts/${c.id}.png?w=480`} alt={c.caption ?? `Chart of ${d.symbol}`} loading="lazy" /><small>{day(c.date)}</small></Go>)}</div></Section>}
              {(d.setups.length > 0 || d.sectors.length > 0) && <Section title="Setups and sector"><div className="tags">{d.setups.map((s) => <TopicTag key={s.id} t={{ ...s, kind: 'setup' }} />)}{d.sectors.map((s) => <TopicTag key={s.id} t={{ ...s, kind: 'sector' }} />)}</div></Section>}
              <Section title="Identity and prices"><dl className="lines"><div><dt>Identity</dt><dd>{d.identity === 'confirmed' ? 'Confirmed by you' : 'Taken from the newsletters, not checked'}</dd></div>{d.aliases.some((a) => a.alias !== d.symbol && a.alias !== d.name) && <div><dt>Also written</dt><dd>{d.aliases.filter((a) => a.alias !== d.symbol && a.alias !== d.name).map((a) => a.alias).join(', ')}</dd></div>}<div><dt>Price history</dt><dd>{d.series.length ? d.series.map((s) => `${s.source}, ${num(s.bars)} days, ${s.first_date.slice(0, 4)} to ${s.last_date.slice(0, 4)}`).join('; ') : 'none imported'}</dd></div>{d.actions.map((a) => <div key={`${a.date}${a.kind}`}><dt>{day(a.date)}</dt><dd>{a.kind.replace('_', ' ')}{a.ratio ? ` ${a.ratio}-for-1` : ''}{a.new_symbol ? ` to ${a.new_symbol}` : ''} ({a.source})</dd></div>)}</dl><SameAs d={d} /></Section>
            </div>
          </div>
        </Page>
      );
    }}</Load>
  );
}

function YearBars({ rows }: { rows: Shown[] }) {
  const n = new Map<string, Set<string>>(); for (const r of rows) if (r.date) n.set(r.date.slice(0, 4), (n.get(r.date.slice(0, 4)) ?? new Set()).add(r.issue_id ?? r.id));
  const a = Number(rows[0].date?.slice(0, 4)), b = Number(rows[rows.length - 1].date?.slice(0, 4)), most = Math.max(1, ...[...n.values()].map((v) => v.size));
  return <ol className="yearbars" aria-label="Letters with its chart, by year">{Array.from({ length: b - a + 1 }, (_, i) => String(a + i)).map((y) => <li key={y} title={`${y}: ${plural(n.get(y)?.size ?? 0, 'letter')}`}><i style={{ height: `${((n.get(y)?.size ?? 0) / most) * 100}%` }} /><span>{y.slice(2)}</span></li>)}</ol>;
}
