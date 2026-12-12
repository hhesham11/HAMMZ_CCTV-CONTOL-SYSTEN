// Client side of the Student Verification service (Client–Server: every call is an HTTP request).
// Used by: pages/StudentVerification.jsx. Server side: server/services/student_verification/controller.py.
import {api, download} from './api';

function post(path, fields, token) {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) f.append(k, v);
  return api(path, token, 'POST', f);
}

// Camera session (administrator and operator)
export const startRecording = (mime, token) => post('/students/recordings', {mime}, token);
export const saveChunk = (id, seq, file, token) => post(`/students/recordings/${id}/chunks`, {seq, file}, token);
export const stopRecording = (id, token) => api(`/students/recordings/${id}/stop`, token, 'POST');
export const publishCamera = (id, file, token) => post('/students/camera', {recording_id: id, file}, token);  // one frame → detection + verification

// Read-only lists (administrator and operator)
export const history = token => api('/students/history', token);
export const roster = token => api('/students/roster', token);
export const verifications = token => api('/students/verifications', token);

// Recordings (administrator only)
export const recordings = token => api('/students/recordings', token);
export const downloadRecording = (r, token) => download(`/students/recordings/${r.id}`, token, `camera-${r.id}.${r.mime.startsWith('video/mp4') ? 'mp4' : 'webm'}`);
