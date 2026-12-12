// One alert waiting for review, with Confirm / Dismiss. Used by: pages/IncidentDetection.jsx.
// onReview sends the decision and the optional comment (FR-05) to the Alert Management service (PATCH /alerts/{id}).
// An alert the server escalated (FR-06, not reviewed in time) is marked in red.
import React, {useState} from 'react';
import {PREDICTION, ALERT_STATUS} from '../labels';

export default function AlertCard({alert, video, onReview, onClip}) {
  const [comment, setComment] = useState('');
  return (
    <article className="panel alert-card">
      <p className="eyebrow">POTENTIAL INCIDENT</p>
      <h2>{PREDICTION[alert.label] || 'Possible violent behavior'}</h2>
      {alert.escalated_at && alert.status === 'PENDING_REVIEW' && <p className="error">Escalated: this alert was not reviewed in time.</p>}
      <p>{alert.timestamp_seconds}s into the video · confidence {Math.round(alert.confidence * 100)}% · {alert.person_count} people visible</p>
      <p className="muted">Camera: {alert.camera || '—'} · Video: {video || alert.video_id}</p>
      {alert.evidence_clip && <p><button className="secondary" onClick={() => onClip(alert)}>Download evidence clip</button></p>}
      <strong>{ALERT_STATUS[alert.status] || alert.status}</strong>
      {alert.status === 'PENDING_REVIEW' && <>
        <label style={{marginTop: 12}}>Comment (optional)
          <input value={comment} maxLength={500} placeholder="What you saw in the footage" onChange={e => setComment(e.target.value)}/>
        </label>
        <div className="actions">
          <button onClick={() => onReview(alert.alert_id, 'CONFIRMED', comment)}>Confirm</button>
          <button className="secondary" onClick={() => onReview(alert.alert_id, 'DISMISSED', comment)}>Dismiss</button>
        </div>
      </>}
    </article>
  );
}
