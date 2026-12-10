// Plain-language labels for values that come from the server.
// Used by: pages/IncidentDetection.jsx, pages/AlertHistory.jsx and components/AlertCard.jsx.

export const PREDICTION = {
  possible_fight: 'Possible violent behavior',
  normal: 'Normal behavior',
  MODEL_NOT_READY: 'Not available',
  COLLECTING_FRAMES: 'Starting…',
};

export const ALERT_STATUS = {PENDING_REVIEW: 'Pending review', CONFIRMED: 'Confirmed', DISMISSED: 'Dismissed'};

export const pct = v => v == null ? '—' : (v * 100).toFixed(1) + '%';
export const shortId = id => (id || '—').slice(0, 8);
