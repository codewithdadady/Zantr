import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { GROUP, Radial, type GLink, type GNode } from '../charts/Radial';
import { Choice, Empty, EmptyArchive, I, Load, Page, Quote, Switch } from '../kit/ui';
import { useApi } from '../lib/api';
import { useApp } from '../lib/app';
import { cap, day, num, plural } from '../lib/format';
import { useGo } from '../lib/period';
import type { Cite } from '../lib/types';

interface Around { centre: string; nodes: GNode[]; links: (GLink & { cite?: Cite | null })[]; totals: Record<string, number>; shown: Record<string, number> }
interface Start { groups: { title: string; items: { type: string; id: string; label: string; n: number }[] }[]; connections: number; by_basis: Record<string, number>; relations: Record<string, string> }
const BASIS: Record<string, string> = { documented: 'a newsletter states it', derived: 'worked out by a fixed rule from what he states', inferred: 'likely, but not proven' };
export const nodePath = (n: { type: string; id: string; kind?: string | null }) => ({ issue: `/archive/${n.id}`, company: `/stocks/${n.id}`, episode: `/trades/${n.id}`, principle: `/lessons/rule/${n.id}`, term: `/${{ psychology: 'mind', cash: 'cash', regime: 'market', market_topic: 'market', lesson: 'lessons', sector: 'sectors', industry: 'sectors', theme: 'sectors' }[n.kind ?? n.id.split(':')[0]] ?? 'method'}/topic/${n.id}` } as Record<string, string>)[n.type];

export function Graph() {
  const [q, set] = useSearchParams();
  const type = q.get('type'), id = q.get('id');
  const { state, openRecord } = useApp();
  const [types, setTypes] = useState(''), [proven, setProven] = useState(false), [picked, setPicked] = useState<{ l: Around['links'][number]; n: GNode } | null>(null);
  const [trail, setTrail] = useState<GNode[]>([]);
  const start = useApi<Start>('/graph/start'), go = useGo();
  const around = useApi<Around>('/graph', { type, id, types, bases: proven ? 'documented,derived' : '', limit: 42 }, { enabled: !!type && !!id });
  const open = (n: { type: string; id: string }) => { setPicked(null); setTypes(''); set((old) => { const p = new URLSearchParams(old); p.set('type', n.type); p.set('id', n.id); return p; }); };
  const middle = useMemo(() => around.data?.nodes.find((n) => n.key === around.data!.centre), [around.data]);
  useEffect(() => { if (middle && !around.isPlaceholderData) setTrail((t) => (t[t.length - 1]?.key === middle.key ? t : [...t.filter((x) => x.key !== middle.key), middle].slice(-7))); }, [middle, around.isPlaceholderData]);
  const go2 = (n: GNode) => { const p = nodePath(n); if (p) go(p); else if (n.type !== 'chart') openRecord(n.id); };
  if (state && !state.issues) return <Page area="Connections" title="How everything hangs together"><EmptyArchive what="connections" /></Page>;
  return (
    <Page area="Connections" facts={[start.data && `${num(start.data.connections)} connections`]} title="How everything hangs together" intro="Pick a setup, a stock, a rule or a trade and see what it is tied to. A line means a stated link, never just that two things share an issue.">
      {!type || !id ? <Load q={start}>{(d) => <div className="starts">{d.groups.map((g) => <div key={g.title}><h3>{g.title}</h3>{g.items.map((i) => <button type="button" key={i.id} onClick={() => open(i)}><span>{i.label}</span><small>{i.n}</small></button>)}</div>)}</div>}</Load> : (
        <Load q={around} lines={10}>{(d) => <>
          <div className="filters"><button type="button" className="btn" onClick={() => { set({}); setTrail([]); setPicked(null); }}>Start over</button>{trail.slice(0, -1).map((n) => <button type="button" key={n.key} className="tag" onClick={() => open(n)}>{n.label.slice(0, 26)}</button>)}<span style={{ marginLeft: 'auto' }}><Switch label="Hide what is only likely" on={proven} onChange={setProven} /></span></div>
          <div className="filters"><Choice label="Show" value={types} onChange={(v) => { setTypes(v); setPicked(null); }} options={[{ id: '', name: 'Everything' }, ...Object.entries(d.totals).sort((a, b) => b[1] - a[1]).map(([t, n]) => ({ id: t, name: GROUP[t], n }))]} /></div>
          <div className="graph">
            {d.nodes.length > 1 ? <Radial centre={d.centre} nodes={d.nodes} links={d.links} picked={picked?.n.key ?? null} onOpen={open} onLink={(l, n) => setPicked({ l, n })} /> : <Empty title="No connections of this kind" />}
            <aside className="paper">
              {picked ? <>
                <p className="soft">{GROUP[picked.n.type]}</p><h2>{picked.n.label}</h2>{picked.n.date && <p className="mono">{day(picked.n.date)}</p>}
                <p className="relation">{picked.l.from === d.centre ? <><b>{middle?.label.slice(0, 60)}</b> {picked.l.label} <b>{picked.n.label.slice(0, 80)}</b></> : <><b>{picked.n.label.slice(0, 80)}</b> {picked.l.label} <b>{middle?.label.slice(0, 60)}</b></>}.</p>
                <p className="soft">{cap(picked.l.basis)}: {BASIS[picked.l.basis]}.</p>
                {picked.l.cite && <Quote cite={picked.l.cite} size="s" />}
                <div className="row"><button type="button" className="btn solid" onClick={() => open(picked.n)}>Put in the middle</button>{picked.n.type !== 'chart' && <button type="button" className="btn" onClick={() => go2(picked.n)}>Open it<I name="arrow" size={13} /></button>}</div>
              </> : middle && <>
                <p className="soft">In the middle</p><h2>{middle.label}</h2>{middle.date && <p className="mono">{day(middle.date)}</p>}
                <ul className="totals">{Object.entries(d.totals).sort((a, b) => b[1] - a[1]).map(([t, n]) => <li key={t}><button type="button" className="linkish" onClick={() => setTypes(t)}>{GROUP[t]}</button><span>{d.shown[t] !== undefined && d.shown[t] < n ? `${d.shown[t]} of ${n} drawn` : n}</span></li>)}</ul>
                {middle.type !== 'chart' && <button type="button" className="btn solid" onClick={() => go2(middle)}>Open it<I name="arrow" size={13} /></button>}
                <p className="soft">Click a dot to read why it is connected. Double-click to move it to the middle.</p>
              </>}
            </aside>
          </div>
          <div className="legend"><span><i className="ln" />stated or worked out by a fixed rule</span><span><i className="ln dashed" />likely, not proven</span></div>
          <details className="fold"><summary>The same as a list<small>{plural(d.links.length, 'link')}</small></summary><div className="table-wrap"><table><tbody>{d.links.map((l, i) => { const other = d.nodes.find((n) => n.key === (l.from === d.centre ? l.to : l.from)); return other && <tr key={i}><td>{l.label}</td><td><button type="button" className="linkish" onClick={() => open(other)}>{other.label}</button></td><td>{day(other.date)}</td><td className="soft">{l.basis}</td></tr>; })}</tbody></table></div></details>
        </>}</Load>
      )}
    </Page>
  );
}
