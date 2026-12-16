import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import StatusToaster, { type ToastItem } from '../notion/StatusToaster';
import { useApi } from './api';
import { useTheme } from './theme';
import type { AppState, Cite } from './types';

export interface Drill { title: string; ids: string[]; note?: string | null; definition?: string; excluded?: { reason: string; n: number; ids: string[] }[]; inputs?: Record<string, number> }

interface App {
  state: AppState | undefined; loading: boolean; error: string | null; refresh: () => void;
  toast: (kind: ToastItem['kind'], title: string, body?: string) => void;
  cite: Cite | null; openCite: (c: Cite | null) => void;
  record: string | null; openRecord: (id: string | null) => void;
  drill: Drill | null; openDrill: (d: Drill | null) => void;
}
const Context = createContext<App>(null as unknown as App);
export const useApp = () => useContext(Context);

export function AppProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const theme = useTheme();
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const toast = useCallback((kind: ToastItem['kind'], title: string, body?: string) => setToasts((t) => [{ id: next.current++, kind, title, body }, ...t].slice(0, 4)), []);
  // A recalculation starts a moment after a change, so the state is looked at often for a while, and as long as a run is going on.
  const hurry = useRef(0);
  const working = (s?: AppState) => s?.run?.status === 'running' || !!s?.run?.started_here;
  const q = useApi<AppState>('/state', undefined, { fresh: true, every: (s) => (working(s) || Date.now() < hurry.current ? 1000 : 30_000) });
  const refresh = useCallback(() => { hurry.current = Date.now() + 8000; void client.invalidateQueries(); }, [client]);
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (!q.data || working(q.data)) return;
    const run = q.data.run, now = run ? `${run.id} ${run.status}` : '';
    if (seen.current !== null && seen.current !== now) {              // a run ended while this page was open: anything may have changed
      void client.invalidateQueries();
      if (run?.status === 'failed') toast('error', 'The run stopped with an error', 'The log on Coverage and quality says why.');
      else if (run?.status === 'done') toast('success', run.command.startsWith('process') ? 'Reading has finished' : 'Trades and numbers are up to date');
    }
    seen.current = now;
  }, [q.data, client, toast]);
  const [cite, openCite] = useState<Cite | null>(null);
  const [record, openRecord] = useState<string | null>(null);
  const [drill, openDrill] = useState<Drill | null>(null);
  const value = useMemo<App>(() => ({ state: q.data, loading: q.isPending, error: q.error?.message ?? null, refresh, toast, cite, openCite, record, openRecord, drill, openDrill }), [q.data, q.isPending, q.error, refresh, toast, cite, record, drill]);
  return (
    <Context.Provider value={value}>
      {children}
      <div className="toasts" aria-live="polite">{toasts.length > 0 && <StatusToaster theme={theme} showControls={false} toasts={toasts} variant="neutral" accent="#2c69b0" colors={{ success: '#0b8768', error: '#d4440f', warning: '#a8690a' }} onDismiss={(t) => setToasts((l) => l.filter((x) => x.id !== t.id))} />}</div>
    </Context.Provider>
  );
}
