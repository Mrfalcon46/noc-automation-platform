import React from 'react';

export const AlertBadge = ({ severity }) => {
  const sev = (severity || 'info').toLowerCase();
  
  let badgeClass = 'badge-info';
  let label = severity;

  if (sev === 'critical' || sev === 'p1' || sev === 'down') {
    badgeClass = 'badge-critical';
  } else if (sev === 'warning' || sev === 'p2') {
    badgeClass = 'badge-warning';
  } else if (sev === 'ok' || sev === 'online' || sev === 'resolved' || sev === 'active') {
    badgeClass = 'badge-ok';
  }

  return (
    <span className={`badge ${badgeClass}`}>
      <span className="pulse-dot"></span>
      {label}
    </span>
  );
};
