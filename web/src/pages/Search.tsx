import { Choice, EmptyArchive, Find, Load, NoneHere, Page, Pager, Pick, RecordCard, Section } from '../kit/ui';
import { useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, KINDS, num, plural, topicPath } from '../lib/format';
import { Go, useParam, useParams2 } from '../lib/period';
import type { Cite, Precision, Rec } from '../lib/types';
import { useYears, type TopicList } from './Topics';

interface Hit { id: string; text: string; kind: string; issue_id: string; page: number; section: string | null; text_method: string; publication_date: string | null; date_precision: Precision; highlights: [number, number][]; found_by: string[]; repeats: number; records: { id: string; type: string; headline: string }[] }
interface Data { total: number; issues: number; years: Record<string, number>; loosened: boolean; meaning_available: boolean; unheard: string[]; hits: Hit[]; offset: number; limit: number; things: { type: string; id: string; label: string; detail: string | null }[]; found_records: Rec[] }

const asCite = (h: Hit): Cite => ({ id: h.id, record_id: '', field: null, quote: h.text, char_start: h.highlights[0]?.[0] ?? null, char_end: h.highlights[0]?.[1] ?? null, matched: 'exact', role: 'supports', passage_id: h.id, chart_id: null, page: h.page, printed: null, scanned: h.text_method === 'ocr' ? 1 : 0, section: h.section, issue_id: h.issue_id, date: h.publication_date, date_precision: h.date_precision, issue_title: null });
/** Search words are underlined. The lime highlighter stays with quotations. */
const Marked = ({ h }: { h: Hit }) => { const out: React.ReactNode[] = []; let at = 0; for (const [a, b] of h.highlights) { out.push(h.text.slice(at, a), <u key={a}>{h.text.slice(a, b)}</u>); at = b; } out.push(h.text.slice(at)); return <>{out}</>; };

export function Search() {
  const [q, setQ] = useParam('q'), [mode, setMode] = useParam('mode', 'all'), [order, setOrder] = useParam('order', 'best'), [symbol, setSymbol] = useParam('symbol'), [term, setTerm] = useParam('term'), [kind, setKind] = useParam('kind'), [page, setPage] = useParam('page', '1');
  const { clear, any } = useParams2(['symbol', 'term', 'kind', 'q']);
  const { state, openCite } = useApp(), { years } = useYears();
  const data = useApi<Data>('/search', { q, mode, order, symbol, term, kind, limit: 20, offset: (Number(page) - 1) * 20 }, { period: true, enabled: !!(q || symbol || term) });
  const topics = useApi<TopicList>('/topics', { kind: 'setup,method,indicator,psychology,cash,regime,market_topic' });
  if (state && !state.issues) return <Page area="Search" title="Search the newsletters"><EmptyArchive what="newsletters to search" /></Page>;
  return (
    <Page area="Search" title="Search the newsletters" intro={q || symbol || term ? undefined : 'Every word of every issue. Put exact words in quotation marks, and a minus before a word you do not want. No AI is involved.'}>
      <div className="bigfind"><Find value={q} onChange={setQ} placeholder="Words, “an exact phrase”, -without this" label="Search the newsletters" /></div>
      <div className="filters"><Choice label="How to search" value={mode} onChange={setMode} options={[{ id: 'all', name: 'Words and meaning' }, { id: 'words', name: 'Words only' }, { id: 'exact', name: 'Exact phrase' }]} /><Find value={symbol} onChange={(v) => setSymbol(v.toUpperCase())} placeholder="Symbol" /><Pick label="Topic" value={term || undefined} onChange={setTerm} options={(topics.data?.items ?? []).map((t) => ({ id: t.id, name: t.name }))} /><Pick label="Part" value={kind || undefined} onChange={setKind} options={[{ id: 'paragraph', name: 'text' }, { id: 'heading', name: 'headings' }, { id: 'table', name: 'tables' }, { id: 'caption', name: 'captions' }]} /><span style={{ marginLeft: 'auto' }}><Pick label="Order" value={order} all={null} onChange={setOrder} options={[{ id: 'best', name: 'best match' }, { id: 'newest', name: 'newest' }, { id: 'oldest', name: 'oldest' }]} /></span></div>
      {!(q || symbol || term) ? <div className="cols"><Section title="Try"><ul className="samples">{['"sitting in cash"', 'volume breakout', 'stopped out', 'patience', '"cup and handle" -failed'].map((s) => <li key={s}><button type="button" onClick={() => setQ(s)}>{s}</button></li>)}</ul></Section></div> : (
        <Load q={data} lines={8}>{(d) => <>
          {d.things.length > 0 && <div className="tags things">{d.things.map((t) => <Go key={`${t.type}${t.id}`} className={t.type === 'stock' ? 'ticker' : 'tag'} to={t.type === 'stock' ? `/stocks/${t.id}` : t.type === 'issue' ? `/archive/${t.id}` : topicPath({ id: t.id, kind: t.detail ?? '' })}>{t.label}{t.type === 'topic' && <small> {KINDS[t.detail ?? '']}</small>}</Go>)}</div>}
          {!d.total ? <NoneHere what="passages" clear={any ? clear : undefined} hint={d.unheard.length ? `No newsletter uses ${d.unheard.length === 1 ? 'this word' : 'these words'}: ${d.unheard.join(', ')}.` : undefined} /> : <div className="cols wide-left">
            <div>
              <p className="sumline"><span>{plural(d.total, 'passage')} in {plural(d.issues, 'issue')}</span>{d.loosened && <span className="soft">Few passages contain every word, so passages with some of them are shown too.</span>}</p>
              <ol className="hits">{d.hits.map((h) => <li key={h.id}>
                <div className="record-top"><button type="button" className="cite" onClick={() => openCite(asCite(h))}>{day(h.publication_date, h.date_precision)}, p. {h.page}</button>{h.section && <span>{h.section}</span>}{h.found_by.length === 1 && h.found_by[0] === 'meaning' && <span>similar in meaning</span>}{h.repeats > 0 && <span>printed in {num(h.repeats + 1)} issues</span>}</div>
                <p className={h.kind === 'heading' ? 'strong' : undefined}><Marked h={h} /></p>
                {h.records.length > 0 && <p className="soft small">Read from it: {h.records.map((r) => r.headline).join('; ')}</p>}
              </li>)}</ol>
              <Pager total={d.total} offset={d.offset} limit={d.limit} what="passage" onChange={(n) => { setPage(String(n)); window.scrollTo({ top: 0 }); }} />
            </div>
            <div>
              <Section title="By year"><div className="microbars tall" role="img" aria-label={Object.entries(d.years).map(([y, n]) => `${y}: ${n}`).join(', ')}>{years.map((y) => <i key={y} title={`${y}: ${plural(d.years[y] ?? 0, 'passage')}`} style={{ height: `${((d.years[y] ?? 0) / Math.max(1, ...Object.values(d.years))) * 100}%` }} />)}</div><p className="microlabels"><span>{years[0]}</span><span>{years[years.length - 1]}</span></p></Section>
              {d.found_records.length > 0 && <Section title="Entries that match">{d.found_records.slice(0, 4).map((r) => <RecordCard key={r.id} r={r} quiet />)}</Section>}
            </div>
          </div>}
          {!d.meaning_available && mode === 'all' && <p className="soft">Search by meaning needs at least 40 passages. Until then only words are matched.</p>}
        </>}</Load>
      )}
    </Page>
  );
}
export { cap };
