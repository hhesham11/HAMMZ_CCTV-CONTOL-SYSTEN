// Video upload form. Used by: pages/IncidentDetection.jsx.
// Sends the file to the Video Processing service (POST /analyze) and hands the result back with onResult.
import React, {useState, useEffect} from 'react';
import {upload} from '../services/api';
import {useAuth} from '../context/AuthContext';

export default function VideoUpload({onResult}) {
  const {session} = useAuth();
  const [file, setFile] = useState(null), [busy, setBusy] = useState(false), [error, setError] = useState(''), [preview, setPreview] = useState('');
  useEffect(() => {
    if (!file) { setPreview(''); return; }
    const url = URL.createObjectURL(file); setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('');
    try { onResult(await upload(file, session.token)); } catch (x) { setError(x.message); } finally { setBusy(false); }
  }
  return (
    <section className="panel">
      <h2>Analyze recorded footage</h2>
      <p>Choose an MP4, AVI or MOV file (up to 100 MB). The video is checked for people and for possible violent behavior.</p>
      {preview && <video src={preview} controls playsInline style={{width: '100%', maxWidth: 640, display: 'block', marginBottom: 16}}/>}
      <form onSubmit={submit}>
        <input aria-label="Video file" type="file" accept=".mp4,.avi,.mov" required onChange={e => setFile(e.target.files[0])}/>
        <button disabled={!file || busy}>{busy ? 'Analyzing video…' : 'Start analysis'}</button>
      </form>
      {error && <p className="error">{error}</p>}
      {busy && <p role="status">Analyzing the video. Results appear when it is finished.</p>}
    </section>
  );
}
