import { useState } from 'react';
import { I, Load } from '../kit/ui';
import { post, useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { plural } from '../lib/format';
import { Go } from '../lib/period';
import { useTheme } from '../lib/theme';
import type { Integration } from '../lib/types';
import UploadQueue, { type UploadItem } from '../notion/UploadQueue';

/** Copies files into the archive folder on this computer, then offers to read them. Corner brackets from the Horizon section. */
export function AddNewsletters() {
  const theme = useTheme();
  const { state, toast, refresh } = useApp();
  const [items, setItems] = useState<UploadItem[]>([]);
  const running = state?.run?.status === 'running';
  const send = async (files: File[]) => {
    const stamp = Date.now();
    const rows = files.map((f, n) => ({ id: `${stamp}-${n}`, name: f.webkitRelativePath || f.name, size: f.size, progress: 0, status: 'uploading' as const }));
    setItems((l) => [...rows, ...l]);
    for (const [n, f] of files.entries()) {
      const form = new FormData();
      form.append('files', f);
      const put = (change: Partial<UploadItem>) => setItems((l) => l.map((x) => (x.id === rows[n].id ? { ...x, ...change } : x)));
      put({ progress: 35 });
      try { const r = await post<{ saved: unknown[]; refused: { why: string }[] }>('/upload', form); put(r.refused.length ? { status: 'failed', error: r.refused[0].why } : { status: 'done', progress: 100 }); } catch (e) { put({ status: 'failed', error: (e as Error).message }); }
    }
    refresh();
  };
  const read = async () => { try { await post('/run', { kind: 'process' }); toast('info', 'Reading has started', 'You can keep using the site.'); refresh(); } catch (e) { toast('error', 'Reading did not start', (e as Error).message); } };
  const done = items.filter((x) => x.status === 'done').length;
  return (
    <div className="add" id="add">
      <div className="brackets"><i /><i /><i /><i />
        <UploadQueue theme={theme} accent={theme === 'dark' ? '#c9ccb8' : '#3b4330'} title="Add newsletters" hint="PDF, scans, Word, web pages, e-mail, text or a ZIP of all of them" accept=".pdf,.doc,.docx,.rtf,.txt,.htm,.html,.eml,.mbox,.msg,.png,.jpg,.jpeg,.tif,.tiff,.heic,.zip" maxSize={2 * 1024 ** 3} items={items} simulate={false} onFiles={(f) => void send(f)} onRemove={(x) => setItems((l) => l.filter((k) => k.id !== x.id))} onRetry={() => toast('info', 'Add the file again', 'The browser does not keep it after a failure.')} />
      </div>
      <div className="row"><button type="button" className="btn solid" disabled={running} onClick={() => void read()}>{running ? 'Reading now' : done ? `Read ${plural(done, 'new file')}` : 'Read new files'}</button><span className="soft">Files are copied into the archive folder on this computer. You can also put them there yourself.</span></div>
    </div>
  );
}

/** What works now and what needs a step from you. */
export function Readiness() {
  const q = useApi<{ integrations: Integration[]; archive_dir: string }>('/quality');
  return (
    <div className="stack tight" id="setup">
      <h3>What is ready</h3>
      <Load q={q} lines={4}>{(d) => (
        <>
          <ul className="ready">{d.integrations.map((x) => <li key={x.key} data-on={x.ready || undefined}><span aria-hidden>{x.ready ? <I name="check" size={13} /> : null}</span><div><b>{x.name}<small>{x.ready ? 'ready' : 'not set up'}</small></b><p>{x.detail}</p>{x.key === 'ai' && !x.ready && <AiSteps />}{x.key === 'prices' && !x.ready && <p>In a terminal: <code>uv run zantr prices FOLDER --source "where they come from" --adjustment split_adjusted</code></p>}</div></li>)}</ul>
          <p className="soft">Archive folder: <code>{d.archive_dir}</code></p>
        </>
      )}</Load>
    </div>
  );
}

function AiSteps() {
  return <p>It sends newsletter text to Anthropic, so it stays off until you decide. To use your Claude login, put <code>ZANTR_AI_PROVIDER=claude-cli</code> into the <code>.env</code> file. To use the Claude API, put <code>ZANTR_AI_PROVIDER=anthropic</code> there. Then restart the site. <Go to="/quality#cost">What would it cost?</Go></p>;
}
