/**
 * Uses the site the way a reader does: filters by year, follows a quotation to its page, corrects a price and takes the
 * correction back, answers a review question, practises, asks, and adds a newsletter. It works on a throw-away copy of the
 * synthetic test workspace (data-flows), never on the real archive.
 *
 *   uv run zantr fixture && uv run zantr --workspace fixture process      (once)
 *   node scripts/check-flows.mjs [--shots folder]
 */
import { spawn, spawnSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { arg, openChrome, sleep } from './chrome.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..'), from = join(root, 'data-fixture'), copy = join(root, 'data-flows'), port = 8423, base = `http://localhost:${port}`, shots = arg('shots');
if (!existsSync(join(from, 'zantr.db'))) { console.error('The test workspace is missing. Run: uv run zantr fixture, then uv run zantr --workspace fixture process'); process.exit(2); }
rmSync(copy, { recursive: true, force: true });
cpSync(from, copy, { recursive: true, filter: (p) => !p.endsWith('run.lock') });
const written = spawnSync('uv', ['run', 'python', '-c', 'import sys; from pathlib import Path; from zantr import db, fixtures; d = Path(sys.argv[1]); print(fixtures.write_study(db.connect(d / "zantr.db"), d)["left_out"])', copy], { cwd: root, encoding: 'utf8' });
if (written.stdout?.trim() !== '0') { console.error(`The invented study was not written: ${written.stderr}`); process.exit(2); }
if (shots) mkdirSync(shots, { recursive: true });
const server = spawn('uv', ['run', 'zantr', '--workspace', 'flows', 'serve', '--port', String(port)], { cwd: root, env: { ...process.env, ZANTR_AI_PROVIDER: 'fixture', ZANTR_PASSWORD: '' }, stdio: 'ignore', detached: true });
for (let i = 0; i < 100; i++) { try { if ((await fetch(`${base}/api/state`)).ok) break; } catch { /* not up yet */ } await sleep(200); }

const c = await openChrome({ calm: true });
const errors = [];
c.listeners.add((d) => {
  if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.exception?.description?.split('\n')[0] ?? d.params.exceptionDetails.text);
  if (d.method === 'Network.responseReceived' && d.params.response.status >= 400) errors.push(`${d.params.response.status} ${d.params.response.url.replace(base, '')}`);
});
const js = c.evaluate, api = async (path, body) => { const r = await fetch(`${base}/api${path}`, body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Zantr': '1', Origin: base }, body: JSON.stringify(body) } : undefined); if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`); return r.json(); };
const until = async (what, test, ms = 12000) => { const end = Date.now() + ms; for (;;) { const v = await js(test).catch(() => null); if (v) return v; if (Date.now() > end) throw new Error(`waited for ${what}`); await sleep(80); } };
const go = async (path) => { await c.send('Page.navigate', { url: base + path }); await until(`${path} to load`, `!!document.querySelector('main h1') && !document.querySelector('main .loading')`); await sleep(120); };
/** Clicks like a mouse does, in the middle of the first visible element whose text or name matches. */
const click = async (name, within = 'body', kinds = 'button, a, [role=radio], [role=button], summary, label') => {
  const at = await until(`“${name}”`, `(() => { const box = document.querySelector(${JSON.stringify(within)}); if (!box) return null; const want = ${JSON.stringify(name)}; const all = [...box.querySelectorAll(${JSON.stringify(kinds)})].filter((e) => e.getClientRects().length && !e.disabled); const text = (e) => (e.getAttribute('aria-label') || e.textContent).trim().replace(/\\s+/g, ' '); const e = all.find((x) => text(x) === want) || all.find((x) => text(x).startsWith(want)); if (!e) return null; e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()`);
  await press(...at);
};
const press = async (x, y) => { for (const type of ['mouseMoved', 'mousePressed', 'mouseReleased']) await c.send('Input.dispatchMouseEvent', { type, x, y, button: 'left', buttons: type === 'mousePressed' ? 1 : 0, clickCount: 1 }); await sleep(120); };
const key = async (k, mods = 0) => { const code = { Enter: 13, Escape: 27, ArrowRight: 39, ArrowLeft: 37, ArrowDown: 40, ArrowUp: 38 }[k] ?? k.toUpperCase().charCodeAt(0); await c.send('Input.dispatchKeyEvent', { type: 'keyDown', key: k, code: k.length === 1 ? `Key${k.toUpperCase()}` : k, windowsVirtualKeyCode: code, modifiers: mods, text: k === 'Enter' ? '\r' : k.length === 1 && !mods ? k : undefined }); await c.send('Input.dispatchKeyEvent', { type: 'keyUp', key: k, windowsVirtualKeyCode: code, modifiers: mods }); await sleep(90); };
const type = async (selector, text) => { await js(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); e.focus(); e.select?.(); })()`); await c.send('Input.insertText', { text }); await sleep(60); };
const choose = (selector, value) => js(`(() => { const e = document.querySelector(${JSON.stringify(selector)}); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(e, ${JSON.stringify(value)}); e.dispatchEvent(new Event('change', { bubbles: true })); })()`);
const snap = async (name) => { if (!shots) return; await sleep(500); const { data } = await c.send('Page.captureScreenshot', { format: 'png' }); writeFileSync(join(shots, `${name}.png`), Buffer.from(data, 'base64')); };
const is = (ok, what) => { if (!ok) throw new Error(what); };

const steps = [];
const flow = (name, run) => steps.push([name, run]);

flow('The year ruler filters the page, with the keyboard and the mouse', async () => {
  await go('/trades');
  const all = await js(`document.querySelector('.sumline span').textContent`);
  await js(`document.querySelector('.ruler-handle').focus()`);
  for (let i = 0; i < 4; i++) await key('ArrowRight');
  await until('the period in the address', `location.search.includes('from=2005')`);
  const some = await until('a shorter list', `(() => { const t = document.querySelector('.sumline span')?.textContent; return t && t !== ${JSON.stringify(all)} && t; })()`);
  is(parseInt(some) < parseInt(all), `${some} of ${all}`);
  await click('Performance', '.rail'); await until('the period to stay on the next page', `location.pathname === '/performance' && location.search.includes('from=2005')`);
  await click('Show all years', '.ruler'); await until('all years again', `!location.search.includes('from=')`);
  const box = await js(`(() => { const r = document.querySelector('.ruler-track').getBoundingClientRect(); return [r.left, r.top, r.width]; })()`), x = (y) => box[0] + ((y - 2001 + 0.5) / 20) * box[2];
  await c.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: x(2005), y: box[1] + 20, button: 'left', buttons: 1, clickCount: 1 });
  for (const y of [2006, 2007]) await c.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: x(y), y: box[1] + 20, button: 'left', buttons: 1 });
  await c.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: x(2007), y: box[1] + 20, button: 'left', clickCount: 1 });
  await until('the dragged period', `location.search.includes('from=2005') && location.search.includes('to=2007')`);
});

flow('Quick search finds a stock', async () => {
  await go('/'); await key('k', 4);
  await until('the search window', `!!document.querySelector('dialog[open] .quick input')`);
  await type('dialog[open] .quick input', 'ZZTE'); await click('ZZTE', 'dialog[open]');
  await until('the page of the stock', `location.pathname.startsWith('/stocks/') && document.querySelector('h1')?.textContent.startsWith('ZZTE')`);
});

flow('A quotation leads to the marked place in the original', async () => {
  const t = (await api('/trades?outcome=win&quality=full&limit=40')).items, detail = (await Promise.all(t.slice(0, 12).map((x) => api(`/trades/${x.id}`)))).find((d) => d.events.some((e) => e.cites[0] && !e.cites[0].scanned));
  await go(`/trades/${detail.id}`);
  await js(`document.querySelector('.chron .cite').scrollIntoView({ block: 'center' })`);
  const quote = await js(`document.querySelector('.chron mark').textContent`);
  const at = await js(`(() => { const r = document.querySelector('.chron .cite').getBoundingClientRect(); return [r.left + 10, r.top + 8]; })()`); await press(...at);
  await until('the passage with the quotation marked', `document.querySelector('dialog[open] mark')?.textContent === ${JSON.stringify(quote)}`);
  await snap('citation'); await click('Open the issue', 'dialog[open]');
  await until('the issue, with the same words marked', `location.pathname.startsWith('/archive/') && document.querySelector('.letter mark')?.textContent === ${JSON.stringify(quote)}`);
  await snap('reader');
});

let trade;
flow('A corrected price changes the result, and taking it back restores it', async () => {
  trade = (await api('/trades?outcome=loss&quality=full&limit=50')).items.find((t) => t.r.value && !t.r.approximate);
  const before = await api(`/trades/${trade.id}`), exit = before.events.find((e) => ['exit', 'stop_hit'].includes(e.type) && e.price_low);
  await go(`/trades/${trade.id}`);
  const n = before.events.indexOf(exit);
  await js(`[...document.querySelectorAll('.chron li')][${n}].querySelector('.small .linkish:last-child').click()`);
  await until('the record', `!!document.querySelector('dialog[open] .fold')`);
  await click('Correct a field', 'dialog[open]'); await choose('dialog[open] .correct select', 'price_text');
  await until('a field for the value', `document.querySelectorAll('dialog[open] .correct input').length === 2`);
  const other = (exit.price_low * 0.97).toFixed(2);        // still a loss, so it fits what he reports
  await type('dialog[open] .correct input', other); await type('dialog[open] .correct label:last-of-type input', 'Test of the correction form');
  await snap('correction'); await click('Save the correction', 'dialog[open]');
  await until('the new result', `fetch('/api/trades/${trade.id}').then((r) => r.json()).then((d) => d.metrics.return_pct.value < ${before.metrics.return_pct.value} - 2 && d.outcome === 'loss')`, 30000);
  const now = (await api(`/trades/${trade.id}`)).metrics.return_pct.value.toFixed(1).replace('-', '\u2212');
  await until('the page itself to show it', `document.querySelector('.verdict')?.textContent.includes(${JSON.stringify(now)})`);
  await until('the undo button', `!!document.querySelector('dialog[open] .change button')`); await click('Undo', 'dialog[open]');
  await until('the old result', `fetch('/api/trades/${trade.id}').then((r) => r.json()).then((d) => Math.abs(d.metrics.return_pct.value - ${before.metrics.return_pct.value}) < 1e-9 && d.outcome === 'loss')`, 30000);
});

flow('A review question is answered in place and reopened', async () => {
  await go('/quality?ask=link');
  const open = (await api('/review?kind=link')).total;
  await click('Two positions', '#review'); await until('the answer', `!!document.querySelector('#review .question.done')`);
  is((await api('/review?kind=link')).total === open - 1, 'the answer was not stored');
  await snap('review'); await click('Undo', '#review .question.done'); await until('the question again', `!document.querySelector('#review .question.done')`);
  is((await api('/review?kind=link')).total === open, 'the question did not come back');
});

flow('Two symbols are joined to one company and separated again', async () => {
  await go('/quality?ask=identity');
  const stocks = async () => (await api('/stocks?limit=200')).total, before = await stocks();
  const card = await until('the question', `(() => { const q = [...document.querySelectorAll('#review .question')].find((x) => x.textContent.includes('printed as')); if (!q) return null; q.id = 'who'; return true; })()`);
  is(card, 'no question about a symbol'); await snap('company');
  await click('Same company', '#who'); await until('the answer', `!!document.querySelector('#review .question.done')`);
  for (let i = 0; i < 60 && await stocks() === before; i++) await sleep(250);
  is(await stocks() === before - 1, 'the two stocks were not joined');
  await go('/quality'); await click('Undo', '#changes'); for (let i = 0; i < 60 && await stocks() !== before; i++) await sleep(250);
  is(await stocks() === before, 'the two stocks were not separated again');
});

flow('A document that is no newsletter is left out and taken back', async () => {
  const count = async () => (await api('/issues?limit=1')).total, before = await count();
  const id = (await api('/issues?limit=1&offset=20')).items[0].id;
  await go(`/archive/${id}`); await click('This is not one of his newsletters, leave it out', '.found');
  await until('the list of newsletters', `location.pathname === '/archive'`);
  is(await count() === before - 1, 'it still counts');
  await sleep(400); for (let i = 0; i < 80 && (await api('/state')).run?.status === 'running'; i++) await sleep(250);
  await go('/quality'); await click('Take it back', '#changes');
  for (let i = 0; i < 80 && await count() !== before; i++) await sleep(250);
  is(await count() === before, 'it did not come back');
  for (let i = 0; i < 80 && (await api('/state')).run?.status === 'running'; i++) await sleep(250);
});

flow('Every number opens the trades behind it', async () => {
  await go('/performance'); await click('Win rate', '.stats');
  await until('the trades and the exclusions', `document.querySelectorAll('dialog[open] .trades tbody tr').length > 5 && document.querySelector('dialog[open]').textContent.includes('Left out, and why')`);
  await snap('drill'); await key('Escape'); await until('the window to close', `!document.querySelector('dialog[open]')`);
});

flow('A flashcard hides its answer, then schedules the next showing', async () => {
  await go('/learn/session?kind=flashcard');
  is(!(await js(`document.querySelector('.flash').textContent.includes('Where it comes from')`)), 'the answer was visible at once');
  await click('Show the answer', '.exercise'); await until('the source', `document.querySelector('.flash').textContent.includes('Where it comes from')`);
  await snap('flashcard'); const first = await js(`document.querySelector('.flash-text').textContent`); await key('3');
  await until('the next card', `document.querySelector('.flash-text') && document.querySelector('.flash-text').textContent !== ${JSON.stringify(first)}`);
  is((await api('/learn')).totals.flashcard.seen === 1, 'the reply was not saved');
});

flow('A quiz marks the reply and explains it', async () => {
  await go('/learn/session?kind=quiz'); await key('1');
  await until('the explanation', `!!document.querySelector('.told') && !!document.querySelector('.options .right')`); await snap('quiz');
});

flow('A decision is revealed only after the learner decides', async () => {
  await go('/learn/session?kind=scenario');
  is(!(await js(`/What happened afterwards|So did he|He decided otherwise/.test(document.querySelector('main').textContent)`)), 'the outcome was visible at once');
  await key('2'); await until('his decision and the outcome', `/So did he|He decided otherwise/.test(document.querySelector('.told h2')?.textContent) && document.querySelector('.told').textContent.includes('What happened afterwards')`); await snap('scenario');
});

flow('A chart exercise stops before the purchase and then shows the rest', async () => {
  await go('/learn/session?kind=chart'); await until('the chart', `!!document.querySelector('.price-plot svg')`);
  const item = (await api('/learn/next?kind=chart&limit=1')).items[0], early = (await api(`/learn/items/${item.id}/bars`)).bars;
  is(early[early.length - 1][0] <= item.cutoff && !JSON.stringify(item).includes('ZZT'), 'the exercise gives something away');
  const at = await js(`(() => { const e = document.querySelector('.price-plot'); e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return [r.left + r.width * 0.6, r.top + r.height * 0.3]; })()`);
  await press(...at); await snap('chart-before'); await click('Your first stop', '.task'); await click('Show what he did', '.task');
  await until('his entry beside the learner’s', `document.querySelector('.told table')?.textContent.includes('Bought') && /ZZT/.test(document.querySelector('.told h2').textContent)`); await snap('chart-after');
});

flow('A short answer opens its source and leads to the long one', async () => {
  await go('/'); const first = await js(`document.querySelector('.answers dt')?.textContent`); is(first === 'What did he do?', `the first answer is “${first}”`);
  await js(`document.querySelector('.answers .ref').click()`); await until('the source', `!!document.querySelector('dialog[open] mark')`); await key('Escape'); await until('the source to close', `!document.querySelector('dialog[open]')`);
  await click('Read the full answer', '.answers'); await until('the study', `location.pathname === '/study' && document.querySelectorAll('.study article h2').length === 6`);
  await js(`document.querySelector('.glance a').click()`); await until('the portrait of the year', `/^\\/study\\/\\d{4}$/.test(location.pathname) && !!document.querySelector('.phases li')`); await snap('portrait');
});

flow('A case keeps its ending to itself until the reader has decided', async () => {
  await go('/cases?tab=decide'); await until('the list of cases', `!!document.querySelector('.case-list a')`); is(!(await js(`document.querySelector('.case-list').textContent.includes('Worked')`)), 'the list gives the ending away');
  is(await js(`document.querySelector('.case-list a b')?.textContent === 'An invented case'`), 'the case is not in the list'); await js(`document.querySelector('.case-list a').click()`); await until('the case', `!!document.querySelector('.think')`);
  is(!(await js(`/This is what he did|This is how it ended/.test(document.querySelector('main').textContent)`)), 'the ending was visible at once');
  await type('.think textarea', 'I would wait.'); await click('Show what he did'); await until('what he did', `document.querySelector('main').textContent.includes('This is what he did') && !document.querySelector('main').textContent.includes('This is how it ended')`);
  await click('Show how it ended'); await until('the ending and the lesson', `document.querySelector('main').textContent.includes('This is how it ended') && document.querySelector('main').textContent.includes('This is what one takes from it')`); await snap('case');
  await go('/study/case/01'); is(await js(`document.querySelector('.think textarea').value === 'I would wait.'`), 'the note of the reader was not kept');
  await click('Show what he did'); await click('Show how it ended'); await click('The trade, step by step'); await until('the trade', `location.pathname.startsWith('/trades/')`);
});

flow('A question gathers evidence and exact counts, and can be opened again', async () => {
  await go('/ask'); await type('.composer textarea', 'Show me all documented losing trades and what went wrong.'); await key('Enter');
  await until('the calculated list', `location.pathname.startsWith('/ask/') && document.querySelector('.turn .calc')?.textContent.length > 200`, 20000); await snap('ask');
  const rows = await js(`document.querySelectorAll('.turn .calc tbody tr').length`); is(rows >= 12, `${rows} rows`);
  const path = await js('location.pathname'); await go(path); await until('the saved question', `document.querySelector('.turn h2')?.textContent.startsWith('Show me all documented losing')`);
  await go('/ask'); await type('.composer textarea', 'What did he say about growing bananas on Mars?'); await key('Enter');
  await until('an honest empty answer', `document.querySelector('.turn') && !document.querySelector('.turn .calc')`, 20000); await snap('ask-nothing');
});

flow('Connections open from the chart', async () => {
  const s = (await api('/stocks?limit=1')).items[0]; await go(`/graph?type=company&id=${s.id}`);
  const at = await js(`(() => { const e = document.querySelector('.node.episode .dot'); e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()`); await press(...at);
  await until('the reason for the link', `!!document.querySelector('.graph aside .relation')`); await snap('graph'); await click('Put in the middle', '.graph aside');
  await until('the trade in the middle', `location.search.includes('type=episode')`);
});

flow('A new newsletter is added, read and shown', async () => {
  const text = ['The Sample Letter', 'Sunday, March 7, 2021', 'SYNTHETIC TEST FIXTURE. The author, the stocks and every number in this letter are invented.', 'Market comment', 'The sample market is in a strong bull market and leaders are breaking out on volume.', 'Stocks and notes', 'A letter added through the website, with a sentence nobody wrote before: purple tape over Wall Street.'].join('\n\n');
  const file = join(copy, 'sample-letter-2021-03-07.txt'); writeFileSync(file, text);
  const before = (await api('/state')).issues; await go('/quality#add');
  const { root: doc } = await c.send('DOM.getDocument', {}), { nodeId } = await c.send('DOM.querySelector', { nodeId: doc.nodeId, selector: '#add input[type=file]' });
  await c.send('DOM.setFileInputFiles', { nodeId, files: [file] });
  await until('the copy to arrive', `document.querySelector('#add').textContent.includes('1 uploaded')`); await snap('upload'); await click('Read 1 new file', '#add');
  await until('the run to finish', `fetch('/api/state').then((r) => r.json()).then((s) => s.issues === ${before + 1} && s.run.status === 'done')`, 90000);
  await go('/search?q=%22purple%20tape%22'); await until('the new sentence in the search', `document.querySelector('.hits')?.textContent.includes('purple tape')`);
  await go('/quality#run'); await until('the run in the list', `document.querySelectorAll('#run .stages li.done').length >= 6`); await snap('run');
});

flow('Night theme and phone menu', async () => {
  await go('/'); await click('Switch to the night theme', '.rail'); is(await js(`document.documentElement.dataset.theme === 'dark'`), 'the theme did not change'); await go('/cash'); is(await js(`document.documentElement.dataset.theme === 'dark'`), 'the theme was forgotten'); await click('Switch to the light theme', '.rail');
  await c.size(390, 844); await go('/'); await click('Open the menu'); await click('Psychology', 'dialog[open]'); await until('the page', `location.pathname === '/mind' && !document.querySelector('dialog[open]')`); await c.size(1440, 900);
});

flow('With a password set, nothing opens before signing in, and signing out closes it again', async () => {
  const secret = randomBytes(12).toString('base64url'), door = `http://localhost:${port + 1}`;
  const guarded = spawn('uv', ['run', 'zantr', '--workspace', 'flows', 'serve', '--port', String(port + 1)], { cwd: root, env: { ...process.env, ZANTR_AI_PROVIDER: 'fixture', ZANTR_PASSWORD: secret }, stdio: 'ignore', detached: true });
  try {
    for (let i = 0; i < 100; i++) { try { if ((await fetch(`${door}/api/session`)).ok) break; } catch { /* not up yet */ } await sleep(200); }
    is((await fetch(`${door}/api/trades`)).status === 401, 'the data can be read without the password');
    await c.send('Page.navigate', { url: `${door}/trades` }); await until('the sign-in page', `!!document.querySelector('.signin input')`);
    await type('.signin input', 'a wrong one'); await click('Open the archive'); await until('a refusal', `document.querySelector('.signin [role=alert]')?.textContent.includes('not right')`);
    await type('.signin input', secret); await click('Open the archive'); await until('the page that was asked for', `location.pathname === '/trades' && !!document.querySelector('main h1') && !document.querySelector('.signin')`);
    await click('Sign out', '.rail'); await until('the sign-in page again', `!!document.querySelector('.signin')`);
    is(await js(`fetch('/api/trades').then((r) => r.status)`) === 401, 'the data can still be read after signing out');
    errors.length = 0;                                  // the refusals above are what this walk is about
  } finally { try { process.kill(-guarded.pid); } catch { guarded.kill(); } }
});

let failed = 0; const started = Date.now();
for (const [name, run] of steps) {
  errors.length = 0;
  try { await run(); if (errors.length) throw new Error(`the page reported: ${[...new Set(errors)].join('; ')}`); console.log(`ok    ${name}`); } catch (e) { failed++; console.log(`FAIL  ${name}\n      ${e.message}`); await snap(`failed-${failed}`); }
}
console.log(`\n${steps.length - failed} of ${steps.length} walks through the site worked, in ${Math.round((Date.now() - started) / 1000)} s.`);
await c.close(); try { process.kill(-server.pid); } catch { server.kill(); } await sleep(600); rmSync(copy, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
process.exit(failed ? 1 : 0);
