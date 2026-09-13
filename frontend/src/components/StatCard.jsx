import React from 'react';

export const StatCard = ({
  title,
  value,
  subtitle,
  icon: Icon,
  color = 'var(--primary)',
  bg = 'rgba(99, 102, 241, 0.12)',
  trend,
}) => {
  return (
    <div className="stat-card">
      <div className="stat-card-top">
        <span className="stat-label">{title}</span>
        {Icon && (
          <div className="stat-icon-wrapper" style={{ background: bg, color }}>
            <Icon size={18} />
          </div>
        )}
      </div>

      <div className="stat-value">{value}</div>

      {(subtitle || trend) && (
        <div className="stat-footer">
          {trend && (
            <span style={{ color: trend.startsWith('+') ? 'var(--status-critical)' : 'var(--status-ok)', fontWeight: 600 }}>
              {trend}
            </span>
          )}
          <span>{subtitle}</span>
        </div>
      )}
    </div>
  );
};
