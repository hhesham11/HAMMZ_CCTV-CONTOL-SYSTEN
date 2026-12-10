// Client side of Incident Detection, Alert Management and Video Processing (HTTP).
// Used by: App.jsx (alert pop-up), pages/IncidentDetection.jsx, pages/AlertHistory.jsx.
import {api,download} from './api';
export const incidents=(id,token)=>api(`/incidents/${id}`,token);
export const alerts=token=>api('/alerts',token);
export const review=(id,status,token)=>api(`/alerts/${id}`,token,'PATCH',{status});

export const incidentHistory=token=>api('/incidents',token);
export const modelStatus=token=>api('/incidents/model-status',token);

export const downloadIncident=(r,token)=>download(`/recordings/incidents/${r.video_id}`,token,r.filename||`incident-${r.video_id}.mp4`);
