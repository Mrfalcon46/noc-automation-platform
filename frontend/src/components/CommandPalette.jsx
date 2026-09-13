import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Search,
  LayoutDashboard,
  AlertTriangle,
  Ticket,
  Server,
  Sliders,
  Users,
  Activity,
  Settings,
  ArrowRight,
  Sparkles,
} from 'lucide-react';

const STATIC_ACTIONS = [
  { id: 'nav-dash', title: 'Dashboard Overview', category: 'Navigation', icon: LayoutDashboard, path: '/' },
  { id: 'nav-alerts', title: 'Active Network Alerts', category: 'Operations', icon: AlertTriangle, path: '/alerts' },
  { id: 'nav-tickets', title: 'Incident Response & Tickets', category: 'Operations', icon: Ticket, path: '/tickets' },
  { id: 'nav-devices', title: 'Device Inventory & Switches', category: 'Infrastructure', icon: Server, path: '/devices' },
  { id: 'nav-config', title: 'Switch Config Wizard', category: 'Automation', icon: Sliders, path: '/config-wizard' },
  { id: 'nav-engineers', title: 'On-Call Engineers & Roster', category: 'Team', icon: Users, path: '/engineers' },
  { id: 'nav-librenms', title: 'LibreNMS Telemetry Sync', category: 'Integrations', icon: Activity, path: '/librenms' },
  { id: 'nav-settings', title: 'Platform Settings & Secrets', category: 'Admin', icon: Settings, path: '/settings' },
];

export const CommandPalette = ({ isOpen, onClose }) => {
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef(null);
  const navigate = useNavigate();

  const filtered = STATIC_ACTIONS.filter(
    (item) =>
      item.title.toLowerCase().includes(query.toLowerCase()) ||
      item.category.toLowerCase().includes(query.toLowerCase())
  );

  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 50);
      setQuery('');
      setSelectedIndex(0);
    }
  }, [isOpen]);

  useEffect(() => {
    const handleKeyDown = (e) => {
      if (!isOpen) return;

      if (e.key === 'Escape') {
        onClose();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        setSelectedIndex((prev) => (prev + 1) % (filtered.length || 1));
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setSelectedIndex((prev) => (prev - 1 + filtered.length) % (filtered.length || 1));
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (filtered[selectedIndex]) {
          navigate(filtered[selectedIndex].path);
          onClose();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, selectedIndex, filtered, navigate, onClose]);

  if (!isOpen) return null;

  return (
    <div className="command-palette-backdrop" onClick={onClose}>
      <div className="command-palette" onClick={(e) => e.stopPropagation()}>
        <div className="command-search-header">
          <Search size={18} color="var(--primary)" />
          <input
            ref={inputRef}
            type="text"
            className="command-input"
            placeholder="Search commands, navigate pages, jump to switches..."
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
          />
          <span className="topbar-kbd">ESC</span>
        </div>

        <div className="command-results">
          {filtered.length === 0 ? (
            <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-dim)' }}>
              No commands matching "{query}"
            </div>
          ) : (
            filtered.map((item, idx) => {
              const Icon = item.icon;
              const isSelected = idx === selectedIndex;
              return (
                <div
                  key={item.id}
                  className={`command-item ${isSelected ? 'selected' : ''}`}
                  onClick={() => {
                    navigate(item.path);
                    onClose();
                  }}
                  onMouseEnter={() => setSelectedIndex(idx)}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <div
                      style={{
                        padding: '0.35rem',
                        borderRadius: '6px',
                        background: isSelected ? 'var(--primary)' : 'rgba(255,255,255,0.06)',
                        color: isSelected ? '#fff' : 'var(--text-muted)',
                      }}
                    >
                      <Icon size={16} />
                    </div>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: '0.9rem', color: isSelected ? '#fff' : 'var(--text-main)' }}>
                        {item.title}
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{item.category}</div>
                    </div>
                  </div>
                  <ArrowRight size={14} color={isSelected ? 'var(--primary)' : 'var(--text-dim)'} />
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
