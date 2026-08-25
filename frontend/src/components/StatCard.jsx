import React from 'react';

export const StatCard = ({ title, value, subtitle, icon: Icon, color = '#3b82f6', bgGlow = 'rgba(59, 130, 246, 0.15)' }) => {
  return (
    <div className="stat-card">
      <div className="stat-icon" style={{ backgroundColor: bgGlow, color: color }}>
        <Icon size={24} />
      </div>
      <div>
        <div className="stat-val" style={{ color: '#ffffff' }}>{value}</div>
        <div className="stat-label">{title}</div>
        {subtitle && <div style={{ fontSize: '0.725rem', color: '#6b7280', marginTop: '2px' }}>{subtitle}</div>}
      </div>
    </div>
  );
};
