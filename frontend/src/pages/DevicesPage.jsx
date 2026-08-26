import React, { useEffect, useState } from 'react';
import { devicesApi } from '../api/client';
import { Server, RefreshCw, Archive, CheckCircle, ExternalLink } from 'lucide-react';
import { AlertBadge } from '../components/AlertBadge';

export const DevicesPage = () => {
  const [devices, setDevices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [backupModal, setBackupModal] = useState({ isOpen: false, device: null, backups: [], loading: false, selectedBackup: null });

  const fetchDevices = async () => {
    setLoading(true);
    try {
      const res = await devicesApi.list();
      setDevices(Array.isArray(res.data) ? res.data : (res.data?.items || []));
    } catch (err) {
      console.error('Failed to load switches', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDevices();
  }, []);

  const handleSyncLibreNMS = async () => {
    setSyncing(true);
    try {
      await devicesApi.sync();
      alert('Inventory synchronization job queued successfully.');
      setTimeout(fetchDevices, 2000);
    } catch (err) {
      alert('Failed syncing devices: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSyncing(false);
    }
  };

  const openBackups = async (device) => {
    setBackupModal({ isOpen: true, device, backups: [], loading: true, selectedBackup: null });
    try {
      const res = await devicesApi.getBackups(device.id);
      const backups = res.data || [];
      setBackupModal({
        isOpen: true,
        device,
        backups,
        loading: false,
        selectedBackup: backups[0] || null,
      });
    } catch (err) {
      setBackupModal({ isOpen: true, device, backups: [], loading: false, selectedBackup: null });
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Switch Inventory</h1>
          <p className="page-subtitle">Managed network switch fleet and running-configuration archives</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={fetchDevices} disabled={loading}>
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
            <span>Refresh</span>
          </button>
          <button className="btn btn-primary" onClick={handleSyncLibreNMS} disabled={syncing}>
            <RefreshCw size={16} className={syncing ? 'animate-spin' : ''} />
            <span>Sync with LibreNMS</span>
          </button>
        </div>
      </div>

      {/* ── Switch Table ────────────────────────────────────────────── */}
      <div className="table-container">
        <table className="table">
          <thead>
            <tr>
              <th>Status</th>
              <th>Hostname</th>
              <th>IP Address</th>
              <th>SSH Port</th>
              <th>Vendor / Driver</th>
              <th>Model / OS</th>
              <th>Site</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {devices.length === 0 ? (
              <tr>
                <td colSpan={8} style={{ textAlign: 'center', padding: '3rem', color: '#9ca3af' }}>
                  No network switches found. Click 'Sync with LibreNMS' or seed virtual lab switches.
                </td>
              </tr>
            ) : (
              devices.map((d) => (
                <tr key={d.id}>
                  <td>
                    <AlertBadge severity={d.status || 'online'} />
                  </td>
                  <td style={{ fontWeight: '600', color: '#ffffff' }}>{d.hostname}</td>
                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.825rem' }}>{d.ip_address}</td>
                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.825rem' }}>{d.ssh_port || 22}</td>
                  <td>
                    <span className="badge badge-info">{d.vendor}</span>
                  </td>
                  <td>
                    <div>{d.hardware || d.model || 'Generic Switch'}</div>
                    <div style={{ fontSize: '0.75rem', color: '#9ca3af' }}>{d.os_version || 'N/A'}</div>
                  </td>
                  <td>{d.location || d.site || 'Global DC'}</td>
                  <td>
                    <button
                      className="btn btn-secondary"
                      style={{ padding: '0.35rem 0.65rem', fontSize: '0.75rem' }}
                      onClick={() => openBackups(d)}
                    >
                      <Archive size={14} /> Backups
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* ── Backups Modal ───────────────────────────────────────────── */}
      {backupModal.isOpen && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.75)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div className="card" style={{ width: '850px', maxWidth: '92vw', height: '650px', display: 'flex', flexDirection: 'column' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <div>
                <h3 style={{ color: '#3b82f6' }}>Running-Config Backups: {backupModal.device?.hostname}</h3>
                <p style={{ fontSize: '0.8rem', color: '#9ca3af' }}>Stored snapshots in PostgreSQL (Contract C10)</p>
              </div>
              <button
                onClick={() => setBackupModal({ ...backupModal, isOpen: false })}
                style={{ background: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer', fontSize: '1.2rem' }}
              >
                ✕
              </button>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '240px 1fr', gap: '1rem', flex: 1, overflow: 'hidden' }}>
              {/* Backups List */}
              <div style={{ borderRight: '1px solid var(--border-color)', overflowY: 'auto', paddingRight: '0.5rem' }}>
                {backupModal.loading ? (
                  <div style={{ color: '#9ca3af', padding: '1rem' }}>Loading snapshots...</div>
                ) : backupModal.backups.length === 0 ? (
                  <div style={{ color: '#6b7280', padding: '1rem', fontSize: '0.85rem' }}>No backups recorded for this switch yet.</div>
                ) : (
                  backupModal.backups.map((b) => (
                    <div
                      key={b.id}
                      onClick={() => setBackupModal({ ...backupModal, selectedBackup: b })}
                      style={{
                        padding: '0.65rem',
                        borderRadius: '6px',
                        cursor: 'pointer',
                        marginBottom: '4px',
                        background: backupModal.selectedBackup?.id === b.id ? 'rgba(59, 130, 246, 0.15)' : 'var(--bg-input)',
                        border: '1px solid',
                        borderColor: backupModal.selectedBackup?.id === b.id ? 'var(--primary)' : 'var(--border-color)',
                      }}
                    >
                      <div style={{ fontSize: '0.8rem', fontWeight: '600', textTransform: 'capitalize' }}>
                        {b.backup_type} Backup
                      </div>
                      <div style={{ fontSize: '0.7rem', color: '#9ca3af' }}>
                        {new Date(b.created_at).toLocaleString()}
                      </div>
                    </div>
                  ))
                )}
              </div>

              {/* Backup Text Viewer */}
              <div style={{ overflowY: 'auto', background: '#030712', borderRadius: '8px', padding: '1rem', border: '1px solid #1f2937' }}>
                {backupModal.selectedBackup ? (
                  <pre style={{ margin: 0, fontFamily: 'var(--font-mono)', fontSize: '0.8rem', color: '#e5e7eb', whiteSpace: 'pre-wrap' }}>
                    {backupModal.selectedBackup.config_text}
                  </pre>
                ) : (
                  <div style={{ color: '#6b7280', textAlign: 'center', marginTop: '3rem' }}>
                    Select a snapshot from the left to view configuration text.
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
