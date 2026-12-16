// Runs before the first paint, so a page never flashes in the wrong theme.
try {
  var t = localStorage.getItem('zantr-theme');
  document.documentElement.dataset.theme = t || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
} catch (e) {
  document.documentElement.dataset.theme = 'light';
}
