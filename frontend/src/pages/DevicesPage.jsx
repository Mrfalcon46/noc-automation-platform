import React, { useEffect, useState } from 'react';
import { devicesApi } from '../api/client';
import { Server, RefreshCw, Archive, CheckCircle2, AlertCircle, Search, Settings as SettingsIcon } from 'lucide-react';
import { AlertBadge } from '../components/AlertBadge';
import { Link } from 'react-router-dom';

export const DevicesPage = () => {
  const [devices, setDevices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [search, setSearch] = useState('');
  const [vendorFilter, setVendorFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [backupModal, setBackupModal] = useState({ isOpen: false, device: null, backups: [], loading: false, selectedBackup: null });

  const fetchDevices = async (showToast = false) => {
    setLoading(true);
    try {
      const params = {};
      if (search) params.search = search;
      if (vendorFilter) params.vendor = vendorFilter;
      if (statusFilter) params.status = statusFilter;
      const res = await devicesApi.list(params);
      const list = Array.isArray(res.data) ? res.data : (res.data?.items || []);
      setDevices(list);
      if (showToast) {
        setFeedback({
          type: 'success',
          message: `Refreshed switch inventory (${list.length} switch${list.length === 1 ? '' : 'es'})`,
        });
        setTimeout(() => setFeedback(null), 4000);
      }
    } catch (err) {
      console.error('Failed to load switches', err);
      setFeedback({
        type: 'error',
        message: 'Failed to load switch inventory: ' + (err.response?.data?.detail || err.message),
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDevices(false);
  }, [vendorFilter, statusFilter]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    fetchDevices(false);
  };

  const handleSyncLibreNMS = async () => {
    setSyncing(true);
    setFeedback({ type: 'info', message: 'Connecting to LibreNMS API and synchronizing switches...' });
    try {
      const res = await devicesApi.sync();
      const result = res.data?.result || {};
      const msg = res.data?.message || `Sync completed: ${result.created ?? 0} added, ${result.updated ?? 0} updated (${result.total_librenms ?? 0} found in LibreNMS)`;
      
      setFeedback({
        type: 'success',
        message: msg,
      });

      // Immediately refetch switch inventory
      await fetchDevices(false);
      setTimeout(() => setFeedback(null), 6000);
    } catch (err) {
      const detail = err.response?.data?.detail || err.message;
      setFeedback({
        type: 'error',
        message: `LibreNMS Synchronization failed: ${detail}`,
        showConfigLink: true,
      });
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

  // Filtered list client-side as well for instant responsiveness
  const filteredDevices = devices.filter((d) => {
    if (search) {
      const q = search.toLowerCase();
      const matchHost = d.hostname?.toLowerCase().includes(q);
      const matchIp = d.ip_address?.toLowerCase().includes(q);
      const matchVendor = d.vendor?.toLowerCase().includes(q);
      const matchHw = d.hardware?.toLowerCase().includes(q);
      if (!matchHost && !matchIp && !matchVendor && !matchHw) return false;
    }
    return true;
  });

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Switch Inventory</h1>
          <p className="page-subtitle">Managed network switch fleet, LibreNMS telemetry sync, and running-config snapshots</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
          <button 
            className="btn btn-secondary" 
            onClick={() => fetchDevices(true)} 
            disabled={loading || syncing}
            title="Reload switch list from database"
          >
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
          </button>
          <button 
            className="btn btn-primary" 
            onClick={handleSyncLibreNMS} 
            disabled={syncing || loading}
            title="Poll LibreNMS API and import all active switches"
          >
            <RefreshCw size={16} className={syncing ? 'animate-spin' : ''} />
            <span>{syncing ? 'Syncing with LibreNMS...' : 'Sync with LibreNMS'}</span>
          </button>
        </div>
      </div>

      {/* ── Status / Feedback Banner ─────────────────────────────────── */}
      {feedback && (
        <div
          style={{
            marginBottom: '1.25rem',
            padding: '0.85rem 1.25rem',
            borderRadius: '8px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '0.75rem',
            background:
              feedback.type === 'success'
                ? 'rgba(16, 185, 129, 0.15)'
                : feedback.type === 'error'
                ? 'rgba(239, 68, 68, 0.15)'
                : 'rgba(59, 130, 246, 0.15)',
            border: `1px solid ${
              feedback.type === 'success'
                ? 'rgba(16, 185, 129, 0.35)'
                : feedback.type === 'error'
                ? 'rgba(239, 68, 68, 0.35)'
                : 'rgba(59, 130, 246, 0.35)'
            }`,
            color:
              feedback.type === 'success'
                ? '#10b981'
                : feedback.type === 'error'
                ? '#ef4444'
                : '#3b82f6',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
            {feedback.type === 'success' && <CheckCircle2 size={18} />}
            {feedback.type === 'error' && <AlertCircle size={18} />}
            {feedback.type === 'info' && <RefreshCw size={18} className="animate-spin" />}
            <span style={{ fontSize: '0.875rem', fontWeight: '500', color: '#f3f4f6' }}>
              {feedback.message}
            </span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            {feedback.showConfigLink && (
              <Link
                to="/librenms"
                className="btn btn-secondary"
                style={{ padding: '0.25rem 0.65rem', fontSize: '0.75rem', display: 'inline-flex', alignItems: 'center', gap: '4px' }}
              >
                <SettingsIcon size={13} />
                <span>Configure LibreNMS</span>
              </Link>
            )}
            <button
              onClick={() => setFeedback(null)}
              style={{ background: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer', fontSize: '1rem', padding: '2px 6px' }}
            >
              ✕
            </button>
          </div>
        </div>
      )}

      {/* ── Filters & Search ────────────────────────────────────────── */}
      <div className="card" style={{ marginBottom: '1.25rem', padding: '0.85rem 1.25rem' }}>
        <form onSubmit={handleSearchSubmit} style={{ display: 'flex', gap: '1rem', alignItems: 'center', flexWrap: 'wrap' }}>
          <div style={{ position: 'relative', flex: 1, minWidth: '220px' }}>
            <Search size={16} style={{ position: 'absolute', left: '10px', top: '50%', transform: 'translateY(-50%)', color: '#6b7280' }} />
            <input
              type="text"
              className="input"
              style={{ paddingLeft: '2rem' }}
              placeholder="Search hostname, IP address, vendor, model..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <div style={{ minWidth: '160px' }}>
            <select
              className="input"
              value={vendorFilter}
              onChange={(e) => setVendorFilter(e.target.value)}
            >
              <option value="">All Vendors</option>
              <option value="cisco_ios">Cisco IOS</option>
              <option value="cisco_xe">Cisco IOS-XE</option>
              <option value="cisco_xr">Cisco IOS-XR</option>
              <option value="cisco_nxos">Cisco NX-OS</option>
              <option value="arista_eos">Arista EOS</option>
              <option value="juniper_junos">Juniper Junos</option>
              <option value="hp_procurve">HP / Aruba ProCurve</option>
              <option value="mikrotik_routeros">MikroTik RouterOS</option>
              <option value="fortinet">Fortinet FortiOS</option>
              <option value="paloalto_panos">Palo Alto PAN-OS</option>
              <option value="linux">Linux / SONiC</option>
            </select>
          </div>
          <div style={{ minWidth: '140px' }}>
            <select
              className="input"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All Statuses</option>
              <option value="active">Active (Up)</option>
              <option value="down">Down</option>
              <option value="maintenance">Maintenance</option>
            </select>
          </div>
        </form>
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
              <th>Location</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filteredDevices.length === 0 ? (
              <tr>
                <td colSpan={8} style={{ textAlign: 'center', padding: '3rem', color: '#9ca3af' }}>
                  {loading ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px' }}>
                      <RefreshCw size={18} className="animate-spin" />
                      <span>Loading switch inventory...</span>
                    </div>
                  ) : (
                    <div>
                      <p style={{ marginBottom: '0.75rem' }}>No network switches found.</p>
                      <button className="btn btn-primary" onClick={handleSyncLibreNMS} disabled={syncing}>
                        <RefreshCw size={14} className={syncing ? 'animate-spin' : ''} />
                        <span>Sync with LibreNMS Now</span>
                      </button>
                    </div>
                  )}
                </td>
              </tr>
            ) : (
              filteredDevices.map((d) => (
                <tr key={d.id}>
                  <td>
                    <AlertBadge severity={d.status || 'online'} />
                  </td>
                  <td style={{ fontWeight: '600', color: '#ffffff' }}>
                    {d.hostname}
                    {d.librenms_id && (
                      <span style={{ fontSize: '0.7rem', color: '#3b82f6', marginLeft: '6px', opacity: 0.8 }}>
                        #{d.librenms_id}
                      </span>
                    )}
                  </td>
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
