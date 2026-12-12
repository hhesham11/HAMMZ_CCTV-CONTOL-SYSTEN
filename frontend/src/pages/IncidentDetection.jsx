// Incident detection page (client side of the Client–Server architecture). Administrator only.
// Uploading calls the Video Processing service, which runs the Pipe-and-Filter pipeline on the server
// (read frames → detect people → classify behavior). Alerts are created on the server by the
// IncidentDetected event (Event-Driven); this page only reads them and sends the review decision.
// Used by: App.jsx.
import React, {useState, useEffect} from 'react';
import {incidentHistory, alerts, review, downloadIncident, downloadClip, modelStatus} from '../services/incidentApi';
import {useAuth} from '../context/AuthContext';
import AlertCard from '../components/AlertCard';
import VideoUpload from '../components/VideoUpload';
import CollapsiblePanel from '../components/CollapsiblePanel';
import {PREDICTION, ALERT_STATUS, pct, shortId} from '../labels';

function DetectionStatus({status}) {
  if (!status) return null;
  const t = status.metadata?.test_metrics;
  return (
    <section className="panel">
      <h2>Detection status</h2>
      {status.state === 'READY'
        ? <p><strong>Ready.</strong>{t ? ` Accuracy on test videos: ${pct(t.accuracy)}.` : ''}</p>
        : <p className="notice">Incident detection is not available yet. Uploaded videos are still checked for people, but no behavior prediction is made.</p>}
    </section>
  );
}

function summary(rows) {
  if (rows.some(r => r.label === 'possible_fight')) return 'Possible violent behavior';
  if (rows.some(r => r.label === 'normal')) return 'Normal behavior';
  if (rows.some(r => r.label === 'MODEL_NOT_READY')) return 'Incident detection not available';
  return 'Video too short to classify';
}

export default function IncidentDetection({result, setResult}) {
  const {session} = useAuth();
  const [rows, setRows] = useState([]), [saved, setSaved] = useState([]), [error, setError] = useState(''), [status, setStatus] = useState(null);

  useEffect(() => { modelStatus(session.token).then(setStatus).catch(e => setError(e.message)); }, [session.token]);
  async function load() {
    try {
      const [r, a] = await Promise.all([incidentHistory(session.token), alerts(session.token)]);
      setRows(r); setSaved(a); setError('');
    } catch (e) { setError(e.message); }
  }
  useEffect(() => { load(); const timer = setInterval(load, 5000); return () => clearInterval(timer); }, [result, session.token]);
  async function change(id, decision, comment) {
    try { await review(id, decision, session.token, comment); await load(); } catch (e) { setError(e.message); }
  }

  const names = Object.fromEntries(rows.map(r => [r.video_id, r.filename]));
  const videoName = id => names[id] || shortId(id);
  const newestFirst = [...saved].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  const pending = newestFirst.filter(a => a.status === 'PENDING_REVIEW');

  return <>
    <h1>Incident detection</h1>
    <p>Upload recorded footage to check it for possible violent behavior. Every alert needs a person to review it.</p>
    <DetectionStatus status={status}/>
    <VideoUpload onResult={setResult}/>
    {result && <section className="panel"><h2>Latest analysis</h2>
      <p><strong>{summary((result.samples || []).map(s => s.activity))}</strong></p><p>{result.filename || shortId(result.video_id)}</p></section>}
    {error && <p className="error">{error}</p>}

    <CollapsiblePanel title="Incident alerts" summary={saved.length ? `${pending.length} waiting for review · ${saved.length} total` : null}>
      {!saved.length && <p>No alerts recorded.</p>}
      {pending.map(a => <AlertCard key={a.alert_id} alert={a} video={videoName(a.video_id)} onReview={change} onClip={x => downloadClip(x, session.token).catch(e => setError(e.message))}/>)}
      {!!saved.length && <div className="table-wrap"><table>
        <thead><tr><th>Video</th><th>Time in video</th><th>Confidence</th><th>Status</th></tr></thead>
        <tbody>{newestFirst.map(a => (
          <tr key={a.alert_id}><td>{videoName(a.video_id)}</td><td>{a.timestamp_seconds}s</td><td>{pct(a.confidence)}</td><td>{ALERT_STATUS[a.status] || a.status}</td></tr>))}
        </tbody>
      </table></div>}
      {!!saved.length && <p className="muted">Who reviewed each alert is on the Alert history page.</p>}
    </CollapsiblePanel>

    {rows.map((r, i) => (
      <CollapsiblePanel key={r.video_id} title={r.filename || shortId(r.video_id)} summary={summary(r.predictions)} defaultOpen={i === 0}>
        <p>{r.created_at ? new Date(r.created_at).toLocaleString() : ''}</p>
        <button className="secondary" onClick={() => downloadIncident(r, session.token).catch(e => setError(e.message))}>Download original footage</button>
        <div className="table-wrap"><table>
          <thead><tr><th>Time (s)</th><th>Prediction</th><th>Confidence</th></tr></thead>
          <tbody>{r.predictions.map((p, k) => (
            <tr key={k}><td>{p.timestamp_seconds}</td><td>{PREDICTION[p.label] || p.label}</td><td>{pct(p.confidence)}</td></tr>))}
          </tbody>
        </table></div>
      </CollapsiblePanel>
    ))}
  </>;
}
