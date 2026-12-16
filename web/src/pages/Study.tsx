import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { TradeLine } from '../kit/trades';
import { Empty, I, Load, Page, Rise, Section, STANCE } from '../kit/ui';
import { brief, CASE, CaseList, cited, From, PhaseBand, SAID, Say, slug, STAND, Text, YearList, YearsAtAGlance, type Block, type CaseLine, type Phase, type Piece, type Short, type Sources, type YearLine } from '../kit/written';
import { useApi } from '../lib/api';
import { day, plural } from '../lib/format';
import { Go } from '../lib/period';
import type { Trade } from '../lib/types';

interface StudyData { study: { short: Short['answers']; sections: { heading: string; paragraphs: { list: boolean; pieces: Piece[] }[] }[]; sources: Sources; by: string } | null; years: YearLine[]; cases: CaseLine[] }
interface YearData { year: string; headline: string; phases: Phase[]; blocks: Block[]; leaders: { name: string; stocks: string[]; text: string; cites: string[] }[]; changed: Block[]; sources: Sources; by: string; letters: number; stocks: Record<string, string>; trades: Trade[]; before: string | null; after: string | null }
interface CaseData { id: string; title: string; kind: string; decision: string; question: string; before: Block[]; then: Block[]; after: Block[]; lesson: Block[]; episode?: string; sources: Sources; by: string; number: number; of: number; before_id: string | null; after_id: string | null }


export function Study() {
  const q = useApi<StudyData>('/study');
  return (
    <Page area="The study" title="What he did, and what it teaches" intro="Written after reading every letter and putting the trades together. Each small number opens the sentence it rests on, so you can check every claim.">
      <Load q={q} lines={14}>{(d) => {
        if (!d.study && !d.years.length && !d.cases.length) return <Empty title="Nothing is written yet">The study belongs to the archive of the letters. It appears here once its files are in the data folder.</Empty>;
        let n = 0;
        return <>
          {d.study && <div className="study">
            <nav aria-label="Parts of the study">{d.study.sections.map((s) => <a key={s.heading} href={`#${slug(s.heading)}`}>{s.heading}</a>)}{!!d.years.length && <a href="#years">The years, one by one</a>}{!!d.cases.length && <a href="#cases">Cases to think through</a>}</nav>
            <article>{d.study.sections.map((s) => <section key={s.heading} id={slug(s.heading)}><h2>{s.heading}</h2>{s.paragraphs.map((p, i) => { const start = n + 1; n += cited(p.pieces, d.study!.sources); return <Text key={i} pieces={p.pieces} sources={d.study!.sources} from={start} className={p.list ? 'point' : undefined} />; })}</section>)}
              <p className="soft">Written by {d.study.by} on the basis of all letters. It describes the past and recommends nothing.</p></article>
          </div>}
          {!!d.years.length && <Section id="years" title="The years, one by one" note="How he saw the market, and when he stood aside."><YearsAtAGlance years={d.years} /><YearList years={d.years} /></Section>}
          {!!d.cases.length && <Section id="cases" title="Cases to think through" note="You see what he saw, decide for yourself, and only then read what he did."><CaseList cases={d.cases} /></Section>}
        </>;
      }}</Load>
    </Page>
  );
}

export function YearPortrait() {
  const { year = '' } = useParams();
  const q = useApi<YearData>(`/study/years/${year}`);
  return (
    <Load q={q} lines={14}>{(d) => (
      <Page area="The study" back={{ to: '/study', label: 'The study' }} facts={[plural(d.letters, 'letter'), plural(d.trades.length, 'documented trade')]} title={d.year} intro={d.headline}>
        <PhaseBand phases={d.phases} year={d.year} />
        <ol className="phases">{d.phases.map((p) => <li key={p.from}><div><b>{brief(p.from)} to {brief(p.to)}</b><span className={`stance ${p.market}`}>{STANCE[p.market] ?? 'Sideways'}</span><span className="soft">{STAND[p.stand]}{p.cash ? `: “${p.cash}”` : ''}</span></div><div><p>{p.text}</p><From cites={p.cites} sources={d.sources} /></div></li>)}</ol>
        <Section title="What stands out">{d.blocks.map((b, i) => <div key={i} className="said-row"><small>{SAID[b.kind]}</small><Say b={b} sources={d.sources} /></div>)}</Section>
        {!!d.leaders.length && <Section title="Groups and stocks that led"><div className="cols three">{d.leaders.map((g) => <div key={g.name} className="paper leader"><h3>{g.name}</h3><p className="tags">{g.stocks.map((s) => (d.stocks[s] ? <Go key={s} to={`/stocks/${d.stocks[s]}`} className="ticker">{s}</Go> : <span key={s} className="ticker">{s}</span>))}</p><p>{g.text}</p><From cites={g.cites} sources={d.sources} /></div>)}</div></Section>}
        {!!d.changed.length && <Section title="Different from the years before">{d.changed.map((b, i) => <div key={i} className="said-row"><small>{SAID[b.kind]}</small><Say b={b} sources={d.sources} years /></div>)}</Section>}
        {!!d.trades.length && <Section title={`Trades of ${d.year}`} right={<Go to={`/trades?from=${d.year}&to=${d.year}`} className="btn">All {d.trades.length}</Go>}><div className="cols">{[0, 1].map((k) => <div key={k}>{d.trades.filter((t) => t.outcome !== 'unknown' || d.trades.length < 13).slice(0, 12).filter((_, i) => i % 2 === k).map((t) => <TradeLine key={t.id} t={t} />)}</div>)}</div></Section>}
        <nav className="row between onward" aria-label="Other years">{d.before ? <Go to={`/study/${d.before}`} className="btn"><I name="back" size={14} />{d.before}</Go> : <span />}<span className="soft small">Written by {d.by}. Every statement was checked against its sentences.</span>{d.after ? <Go to={`/study/${d.after}`} className="btn">{d.after}<I name="arrow" size={14} /></Go> : <span />}</nav>
      </Page>
    )}</Load>
  );
}

export function CaseStudy() {
  const { id = '' } = useParams();
  return <OneCase key={id} id={id} />;
}

function OneCase({ id }: { id: string }) {
  const q = useApi<CaseData>(`/study/cases/${id}`);
  const key = `case-${id}`;
  const [step, setStep] = useState(0), [mine, setMine] = useState(() => { try { return localStorage.getItem(key) ?? ''; } catch { return ''; } });
  const keep = (v: string) => { setMine(v); try { if (v) localStorage.setItem(key, v); else localStorage.removeItem(key); } catch { /* private window: it stays on the page only */ } };
  const part = (title: string, rows: Block[], sources: Sources, note?: string) => <Section title={title} note={note}>{rows.map((b, i) => <Say key={i} b={b} sources={sources} years />)}</Section>;
  return (
    <Load q={q} lines={10}>{(d) => (
      <Page area="The study" back={{ to: '/study#cases', label: 'Cases to think through' }} facts={[`Case ${d.number} of ${d.of}`, day(d.decision)]} title={d.title}>
        <div className="case-study">
          {part('What he knew', d.before, d.sources, `Only letters up to ${day(d.decision)}.`)}
          <div className="plate think">
            <h2>{d.question || 'What would you do?'}</h2>
            <label htmlFor={`mine-${id}`}>Write it down before you look. It stays on this computer.</label>
            <textarea id={`mine-${id}`} className="field" rows={2} value={mine} onChange={(e) => keep(e.target.value)} placeholder="I would …" />
            {step === 0 && <button type="button" className="btn solid" onClick={() => setStep(1)}>Show what he did</button>}
          </div>
          {step > 0 && <Rise>{part('What he did', d.then, d.sources)}{step === 1 && <button type="button" className="btn solid" onClick={() => setStep(2)}>Show how it ended</button>}</Rise>}
          {step > 1 && <Rise>{part('How it ended', d.after, d.sources)}<p className="row"><span className={`case-kind ${d.kind}`}>{CASE[d.kind]}</span>{d.episode && <Go to={`/trades/${d.episode}`} className="btn">The trade, step by step</Go>}</p>{part('What to take from it', d.lesson, d.sources)}</Rise>}
        </div>
        <nav className="row between onward" aria-label="Other cases">{d.before_id ? <Go to={`/study/case/${d.before_id}`} className="btn"><I name="back" size={14} />Case {d.number - 1}</Go> : <span />}{d.after_id ? <Go to={`/study/case/${d.after_id}`} className="btn">Case {d.number + 1}<I name="arrow" size={14} /></Go> : <span />}</nav>
      </Page>
    )}</Load>
  );
}
