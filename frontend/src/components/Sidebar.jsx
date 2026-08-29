import React from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  FileText,
  Server,
  Terminal,
  Users,
  Settings,
  LogOut,
  Shield,
  Radio,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export const Sidebar = () => {
  const { user, logout } = useAuth();
  const isAdmin = user?.role === 'admin';

  const navItems = [
    { to: '/', label: 'Overview', icon: Activity },
    { to: '/alerts', label: 'Alerts Feed', icon: AlertTriangle },
    { to: '/tickets', label: 'Incident Tickets', icon: FileText },
    { to: '/devices', label: 'Switch Inventory', icon: Server },
    { to: '/config-wizard', label: 'Config Wizard', icon: Terminal },
    { to: '/engineers', label: 'Engineer Roster', icon: Users, adminOnly: true },
    { to: '/librenms', label: 'LibreNMS NMS', icon: Radio, adminOnly: true },
    { to: '/settings', label: 'WhatsApp & Settings', icon: Settings, adminOnly: true },
  ];

  const visibleNavItems = navItems.filter((item) => !item.adminOnly || isAdmin);

  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <div className="sidebar-logo">
          <Shield size={20} />
        </div>
        <div>
          <div className="sidebar-title">NOC Core</div>
          <div style={{ fontSize: '0.725rem', color: '#10b981', display: 'flex', alignItems: 'center', gap: '4px' }}>
            <span className="pulse-dot"></span> System Online
          </div>
        </div>
      </div>

      <nav className="sidebar-nav">
        {visibleNavItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
            >
              <Icon size={18} />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="sidebar-footer">
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          <span style={{ fontSize: '0.85rem', fontWeight: '600', color: '#f3f4f6' }}>
            {user?.full_name || user?.username || 'Operator'}
          </span>
          <span style={{ fontSize: '0.75rem', color: '#9ca3af', textTransform: 'capitalize' }}>
            {user?.role || 'admin'}
          </span>
        </div>
        <button
          onClick={logout}
          title="Sign Out"
          style={{
            background: 'transparent',
            border: 'none',
            color: '#9ca3af',
            cursor: 'pointer',
            padding: '4px',
            borderRadius: '4px',
          }}
        >
          <LogOut size={18} />
        </button>
      </div>
    </aside>
  );
};
