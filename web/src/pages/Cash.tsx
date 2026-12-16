import { MarketBand, MonthBand, type Month, type Reading } from '../charts/MarketBand';
import { BarList } from '../charts/basic';
import { Fold, Load, NoneHere, OutcomeMark, Page, Quote, RecordCard, Section, StatTile } from '../kit/ui';
import { get, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { num, pct, plural, topicPath } from '../lib/format';
import { Go, useGo, usePeriod } from '../lib/period';
import type { Breakdown, Rec, Stat, Topic } from '../lib/types';

interface Bucket { total: number; items: Rec[] }
interface Data { groups: Record<'advice' | 'actions' | 'warnings' | 'reentry' | 'views', Bucket>; exposures: (Reading & { issue_id: string; move: string })[]; signals: { signal: string; issues: number }[]; by_market: Breakdown; losses: { id: string; symbol: string; date: string; exit_date: string | null }[]; months: Month[]; known: number; unknown: number; topics: Topic[]; note: string }

export function Cash() {
  const q = useApi<Data>('/cash', undefined, { period: true });
  const go = useGo(), { openCite, state } = useApp(), period = usePeriod();
  const read = async (id: string) => { const r = await get<Rec>(`/records/${id}`); if (r.cites[0]) openCite(r.cites[0]); };
  return (
    <Load q={q} lines={12}>{(d) => {
      const g = d.groups, lead = g.warnings.items[0] ?? g.advice.items[0];
      const nothing = !Object.values(g).some((x) => x.total) && !d.exposures.length && !d.months.length;
      return (
        <Page area="Cash and survival" title="Staying alive between good markets" intro="When he stops, how far he pulls back, what warns him and what brings him back. What he advises and what he says he did are kept apart.">
          {nothing ? <NoneHere what="words about cash" /> : <>
            <div className="plate survival">
              {lead?.cites[0] && <Quote cite={lead.cites[0]} size="xl" />}
              {d.months.length > 0 && <><h3>How much was invested, when he says so</h3><MonthBand months={d.months} trades={d.losses.map((l) => ({ ...l, outcome: 'loss' }))} onMonth={(m) => go(`/cash?from=${m.slice(0, 4)}&to=${m.slice(0, 4)}`)} /><p className="soft">Stated in {plural(d.known, 'reading')}, not stated in {num(d.unknown)}. {d.note}</p></>}
              {d.exposures.length > 0 && <><h3>How much was invested, when he says so</h3><MarketBand readings={d.exposures.map((e) => ({ ...e, regimes: [] }))} trades={d.losses.map((l) => ({ ...l, outcome: 'loss' }))} gaps={state?.gaps} onRead={(id) => void read(id)} onTrade={(id) => go(`/trades/${id}`)} />
                <p className="soft">Stated in {plural(d.known, 'reading')}, not stated in {num(d.unknown)}. {d.note} The marks in the last row are trades that ended in a loss, placed at the purchase.</p></>}
            </div>
            <div className="cols">
              <Pillar title="What he advises" note="Said to his readers." b={g.advice} /><Pillar title="What he says he did" note="Only where he reports it himself." b={g.actions} none="He does not report his own cash moves in these issues." />
              <Pillar title="What warns him" note="Warnings, rants and signs of trouble." b={g.warnings} /><Pillar title="What brings him back" note="Conditions for trading again." b={g.reentry} none="No condition for coming back is stated in these issues." />
            </div>
            <div className="cols">
              {d.signals.length > 0 && <Section title="Signals he names" note="Counted once per issue."><BarList rows={d.signals.map((s) => ({ id: s.signal, name: s.signal, value: s.issues }))} onPick={(id) => go(`/search?q=${encodeURIComponent(id)}`)} /></Section>}
              <Section title="Trades by the market he saw" note="His own reading in the 30 days before he bought.">
                <div className="table-wrap"><table><thead><tr><th>Market</th><th className="n">Trades</th><th className="n"><OutcomeMark outcome="win" /></th><th className="n"><OutcomeMark outcome="loss" /></th><th className="n">Win rate</th><th className="n">Average return</th></tr></thead><tbody>{d.by_market.rows.map((r) => <tr key={r.key}><td>{r.key === 'none' ? r.name : <Go to={topicPath({ id: r.key, kind: 'regime' })}>{r.name}</Go>}</td><td className="n">{r.trades}</td><td className="n">{r.wins}</td><td className="n">{r.losses}</td><td className="n">{pct(r.win_rate, { digits: 0 })}</td><td className="n">{pct(r.average_return, { signed: true })}</td></tr>)}</tbody></table></div>
                <p className="soft">Documented trades only. A market in which he did not trade leaves no row here, and that restraint is the point of this page.</p>
              </Section>
            </div>
            {g.views.total > 0 && <Section title="Other remarks"><Fold title="Show them" count={g.views.items.length}>{g.views.items.map((r) => <RecordCard key={r.id} r={r} />)}</Fold></Section>}
            <Section title="By topic"><div className="tags">{d.topics.map((t) => <Go key={t.id} to={topicPath(t)} className="tag">{t.name}<small> {t.issues || t.wording}</small></Go>)}</div></Section>
            {period.active && <p className="soft">A stretch without any issue is a gap in the archive. It says nothing about what he did.</p>}
          </>}
        </Page>
      );
    }}</Load>
  );
}

function Pillar({ title, note, b, none }: { title: string; note: string; b: Bucket; none?: string }) {
  return <Section title={title} note={note}>{b.items.slice(0, 3).map((r) => <RecordCard key={r.id} r={r.also ? { ...r, times: r.also.length + 1 } : r} />)}{b.items.length > 3 && <Fold title="Show the rest" count={b.items.length - 3}>{b.items.slice(3).map((r) => <RecordCard key={r.id} r={r} />)}</Fold>}{!b.items.length && <p className="soft">{none ?? 'Nothing in these issues.'}</p>}</Section>;
}
export type { Stat };
