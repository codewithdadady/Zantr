import { forwardRef, useCallback, useMemo, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useSearchParams, type LinkProps } from 'react-router-dom';

/** The stretch of years chosen on the ruler. It lives in the address, so it survives reloads, links and the back button. */
export function usePeriod() {
  const [q] = useSearchParams();
  const from = valid(q.get('from')), to = valid(q.get('to'));
  return useMemo(() => ({ from, to, active: !!(from || to), label: !from && !to ? 'All years' : from === to ? from! : `${from ?? 'start'}–${to ?? 'end'}` }), [from, to]);
}
const valid = (v: string | null) => (v && /^\d{4}$/.test(v) ? v : undefined);

export function useSetPeriod() {
  const [, set] = useSearchParams();
  return useCallback((from?: string, to?: string) => set((old) => {
    const q = new URLSearchParams(old);
    if (from) q.set('from', from); else q.delete('from');
    if (to) q.set('to', to); else q.delete('to');
    q.delete('page');
    return q;
  }, { replace: true }), [set]);
}

const keep = (to: string, search: string, drop = false) => {
  const [path, own = ''] = to.split('#')[0].split('?');
  const hash = to.includes('#') ? `#${to.split('#')[1]}` : '';
  const q = new URLSearchParams(own), old = new URLSearchParams(search);
  if (!drop) for (const k of ['from', 'to']) if (!q.has(k) && old.get(k)) q.set(k, old.get(k)!);
  const s = q.toString();
  return `${path}${s ? `?${s}` : ''}${hash}`;
};

/** A link that takes the chosen period along. */
export const Go = forwardRef<HTMLAnchorElement, Omit<LinkProps, 'to'> & { to: string; children?: ReactNode; allYears?: boolean }>(({ to, allYears, ...rest }, ref) => {
  const { search } = useLocation();
  return <Link ref={ref} to={keep(to, search, allYears)} {...rest} />;
});
Go.displayName = 'Go';

export function useGo() {
  const nav = useNavigate();
  const { search } = useLocation();
  return useCallback((to: string) => nav(keep(to, search)), [nav, search]);
}

/** One page setting kept in the address, so a filtered view can be bookmarked and shared between tabs. */
export function useParam(name: string, fallback = ''): [string, (v: string | null) => void] {
  const [q, set] = useSearchParams();
  const value = q.get(name) ?? fallback;
  const change = useCallback((v: string | null) => set((old) => {
    const next = new URLSearchParams(old);
    if (v === null || v === '' || v === fallback) next.delete(name); else next.set(name, v);
    if (name !== 'page') next.delete('page');
    return next;
  }, { replace: true }), [set, name, fallback]);
  return [value, change];
}

export function useParams2(names: string[]) {
  const [q, set] = useSearchParams();
  const values = Object.fromEntries(names.map((n) => [n, q.get(n) ?? undefined])) as Record<string, string | undefined>;
  const clear = () => set((old) => { const next = new URLSearchParams(old); for (const n of [...names, 'page']) next.delete(n); return next; }, { replace: true });
  return { values, clear, any: names.some((n) => q.get(n)) };
}
