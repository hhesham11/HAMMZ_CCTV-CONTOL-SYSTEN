// Light / dark mode. Presentation only: nothing is sent to the server.
// Used by: main.jsx (applies the theme before the first paint) and components/ThemeToggle.jsx.

const KEY = 'campus-ai-theme';

// Saved choice if there is one, otherwise the computer's own light/dark setting.
export function initialTheme() {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === 'light' || saved === 'dark') return saved;
  } catch (e) { /* storage blocked: fall back to the system setting */ }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

// styles.css switches colours on <html data-theme="...">.
export function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
}

// Called by ThemeToggle when the user clicks; remembered in this browser only.
export function saveTheme(theme) {
  applyTheme(theme);
  try { localStorage.setItem(KEY, theme); } catch (e) { /* not remembered, still applied */ }
}
