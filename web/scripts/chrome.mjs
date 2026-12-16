/** Starts the installed Chrome without a window and with an empty temporary profile, and speaks its debugging protocol. */
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export const arg = (name, fallback) => { const i = process.argv.indexOf(`--${name}`); return i < 0 ? fallback : (process.argv[i + 1] ?? '').startsWith('--') ? true : process.argv[i + 1] ?? true; };
export const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));

export async function openChrome({ width = 1440, height = 900, dark = false, calm = true } = {}) {
  const chrome = [process.env.CHROME, '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome', '/usr/bin/chromium', 'C:/Program Files/Google/Chrome/Application/chrome.exe'].find((p) => p && existsSync(p));
  if (!chrome) { console.error('Chrome was not found. Set CHROME to its full path.'); process.exit(2); }
  const profile = mkdtempSync(join(tmpdir(), 'zantr-pages-'));
  const proc = spawn(chrome, ['--headless=new', `--user-data-dir=${profile}`, '--remote-debugging-port=0', '--no-first-run', '--disable-extensions', '--hide-scrollbars', '--disable-background-networking', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
  const endpoint = await new Promise((ok, no) => { let text = ''; proc.stderr.on('data', (d) => { text += d; const m = text.match(/ws:\/\/\S+/); if (m) ok(m[0]); }); proc.on('exit', () => no(new Error(`Chrome closed: ${text}`))); setTimeout(() => no(new Error('Chrome did not start')), 20000).unref(); });
  const ws = new WebSocket(endpoint); await new Promise((ok) => { ws.onopen = ok; });
  let n = 0; const waiting = new Map(), listeners = new Set();
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id) { const w = waiting.get(d.id); waiting.delete(d.id); d.error ? w.no(new Error(d.error.message)) : w.ok(d.result); } else for (const l of listeners) l(d); };
  const raw = (method, params = {}, sessionId) => new Promise((ok, no) => { waiting.set(++n, { ok, no }); ws.send(JSON.stringify({ id: n, method, params, sessionId })); });
  const { targetId } = await raw('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await raw('Target.attachToTarget', { targetId, flatten: true });
  const send = (method, params) => raw(method, params, sessionId);
  for (const d of ['Page', 'Runtime', 'Network', 'Log', 'DOM']) await send(`${d}.enable`);
  const size = (w, h) => send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: w < 700 });
  await size(width, height);
  await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: dark ? 'dark' : 'light' }, { name: 'prefers-reduced-motion', value: calm ? 'reduce' : 'no-preference' }] });
  const evaluate = async (expression) => { const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text); return r.result.value; };
  const close = async () => { ws.close(); proc.kill(); await new Promise((ok) => proc.on('exit', ok)); rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); };
  return { send, size, evaluate, close, listeners };
}
