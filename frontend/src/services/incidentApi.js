// Client side of Incident Detection, Alert Management and Video Processing (HTTP).
// Used by: App.jsx (alert pop-up), pages/IncidentDetection.jsx, pages/AlertHistory.jsx.
import {api,download} from './api';
export const incidents=(id,token)=>api(`/incidents/${id}`,token);
export const alerts=token=>api('/alerts',token);
export const review=(id,status,token,comment)=>api(`/alerts/${id}`,token,'PATCH',comment?{status,comment}:{status});  // FR-05: optional comment

export const incidentHistory=token=>api('/incidents',token);
export const modelStatus=token=>api('/incidents/model-status',token);

export const downloadIncident=(r,token)=>download(`/recordings/incidents/${r.video_id}`,token,r.filename||`incident-${r.video_id}.mp4`);
// FR-03: the short evidence clip saved for one alert.
export const downloadClip=(a,token)=>download(`/recordings/clips/${a.alert_id}`,token,`evidence-${a.alert_id.slice(0,8)}.mp4`);
