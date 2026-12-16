/**
 * Opens every page of a running site in the installed Chrome (its own empty, temporary profile, no window) and reports what a
 * reader would trip over: script errors, failed requests, requests to any other computer, text or controls wider than the screen, controls without a name,
 * dead links and empty pages. With --shots FOLDER it also saves a picture of each page.
 *
 *   node scripts/check-pages.mjs --base http://localhost:8421 [--shots folder] [--only /trades,/cash] [--width 1440] [--dark]
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { arg, openChrome, sleep } from './chrome.mjs';

const base = arg('base', 'http://localhost:8421'), shots = arg('shots'), width = Number(arg('width', 1440)), dark = process.argv.includes('--dark'), only = arg('only');
const json = async (path) => (await fetch(`${base}/api${path}`)).json();
async function routes() {
  if (only) return String(only).split(',');
  const list = ['/', '/study', '/study/2000', '/study/2011', '/study/2025', '/study/case/01', '/study/case/21', '/ask', '/learn', '/learn/session', '/learn/session?kind=quiz', '/learn/session?kind=scenario', '/learn/session?kind=chart', '/method', '/method?kind=method', '/decisions', '/decisions?tab=general', '/mind', '/cash', '/lessons', '/lessons?tab=library', '/lessons?tab=rants', '/trades', '/trades?kind=ideas', '/performance', '/performance?unit=R&by=regime', '/compare', '/cases', '/cases?tab=decide', '/cases?tab=charts', '/cases?tab=charts&view=table', '/market', '/stocks', '/stocks?tab=sectors', '/evolution', '/evolution?tab=compare', '/archive', '/archive?view=list', '/graph', '/quality', '/search', '/search?q=breakout', '/nowhere'];
  try {
    const trades = (await json('/trades?outcome=win&sort=quality&order=desc&quality=full&limit=1')).items, issues = (await json('/issues?limit=3')).items, rules = (await json('/principles?limit=1')).items, stocks = (await json('/stocks?limit=1')).items, topics = (await json('/topics?kind=setup,psychology,cash')).items;
    if (trades[0]) list.push(`/trades/${trades[0].id}`, `/trades/${trades[0].id}?view=case`, `/trades/${trades[0].id}?view=numbers`, `/graph?type=episode&id=${trades[0].id}`);
    if (issues[0]) list.push(`/archive/${issues[0].id}`);
    if (rules[0]) list.push(`/lessons/rule/${rules[0].id}`);
    if (stocks[0]) list.push(`/stocks/${stocks[0].id}`, `/graph?type=company&id=${stocks[0].id}`);
    for (const [kind, area] of [['setup', 'method'], ['psychology', 'mind'], ['cash', 'cash']]) { const t = topics.find((x) => x.kind === kind); if (t) list.push(`/${area}/topic/${t.id}`); }
  } catch (e) { console.warn(`Example pages were skipped: ${e.message}`); }
  return list;
}

const { send, size, evaluate, close, listeners } = await openChrome({ width, height: width < 700 ? 844 : 900, dark });

const LOOK = `(() => {
  const w = document.documentElement.clientWidth, out = { title: document.querySelector('h1')?.innerText ?? '', text: document.querySelector('main')?.innerText.length ?? 0, loading: !!document.querySelector('main .loading'), wrong: [...document.querySelectorAll('main .state.wrong')].map((e) => e.innerText), wide: [], unnamed: [], small: [], height: document.documentElement.scrollHeight, links: [...new Set([...document.querySelectorAll('a[href^="/"]')].map((a) => a.getAttribute('href')))] };
  const scrolls = (e) => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) { const o = getComputedStyle(p); if (/(auto|scroll|hidden|clip)/.test(o.overflowX)) return true; } return false; };
  if (document.documentElement.scrollWidth > w + 1) for (const e of document.querySelectorAll('body *')) { const r = e.getBoundingClientRect(); if (r.width && r.right > w + 1 && !scrolls(e)) { out.wide.push((e.className?.baseVal ?? e.className ?? e.tagName) + ' ' + Math.round(r.right - w) + 'px'); if (out.wide.length > 4) break; } }
  for (const e of document.querySelectorAll('button, a, input, select, textarea, [role=button], [role=radio], [role=slider]')) { if (!e.offsetParent && e.tagName !== 'g') continue; const name = e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.textContent?.trim() || e.title || e.placeholder || e.labels?.[0]?.innerText || e.querySelector?.('img')?.alt; if (!name) out.unnamed.push(e.outerHTML.slice(0, 110)); }
  for (const e of document.querySelectorAll('main *')) { if (e.children.length || !e.textContent.trim() || !e.offsetParent) continue; if (parseFloat(getComputedStyle(e).fontSize) < 9) out.small.push(e.textContent.trim().slice(0, 30)); }
  return out; })()`;

if (shots) mkdirSync(shots, { recursive: true });

const all = await routes(), linked = new Set(), slow = []; let bad = 0;
for (const route of all) {
  const errors = [], open = new Set(); let started = Date.now(), settled = started;
  const hear = (d) => {
    if (d.method === 'Runtime.exceptionThrown') errors.push(`script: ${d.params.exceptionDetails.exception?.description?.split('\n').slice(0, 3).join(' ') ?? d.params.exceptionDetails.text}`);
    if (d.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(d.params.type)) errors.push(`console: ${d.params.args.map((a) => a.value ?? a.description).join(' ').slice(0, 240)}`);
    if (d.method === 'Network.requestWillBeSent') { open.add(d.params.requestId); const { url } = d.params.request; if (/^(https?|wss?):/.test(url) && new URL(url).host !== new URL(base).host) errors.push(`goes to another computer: ${url.slice(0, 120)}`); }
    if (['Network.loadingFinished', 'Network.loadingFailed'].includes(d.method)) { open.delete(d.params.requestId); settled = Date.now(); }
    if (d.method === 'Network.responseReceived' && d.params.response.status >= 400) errors.push(`request ${d.params.response.status}: ${d.params.response.url.replace(base, '')}`);
  };
  listeners.add(hear);
  started = Date.now();
  await send('Page.navigate', { url: base + route });
  let quiet = 0; for (let i = 0; i < 120 && quiet < 5; i++) { await sleep(100); quiet = open.size ? 0 : quiet + 1; }
  await sleep(350);
  const v = await evaluate(LOOK);
  for (const l of v.links) linked.add(l.split('#')[0]);
  const problems = [...errors, ...v.wrong.map((x) => `error shown: ${x}`), ...(v.loading ? ['still loading'] : []), ...(v.text < 60 ? ['almost empty'] : []), ...v.wide.map((x) => `too wide: ${x}`), ...v.unnamed.map((x) => `no name: ${x}`), ...(v.small.length ? [`tiny text: ${v.small.slice(0, 4).join(' | ')}`] : [])];
  if (problems.length) bad++;
  const ms = settled - started; slow.push([ms, route]);
  console.log(`${problems.length ? 'LOOK' : 'ok  '} ${route}  "${v.title.replace(/\s+/g, ' ').slice(0, 50)}"  ${ms} ms`); for (const p of problems) console.log(`       ${p}`);
  if (shots) { const height = Math.min(v.height, 9000); await size(width, height); await sleep(250); const { data } = await send('Page.captureScreenshot', { format: 'png' }); writeFileSync(join(shots, `${(route.slice(1).replace(/[^\w]+/g, '_') || 'home').slice(0, 60)}${dark ? '-dark' : ''}-${width}.png`), Buffer.from(data, 'base64')); await size(width, width < 700 ? 844 : 900); }
  listeners.delete(hear);
}
console.log(`\n${all.length} pages opened, ${bad} with something to look at. ${linked.size} different internal links were seen.`);
slow.sort((a, b) => b[0] - a[0]); console.log(`Slowest: ${slow.slice(0, 5).map(([ms, r]) => `${r} ${ms} ms`).join(', ')}.`);
if (process.argv.includes('--links')) {
  // Each link must lead to something: the page itself is the same file for every address, so the API behind it is asked.
  const api = { archive: 'issues', trades: 'trades', stocks: 'stocks' }; let dead = 0;
  for (const l of linked) { const [, area, a, b] = l.split('?')[0].split('/'); const path = a === 'topic' ? `/topics/${b}` : area === 'lessons' && a === 'rule' ? `/principles/${b}` : api[area] && a ? `/${api[area]}/${a}` : null; if (path) { const r = await fetch(`${base}/api${path}`); if (!r.ok) { dead++; console.log(`DEAD ${l} (${r.status})`); } } }
  console.log(`${dead} dead links.`); bad += dead;
}
await close();
process.exit(bad ? 1 : 0);
