import React, { useState, useEffect } from 'react';
import { Radio, ShieldAlert, LogOut, ChevronDown } from 'lucide-react';
import { alertsApi } from '../api/client';
import { useAuth } from '../context/AuthContext';

export const TopBar = ({ isSidebarCollapsed = false }) => {
  const [activeCriticalCount, setActiveCriticalCount] = useState(0);
  const { user, logout } = useAuth();

  useEffect(() => {
    const fetchTopStats = async () => {
      try {
        const alertsRes = await alertsApi.summary().catch(() => ({ data: { critical_active: 0 } }));
        setActiveCriticalCount(alertsRes.data?.critical_active || 0);
      } catch (err) {
        console.debug('Failed to fetch topbar stats', err);
      }
    };

    fetchTopStats();
    const interval = setInterval(fetchTopStats, 20000);
    return () => clearInterval(interval);
  }, []);

  const displayName = user?.full_name || (user?.email ? user.email.split('@')[0] : 'Operator');
  const userInitial = displayName.charAt(0).toUpperCase();

  return (
    <header className="topbar">
      <div className="topbar-left">
        {activeCriticalCount > 0 ? (
          <div className="ticker-badge critical">
            <span className="pulse-dot" />
            <ShieldAlert size={14} />
            <span>{activeCriticalCount} ACTIVE CRITICAL OUTAGE{activeCriticalCount > 1 ? 'S' : ''}</span>
          </div>
        ) : (
          <div className="ticker-badge nominal">
            <span className="pulse-dot" />
            <Radio size={14} />
            <span>ALL SYSTEMS OPERATIONAL</span>
          </div>
        )}
      </div>

      <div className="topbar-right">
        {/* User Profile Dropdown on Hover */}
        <div className="topbar-user-wrapper">
          <button
            type="button"
            className={`btn btn-primary topbar-user-trigger-btn ${isSidebarCollapsed ? 'expanded-user' : 'compact-user'}`}
            aria-label="User profile menu"
          >
            <div className="user-avatar-badge">
              {userInitial}
            </div>
            {isSidebarCollapsed && (
              <span className="topbar-user-name-expanded">{displayName}</span>
            )}
            <ChevronDown size={14} className="topbar-user-chevron" />
          </button>

          <div className="topbar-user-dropdown" role="menu">
            <div className="dropdown-user-header">
              <div className="user-avatar dropdown-avatar">
                {userInitial}
              </div>
              <div className="dropdown-user-info">
                <div className="dropdown-user-fullname">{user?.full_name || displayName}</div>
                <div className="dropdown-user-email">{user?.email || 'operator@noc.local'}</div>
                <div className="dropdown-user-badge-row">
                  <span className={`badge ${user?.role === 'admin' ? 'badge-warn' : 'badge-info'}`}>
                    {user?.role?.toUpperCase() || 'OPERATOR'}
                  </span>
                </div>
              </div>
            </div>

            <div className="dropdown-divider" />

            <button
              type="button"
              className="dropdown-signout-btn"
              onClick={logout}
            >
              <LogOut size={16} />
              <span>Sign Out</span>
            </button>
          </div>
        </div>
      </div>
    </header>
  );
};
