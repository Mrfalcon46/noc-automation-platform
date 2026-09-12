import React, { useEffect, useState } from 'react';
import { alertsApi } from '../api/client';
import { AlertBadge } from '../components/AlertBadge';
import { AlertTriangle, CheckCircle, CheckCircle2, AlertCircle, RefreshCw, Check } from 'lucide-react';

export const AlertsPage = () => {
  const [alerts, setAlerts] = useState([]);
  const [severityFilter, setSeverityFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState(null);
  const [ackModal, setAckModal] = useState({ isOpen: false, alertId: null, note: '' });

  const fetchAlerts = async (showToast = false) => {
    setLoading(true);
    try {
      const params = {};
      if (severityFilter) params.severity = severityFilter;
      if (statusFilter) params.status = statusFilter;
      const res = await alertsApi.list(params);
      const list = Array.isArray(res.data) ? res.data : (res.data?.items || []);
      setAlerts(list);
      if (showToast) {
        setFeedback({
          type: 'success',
          message: `Alerts feed refreshed (${list.length} alert${list.length === 1 ? '' : 's'})`,
        });
        setTimeout(() => setFeedback(null), 3500);
      }
    } catch (err) {
      console.error('Failed to load alerts', err);
      setFeedback({
        type: 'error',
        message: 'Failed to load alerts: ' + (err.response?.data?.detail || err.message),
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAlerts(false);
  }, [severityFilter, statusFilter]);

  const submitAck = async () => {
    try {
      await alertsApi.acknowledge(ackModal.alertId, ackModal.note || 'Acknowledged by operator');
      setAckModal({ isOpen: false, alertId: null, note: '' });
      setFeedback({ type: 'success', message: 'Alert acknowledged successfully' });
      setTimeout(() => setFeedback(null), 3500);
      fetchAlerts(false);
    } catch (err) {
      setFeedback({
        type: 'error',
        message: 'Failed acknowledging alert: ' + (err.response?.data?.detail || err.message),
      });
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Network Alerts Feed</h1>
          <p className="page-subtitle">Real-time alerts collected via LibreNMS integration poller</p>
        </div>
        <button className="btn btn-secondary" onClick={() => fetchAlerts(true)} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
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
                : 'rgba(239, 68, 68, 0.15)',
            border: `1px solid ${
              feedback.type === 'success'
                ? 'rgba(16, 185, 129, 0.35)'
                : 'rgba(239, 68, 68, 0.35)'
            }`,
            color: feedback.type === 'success' ? '#10b981' : '#ef4444',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
            {feedback.type === 'success' ? <CheckCircle2 size={18} /> : <AlertCircle size={18} />}
            <span style={{ fontSize: '0.875rem', fontWeight: '500', color: '#f3f4f6' }}>
              {feedback.message}
            </span>
          </div>
          <button
            onClick={() => setFeedback(null)}
            style={{ background: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer', fontSize: '1rem' }}
          >
            ✕
          </button>
        </div>
      )}

      {/* ── Filters ─────────────────────────────────────────────────── */}
      <div className="card" style={{ marginBottom: '1.5rem', display: 'flex', gap: '1rem', alignItems: 'center' }}>
        <div style={{ flex: 1 }}>
          <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
            Filter by Severity
          </label>
          <select
            className="select"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
          >
            <option value="">All Severities</option>
            <option value="critical">Critical</option>
            <option value="warning">Warning</option>
            <option value="ok">Resolved / OK</option>
          </select>
        </div>

        <div style={{ flex: 1 }}>
          <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
            Filter by Status
          </label>
          <select
            className="select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="active">Active</option>
            <option value="acknowledged">Acknowledged</option>
            <option value="cleared">Cleared</option>
          </select>
        </div>
      </div>

      {/* ── Alerts Table ────────────────────────────────────────────── */}
      <div className="table-container">
        <table className="table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Severity</th>
              <th>Rule Name</th>
              <th>Switch / Device</th>
              <th>Status</th>
              <th>Timestamp</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {alerts.length === 0 ? (
              <tr>
                <td colSpan={7} style={{ textAlign: 'center', padding: '3rem', color: '#9ca3af' }}>
                  <CheckCircle size={32} color="#10b981" style={{ margin: '0 auto 12px', display: 'block' }} />
                  No alerts matching the selected filters.
                </td>
              </tr>
            ) : (
              alerts.map((a) => (
                <tr key={a.id}>
                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.8rem', color: '#9ca3af' }}>
                    #{a.librenms_alert_id}
                  </td>
                  <td>
                    <AlertBadge severity={a.severity} />
                  </td>
                  <td style={{ fontWeight: '600' }}>{a.rule_name}</td>
                  <td>
                    <div>{a.device?.hostname || 'Unknown Host'}</div>
                    <div style={{ fontSize: '0.75rem', color: '#9ca3af' }}>{a.device?.ip_address}</div>
                  </td>
                  <td>
                    <span style={{ textTransform: 'capitalize', fontSize: '0.8rem', color: '#9ca3af' }}>
                      {a.status}
                    </span>
                  </td>
                  <td style={{ fontSize: '0.8rem', color: '#9ca3af' }}>
                    {new Date(a.first_triggered_at || a.created_at || Date.now()).toLocaleString()}
                  </td>
                  <td>
                    {a.status !== 'acknowledged' && (
                      <button
                        className="btn btn-secondary"
                        style={{ padding: '0.35rem 0.75rem', fontSize: '0.75rem' }}
                        onClick={() => setAckModal({ isOpen: true, alertId: a.id, note: '' })}
                      >
                        <Check size={14} /> ACK
                      </button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* ── ACK Modal ───────────────────────────────────────────────── */}
      {ackModal.isOpen && (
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
            <h3 style={{ marginBottom: '1rem' }}>Acknowledge Alert</h3>
            <p style={{ fontSize: '0.875rem', color: '#9ca3af', marginBottom: '1rem' }}>
              Add an optional triage note to attach to this alert record and forward to LibreNMS.
            </p>
            <textarea
              className="textarea"
              placeholder="e.g. Investigation in progress, checking SFP..."
              rows={3}
              value={ackModal.note}
              onChange={(e) => setAckModal({ ...ackModal, note: e.target.value })}
              style={{ marginBottom: '1.5rem' }}
            />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
              <button
                className="btn btn-secondary"
                onClick={() => setAckModal({ isOpen: false, alertId: null, note: '' })}
              >
                Cancel
              </button>
              <button className="btn btn-primary" onClick={submitAck}>
                Confirm ACK
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
