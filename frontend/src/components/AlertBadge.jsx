import React from 'react';

export const AlertBadge = ({ severity }) => {
  const sev = (severity || 'info').toLowerCase();
  
  let badgeClass = 'badge-info';
  let label = severity;

  if (sev === 'critical' || sev === 'p1' || sev === 'down' || sev === 'failed') {
    badgeClass = 'badge-critical';
  } else if (sev === 'warning' || sev === 'p2' || sev === 'partially_failed' || sev === 'assigned') {
    badgeClass = 'badge-warning';
  } else if (sev === 'ok' || sev === 'online' || sev === 'resolved' || sev === 'active' || sev === 'completed') {
    badgeClass = 'badge-ok';
  } else if (sev === 'running' || sev === 'in_progress') {
    badgeClass = 'badge-info';
  } else {
    badgeClass = 'badge-neutral';
  }

  return (
    <span className={`badge ${badgeClass}`}>
      {(badgeClass === 'badge-critical' || badgeClass === 'badge-ok' || badgeClass === 'badge-info') && (
        <span className="pulse-dot" />
      )}
      <span>{label}</span>
    </span>
  );
};
