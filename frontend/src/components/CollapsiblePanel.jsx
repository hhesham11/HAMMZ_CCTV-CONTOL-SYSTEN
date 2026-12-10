// A panel whose content can be minimised or maximised with the arrow next to its title.
// Used by: pages/StudentVerification.jsx and pages/IncidentDetection.jsx (history tables).
// Presentation only: it hides content on screen, it does not change any data.
import React, {useState, useId} from 'react';

export default function CollapsiblePanel({title, summary, defaultOpen = true, children}) {
  const [open, setOpen] = useState(defaultOpen);
  const bodyId = useId();
  return (
    <section className="panel">
      <h2 className="collapse-head">
        <button type="button" className="collapse-toggle" aria-expanded={open} aria-controls={bodyId}
                onClick={() => setOpen(!open)}>
          <span className="arrow" aria-hidden="true">{open ? '▾' : '▸'}</span>
          <span>{title}</span>
          {summary && <span className="collapse-summary">{summary}</span>}
        </button>
      </h2>
      <div id={bodyId} hidden={!open}>{children}</div>
    </section>
  );
}
