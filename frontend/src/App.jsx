// App shell: login screen, side menu and the current page.
// Client–Server: the whole frontend is the client; it reaches the FastAPI server only through services/*.js.
// Layers on the client: pages + components (what the user sees) → services/*Api.js (HTTP calls) → services/api.js.
// Used by: main.jsx.
import React, {useState, useEffect, useRef} from 'react';
import {useAuth} from './context/AuthContext';
import Login from './pages/Login';
import StudentVerification from './pages/StudentVerification';
import IncidentDetection from './pages/IncidentDetection';
import AlertHistory from './pages/AlertHistory';
import UserManagement from './pages/UserManagement';
import Audit from './pages/Audit';
import Navbar, {PAGES} from './components/Navbar';
import ProtectedRoute from './components/ProtectedRoute';
import {alerts} from './services/incidentApi';

function Workspace() {
  const {session} = useAuth(), role = session.user.role;
  const [page, setPage] = useState(PAGES[role]?.[0]), [result, setResult] = useState(null), [popup, setPopup] = useState(null);
  const seen = useRef(new Set()), seenEscalated = useRef(new Set());

  // New alerts (created on the server by the IncidentDetected event) show as a red pop-up for the administrator.
  // So do alerts the server escalated because nobody reviewed them in time (FR-06, AlertEscalated),
  // including ones already waiting when the administrator logs in (startup = true).
  function notify(rows, startup = false) {
    const fresh = startup ? [] : rows.filter(a => !seen.current.has(a.alert_id));
    rows.forEach(a => seen.current.add(a.alert_id));
    const late = rows.filter(a => a.escalated_at && a.status === 'PENDING_REVIEW' && !seenEscalated.current.has(a.alert_id));
    late.forEach(a => seenEscalated.current.add(a.alert_id));
    if (fresh.length || late.length) setPopup(old => ({fresh: [...(old?.fresh || []), ...fresh], late: [...(old?.late || []), ...late]}));
  }
  function handleResult(r) { setResult(r); notify(r.alerts || []); }
  useEffect(() => {
    if (role !== 'administrator') return;
    let active = true, busy = false, baseline = true;
    async function poll() {
      if (busy) return; busy = true;
      try {
        const rows = await alerts(session.token); if (!active) return;
        notify(rows, baseline); baseline = false;
      } catch (e) { /* upload results also deliver alerts */ } finally { busy = false; }
    }
    poll(); const timer = setInterval(poll, 2000);
    return () => { active = false; clearInterval(timer); };
  }, [role, session.token]);

  const views = {
    'User management': <UserManagement/>,
    'Student verification': <StudentVerification/>,
    'Incident detection': <IncidentDetection result={result} setResult={handleResult}/>,
    'Alert history': <AlertHistory/>,
    'Audit': <Audit/>,
  };
  const allowed = Object.keys(PAGES).filter(r => PAGES[r].includes(page));
  return (
    <div className="layout">
      <Navbar page={page} setPage={setPage}/>
      <main className="workspace">
        <header><span>Campus safety / {page}</span><span className="tag">Campus AI · v1</span></header>
        <ProtectedRoute roles={allowed}>{views[page]}</ProtectedRoute>
        {role === 'administrator' && popup && <div role="alert" className="alert-popup">
          {popup.late.length > 0 ? <>
            <h2>Alert not reviewed in time</h2>
            <p>{popup.late.length} alert(s) were not confirmed or dismissed in time and have been escalated.</p>
          </> : <>
            <h2>Possible violent behavior detected</h2>
            <p>{popup.fresh.length} incident alert(s) saved. Review the footage before confirming.</p>
          </>}
          <button className="secondary" onClick={() => { setPopup(null); setPage('Incident detection'); }}>View incidents</button>{' '}
          <button className="secondary" onClick={() => setPopup(null)}>Dismiss</button>
        </div>}
      </main>
    </div>
  );
}

export default function App() {
  const {session} = useAuth();
  return session ? <Workspace key={session.token}/> : <Login/>;
}
