import { useApp } from '../lib/app';
import { useApi } from '../lib/api';
import { YearColumns } from '../charts/basic';
import { TradeLine } from '../kit/trades';
import { Load, NotRead, nothingRead, OutcomeMark, Page, Quote, RecordCard, Rise, Section } from '../kit/ui';
import { day, num, plural, topicPath } from '../lib/format';
import { Go, useGo, usePeriod, useSetPeriod } from '../lib/period';
import { useTheme } from '../lib/theme';
import type { Counts, Integration, Precision, Principle, Rec, Topic, Trade } from '../lib/types';
import ConversionFunnel from '../notion/ConversionFunnel';
import PetalChart from '../notion/PetalChart';
import PromoCards, { type Promo } from '../notion/PromoCards';
import { AddNewsletters, Readiness } from './Add';
import { ShortAnswers, YearsAtAGlance, type Short, type YearLine } from '../kit/written';
import { InTextList, type InText } from './Stocks';

interface Data {
  coverage: { files: { total: number; by_status: Record<string, number> }; issues: { distinct_issues: number; first: string | null; last: string | null; pages: number; words: number; undated: number }; funnel: { label: string; value: number }[]; trade_funnel: { label: string; value: number }[]; reading: { passages: number; unread: number } };
  integrations: Integration[]; counts: Counts; setups: Topic[]; rules: Principle[]; survival: Rec[]; market: Rec[]; passage: Rec | null; on_this_day: { id: string; date: string; date_precision?: Precision }[]; notable: { gains: Trade[]; losses: Trade[] }; outcomes: Record<string, Record<string, number>>; study: Record<string, number>; short: Short | null; portraits: YearLine[];
}

const DOORS = [
  ['What did he do?', '/trades', 'Every documented trade, from the first mention to the last.'],
  ['Why did he do it?', '/decisions', 'His reasons for buying, waiting, adding and getting out.'],
  ['How does he work?', '/method', 'Setups, entries, stops and size, in his own terms.'],
  ['When did it change?', '/evolution', 'Year by year, and any two periods side by side.'],
  ['What can I learn?', '/learn', 'Cards, quizzes and real decisions to think through.'],
];

export function Overview() {
  const { state } = useApp();
  if (state && !state.issues) return <FirstRun />;
  if (state && nothingRead(state)) return <Unread />;
  return <Filled />;
}

function Filled() {
  const { state } = useApp();
  const theme = useTheme(), go = useGo(), period = usePeriod(), set = useSetPeriod();
  const q = useApi<Data>('/overview', undefined, { period: true });
  return (
    <Load q={q} lines={10}>{(d) => {
      const c = d.counts, i = d.coverage.issues;
      const first = Number((state?.first ?? i.first ?? '2000').slice(0, 4)), last = Number((state?.last ?? i.last ?? '2000').slice(0, 4));
      const years = Array.from({ length: last - first + 1 }, (_, n) => first + n), dated = new Set(Object.keys(state?.months ?? {}).map((m) => Number(m.slice(0, 4)))), empty = new Set(years.filter((y) => !dated.has(y)));
      const questions = Object.values(state?.review ?? {}).reduce((a, b) => a + b, 0);
      const next: Promo[] = [];
      if (state?.due) next.push({ id: 'due', title: `${plural(state.due, 'study card')} due today`, body: 'Cards come back just before you would forget them.', cta: 'Review them', icon: 'live' });
      else if (d.study.flashcard) next.push({ id: 'learn', title: `${plural(Object.values(d.study).reduce((a, b) => a + b, 0), 'exercise')} made from his own words`, body: 'Flashcards, quizzes, decisions he faced and charts to read.', cta: 'Start practising', icon: 'sparkle' });
      if (questions) next.push({ id: 'review', title: `${plural(questions, 'open question')} about the data`, body: 'Doubtful dates, links and prices that need your eye.', cta: 'Look at them', icon: 'templates' });
      const waiting = d.integrations.find((x) => x.key === 'ai' && (x.waiting_issues ?? 0) > 0);
      if (waiting) next.push({ id: 'ai', title: `${plural(waiting.waiting_issues!, 'issue')} not read for meaning yet`, body: waiting.ready ? 'AI reading is ready to start.' : 'AI reading is switched off. Search and the originals work without it.', cta: 'See how', icon: 'release' });
      return (
        <Page area="Overview" facts={[`${num(i.distinct_issues)} issues`, `${day(i.first)} to ${day(i.last)}`, period.active && `showing ${period.label}`]} title={`${first} to ${last}, in his own words`}
          intro="A study copy of Dan Zanger’s newsletters. Every figure on these pages leads back to the sentence it came from.">
          {d.passage && <Rise className="opening"><Quote cite={d.passage.cites[0]} size="xl" /><p className="soft">{d.passage.topics[0] ? <>One passage a day. Today: <Go to={topicPath(d.passage.topics[0])}>{d.passage.topics[0].name.toLowerCase()}</Go>.</> : 'One passage a day.'}</p></Rise>}

          {d.short ? <ShortAnswers short={d.short} /> : <nav className="doors" aria-label="Where to start">{DOORS.map(([q_, to, text]) => <Go key={to} to={to}><b>{q_}</b><span>{text}</span></Go>)}</nav>}
          {!!d.portraits.length && <Section title="How he saw the market, and when he stood aside" note="Open a year for its portrait." right={<Go to="/study#cases" className="btn">Cases to think through</Go>}><YearsAtAGlance years={d.portraits} /></Section>}

          <Section title="His documented trades" note="Only what the newsletters tell. He may have made trades he never wrote about, so this is not his track record." right={<Go to="/performance" className="btn">All statistics</Go>}>
            <div className="cols wide-left">
              <YearColumns data={d.outcomes} years={years} empty={empty} onPick={(y) => set(String(y), String(y))} />
              <div className="facts">
                <div className="fact"><b>{num(c.episodes)}</b><span>documented trades</span></div><div className="fact"><b>{num(c.wins)}</b><span><OutcomeMark outcome="win" /></span></div><div className="fact"><b>{num(c.losses)}</b><span><OutcomeMark outcome="loss" /></span></div>
                <div className="fact"><b>{num(c.breakevens)}</b><span><OutcomeMark outcome="breakeven" /></span></div><div className="fact"><b>{num(c.outcome_unknown)}</b><span><OutcomeMark outcome="unknown" /></span></div><div className="fact"><b>{num(Object.values(c.ideas).reduce((a, b) => a + b, 0))}</b><span>ideas, kept apart</span></div>
              </div>
            </div>
          </Section>

          <div className="cols wide-right">
            <PetalChart theme={theme} accent={theme === 'dark' ? '#c9ccb8' : '#3b4330'} title="Setups he talks about" unit="times named, once per issue" period={period.label} petals={d.setups.map((s) => ({ label: s.name, value: Math.max(s.wording, s.issues) }))} onOpen={(p) => { const s = d.setups.find((x) => x.name === p.label); if (s) go(topicPath(s)); }} />
            <Section plain title="What he keeps repeating" note="Counted once per issue. Repeating a rule shows that he believed it, not that it works." right={<Go to="/lessons" className="btn">All rules</Go>}>
              <ol className="rules">{d.rules.map((r) => <li key={r.id}><Go to={`/lessons/rule/${r.id}`}><span className="rule-text">{r.basis === 'his_words' ? <mark>{r.statement}</mark> : r.statement}</span><small>{plural(r.issues, 'issue')}, {r.years[0]} to {r.years[r.years.length - 1]}</small></Go></li>)}</ol>
              {!d.rules.length && <p className="soft">A rule appears here once he has said it in at least two issues.</p>}
            </Section>
          </div>

          {d.survival.length > 0 && <Section title="When he stops trading" note="Cash and survival is the part he returns to in every bad market." right={<Go to="/cash" className="btn">Cash and survival</Go>}><div className="cols three">{d.survival.map((r, n) => <Rise key={r.id} delay={n * 90}><RecordCard r={r} quiet /></Rise>)}</div></Section>}

          <div className="cols">
            <Section title="Largest results either way" note="Among trades with both prices documented. The losses teach as much.">{d.notable.gains.map((t) => <TradeLine key={t.id} t={t} />)}{d.notable.losses.map((t) => <TradeLine key={t.id} t={t} />)}{!d.notable.gains.length && !d.notable.losses.length && <p className="soft">No trade in this period documents both prices.</p>}</Section>
            <Section title="Next">
              <PromoCards theme={theme} accent={theme === 'dark' ? '#c9ccb8' : '#3b4330'} promos={next} restorable={false} onAction={(p) => go({ due: '/learn/session?mode=due', learn: '/learn', review: '/quality#review', ai: '/quality#setup' }[p.id]!)} key={next.map((n) => n.id).join()} />
              {d.on_this_day.length > 0 && <div className="onthisday"><h3>Around this day</h3>{d.on_this_day.map((o) => <Go key={o.id} to={`/archive/${o.id}`} className="tag">{day(o.date)}</Go>)}</div>}
            </Section>
          </div>

          <Section title="From paper to numbers" note="How much of the archive reaches each step. Nothing is dropped in silence: every file and trade that stops short has its reason listed." right={<Go to="/quality" className="btn">Coverage and quality</Go>}>
            <div className="cols"><ConversionFunnel theme="dark" accent="#c9ccb8" title="Newsletters" noun="issues" stages={d.coverage.funnel} mode="overall" /><ConversionFunnel theme="dark" accent="#c9ccb8" title="Trades" noun="trades" stages={d.coverage.trade_funnel} mode="overall" /></div>
          </Section>
        </Page>
      );
    }}</Load>
  );
}

/** The letters are in, the AI has not read them. Everything that works without it, and nothing that would look like a zero. */
function Unread() {
  const { state } = useApp();
  const theme = useTheme(), go = useGo(), period = usePeriod();
  const q = useApi<Data>('/overview', undefined, { period: true }), stocks = useApi<{ in_text: InText[] }>('/stocks', { limit: 1 }, { period: true });
  return (
    <Page area="Overview" facts={[`${num(state!.issues)} issues`, `${day(state!.first ? `${state!.first}-01` : null, 'month')} to ${day(state!.last ? `${state!.last}-01` : null, 'month')}`]} title="The letters are in. Reading them comes next" intro="You can open every issue and search every word now. What he traded, why, and what he believed is read out in a second step."
      actions={<><Go to="/archive" className="btn solid">Open the newsletters</Go></>}>
      <div className="cols wide-left" style={{ marginBottom: 20 }}><NotRead what="his trades and rules" /><Readiness /></div>
      <Load q={q} lines={8}>{(d) => <>
        <div className="cols wide-right">
          <PetalChart theme={theme} accent={theme === 'dark' ? '#c9ccb8' : '#3b4330'} title="Setups named in the text" unit="times named, once per issue" period={period.label} petals={d.setups.map((s) => ({ label: s.name, value: s.wording }))} onOpen={(p) => { const s = d.setups.find((x) => x.name === p.label); if (s) go(`/search?term=${encodeURIComponent(s.id)}`); }} />
          <div>{!!stocks.data?.in_text.length && <InTextList rows={stocks.data.in_text.slice(0, 40)} />}{d.on_this_day.length > 0 && <div className="onthisday"><h3>Around this day</h3>{d.on_this_day.map((o) => <Go key={o.id} to={`/archive/${o.id}`} className="tag">{day(o.date)}</Go>)}</div>}</div>
        </div>
        <Section title="From paper to text" note="Every file is listed, with the reason when it stops short." right={<Go to="/quality" className="btn">Coverage and quality</Go>}><ConversionFunnel theme="dark" accent="#c9ccb8" title="Newsletters" noun="issues" stages={d.coverage.funnel} mode="overall" /></Section>
      </>}</Load>
    </Page>
  );
}

function FirstRun() {
  const { state } = useApp();
  return (
    <Page area="Overview" facts={['no newsletters yet', state?.ai.sends_data ? 'AI reading is on and sends text to Anthropic' : 'everything stays on this computer']} title="The archive is empty, and ready to read" intro="Add the newsletters and this site fills itself: every trade with its history, every rule with its dates, every quotation linked to the page it came from. Until then nothing is shown, because nothing is made up.">
      <div className="cols wide-left"><AddNewsletters /><Readiness /></div>
      <Section title="What happens to a newsletter">
        <ol className="steps">{[['Found', 'Every file in the archive folder is listed with a fingerprint. Originals are never changed, moved or renamed.'], ['Read', 'Text is taken from PDFs, Word files, web pages and e-mails. Scans are read on this computer.'], ['Understood', 'With AI switched on, each issue is searched for trades, reasons, rules, market views and more. A quotation that is not on the page is refused.'], ['Linked', 'Updates about one position become one trade. Doubtful links wait for you.'], ['Counted', 'Returns, R and win rates are calculated by tested code, never by the AI, with the reason whenever something is missing.']].map(([t, x], n) => <li key={t}><b>{n + 1}</b><div><h3>{t}</h3><p>{x}</p></div></li>)}</ol>
      </Section>
    </Page>
  );
}
