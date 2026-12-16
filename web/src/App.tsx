import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import { Route, Routes, useLocation } from 'react-router-dom';
import { YearRuler } from './charts/YearRuler';
import { Layers } from './kit/evidence';
import { I, Layer, Loading, nothingRead, Page, Wrong } from './kit/ui';
import { get, post, useApi } from './lib/api';
import { AppProvider, useApp } from './lib/app';
import { cap, KINDS, num } from './lib/format';
import { Go, useGo } from './lib/period';
import { setTheme, useTheme } from './lib/theme';
import { Overview } from './pages/Overview';

const page = <T extends string>(load: () => Promise<Record<T, () => ReactNode>>, name: T) => lazy(async () => ({ default: (await load())[name] }));
const Archive = page(() => import('./pages/Archive'), 'Archive'), Reader = page(() => import('./pages/Archive'), 'Reader');
const Trades = page(() => import('./pages/Trades'), 'Trades'), TradePage = page(() => import('./pages/TradePage'), 'TradePage');
const Performance = page(() => import('./pages/Performance'), 'Performance'), Compare = page(() => import('./pages/Compare'), 'Compare'), Cases = page(() => import('./pages/Cases'), 'Cases');
const Method = page(() => import('./pages/Topics'), 'Method'), Mind = page(() => import('./pages/Topics'), 'Mind'), TopicPage = page(() => import('./pages/Topics'), 'TopicPage');
const Market = page(() => import('./pages/Market'), 'Market'), Cash = page(() => import('./pages/Cash'), 'Cash');
const Lessons = page(() => import('./pages/Lessons'), 'Lessons'), Rule = page(() => import('./pages/Lessons'), 'Rule'), Decisions = page(() => import('./pages/Lessons'), 'Decisions');
const Evolution = page(() => import('./pages/Evolution'), 'Evolution'), Stocks = page(() => import('./pages/Stocks'), 'Stocks'), StockPage = page(() => import('./pages/Stocks'), 'StockPage');
const Graph = page(() => import('./pages/Graph'), 'Graph'), Ask = page(() => import('./pages/Ask'), 'Ask'), Search = page(() => import('./pages/Search'), 'Search');
const Study = page(() => import('./pages/Study'), 'Study'), YearPortrait = page(() => import('./pages/Study'), 'YearPortrait'), CaseStudy = page(() => import('./pages/Study'), 'CaseStudy');
const Learn = page(() => import('./pages/Learn'), 'Learn'), Session = page(() => import('./pages/Learn'), 'Session'), Quality = page(() => import('./pages/Quality'), 'Quality');

export const NAV: { group: string; items: [string, string][] }[] = [
  { group: 'Study', items: [['/', 'Overview'], ['/study', 'The study'], ['/ask', 'Ask the archive'], ['/learn', 'Practice']] },
  { group: 'How he thinks', items: [['/method', 'Method and setups'], ['/decisions', 'Decisions'], ['/mind', 'Psychology'], ['/cash', 'Cash and survival'], ['/lessons', 'Lessons and rules']] },
  { group: 'What he did', items: [['/trades', 'Trades'], ['/performance', 'Performance'], ['/compare', 'Winners and losers'], ['/cases', 'Cases and charts']] },
  { group: 'When and where', items: [['/market', 'Market'], ['/stocks', 'Stocks and sectors'], ['/evolution', 'Years and change']] },
  { group: 'The source', items: [['/archive', 'Newsletters'], ['/graph', 'Connections'], ['/quality', 'Coverage and quality']] },
];
/** Pages where the year ruler filters what is shown. Elsewhere it would promise something it does not do. */
const RULED = /^\/($|archive$|trades$|performance|compare|cases|method|mind|cash|market|decisions|lessons($|\/topic)|sectors|stocks$|search|evolution)/;

/** Pages built from what was read out of the letters, as opposed to the letters themselves. */
const COUNTS = /^\/($|trades|performance|compare|cases|method|mind|cash|market|decisions|lessons|sectors|stocks|evolution|graph|learn)/;

function Rail({ onPick }: { onPick?: () => void }) {
  const { pathname } = useLocation();
  const { state } = useApp();
  const theme = useTheme();
  const open = (state?.review.high ?? 0) + (state?.review.medium ?? 0) + (state?.review.low ?? 0);
  const badge: Record<string, number | undefined> = { '/learn': state?.due || undefined, '/quality': open || undefined };
  const here = (to: string) => (to === '/' ? pathname === '/' : pathname === to || pathname.startsWith(`${to}/`) || (to === '/stocks' && pathname.startsWith('/sectors')));
  return (
    <>
      <Go to="/" className="brand" onClick={onPick}><img src="/mark.svg" alt="" /><span><b>Dan Zanger Archive</b><small>{state?.synthetic ? 'test workspace' : 'private research copy'}</small></span></Go>
      {NAV.map((g) => <div className="rail-group" key={g.group}><span>{g.group}</span>{g.items.map(([to, name]) => <Go key={to} to={to} onClick={onPick} className={`nav${here(to) ? ' active' : ''}`} aria-current={here(to) ? 'page' : undefined}>{name}{badge[to] && <small aria-label={to === '/learn' ? 'due today' : 'open questions'}>{badge[to]}</small>}</Go>)}</div>)}
      <div className="rail-foot"><button type="button" className="icon" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} aria-label={theme === 'dark' ? 'Switch to the light theme' : 'Switch to the night theme'}><I name={theme === 'dark' ? 'sun' : 'moon'} /></button>{state?.run?.status === 'running' ? <Go to="/quality#run">{state.run.command.startsWith('process') ? 'Reading newsletters' : 'Recalculating'}</Go> : <span>{theme === 'dark' ? 'Night' : 'Light'}</span>}{state?.password && <button type="button" className="linkish" style={{ marginLeft: 'auto' }} onClick={() => void post('/logout', {}).finally(() => window.dispatchEvent(new Event('zantr-signed-out')))}>Sign out</button>}</div>
    </>
  );
}

interface Hit { type: string; id: string; label: string; detail: string | null }
function QuickSearch({ open, onClose }: { open: boolean; onClose: () => void }) {
  const go = useGo();
  const [text, setText] = useState('');
  const q = useApi<{ items: Hit[] }>('/suggest', { q: text }, { enabled: open && text.trim().length > 0 });
  const to = (h: Hit) => (h.type === 'stock' ? `/stocks/${h.id}` : h.type === 'issue' ? `/archive/${h.id}` : `/${{ psychology: 'mind', cash: 'cash', regime: 'market', market_topic: 'market', lesson: 'lessons', sector: 'sectors', industry: 'sectors', theme: 'sectors' }[h.detail ?? ''] ?? 'method'}/topic/${h.id}`);
  const leave = (path: string) => { onClose(); setText(''); go(path); };
  return (
    <Layer open={open} onClose={onClose} title="Find something">
      <form onSubmit={(e) => { e.preventDefault(); if (text.trim()) leave(`/search?q=${encodeURIComponent(text.trim())}`); }} className="quick">
        <input autoFocus className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder="A stock, a topic, a date, or words he used" aria-label="Find something" />
        <ul>{text.trim() && q.data?.items.map((h) => <li key={`${h.type}${h.id}`}><button type="button" onClick={() => leave(to(h))}><b className={h.type === 'stock' ? 'ticker' : ''}>{h.label}</b><span>{h.type === 'topic' ? KINDS[h.detail ?? ''] ?? cap(h.detail ?? '') : h.detail}</span></button></li>)}
          {text.trim() && <li><button type="submit"><b>{`Search the newsletters for “${text.trim()}”`}</b><I name="arrow" size={14} /></button></li>}</ul>
      </form>
    </Layer>
  );
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  return (
    <main className="signin"><form className="paper" onSubmit={async (e) => { e.preventDefault(); setBusy(true); try { await post('/login', { password }); onDone(); } catch (x) { setError((x as Error).message); } setBusy(false); }}>
      <img src="/mark.svg" alt="" width={40} /><h1>Dan Zanger Archive</h1><p className="soft">This archive is private.</p>
      <label>Password<input className="field" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus /></label>
      {error && <p role="alert">{error}</p>}<button type="submit" className="btn solid" disabled={busy || !password}>Open the archive</button>
    </form></main>
  );
}

class Catch extends Component<{ children: ReactNode; at: string }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidUpdate(before: { at: string }) { if (before.at !== this.props.at && this.state.error) this.setState({ error: null }); }
  render() { return this.state.error ? <Page area="Error" title="This page stopped working"><Wrong error={this.state.error} retry={() => this.setState({ error: null })} /></Page> : this.props.children; }
}

function Shell() {
  const { pathname, hash } = useLocation();
  const { state, error, refresh } = useApp();
  const theme = useTheme();
  const [menu, setMenu] = useState(false), [find, setFind] = useState(false);
  useEffect(() => { if (!hash) window.scrollTo(0, 0); }, [pathname, hash]);
  useEffect(() => { if (!hash) return; let tries = 0; const t = setInterval(() => { const el = document.getElementById(hash.slice(1)); if (el || ++tries > 25) { clearInterval(t); el?.scrollIntoView(); } }, 80); return () => clearInterval(t); }, [hash, pathname]);
  useEffect(() => {
    const key = (e: globalThis.KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setFind(true); } if (e.key === '/' && !(e.target as HTMLElement).closest('input, textarea, select, dialog')) { e.preventDefault(); setFind(true); } };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, []);
  const ruled = RULED.test(pathname) && !!state?.first;
  return (
    <>
      {state?.synthetic && <div className="testbar"><b>Test workspace.</b> Every newsletter, stock, price and quotation here is invented to check the software. Nothing on these pages is Dan Zanger.</div>}
      <div className="shell">
        <nav className="rail" aria-label="Areas"><Rail /></nav>
        <div className="main">
          <div className="mobile-bar"><button type="button" className="icon" aria-label="Open the menu" onClick={() => setMenu(true)}><I name="menu" size={20} /></button><Go to="/">Dan Zanger Archive</Go><button type="button" className="icon" aria-label="Search" onClick={() => setFind(true)}><I name="search" size={18} /></button></div>
          <div className={`top${ruled ? '' : ' bare'}`}>
            <div>{ruled && <YearRuler state={state!} />}</div>
            <div className="top-tools"><button type="button" className="searchkey" onClick={() => setFind(true)}><I name="search" size={14} />Find<kbd>{navigator.platform.includes('Mac') ? '⌘K' : 'Ctrl K'}</kbd></button></div>
          </div>
          <main className="content" id="content">
            {error && !state && <Wrong error={error} retry={refresh} />}
            {state && COUNTS.test(pathname) && state.unread > 0 && !nothingRead(state) && <p className="partial"><b>{num(state.issues - state.unread - state.unreadable)} of {num(state.issues)}</b> issues have been read for meaning so far. What you see here comes from those, so a gap may only mean “not read yet”. <Go to="/quality#run">See the progress</Go></p>}
            {state && COUNTS.test(pathname) && state.unread === 0 && state.first_readings > 0 && <p className="partial"><b>{num(state.first_readings)} of {num(state.issues)}</b> issues have only had a first, quick reading. The careful one follows and corrects it. <Go to="/quality#run">See the progress</Go></p>}
            <Catch at={pathname}>
              <Suspense fallback={<div className="page-wait"><Loading /></div>}>
                <Routes>
                  <Route path="/" element={<Overview />} />
                  <Route path="/archive" element={<Archive />} /><Route path="/archive/:id" element={<Reader />} />
                  <Route path="/trades" element={<Trades />} /><Route path="/trades/:id" element={<TradePage />} />
                  <Route path="/performance" element={<Performance />} /><Route path="/compare" element={<Compare />} /><Route path="/cases" element={<Cases />} />
                  <Route path="/method" element={<Method />} /><Route path="/mind" element={<Mind />} />
                  {['method', 'mind', 'cash', 'market', 'lessons', 'sectors'].map((a) => <Route key={a} path={`/${a}/topic/:id`} element={<TopicPage />} />)}
                  <Route path="/market" element={<Market />} /><Route path="/cash" element={<Cash />} /><Route path="/decisions" element={<Decisions />} />
                  <Route path="/lessons" element={<Lessons />} /><Route path="/lessons/rule/:id" element={<Rule />} />
                  <Route path="/evolution" element={<Evolution />} /><Route path="/stocks" element={<Stocks />} /><Route path="/stocks/:id" element={<StockPage />} />
                  <Route path="/graph" element={<Graph />} /><Route path="/ask" element={<Ask />} /><Route path="/ask/:id" element={<Ask />} /><Route path="/search" element={<Search />} />
                  <Route path="/study" element={<Study />} /><Route path="/study/case/:id" element={<CaseStudy />} /><Route path="/study/:year" element={<YearPortrait />} />
                  <Route path="/learn" element={<Learn />} /><Route path="/learn/session" element={<Session />} /><Route path="/learn/item/:id" element={<Session />} />
                  <Route path="/quality" element={<Quality />} />
                  <Route path="*" element={<Page area="Not found" title="There is no page here" intro="The address may be old, or an issue was read again and its entry got a new one." actions={<Go to="/" className="btn solid">Go to the overview</Go>} />} />
                </Routes>
              </Suspense>
            </Catch>
          </main>
        </div>
      </div>
      <nav className="dock" aria-label="Main areas">{[['/', 'Overview'], ['/trades', 'Trades'], ['/ask', 'Ask'], ['/learn', 'Practice'], ['/archive', 'Issues']].map(([to, name]) => <Go key={to} to={to} aria-current={pathname === to ? 'page' : undefined}>{name}</Go>)}</nav>
      <Layer side open={menu} onClose={() => setMenu(false)} title="Areas"><nav className="menu">{menu && <Rail onPick={() => setMenu(false)} />}</nav></Layer>
      <QuickSearch open={find} onClose={() => setFind(false)} />
      <Layers />
      <span hidden data-theme-now={theme} />
    </>
  );
}

export function App() {
  const [session, setSession] = useState<'checking' | 'in' | 'out'>('checking');
  const check = () => get<{ needed: boolean; signed_in: boolean }>('/session').then((s) => setSession(s.signed_in ? 'in' : 'out')).catch(() => setSession('in'));
  useEffect(() => { void check(); const out = () => setSession('out'); window.addEventListener('zantr-signed-out', out); return () => window.removeEventListener('zantr-signed-out', out); }, []);
  if (session === 'checking') return <div className="content"><Loading lines={3} /></div>;
  if (session === 'out') return <SignIn onDone={() => setSession('in')} />;      // the address stays, so the page that was asked for opens
  return <AppProvider><Shell /></AppProvider>;
}
