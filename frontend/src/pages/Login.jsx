// Sign-in page. Calls the User Management service (POST /auth/login) through context/AuthContext.jsx.
// Used by: App.jsx when nobody is signed in.
import React, {useState} from 'react';
import {useAuth} from '../context/AuthContext';
import ThemeToggle from '../components/ThemeToggle';

export default function Login() {
  const {signIn} = useAuth();
  const [error, setError] = useState(''), [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('');
    const f = new FormData(e.target);
    try { await signIn(f.get('username'), f.get('password')); } catch (x) { setError(x.message); } finally { setBusy(false); }
  }
  return (
    <main className="login">
      <div className="panel login-panel">
        <div className="login-top"><div className="brand">CA <span>Campus AI</span></div><ThemeToggle/></div>
        <p className="eyebrow">AUTHORIZED ACCESS</p>
        <h1>Welcome back</h1>
        <p>Sign in to the campus safety prototype.</p>
        <form onSubmit={submit}>
          <label>Username<input name="username" autoComplete="username" required/></label>
          <label>Password<input name="password" type="password" autoComplete="current-password" required/></label>
          <button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
        </form>
        {error && <p className="error">{error}</p>}
        <small>Research prototype · Human review required</small>
      </div>
    </main>
  );
}
