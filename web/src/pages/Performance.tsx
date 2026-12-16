import { HeldBars, Histogram, Pareto, Running } from '../charts/basic';
import { Choice, Load, NoneHere, OutcomeMark, Page, Quote, Section, StatTile } from '../kit/ui';
import { useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, num, pct, plural, rr, unit } from '../lib/format';
import { Go, useGo, useParam, useParams2, usePeriod } from '../lib/period';
import type { Breakdown, Counts, Stat } from '../lib/types';
import { TRADE_FILTERS, TradeFilters, type Facets } from './Trades';
import { Areas } from '../kit/areas';
import UsageMeters from '../notion/UsageMeters';

interface Bins { n: number; excluded: { reason: string; n: number; ids: string[] }[]; bins: { from: number | null; to: number | null; count: number; ids: string[]; label?: string }[] }
interface Source { id: string; label: string; note: string; n: number; wins: number; losses: number; breakevens: number; unknown: number; measured: number; average: number | null; ids: string[] }
interface Report {
  sources: Source[];
  bias: string; counts: Counts; stats: Record<string, Stat>; reached: { metric: string; label: string; n: number; excluded: { reason: string; n: number; ids: string[] }[]; levels: { level: number; count: number; percent: number | null; ids: string[] }[] }[];
  streaks: { n: number; same_day_ties: number; wins: { length: number; ids: string[] }; losses: { length: number; ids: string[] }; note: string; excluded: { reason: string; n: number; ids: string[] }[] }; behaviour: { label: string; count: number; n: number; against: string; percent: number | null; ids: string[] }[];
  concentration: Record<string, { n: number; winners: number; gains: number; net: number; tops: { label: string; trades: number; share_of_gains: number; share_of_net: number | null; ids: string[] }[]; curve: { id: string; symbol: string; value: number; running: number }[]; note: string }>;
  returns: Bins; r_results: Bins; holding: { n: number; excluded: { reason: string; n: number; ids: string[] }[]; bins: { label: string; count: number; ids: string[]; outcomes: Record<string, number> }[] }; running: Record<string, { n: number; points: { date: string; symbol: string; value: number; total: number; id: string }[]; note: string }>; groups: Record<string, Breakdown>; claims: { id: string; headline: string; published_on: string | null; issue_id: string; statement: string; speaker: string }[];
}
/** What he wrote about without saying he did it, in words: "100 reports of a stock to watch and 1 example". */
const IDEAS: [string, string, string][] = [['watchlist', 'report of a stock to watch', 'reports of a stock to watch'], ['planned', 'plan', 'plans'], ['recommendation', 'piece of advice', 'pieces of advice'], ['hypothetical', 'example', 'examples'], ['unnamed', 'trade in a stock he does not name', 'trades in stocks he does not name'], ['other', 'other mention', 'other mentions']];
function ideasText(ideas: Record<string, number>, unclear: number) {
  const parts = [...IDEAS.filter(([k]) => ideas[k]).map(([k, one, many]) => plural(ideas[k], one, many)), ...(unclear ? [plural(unclear, 'report that does not say whether he traded', 'reports that do not say whether he traded')] : [])];
  return parts.length ? parts.join(', ').replace(/, ([^,]*)$/, ' and $1') : 'nothing, because he names no mere ideas here';
}

const GROUPS: [string, string][] = [['year', 'Year'], ['setup', 'Setup'], ['regime', 'Market'], ['sector', 'Sector'], ['industry', 'Industry'], ['holding', 'Days held']];
export const Bias = ({ text }: { text?: string }) => <div className="notice"><b aria-hidden>!</b><p>{text ?? 'These figures describe the trades his newsletters document well enough to measure. They are not his verified track record: a newsletter can leave trades out, and the ones that were left out cannot be counted.'}</p></div>;

export function Performance() {
  const { values, clear, any } = useParams2(TRADE_FILTERS);
  const q = useApi<Report>('/performance', values, { period: true });
  const facets = useApi<{ facets: Facets }>('/trades', { ...values, limit: 1 }, { period: true });
  const [u, setU] = useParam('unit', 'percent');
  const { openDrill } = useApp();
  const go = useGo(), period = usePeriod();
  const s = u === 'R' ? 'r' : u === 'usd' ? 'usd' : 'pct', metric = u === 'R' ? 'r_multiple' : 'return_pct';
  return (
    <Page area="Performance" title="What the documented trades add up to" intro="Percent, R and dollars are never mixed. Click any number to see the trades it rests on, and the ones that had to be left out.">
      <Bias text={q.data?.bias} />
      <TradeFilters facets={facets.data?.facets} basis />
      <Load q={q} lines={10}>{(d) => !d.counts.episodes ? <NoneHere what="trades" clear={any ? clear : undefined} /> : <>
        <div className="facts count-line">{([['Documented trades', d.counts.episodes], ['Known result', d.counts.outcome_known], ['Won', d.counts.wins], ['Lost', d.counts.losses], ['Breakeven', d.counts.breakevens], ['Result unknown', d.counts.outcome_unknown], ['Still open at last mention', d.counts.open + d.counts.partially_exited], ['Barely documented', d.counts.incomplete]] as const).map(([label, n]) => <div className="fact" key={label}><b>{num(n)}</b><span>{label}</span></div>)}</div>
        {d.sources.length > 1 && <div className="cols sources">{d.sources.map((x) => <div key={x.id}><h3>{x.label}</h3><p className="soft">{x.note}</p><p><b>{num(x.wins)}</b> won, <b>{num(x.losses)}</b> lost{x.breakevens > 0 && <>, <b>{num(x.breakevens)}</b> even</>}, {num(x.unknown)} without a known result.{x.average !== null && ` ${pct(x.average)} on average in the ${plural(x.measured, 'trade')} that can be measured.`} <button type="button" className="linkish" onClick={() => openDrill({ title: x.label, ids: x.ids })}>See them</button></p></div>)}</div>}
        <p className="soft apart">Kept apart and in none of these numbers: {ideasText(d.counts.ideas, d.counts.ambiguous_reports)}. <Go to="/trades?kind=ideas">See the ideas</Go></p>
        <Section title="The averages" note={`Every trade counts the same, because he rarely states how much money was in it.${d.sources.length > 1 ? ' These averages mix both groups above. For a fair picture, choose one under “Whose”.' : ''}`} right={<Choice label="Unit" value={u} onChange={setU} options={[{ id: 'percent', name: 'Percent' }, { id: 'R', name: 'R' }, { id: 'usd', name: 'Dollars' }]} />}>
          <div className="stats">
            <StatTile s={d.stats.win_rate} big /><StatTile s={d.stats[`expectancy_${s}`]} big />
          </div>
          <div className="stats rest">{[`average_win_${s}`, `average_loss_${s}`, `payoff_${s}`, `profit_factor_${s}`, `median_${s}`, `largest_win_${s}`, `largest_loss_${s}`, 'average_holding', 'median_holding', 'average_initial_risk', 'average_planned_rr', 'win_rate_without_breakeven'].map((k) => <StatTile key={k} s={d.stats[k]} />)}</div>
        </Section>
        <div className="cols">
          <Section title="How results are spread" note={`${plural(u === 'R' ? d.r_results.n : d.returns.n, 'measured trade')}.`}><Histogram bins={u === 'R' ? d.r_results.bins : d.returns.bins} unit={u === 'R' ? 'R' : 'percent'} onPick={(title, ids) => openDrill({ title, ids })} /></Section>
          <Section title="How much came from the biggest winners" note={d.concentration[metric].note}>
            <Pareto curve={d.concentration[metric].curve} onPick={(title, ids) => openDrill({ title, ids })} />
            <table className="mini"><thead><tr><th /><th className="n">of all gains</th><th className="n">of the net total</th></tr></thead><tbody>{d.concentration[metric].tops.map((t) => <tr key={t.label}><td><button type="button" className="linkish" onClick={() => openDrill({ title: t.label, ids: t.ids })}>{t.label}</button></td><td className="n">{pct(t.share_of_gains, { digits: 0 })}</td><td className="n">{t.share_of_net == null ? <span className="value none" title="The net total is not clearly positive, so a share of it would mislead.">not shown</span> : pct(t.share_of_net, { digits: 0 })}</td></tr>)}</tbody></table>
          </Section>
        </div>
        <Section title="How long he held" note={`${plural(d.holding.n, 'closed trade')} with both days known. Calendar days from the purchase to the last sale.`} right={d.holding.excluded.length > 0 && <button type="button" className="linkish" onClick={() => openDrill({ title: 'How long he held', ids: d.holding.bins.flatMap((b) => b.ids), excluded: d.holding.excluded })}>What is left out</button>}><HeldBars bins={d.holding.bins} onPick={(title, ids) => openDrill({ title, ids })} /></Section>
        <Section title="How far trades ran" note="The first row is what he closed with. The second is the best point the price touched while he held it, from daily bars.">
          <div className="reached">{d.reached.map((r) => <div key={r.metric}><h3>{r.label}<small> {r.n ? `${plural(r.n, 'trade')} can be measured` : 'no trade can be measured: price history and a first stop are needed'}</small></h3><div>{r.levels.map((l) => <button type="button" key={l.level} disabled={!r.n} onClick={() => openDrill({ title: `${r.label}: at least ${l.level}R`, ids: l.ids, excluded: r.excluded })}><strong>{l.percent == null ? '–' : pct(l.percent, { digits: 0 })}</strong><span>{l.level}R or more</span><small>{l.count} of {r.n}</small></button>)}</div></div>)}</div>
        </Section>
        <Groups groups={d.groups} onPick={(by, key) => { if (by === 'year') go(`/trades?from=${key}&to=${key}`); else if (key !== 'none') go(`/trades?${by}=${encodeURIComponent(key)}`); }} onTrades={(t, ids) => openDrill({ title: t, ids })} />
        <div className="cols">
          <Section title="Trade after trade, in R" note={d.running.r_multiple.note}><Running points={d.running.r_multiple.points} unit="R" /></Section>
          <Section title="Longest runs" note={d.streaks.note}>
            <div className="facts"><button type="button" className="fact linkish" onClick={() => openDrill({ title: 'Longest observed run of wins', ids: d.streaks.wins.ids, excluded: d.streaks.excluded })}><b>{d.streaks.wins.length || '–'}</b><span>wins in a row</span></button><button type="button" className="fact linkish" onClick={() => openDrill({ title: 'Longest observed run of losses', ids: d.streaks.losses.ids, excluded: d.streaks.excluded })}><b>{d.streaks.losses.length || '–'}</b><span>losses in a row</span></button></div>
            <p className="soft" style={{ marginTop: 14 }}>From {plural(d.streaks.n, 'trade')} with a known result and exit day{d.streaks.same_day_ties ? `; ${d.streaks.same_day_ties} closed on the same day as another, so their order is uncertain` : ''}.</p>
          </Section>
        </div>
        <Section title="What he does with a trade" note="Counted only where he writes about it. If an issue does not mention an added position, that does not prove there was none.">
          <UsageMeters theme="dark" accent="#c9ccb8" title="Documented behaviour" items={d.behaviour.map((b) => ({ label: b.label, used: b.count, limit: b.n }))} onItemClick={(_, i) => openDrill({ title: d.behaviour[i].label, ids: d.behaviour[i].ids, note: `${d.behaviour[i].count} of ${d.behaviour[i].n} ${d.behaviour[i].against}` })} />
        </Section>
        {d.claims.length > 0 && <Section title="What he claims himself" note="His own statements about his results, kept apart from everything calculated above. The archive cannot check them."><div className="cols three">{d.claims.map((c) => <Claim key={c.id} id={c.id} />)}</div></Section>}
        {period.active && <p className="soft">Years count by {values.date_basis === 'exit' ? 'sale' : values.date_basis === 'first_report' ? 'first mention' : 'purchase'} date, so a trade that runs into the next year is counted once.{values.date_basis === 'exit' || values.date_basis === 'first_report' ? '' : ' When the letters do not give the day of the purchase, the first mention counts.'}</p>}
      </>}</Load>
      {!any && <Areas />}
    </Page>
  );
}

import type { Rec } from '../lib/types';
function Claim({ id }: { id: string }) {
  const q = useApi<Rec>(`/records/${id}`);
  return <Load q={q} lines={2}>{(r) => <div className="stack tight">{r.cites[0] && <Quote cite={r.cites[0]} size="s" />}<p className="soft">{r.statement}</p></div>}</Load>;
}

function Groups({ groups, onPick, onTrades }: { groups: Record<string, Breakdown>; onPick: (by: string, key: string) => void; onTrades: (title: string, ids: string[]) => void }) {
  const [by, setBy] = useParam('by', 'year');
  const g = groups[by] ?? groups.year;
  const widest = Math.max(1, ...g.rows.map((r) => Math.abs(r.average_return ?? 0)));
  const row = (r: Breakdown['total'], total = false) => (
    <tr key={r.key} className={total ? 'total' : ''}>
      <td>{total || r.key === 'none' ? <button type="button" className="linkish" onClick={() => onTrades(r.name, r.ids)}>{r.name}</button> : <button type="button" className="linkish" onClick={() => onPick(by, r.key)}>{r.name}</button>}</td>
      <td className="n">{r.trades}</td><td className="n">{r.wins}</td><td className="n">{r.losses}</td><td className="n">{r.breakevens || ''}</td><td className="n">{r.undecided || ''}</td>
      <td className="n">{r.win_rate == null ? <span className="value none">{'–'}</span> : <>{pct(r.win_rate, { digits: 0 })}{r.decided < 10 && <small title="Fewer than ten trades prove little."> of {r.decided}</small>}</>}</td>
      <td className="n">{unit(r.average_return, 'percent', true)}{r.average_return != null && <small> ({r.with_return})</small>}</td>
      <td className="spark" aria-hidden>{r.average_return != null && <i style={{ [r.average_return >= 0 ? 'left' : 'right']: '50%', width: `${(Math.min(1, Math.abs(r.average_return) / widest)) * 50}%`, background: r.average_return >= 0 ? 'var(--win)' : 'var(--loss)' }} />}</td>
      <td className="n">{rr(r.average_r)}{r.average_r != null && <small> ({r.with_r})</small>}</td>
    </tr>
  );
  return (
    <Section title="Where it worked and where it did not" note="Small groups prove little. The number in brackets is how many trades an average rests on." right={<Choice label="Group by" value={by} onChange={setBy} options={GROUPS.map(([id, name]) => ({ id, name }))} />}>
      <div className="table-wrap"><table className="groups"><thead><tr><th>{GROUPS.find(([k]) => k === by)?.[1]}</th><th className="n">Trades</th><th className="n"><OutcomeMark outcome="win" /></th><th className="n"><OutcomeMark outcome="loss" /></th><th className="n">Even</th><th className="n">Unknown</th><th className="n">Win rate</th><th className="n">Average return</th><th /><th className="n">Average R</th></tr></thead><tbody>{g.rows.map((r) => row(r))}{row(g.total, true)}</tbody></table></div>
      {g.note && <p className="soft">{cap(g.note)}</p>}
      {by === 'regime' && <p className="soft">The market is his own latest reading in the 30 days before he bought. Nothing written later is used. <Go to="/market">See his market notes</Go></p>}
    </Section>
  );
}
