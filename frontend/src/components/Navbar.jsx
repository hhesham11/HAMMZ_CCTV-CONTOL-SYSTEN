// Side menu. The pages listed depend on the role (the server enforces the same rules on every request).
// Used by: App.jsx.
import React from 'react';
import {useAuth} from '../context/AuthContext';
import ThemeToggle from './ThemeToggle';

export const PAGES = {
  administrator: ['User management', 'Student verification', 'Incident detection', 'Alert history', 'Audit'],
  operator: ['Student verification'],
  auditor: ['Audit', 'Alert history'],
};

export default function Navbar({page, setPage}) {
  const {session, signOut} = useAuth();
  const role = session.user.role;
  return (
    <aside>
      <div className="brand">CA <span>Campus AI</span></div>
      <p className="eyebrow">WORKSPACE</p>
      {(PAGES[role] || []).map(l => <button key={l} className={'nav ' + (page === l ? 'selected' : '')} onClick={() => setPage(l)}>{l}</button>)}
      <div className="account">
        <ThemeToggle/>
        <strong>{session.user.username}</strong><small>{role}</small>
        <button className="secondary" onClick={signOut}>Sign out</button>
      </div>
    </aside>
  );
}
