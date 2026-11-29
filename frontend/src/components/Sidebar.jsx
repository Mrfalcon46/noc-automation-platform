import React, { useState, useEffect } from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  AlertTriangle,
  Ticket,
  Server,
  Terminal,
  Users,
  Radio,
  Settings,
  Shield,
  PanelLeftClose,
  PanelLeftOpen,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { alertsApi, ticketsApi } from '../api/client';

export const Sidebar = ({ isCollapsed = false, onToggleCollapse }) => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [criticalCount, setCriticalCount] = useState(0);
  const [openTicketCount, setOpenTicketCount] = useState(0);

  useEffect(() => {
    const fetchCounters = async () => {
      try {
        const [sumRes, ticketRes] = await Promise.all([
          alertsApi.summary().catch(() => ({ data: { critical_active: 0 } })),
          ticketsApi.summary().catch(() => ({ data: { open: 0, assigned: 0 } })),
        ]);
        setCriticalCount(sumRes.data?.critical_active || 0);
        const openTotal = (ticketRes.data?.open || 0) + (ticketRes.data?.assigned || 0);
        setOpenTicketCount(openTotal);
      } catch (e) {
        console.debug('Failed to fetch sidebar counters', e);
      }
    };

    fetchCounters();
    const interval = setInterval(fetchCounters, 10000);
    return () => clearInterval(interval);
  }, []);

  const sections = [
    {
      title: 'Operations',
      items: [
        { to: '/', label: 'Overview', icon: LayoutDashboard },
        { to: '/alerts', label: 'Network Alerts', icon: AlertTriangle, count: criticalCount, isCritical: criticalCount > 0 },
        { to: '/tickets', label: 'Incident Tickets', icon: Ticket, count: openTicketCount },
      ],
    },
    {
      title: 'Automation & Config',
      items: [
        { to: '/config-wizard', label: 'Config Studio', icon: Terminal },
        { to: '/devices', label: 'Device Inventory', icon: Server },
      ],
    },
    {
      title: 'Administration',
      adminOnly: true,
      items: [
        { to: '/engineers', label: 'Engineer Roster', icon: Users },
        { to: '/librenms', label: 'LibreNMS Sync', icon: Radio },
        { to: '/settings', label: 'System & Secrets', icon: Settings },
      ],
    },
  ];

  return (
    <aside className={`sidebar ${isCollapsed ? 'collapsed' : ''}`}>
      <div className="sidebar-brand">
        {!isCollapsed ? (
          <>
            <div className="sidebar-brand-content">
              <div className="sidebar-logo-icon" title="NOC Automation Platform">
                <Shield size={18} />
              </div>
              <div className="sidebar-brand-text">
                <span className="sidebar-title">NOC PLATFORM</span>
              </div>
            </div>
            <button
              type="button"
              onClick={onToggleCollapse}
              className="sidebar-collapse-btn"
              title="Collapse Sidebar"
              aria-label="Collapse Sidebar"
            >
              <PanelLeftClose size={18} />
            </button>
          </>
        ) : (
          <button
            type="button"
            onClick={onToggleCollapse}
            className="sidebar-collapse-btn collapsed-toggle"
            title="Expand Sidebar"
            aria-label="Expand Sidebar"
          >
            <PanelLeftOpen size={18} />
          </button>
        )}
      </div>

      <nav className="sidebar-nav">
        {sections.map((sec, idx) => {
          if (sec.adminOnly && !isAdmin) return null;
          return (
            <div key={idx} className="sidebar-section">
              {!isCollapsed && <div className="sidebar-section-title">{sec.title}</div>}
              {isCollapsed && <div className="sidebar-section-divider" />}
              {sec.items.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    title={isCollapsed ? item.label : undefined}
                    className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''} ${isCollapsed ? 'collapsed' : ''}`}
                  >
                    <div className="sidebar-link-left">
                      <Icon size={18} className="sidebar-link-icon" />
                      {!isCollapsed && <span className="sidebar-link-label">{item.label}</span>}
                    </div>
                    {item.count !== undefined && item.count > 0 && (
                      <span className={`sidebar-counter ${item.isCritical ? 'critical' : 'neutral'} ${isCollapsed ? 'collapsed-counter' : ''}`}>
                        {item.count}
                      </span>
                    )}
                  </NavLink>
                );
              })}
            </div>
          );
        })}
      </nav>
    </aside>
  );
};
