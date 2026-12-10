// One alert waiting for review, with Confirm / Dismiss. Used by: pages/IncidentDetection.jsx.
// onReview sends the decision to the Alert Management service (PATCH /alerts/{id}).
import React from 'react';
import {PREDICTION, ALERT_STATUS} from '../labels';

export default function AlertCard({alert, video, onReview}) {
  return (
    <article className="panel alert-card">
      <p className="eyebrow">POTENTIAL INCIDENT</p>
      <h2>{PREDICTION[alert.label] || 'Possible violent behavior'}</h2>
      <p>{alert.timestamp_seconds}s into the video · confidence {Math.round(alert.confidence * 100)}% · {alert.person_count} people visible</p>
      <p className="muted">Video: {video || alert.video_id}</p>
      <strong>{ALERT_STATUS[alert.status] || alert.status}</strong>
      {alert.status === 'PENDING_REVIEW' && <div className="actions">
        <button onClick={() => onReview(alert.alert_id, 'CONFIRMED')}>Confirm</button>
        <button className="secondary" onClick={() => onReview(alert.alert_id, 'DISMISSED')}>Dismiss</button>
      </div>}
    </article>
  );
}
