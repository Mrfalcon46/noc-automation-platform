import React, { useEffect, useState } from 'react';
import { engineersApi } from '../api/client';
import { Users, UserPlus, Upload, Phone, Mail, Award, Check, RefreshCw } from 'lucide-react';

export const EngineersPage = () => {
  const [engineers, setEngineers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [createModal, setCreateModal] = useState(false);
  const [newEngineer, setNewEngineer] = useState({ name: '', email: '', phone: '', tier: 1 });

  const fetchEngineers = async () => {
    setLoading(true);
    try {
      const res = await engineersApi.list();
      setEngineers(Array.isArray(res.data) ? res.data : (res.data?.items || []));
    } catch (err) {
      console.error('Failed to load engineers', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchEngineers();
  }, []);

  const handleToggleOnCall = async (eng) => {
    try {
      await engineersApi.toggleOnCall(eng.id, !eng.is_on_call);
      fetchEngineers();
    } catch (err) {
      alert('Failed updating on-call status');
    }
  };

  const handleCreateEngineer = async () => {
    try {
      await engineersApi.create(newEngineer);
      setCreateModal(false);
      setNewEngineer({ name: '', email: '', phone: '', tier: 1 });
      fetchEngineers();
    } catch (err) {
      alert('Failed creating engineer: ' + (err.response?.data?.detail || err.message));
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Engineer Roster & On-Call Dispatch</h1>
          <p className="page-subtitle">Manage escalation tiers, contact numbers for WhatsApp alerts, and shift schedules</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={fetchEngineers} disabled={loading}>
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
            <span>Refresh</span>
          </button>
          <button className="btn btn-primary" onClick={() => setCreateModal(true)}>
            <UserPlus size={16} />
            <span>Add Engineer</span>
          </button>
        </div>
      </div>

      {/* ── Engineers Grid ─────────────────────────────────────────── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: '1.25rem' }}>
        {engineers.map((eng) => (
          <div key={eng.id} className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <h3 style={{ fontSize: '1.1rem', color: '#ffffff' }}>{eng.name}</h3>
                <div style={{ display: 'flex', gap: '6px', marginTop: '4px' }}>
                  <span className="badge badge-info">Tier {eng.tier}</span>
                  {eng.is_on_call && <span className="badge badge-ok">On-Call Primary</span>}
                </div>
              </div>

              {/* On-Call Toggle Button */}
              <button
                className={`btn ${eng.is_on_call ? 'btn-success' : 'btn-secondary'}`}
                style={{ padding: '0.35rem 0.75rem', fontSize: '0.75rem' }}
                onClick={() => handleToggleOnCall(eng)}
              >
                {eng.is_on_call ? 'On-Call Active' : 'Set On-Call'}
              </button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', fontSize: '0.85rem', color: '#9ca3af' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Phone size={14} color="#3b82f6" />
                <span style={{ fontFamily: 'var(--font-mono)' }}>{eng.phone || 'No phone set'}</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Mail size={14} color="#3b82f6" />
                <span>{eng.email}</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Award size={14} color="#3b82f6" />
                <span>Max Active Capacity: {eng.max_active_tickets || 5} Tickets</span>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* ── Add Engineer Modal ─────────────────────────────────────── */}
      {createModal && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.7)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div className="card" style={{ width: '420px', maxWidth: '90vw' }}>
            <h3 style={{ marginBottom: '1.25rem' }}>Add Engineer to Roster</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Full Name</label>
                <input
                  className="input"
                  placeholder="e.g. Alice Cisco"
                  value={newEngineer.name}
                  onChange={(e) => setNewEngineer({ ...newEngineer, name: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Email</label>
                <input
                  className="input"
                  placeholder="alice@noc.local"
                  value={newEngineer.email}
                  onChange={(e) => setNewEngineer({ ...newEngineer, email: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Phone Number (WhatsApp with Country Code)</label>
                <input
                  className="input"
                  placeholder="+15551234567"
                  value={newEngineer.phone}
                  onChange={(e) => setNewEngineer({ ...newEngineer, phone: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Escalation Tier (1-3)</label>
                <select
                  className="select"
                  value={newEngineer.tier}
                  onChange={(e) => setNewEngineer({ ...newEngineer, tier: Number(e.target.value) })}
                >
                  <option value={1}>Tier 1 (Triage & Monitoring)</option>
                  <option value={2}>Tier 2 (Core & Switching Specialist)</option>
                  <option value={3}>Tier 3 (Principal / Architecture)</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
              <button className="btn btn-secondary" onClick={() => setCreateModal(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={handleCreateEngineer}>
                Save Engineer
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
