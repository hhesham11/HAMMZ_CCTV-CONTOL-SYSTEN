// Alert history page: every incident alert and how it was reviewed. Read-only.
// Visible to the administrator and the auditor (the server checks the role on GET /alerts too).
// Alerts are created by the Alert Management service when it receives an IncidentDetected event
// (Event-Driven); this page reads them from that service over HTTP (Client–Server).
// Used by: App.jsx.
import React, {useEffect, useState} from 'react';
import {alerts} from '../services/incidentApi';
import {useAuth} from '../context/AuthContext';
import {PREDICTION, ALERT_STATUS, pct, shortId} from '../labels';

const FILTERS = ['ALL', 'PENDING_REVIEW', 'CONFIRMED', 'DISMISSED'];
const when = t => t ? new Date(t).toLocaleString() : '—';

export default function AlertHistory() {
  const {session} = useAuth();
  const [rows, setRows] = useState([]), [error, setError] = useState(''), [filter, setFilter] = useState('ALL');

  async function load() {
    try { setRows(await alerts(session.token)); setError(''); } catch (e) { setError(e.message); }
  }
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [session.token]);

  const sorted = [...rows].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  const shown = filter === 'ALL' ? sorted : sorted.filter(a => a.status === filter);
  const total = s => rows.filter(a => a.status === s).length;

  return <>
    <h1>Alert history</h1>
    <p>Every incident alert raised by the system, and who reviewed it.</p>
    <div className="metrics">
      <section className="panel"><p className="eyebrow">PENDING REVIEW</p><h2>{total('PENDING_REVIEW')}</h2></section>
      <section className="panel"><p className="eyebrow">CONFIRMED</p><h2>{total('CONFIRMED')}</h2></section>
      <section className="panel"><p className="eyebrow">DISMISSED</p><h2>{total('DISMISSED')}</h2></section>
    </div>
    <section className="panel">
      <label style={{maxWidth: 260}}>Show
        <select value={filter} onChange={e => setFilter(e.target.value)}>
          {FILTERS.map(f => <option key={f} value={f}>{f === 'ALL' ? 'All alerts' : ALERT_STATUS[f]}</option>)}
        </select>
      </label>
      {error && <p className="error">{error}</p>}
      {!shown.length && !error && <p>No alerts{filter === 'ALL' ? '' : ' with this status'}.</p>}
      {!!shown.length && <div className="table-wrap"><table>
        <thead><tr><th>Raised</th><th>Camera</th><th>Video</th><th>Time in video</th><th>Behavior</th><th>Confidence</th><th>People</th><th>Status</th><th>Escalated</th><th>Reviewed by</th><th>Reviewed at</th><th>Comment</th></tr></thead>
        <tbody>{shown.map(a => (
          <tr key={a.alert_id}>
            <td>{when(a.created_at)}</td><td>{a.camera || '—'}</td><td>{shortId(a.video_id)}</td><td>{a.timestamp_seconds}s</td>
            <td>{PREDICTION[a.label] || a.label}</td><td>{pct(a.confidence)}</td><td>{a.person_count ?? '—'}</td>
            <td>{ALERT_STATUS[a.status] || a.status}</td><td>{when(a.escalated_at)}</td><td>{a.reviewed_by || '—'}</td><td>{when(a.reviewed_at)}</td><td>{a.comment || '—'}</td>
          </tr>))}
        </tbody>
      </table></div>}
    </section>
  </>;
}
