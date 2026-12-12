// Light/dark switch button. Used by: components/Navbar.jsx and pages/Login.jsx.
import React, {useState} from 'react';
import {initialTheme, saveTheme} from '../theme';

export default function ThemeToggle() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || initialTheme());
  function toggle() {
    const next = theme === 'dark' ? 'light' : 'dark';
    saveTheme(next);
    setTheme(next);
  }
  return (
    <button type="button" className="secondary theme-toggle" onClick={toggle} aria-pressed={theme === 'dark'}>
      {theme === 'dark' ? '☀ Light mode' : '☾ Dark mode'}
    </button>
  );
}
