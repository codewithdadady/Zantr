import { keepPreviousData, useQuery, type UseQueryResult } from '@tanstack/react-query';
import { usePeriod } from './period';

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function read(r: Response) {
  if (r.ok) return r.json();
  let text = `The server answered with error ${r.status}.`;
  try { const body = await r.json(); if (typeof body.detail === 'string') text = body.detail; } catch { /* not JSON */ }
  if (r.status === 401) window.dispatchEvent(new Event('zantr-signed-out'));
  throw new ApiError(r.status, text);
}

async function reach(url: string, init?: RequestInit) {
  try { return await fetch(url, init); } catch { throw new ApiError(0, 'The archive server is not answering. Start it with “zantr serve”, then try again.'); }
}

export type Params = Record<string, string | number | boolean | null | undefined>;
export const query = (params?: Params) => {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined && v !== null && v !== '' && v !== false) q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : '';
};

export const get = async <T,>(path: string, params?: Params): Promise<T> => read(await reach(`/api${path}${query(params)}`));
/** Every change carries a header that other websites cannot send. */
export const post = async <T,>(path: string, body?: unknown): Promise<T> =>
  read(await reach(`/api${path}`, { method: 'POST', headers: { 'X-Zantr': '1', ...(body instanceof FormData ? {} : { 'Content-Type': 'application/json' }) }, body: body instanceof FormData ? body : JSON.stringify(body ?? {}) }));

interface Options<T> { period?: boolean; enabled?: boolean; every?: number | false | ((data: T | undefined) => number | false); fresh?: boolean }

/** Reads from the archive. With `period`, the stretch chosen on the year ruler is applied. */
export function useApi<T>(path: string, params?: Params, { period = false, enabled = true, every = false, fresh = false }: Options<T> = {}): UseQueryResult<T, ApiError> {
  const p = usePeriod();
  const all = period ? { start: p.from, end: p.to, ...params } : params;
  return useQuery<T, ApiError>({
    queryKey: [path, all], queryFn: () => get<T>(path, all), enabled, placeholderData: keepPreviousData, staleTime: fresh ? 0 : 60_000, refetchInterval: typeof every === 'function' ? (q) => every(q.state.data as T | undefined) : every,
    retry: (n, e) => n < 2 && (e.status === 0 || e.status === 503), refetchOnWindowFocus: false,
  });
}
