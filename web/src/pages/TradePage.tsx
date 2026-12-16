import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { ChartSource, PriceChart, type ChartData } from '../charts/PriceChart';
import { TradeLine } from '../kit/trades';
import { Basis, CiteChip, Choice, Fold, I, Load, OutcomeMark, Page, Quote, RecordCard, Section, TopicTag, Value } from '../kit/ui';
import { useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { ACCOUNT, cap, CLASSES, day, eventName, INPUTS, num, OUTCOME, plural, QUALITY, sameWords, STATE, unit, words } from '../lib/format';
import { Go, useParam } from '../lib/period';
import type { Cite, Metric, Precision, Rec, TermRef, Trade } from '../lib/types';

interface Event { id: string; seq: number; type: string; executed: string; event_date: string | null; date_precision: Precision; price_low: number | null; price_high: number | null; price_text: string | null; implied: string | null; price_kind: string; quantity_text: string | null; rationale: string | null; first_published_on: string | null; conflict: number; cites: Cite[]; records: string[] }
interface Reason { question: string; label: string; answers: { id: string; answer: string; basis: string; date: string | null; cite: Cite | null }[] }
export interface Detail extends Omit<Trade, 'return' | 'r'> {
  exchange: string | null; identity: string; known_until: string | null; events: Event[]; metrics: Record<string, Metric & { unit: string; detail: Record<string, unknown> }>; reports: (Rec & { report_id: string; linked_by: string; reason: string })[]; reasons: Reason[]; terms: TermRef[]; ideas: Rec[]; notes: Rec[];
  rules: { id: string; statement: string; basis: string; topic: string; n: number }[]; others: { id: string; symbol: string; direction: string; outcome: Trade['outcome']; entry_date: string | null; first_seen_on: string | null }[]; pictures: { id: string; issue_id: string; date: string; caption: string | null; page: number }[]; study: { id: string; kind: string; topic: string }[];
  doubts: { id: string; report_id: string; score: number; reasons: string[]; date: string | null; headline: string }[]; chart: ChartData; review: { id: string; message: string }[]; context: { before: Rec[]; during: Rec[]; after: Rec[] };
}

const METRICS: [string, string, string][] = [
  ['return_pct', 'Return', 'Price change between purchase and sale, in percent of the purchase price. Parts are weighted only where he gives their size.'], ['r_multiple', 'Result in R', 'Result divided by the risk he took at the start. A stop moved later does not change it.'], ['avg_entry', 'Average purchase price', 'Per share. Several purchases are averaged only when he gives their sizes.'], ['avg_exit', 'Average sale price', 'Per share, over every part he sold. Only when the sizes are known.'], ['risk_per_share', 'Risk per share', 'Purchase price against his first stop. A gap could have cost more.'], ['initial_risk_pct', 'Distance to the first stop', 'The same risk in percent of the purchase price.'], ['planned_rr', 'Planned reward-to-risk', 'His target against his first stop, both named in advance. A plan, not a result.'],
  ['pnl_gross_usd', 'Profit or loss in dollars', 'Only when he prints the number of shares, or a total. Before fees.'], ['pnl_net_usd', 'After fees', 'Only when he states the fees.'], ['planned_loss_usd', 'Loss at the first stop', 'What the first stop would have cost. A gap could have cost more.'], ['holding_days', 'Days held', 'Calendar days from purchase to the last sale.'], ['holding_sessions', 'Trading days held', 'Days the US market was open.'],
  ['mfe_pct', 'Best point while open', 'Highest price after the purchase day, from daily bars. Not his doing, only where the price went.'], ['mae_pct', 'Worst point while open', 'Lowest price after the purchase day, from daily bars.'], ['mfe_r', 'Best point in R', 'The best point against his first risk.'], ['mae_r', 'Worst point in R', 'The worst point against his first risk.'], ['after_exit_pct', 'Best price after he sold', 'How far it went in his direction in the 60 trading days after the sale. Known only in hindsight.'], ['adds_known', 'Times he added', 'Additions he writes about. He may have made others.'], ['partials_known', 'Part sales', 'Sales before the last one that he writes about.'], ['target_reached', 'Target reached', 'Whether the daily range touched his target while he held it.'], ['stop_executed', 'Sold at the stop', 'Whether he says the stop took him out.'],
];
/** A reason set into a sentence starts small, unless its first word is a ticker or "I". */
const lower = (s: string) => (/^[A-Z][a-z]/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s);
const COUNTED = new Set(['adds_known', 'partials_known']);
const YESNO = new Set(['target_reached', 'stop_executed']);

export function TradePage() {
  const { id } = useParams();
  const q = useApi<Detail & { market: { before: Rec[]; during: Rec[]; after: Rec[] } }>(`/trades/${id}`);
  return <Load q={q} lines={12}>{(d) => <Body d={d} market={d.market as unknown as { before: Rec[]; during: Rec[]; after: Rec[] }} />}</Load>;
}

function Body({ d, market }: { d: Detail; market: { before: Rec[]; during: Rec[]; after: Rec[] } }) {
  const [focus, setFocus] = useState<string | null>(null);
  const [view, setView] = useParam('view', 'story');
  const { openRecord } = useApp();
  const m = d.metrics, answered = d.reasons.filter((r) => r.answers.length), silent = d.reasons.filter((r) => !r.answers.length), name = d.direction === 'short' ? 'Short position' : 'Trade';
  const knew = answered.filter((r) => !['went_right', 'went_wrong', 'his_lesson', 'learner_lesson', 'exit'].includes(r.question)), after = answered.filter((r) => ['exit', 'went_right', 'went_wrong', 'his_lesson', 'learner_lesson'].includes(r.question));
  const gain = m.after_exit_pct?.value;
  return (
    <Page area="Trades" back={{ to: '/trades', label: 'Trades' }} facts={[ACCOUNT[d.account] ?? null, CLASSES[d.classification], STATE[d.state], QUALITY[d.quality]]}
      title={<>{d.symbol}<small className="title-note">{d.company && d.company !== d.symbol ? d.company : name}</small></>}
      intro={<span className="row">{d.entry_date ? `${d.direction === 'short' ? 'Sold short' : 'Bought'} ${day(d.entry_date, d.entry_precision, true)}` : `First named ${day(d.first_seen_on, 'day', true)}; the purchase date is not documented`}{d.exit_date ? `, closed ${day(d.exit_date, d.exit_precision, true)}.` : d.state === 'closed' ? ', closed on an unknown date.' : `, last mentioned ${day(d.last_seen_on, 'day', true)}.`}</span>}
      actions={<>{d.company_id && <Go to={`/stocks/${d.company_id}`} className="btn">All about {d.symbol}</Go>}<Go to={`/graph?type=episode&id=${d.id}`} className="btn">Connections</Go><Go to={`/compare?a=${d.id}`} className="btn">Compare</Go></>}>
      <div className="verdict">
        <div><OutcomeMark outcome={d.outcome} /><small>{d.outcome === 'unknown' ? (d.outcome_basis === 'conflict' ? 'His words and his prices disagree' : d.state === 'closed' ? 'The result is not documented' : 'Never closed in the archive') : d.outcome_basis === 'reported' ? 'as he reports it' : d.outcome_basis === 'calculated_range' ? 'whatever he paid in his price range' : 'from his own prices'}</small></div>
        {([['Return', m.return_pct, 'percent'], ['In R', m.r_multiple, 'R'], ['Days held', m.holding_days, 'days']] as const).map(([label, x, u]) => <div key={label}><span>{label}</span><strong><Value m={x} unit={u} signed={u !== 'days'} /></strong>{x.value == null && x.low == null && <small>{cap(x.reason ?? 'not documented')}</small>}{x.value != null && INPUTS[x.inputs] && u !== 'days' && <small>{INPUTS[x.inputs]}</small>}</div>)}
      </div>

      <div className="plate chart-plate">
        {d.chart.available ? <><PriceChart bars={d.chart.bars} markers={d.chart.markers} direction={d.direction} focus={focus} onFocus={setFocus} hold={[d.entry_date, d.exit_date]} /><ChartSource c={d.chart} /></> : <div className="no-chart"><strong>No rebuilt chart</strong><p>{d.chart.reason}</p></div>}
      </div>

      <div className="filters" style={{ marginTop: 30 }}><Choice label="View" value={view} onChange={setView} options={[{ id: 'story', name: 'Step by step' }, { id: 'case', name: 'As a case study' }, { id: 'numbers', name: 'Numbers' }]} /></div>

      {view === 'story' && <div className="cols wide-left">
        <Section title="What happened" note="One entry per event, however often he repeated it.">
          {!d.events.length && <p className="soft">He only looks back at this trade. No single step is dated or priced.</p>}
          <ol className="chron">{d.events.map((e) => (
            <li key={e.id} className={`${e.type}${e.executed === 'yes' ? ' did' : ''}${focus === e.id ? ' on' : ''}`} onPointerEnter={() => setFocus(e.id)} onPointerLeave={() => setFocus(null)}>
              <i aria-hidden />
              <div className="chron-head"><b>{eventName(e.type, d.direction)}</b>{e.price_text && <strong>{e.implied ? `about ${e.price_text}` : e.price_text}</strong>}{e.implied && !e.records.length ? null : e.implied && <span className="soft">not stated here; {e.implied}</span>}{e.quantity_text && <span>{e.quantity_text}</span>}<time>{e.event_date ? day(e.event_date, e.date_precision) : `told on ${day(e.first_published_on)}, day not given`}</time></div>
              {e.executed !== 'yes' && ['entry', 'exit', 'stop_hit', 'partial_exit', 'add'].includes(e.type) && <p className="doubt">{e.executed === 'no' ? 'A plan. It is not documented that this happened.' : 'It is not clear whether this happened.'}</p>}
              {e.conflict > 0 && <p className="doubt">His issues disagree about this step. Both versions are kept.</p>}
              {e.implied && !e.records.length && <p className="soft">{cap(e.implied)}.</p>}
              {e.cites[0] && <Quote cite={e.cites[0]} size="s" />}
              {e.rationale && e.rationale !== e.cites[0]?.quote && <p className="soft">His reason: {lower(e.rationale.replace(/^because\s+/i, ''))}</p>}
              <div className="row small">{e.cites.length > 1 && <span className="soft">Also in {e.cites.slice(1, 5).map((c) => <CiteChip key={c.id} cite={c} short />)}</span>}{e.records[0] && <button type="button" className="linkish" onClick={() => openRecord(e.records[0])}>Check or correct</button>}</div>
            </li>
          ))}</ol>
        </Section>
        <div>
          <Section title="His reasons" note={answered.length ? `${answered.length} of ${d.reasons.length} questions are answered in the newsletters.` : undefined}>
            {answered.map((r) => <Answer key={r.question} r={r} />)}
            {!answered.length && <p className="soft">He gives no reasons for this trade in the archive.</p>}
            {silent.length > 0 && <Fold title="What he does not tell us" count={silent.length}><ul className="silent">{silent.map((r) => <li key={r.question}>{r.label}</li>)}</ul></Fold>}
          </Section>
        </div>
      </div>}

      {view === 'case' && <>
        <p className="notice"><b aria-hidden>{'⧖'}</b><span>Read the left side first. It holds only what was written before or while he held the stock. The right side came later, and a good result there does not prove the decision was right.</span></p>
        <div className="cols case">
          <Section title="Known at the time">
            <h3>The market</h3>{market.before.length ? market.before.slice(0, 2).map((r) => <RecordCard key={r.id} r={r} quiet />) : <p className="soft">{d.entry_date || d.known_until ? 'The archive holds no market comment from the weeks before.' : 'The purchase is not documented, so no market comment can safely be called earlier.'}</p>}
            <h3>The stock and its setup</h3><div className="tags">{d.terms.filter((t) => t.kind !== 'regime').map((t) => <TopicTag key={t.id} t={t} />)}{!d.terms.some((t) => t.kind !== 'regime') && <span className="soft">No setup or sector is stated.</span>}</div>{d.terms.some((t) => t.kind !== 'regime' && (t as { basis?: string }).basis === 'classified') && <p className="soft small" style={{ marginTop: 8 }}>Dashed: our label, not his word.</p>}
            {d.ideas.slice(0, 2).map((r) => <RecordCard key={r.id} r={r} topics={false} quiet />)}
            <h3>The decision</h3>{knew.length ? knew.map((r) => <Answer key={r.question} r={r} />) : <p className="soft">His reasons are not documented.</p>}
            <h3>The plan</h3><ul className="plan">{d.events.filter((e) => ['entry', 'planned_entry', 'initial_stop', 'target'].includes(e.type)).map((e) => <li key={e.id}><span>{eventName(e.type, d.direction)}</span><b>{e.price_text ?? 'no price'}</b></li>)}{!d.events.some((e) => e.type === 'initial_stop') && <li><span>First stop</span><b className="value none">not documented</b></li>}</ul>
          </Section>
          <Section title="What came later">
            <h3>How he handled it</h3><ul className="plan">{d.events.filter((e) => !['entry', 'planned_entry', 'initial_stop', 'target'].includes(e.type)).map((e) => <li key={e.id}><span>{eventName(e.type, d.direction)}{e.event_date ? `, ${day(e.event_date, e.date_precision)}` : ''}</span><b>{e.price_text ?? ''}</b></li>)}</ul>
            <h3>The result</h3><p>{OUTCOME[d.outcome]}{m.return_pct.value != null ? `, ${unit(m.return_pct.value, 'percent', true)}` : ''}{m.r_multiple.value != null ? `, ${unit(m.r_multiple.value, 'R', true)}` : ''}.{gain != null ? ` In the 60 trading days after the sale the price went up to ${unit(gain, 'percent', true)} further in his direction.` : ''}</p>
            {after.map((r) => <Answer key={r.question} r={r} />)}
            {!after.some((r) => r.question === 'went_wrong' || r.question === 'went_right') && <p className="soft">He does not say what went right or wrong.</p>}
            {market.after.length > 0 && <><h3>The market afterwards</h3>{market.after.slice(0, 2).map((r) => <RecordCard key={r.id} r={r} quiet />)}</>}
            {d.rules.length > 0 && <><h3>Rules this trade touches</h3><ol className="rules">{d.rules.map((r) => <li key={r.id}><Go to={`/lessons/rule/${r.id}`}><span className="rule-text">{r.basis === 'his_words' ? <mark>{r.statement}</mark> : r.statement}</span><small>{r.topic}</small></Go></li>)}</ol></>}
          </Section>
        </div>
        {d.study.length > 0 && <div className="row"><Go to={`/learn/session?ids=${d.study.map((s) => s.id).join(',')}`} className="btn solid">Practise on this trade<I name="arrow" size={14} /></Go><span className="soft">{plural(d.study.length, 'exercise')} with the ending hidden</span></div>}
      </>}

      {view === 'numbers' && <Section title="Every number and where it comes from" note="When a number is missing, the reason is given. Nothing is estimated."><div className="table-wrap"><table className="metrics"><thead><tr><th>Measure</th><th className="n">Value</th><th>Source</th><th>What it means</th></tr></thead><tbody>{METRICS.filter(([k]) => m[k]).map(([k, label, text]) => <tr key={k}><td>{label}</td><td className="n">{COUNTED.has(k) && !m[k].value ? <span className="value none">none told</span> : YESNO.has(k) ? (m[k].value == null ? <span className="value none">not known</span> : m[k].value ? 'yes' : 'no') : <Value m={m[k]} unit={m[k].unit} signed={!/days|sessions|ratio|risk|planned|price|count/.test(`${m[k].unit}${k}`)} />}</td><td>{m[k].value == null && m[k].low == null ? <span className="soft">{cap(m[k].reason ?? 'not documented')}</span> : COUNTED.has(k) && !m[k].value ? <span className="soft">He writes about none</span> : <>{cap(INPUTS[m[k].inputs] ?? words(m[k].inputs))}{typeof m[k].detail.basis === 'string' && <small>, {m[k].detail.basis as string}</small>}{typeof m[k].detail.split === 'string' && <small>, {m[k].detail.split as string}</small>}</>}</td><td className="soft">{text}</td></tr>)}</tbody></table></div></Section>}

      <div className="cols">
        <div>
          {view !== 'case' && <Section title="The market around it" note="Written before he bought or while he held it.">{[...market.before.slice(0, 2), ...market.during.slice(0, 2)].map((r) => <RecordCard key={r.id} r={r} quiet />)}{!market.before.length && !market.during.length && <p className="soft">No market comment from these weeks is in the archive.</p>}</Section>}
          {d.notes.length > 0 && <Section title="What he wrote about it">{d.notes.map((r) => <RecordCard key={r.id} r={r} />)}</Section>}
        </div>
        <div>
          {d.pictures.length > 0 && <Section title="Charts he printed" note="Untouched, with his own marks.">{<div className="prints">{d.pictures.map((p) => <Go key={p.id} to={`/archive/${p.issue_id}`}><img src={`/api/charts/${p.id}.png?w=480`} alt={p.caption ?? `Chart of ${d.symbol}`} loading="lazy" /><small>{day(p.date)}{p.caption ? `, ${p.caption}` : ''}</small></Go>)}</div>}</Section>}
          {d.others.length > 0 && <Section title={`Other ${d.symbol} trades`}>{d.others.map((o) => <Go key={o.id} to={`/trades/${o.id}`} className="trade-line slim"><span>{day(o.entry_date ?? o.first_seen_on)}{o.direction === 'short' ? ', short' : ''}</span><OutcomeMark outcome={o.outcome} /></Go>)}</Section>}
          <Section title="Where this rests">
            <dl className="lines">{d.reports.map((r) => <div key={r.report_id}><dt>{r.cites?.[0] ? <CiteChip cite={r.cites[0]} short /> : day(r.date)}</dt><dd>{r.headline}<small className="soft block">{r.linked_by === 'person' ? 'Linked by you' : cap(r.reason)}</small></dd></div>)}</dl>
            {d.gaps.length > 0 && <><h3>Open points</h3><ul className="silent">{d.gaps.map((g) => <li key={g}>{cap(g)}</li>)}</ul></>}
            {(d.doubts.length > 0 || d.review.length > 0) && <p><Go to="/quality#review">{plural(Math.max(d.doubts.length, d.review.length), 'open question')} about this trade</Go></p>}
          </Section>
        </div>
      </div>
    </Page>
  );
}

const Answer = ({ r }: { r: Reason }) => <div className="answer"><h3>{r.label}</h3>{r.answers.map((a) => <div key={a.id}>{!sameWords(a.answer, a.cite?.quote) && <p className="said">{a.answer}</p>}{a.cite && <Quote cite={a.cite} size="s" />}<Basis type={a.basis} /></div>)}</div>;
export { num };
