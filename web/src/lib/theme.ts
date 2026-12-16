import { useSyncExternalStore } from 'react';

type Mode = 'light' | 'dark';
const listeners = new Set<() => void>();
const current = (): Mode => (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');

export function setTheme(mode: Mode) {
  document.documentElement.dataset.theme = mode;
  try { localStorage.setItem('zantr-theme', mode); } catch { /* private window */ }
  listeners.forEach((f) => f());
}
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
  let chosen: string | null = null;
  try { chosen = localStorage.getItem('zantr-theme'); } catch { /* private window */ }
  if (!chosen) { document.documentElement.dataset.theme = e.matches ? 'dark' : 'light'; listeners.forEach((f) => f()); }
});
export const useTheme = () => useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, current);
