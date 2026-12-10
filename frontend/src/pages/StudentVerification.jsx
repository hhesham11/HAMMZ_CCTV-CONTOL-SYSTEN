// Student verification page (client side of the Client–Server architecture).
// It only talks to the Student Verification service through services/studentApi.js (HTTP).
// Used by: App.jsx, for the administrator and the operator. Both can run the camera;
// only the administrator sees and downloads saved recordings.
import React, {useState, useEffect, useRef} from 'react';
import {startRecording, saveChunk, stopRecording, publishCamera, history, recordings, downloadRecording, roster, verifications} from '../services/studentApi';
import {useAuth} from '../context/AuthContext';
import CollapsiblePanel from '../components/CollapsiblePanel';

// Box colours drawn over the live video (the same in light and dark mode).
const COLOURS = {VERIFIED: '#16a34a', NOT_MATCHED: '#dc2626', UNVERIFIED: '#6b7280'};
const PERSON_COLOUR = '#1e78be';
// Text colours in tables come from styles.css so they work in both themes.
const STATUS_CLASS = {VERIFIED: 'status-verified', NOT_MATCHED: 'status-not-matched', UNVERIFIED: 'status-unverified'};
const ROSTER_LABELS = {
  ENROLLED: 'Enrolled', PHOTO_MISSING: 'Reference photo missing', NO_FACE: 'No face found in photo',
  MULTIPLE_FACES: 'More than one face in photo', DUPLICATE_PHOTO: 'Same photo used by two students',
  PHOTO_UNREADABLE: 'Photo unreadable', MODEL_UNAVAILABLE: 'Verification unavailable', FAILED: 'Verification unavailable',
  LOADING: 'Loading', NOT_STARTED: 'Not loaded yet',
};

const faceLabel = f => f.status === 'VERIFIED' ? `${f.student_name} · ${f.student_id}` : f.status === 'NOT_MATCHED' ? 'Not Matched' : 'Unverified';
const resultLabel = s => s === 'VERIFIED' ? 'Verified' : s === 'NOT_MATCHED' ? 'Not Matched' : s === 'UNVERIFIED' ? 'Unverified'
  : String(s || '—').replace(/_/g, ' ').toLowerCase().replace(/^./, c => c.toUpperCase());

function summarize(faces) {
  if (!faces?.length) return 'Unverified';
  const v = faces.filter(f => f.status === 'VERIFIED').length, n = faces.filter(f => f.status === 'NOT_MATCHED').length;
  return v || n ? [v && `${v} verified`, n && `${n} not matched`].filter(Boolean).join(', ') : 'Unverified';
}

// Plain-language readiness line (users do not need to know which technology is used).
function readiness(m) {
  if (!m) return 'Checking face verification…';
  if (m.state === 'READY') return `Face verification ready · ${m.enrolled} of ${m.students.length} students enrolled`;
  if (m.state === 'MODEL_UNAVAILABLE' || m.state === 'FAILED') return 'Face verification is unavailable. Please contact the administrator.';
  return 'Face verification is starting… faces show as Unverified until it is ready.';
}

// Draws the person and face boxes returned by the server over the live video.
function draw(overlay, width, height, result) {
  overlay.width = width; overlay.height = height;
  const ctx = overlay.getContext('2d');
  ctx.clearRect(0, 0, width, height);
  ctx.lineWidth = 1; ctx.font = '12px sans-serif'; ctx.strokeStyle = ctx.fillStyle = PERSON_COLOUR;
  for (const p of result.persons || []) {
    const [x, y, x2, y2] = p.bbox;
    ctx.strokeRect(x, y, x2 - x, y2 - y);
    ctx.fillText(p.track_id != null ? `Person ${p.track_id}` : 'Person', x + 4, y + 14);
  }
  ctx.lineWidth = 3; ctx.font = 'bold 13px sans-serif';
  for (const f of result.faces || []) {
    const [x, y, x2, y2] = f.bbox, colour = COLOURS[f.status] || COLOURS.UNVERIFIED, text = faceLabel(f), top = Math.max(0, y - 22);
    ctx.strokeStyle = colour; ctx.strokeRect(x, y, x2 - x, y2 - y);
    ctx.fillStyle = colour; ctx.fillRect(x, top, ctx.measureText(text).width + 10, 22);
    ctx.fillStyle = 'white'; ctx.fillText(text, x + 5, top + 16);
  }
}

const Legend = () => (
  <p className="legend">
    <span className="status-verified">■ Verified (name · ID)</span>
    <span className="status-not-matched">■ Not Matched</span>
    <span className="status-unverified">■ Unverified</span>
    <span className="status-person">□ Person (not identified)</span>
  </p>
);

const count = (rows, word) => rows.length ? `${rows.length} ${word}${rows.length === 1 ? '' : 's'}` : null;

function ResultsPanel({results, error}) {
  return (
    <CollapsiblePanel title="Verification results" summary={count(results, 'record')}>
      <p>Each student is saved once per camera session. Green means verified.</p>
      {error && <p className="error">Verification results could not load: {error}</p>}
      {!results.length && !error && <p>No verification results yet.</p>}
      <div className="table-wrap"><table>
        <thead><tr><th>Time</th><th>Result</th><th>Student</th><th>Student ID</th><th>Person</th></tr></thead>
        <tbody>{results.map(r => (
          <tr key={r.id}>
            <td>{new Date(r.observed).toLocaleString()}</td>
            <td className={STATUS_CLASS[r.status]} style={{fontWeight: 700}}>{resultLabel(r.status)}{r.legacy && <small> (earlier version)</small>}</td>
            <td>{r.student_name || '—'}</td><td>{r.student_id || '—'}</td><td>{r.track_id ?? '—'}</td>
          </tr>))}
        </tbody>
      </table></div>
    </CollapsiblePanel>
  );
}

function HistoryPanel({logs, error}) {
  return (
    <CollapsiblePanel title="Detection history" summary={count(logs, 'record')}>
      {error && <p className="error">Detection history could not load: {error}</p>}
      {!logs.length && !error && <p>No detections yet.</p>}
      <div className="table-wrap"><table>
        <thead><tr><th>Time</th><th>Session</th><th>People</th><th>Faces</th><th>Person numbers</th><th>Verification</th></tr></thead>
        <tbody>{logs.map(r => (
          <tr key={r.id}>
            <td>{r.timestamp ? new Date(r.timestamp).toLocaleString() : '—'}</td>
            <td>{(r.recording_id || '—').slice(0, 8)}</td><td>{r.person_count ?? '—'}</td><td>{r.face_count ?? '—'}</td>
            <td>{(r.persons || []).map(p => p?.track_id ?? '—').join(', ')}</td><td>{summarize(r.faces)}</td>
          </tr>))}
        </tbody>
      </table></div>
    </CollapsiblePanel>
  );
}

// Administrator only (the server also refuses these requests for other roles).
function RecordingsPanel({saved, error, onDownload}) {
  return (
    <CollapsiblePanel title="Saved camera recordings" summary={count(saved, 'recording')}>
      <p>A recording can be downloaded after its camera is stopped.</p>
      {error && <p className="error">Recordings could not load: {error}</p>}
      {!saved.length && !error && <p>No recordings yet.</p>}
      <div className="table-wrap"><table>
        <thead><tr><th>Started</th><th>Recorded by</th><th>Status</th><th>Footage</th></tr></thead>
        <tbody>{saved.map(r => (
          <tr key={r.id}>
            <td>{r.started ? new Date(r.started).toLocaleString() : '—'}</td><td>{r.owner || '—'}</td>
            <td>{r.ended ? 'Closed' : 'Open / incomplete'}</td>
            <td><button className="secondary" disabled={!r.ended} onClick={() => onDownload(r)}>Download</button></td>
          </tr>))}
        </tbody>
      </table></div>
    </CollapsiblePanel>
  );
}

function RosterPanel({model}) {
  const students = model?.students || [];
  return (
    <CollapsiblePanel title="Enrolled students" summary={count(students, 'student')}>
      <p>Only enrolled students can be verified.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Student</th><th>Student ID</th><th>Status</th></tr></thead>
        <tbody>{students.map(s => (
          <tr key={s.student_id}><td>{s.student_name}</td><td>{s.student_id}</td><td>{ROSTER_LABELS[s.status] || s.status}</td></tr>))}
        </tbody>
      </table></div>
    </CollapsiblePanel>
  );
}

function CameraPage({token, isAdmin}) {
  const video = useRef(null), canvas = useRef(null), capture = useRef(null), mounted = useRef(true);
  const [running, setRunning] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [live, setLive] = useState(null), [logs, setLogs] = useState([]), [saved, setSaved] = useState([]);
  const [results, setResults] = useState([]), [model, setModel] = useState(null), [listErrors, setListErrors] = useState({});

  // Each list loads on its own, so one failing list never blanks the others.
  async function refresh() {
    const [rows, files, checks] = await Promise.allSettled([
      history(token), isAdmin ? recordings(token) : Promise.resolve([]), verifications(token)]);
    if (!mounted.current) return;
    if (rows.status === 'fulfilled') setLogs(rows.value);
    if (files.status === 'fulfilled') setSaved(files.value);
    if (checks.status === 'fulfilled') setResults(checks.value);
    setListErrors({history: rows.reason?.message, recordings: files.reason?.message, results: checks.reason?.message});
  }
  async function loadModel() {
    try { const m = await roster(token); if (mounted.current) setModel(m); }
    catch (e) { if (mounted.current) setError(e.message); }
  }

  // Stop: finish the browser recording, upload the last piece, close the session on the server, release the camera.
  async function stop() {
    const s = capture.current; if (!s) return;
    capture.current = null; clearInterval(s.timer);
    if (mounted.current) { setRunning(false); setBusy(true); setLive(null); }
    try {
      if (s.rec.state !== 'inactive') await new Promise(resolve => { s.rec.addEventListener('stop', resolve, {once: true}); s.rec.stop(); });
      await Promise.allSettled([s.pending, s.frameTask]);
      await stopRecording(s.id, token);
    } catch (e) { if (mounted.current) setError('Recording may be incomplete: ' + e.message); }
    finally {
      s.stream.getTracks().forEach(t => t.stop());
      if (video.current) video.current.srcObject = null;
      if (canvas.current) canvas.current.getContext('2d').clearRect(0, 0, canvas.current.width, canvas.current.height);
      if (mounted.current) { setBusy(false); refresh(); }
    }
  }

  // Start: open the camera, start a session on the server, upload the recording every 2 s
  // and send one frame per second for detection and verification.
  async function start() {
    setBusy(true); setError(''); let stream, id;
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw Error('Use a camera-enabled browser on this computer.');
      stream = await navigator.mediaDevices.getUserMedia({video: {width: {ideal: 640}, height: {ideal: 480}}, audio: false});
      const rec = new MediaRecorder(stream, {videoBitsPerSecond: 1000000});
      id = (await startRecording(rec.mimeType || 'video/webm', token)).recording_id;
      if (!mounted.current) { stream.getTracks().forEach(t => t.stop()); await stopRecording(id, token); return; }
      const s = {stream, rec, id, seq: 0, pending: Promise.resolve(), frameTask: Promise.resolve(), sending: false, lastResult: 0, lastRefresh: Date.now()};
      capture.current = s; video.current.srcObject = stream;
      rec.ondataavailable = e => {
        if (!e.data.size) return;
        const n = s.seq++;
        s.pending = s.pending.then(() => saveChunk(id, n, e.data, token));
        s.pending.catch(err => { if (mounted.current) setError('Recording upload failed: ' + err.message); stop(); });
      };
      rec.onerror = () => { setError('Camera recording failed'); stop(); };
      rec.start(2000); setRunning(true);
      s.timer = setInterval(() => {
        if (capture.current !== s) return;
        if (s.lastResult && Date.now() - s.lastResult > 2500 && canvas.current) canvas.current.getContext('2d').clearRect(0, 0, canvas.current.width, canvas.current.height);
        if (s.sending || !video.current?.videoWidth) return;
        s.sending = true;
        s.frameTask = (async () => {
          try {
            const v = video.current, c = document.createElement('canvas');
            c.width = Math.min(v.videoWidth, 640); c.height = Math.round(c.width * v.videoHeight / v.videoWidth);
            c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
            const blob = await new Promise(resolve => c.toBlob(resolve, 'image/jpeg', .8)); if (!blob) return;
            const result = await publishCamera(id, blob, token);
            if (capture.current !== s) return;
            s.lastResult = Date.now(); setLive(result);
            if (canvas.current) draw(canvas.current, c.width, c.height, result);
            if (result.stored_verifications || Date.now() - s.lastRefresh > 5000) { s.lastRefresh = Date.now(); await refresh(); }
          } catch (e) { if (mounted.current) setError('Detection: ' + e.message); }
          finally { s.sending = false; }
        })();
      }, 1000);
    } catch (e) {
      stream?.getTracks().forEach(t => t.stop());
      if (id) stopRecording(id, token).catch(() => {});
      setError(e.message);
    } finally { if (mounted.current) setBusy(false); }
  }

  useEffect(() => { mounted.current = true; refresh(); loadModel(); return () => { mounted.current = false; stop(); }; }, [token]);
  // Lists also refresh while the camera is off (e.g. another user's session).
  useEffect(() => { const t = setInterval(() => { if (!capture.current) refresh(); }, 5000); return () => clearInterval(t); }, [token]);
  useEffect(() => { if (model && !['NOT_STARTED', 'LOADING'].includes(model.state)) return; const t = setInterval(loadModel, 4000); return () => clearInterval(t); }, [model?.state, token]);

  const status = running
    ? (live ? `Recording · ${live.person_count} people · ${live.face_count} faces · ${live.verified_count ?? 0} verified · ${live.not_matched_count ?? 0} not matched` : 'Recording · waiting for first detection')
    : 'Camera stopped';
  return <>
    <h1>Student verification</h1>
    <section className="panel">
      <h2>Live camera</h2>
      <p>Open the camera and stand in front of it. Each face is checked against the enrolled students, and the session is recorded{isAdmin ? '.' : ' for the administrator.'} Use consented footage only.</p>
      <p className={model?.state === 'READY' ? 'muted' : 'notice'}>{readiness(model)}</p>
      <div style={{position: 'relative', maxWidth: 640}}>
        <video ref={video} autoPlay playsInline muted style={{width: '100%', display: 'block', background: '#152530', borderRadius: 8}}/>
        <canvas ref={canvas} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none', display: running ? 'block' : 'none'}}/>
      </div>
      <div className="actions">
        <button onClick={start} disabled={running || busy}>Open camera</button>
        <button className="secondary" onClick={stop} disabled={!running}>Stop camera</button>
      </div>
      <p role="status">{status}</p>
      {running && live?.verification_message && <p className="notice">{live.verification_message}</p>}
      {running && live?.storage_error && <p className="error">A verification result could not be saved. Please tell the administrator.</p>}
      <Legend/>
      {error && <p className="error">{error}</p>}
    </section>
    <ResultsPanel results={results} error={listErrors.results}/>
    <HistoryPanel logs={logs} error={listErrors.history}/>
    {isAdmin && <RecordingsPanel saved={saved} error={listErrors.recordings} onDownload={r => downloadRecording(r, token).catch(e => setError(e.message))}/>}
    <RosterPanel model={model}/>
  </>;
}

export default function StudentVerification() {
  const {session} = useAuth();
  return <CameraPage token={session.token} isAdmin={session.user.role === 'administrator'}/>;
}
