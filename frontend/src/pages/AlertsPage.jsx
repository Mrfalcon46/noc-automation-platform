import React, { useCallback, useEffect, useRef, useState } from 'react';
import { alertsApi, ticketsApi } from '../api/client';
import { AlertBadge } from '../components/AlertBadge';
import { Modal } from '../components/Modal';
import { CustomSelect } from '../components/CustomSelect';
import { useToast } from '../context/ToastContext';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Search,
  Check,
  FilePlus,
  ShieldAlert,
  Server,
  Filter,
  ArrowUpDown,
} from 'lucide-react';

export const AlertsPage = () => {
  const [alerts, setAlerts] = useState([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [activeTab, setActiveTab] = useState('all'); // all, critical, warning, acked, cleared
  const [loading, setLoading] = useState(true);
  const [ackModal, setAckModal] = useState({ isOpen: false, alertId: null, note: '' });
  const [ticketModal, setTicketModal] = useState({ isOpen: false, alert: null, priority: 'P1', description: '' });
  const [submitting, setSubmitting] = useState(false);
  const toast = useToast();
  const navigate = useNavigate();
  const knownActiveIdsRef = useRef(null);

  const fetchAlerts = useCallback(async (showToast = false, silent = false) => {
    if (!silent) {
      setLoading(true);
    }
    try {
      if (showToast) {
        await alertsApi.sync().catch(() => null);
      }
      const res = await alertsApi.list();
      const list = Array.isArray(res.data) ? res.data : res.data?.items || [];
      const activeAlerts = list.filter((a) => a.status === 'active');
      const nextActiveIds = new Set(activeAlerts.map((a) => a.id));

      if (knownActiveIdsRef.current !== null) {
        const newAlerts = activeAlerts.filter((a) => !knownActiveIdsRef.current.has(a.id));
        if (newAlerts.length === 1) {
          const item = newAlerts[0];
          toast.error(`New Alert: ${item.rule_name || 'Network Alert'} (${item.device_hostname || 'Device'})`);
        } else if (newAlerts.length > 1) {
          toast.error(`${newAlerts.length} new active network alerts detected`);
        }
      }
      knownActiveIdsRef.current = nextActiveIds;

      setAlerts(list);
      if (showToast) {
        toast.success(`Loaded ${list.length} network alerts`);
      }
    } catch (err) {
      console.error('Failed to load alerts', err);
      if (!silent) {
        toast.error('Failed to load alerts from LibreNMS');
      }
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  }, [toast]);

  useEffect(() => {
    fetchAlerts(false, false);
    const interval = setInterval(() => {
      fetchAlerts(false, true);
    }, 10000);
    return () => clearInterval(interval);
  }, [fetchAlerts]);

  const handleAckSubmit = async () => {
    setSubmitting(true);
    try {
      await alertsApi.acknowledge(ackModal.alertId, ackModal.note || 'Acknowledged via NOC Alert Portal');
      toast.success(`Alert #${ackModal.alertId} acknowledged`);
      setAckModal({ isOpen: false, alertId: null, note: '' });
      fetchAlerts(false);
    } catch (err) {
      toast.error('ACK failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSubmitting(false);
    }
  };

  const handleCreateTicketFromAlert = async () => {
    if (!ticketModal.alert) return;
    setSubmitting(true);
    try {
      const payload = {
        title: `Incident: ${ticketModal.alert.rule_name || ticketModal.alert.device_hostname || 'Network Outage'}`,
        description: ticketModal.description || ticketModal.alert.message || `Alert #${ticketModal.alert.id} triggered on ${ticketModal.alert.device_hostname}`,
        priority: ticketModal.priority,
        device_id: ticketModal.alert.device_id || null,
        alert_id: ticketModal.alert.id,
      };
      const res = await ticketsApi.create(payload);
      toast.success(`Ticket ${res.data.ticket_number} created successfully`);
      setTicketModal({ isOpen: false, alert: null, priority: 'P1', description: '' });
      navigate('/tickets');
    } catch (err) {
      toast.error('Failed creating ticket: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSubmitting(false);
    }
  };

  // Filter alerts by tab and search
  const filteredAlerts = alerts.filter((a) => {
    const sev = (a.severity || '').toLowerCase();
    const isCrit = sev === 'critical' || a.state === 1;
    const isWarn = sev === 'warning';
    const isAck = a.state === 2;
    const isCleared = a.state === 0;

    if (activeTab === 'critical' && !isCrit) return false;
    if (activeTab === 'warning' && !isWarn) return false;
    if (activeTab === 'acked' && !isAck) return false;
    if (activeTab === 'cleared' && !isCleared) return false;

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const matchHost = (a.device_hostname || '').toLowerCase().includes(q);
      const matchRule = (a.rule_name || '').toLowerCase().includes(q);
      const matchMsg = (a.message || '').toLowerCase().includes(q);
      const matchId = String(a.id).includes(q);
      return matchHost || matchRule || matchMsg || matchId;
    }

    return true;
  });

  const criticalCount = alerts.filter((a) => (a.severity || '').toLowerCase() === 'critical' || a.state === 1).length;
  const warningCount = alerts.filter((a) => (a.severity || '').toLowerCase() === 'warning').length;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            <AlertTriangle size={24} color="var(--status-critical)" />
            <span>Network Alerts Feed</span>
          </h1>
          <p className="page-subtitle">Real-time alerts collected via LibreNMS integration poller</p>
        </div>
        <button className="btn btn-secondary" onClick={() => fetchAlerts(true)} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {/* ── Filter Bar & Tabs ───────────────────────────────────────── */}
      <div
        className="card"
        style={{
          padding: '1rem',
          marginBottom: '1.5rem',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '1rem',
        }}
      >
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <button
            className={`btn btn-sm ${activeTab === 'all' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setActiveTab('all')}
          >
            All Alerts ({alerts.length})
          </button>
          <button
            className={`btn btn-sm ${activeTab === 'critical' ? 'btn-danger' : 'btn-secondary'}`}
            onClick={() => setActiveTab('critical')}
          >
            Critical ({criticalCount})
          </button>
          <button
            className={`btn btn-sm ${activeTab === 'warning' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setActiveTab('warning')}
          >
            Warnings ({warningCount})
          </button>
          <button
            className={`btn btn-sm ${activeTab === 'acked' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setActiveTab('acked')}
          >
            Acknowledged
          </button>
        </div>

        <div className="search-bar-wrapper" style={{ width: '280px' }}>
          <Search size={15} className="search-bar-icon" />
          <input
            type="text"
            className="search-bar-input"
            placeholder="Search rule, switch, ID..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>
      </div>

      {/* ── Alerts Data Table ──────────────────────────────────────── */}
      <div className="table-container">
        <table className="table">
          <thead>
            <tr>
              <th>ID & Severity</th>
              <th>Trigger Rule</th>
              <th>Target Switch / Device</th>
              <th>Timestamp</th>
              <th>Status</th>
              <th style={{ textAlign: 'right' }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filteredAlerts.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-dim)' }}>
                  {loading ? 'Polling active network alerts...' : 'No alerts match the selected filter'}
                </td>
              </tr>
            ) : (
              filteredAlerts.map((alert) => (
                <tr key={alert.id}>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
                      <span className="code-pill">#{alert.id}</span>
                      <AlertBadge severity={alert.severity || (alert.state === 1 ? 'critical' : 'warning')} />
                    </div>
                  </td>
                  <td>
                    <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>
                      {alert.rule_name || 'Generic Alert'}
                    </div>
                    {alert.message && (
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)', maxWidth: '340px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {alert.message}
                      </div>
                    )}
                  </td>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                      <Server size={14} color="var(--text-dim)" />
                      <span style={{ fontWeight: 500, color: 'var(--text-secondary)' }}>
                        {alert.device_hostname || `Device #${alert.device_id || 'N/A'}`}
                      </span>
                    </div>
                  </td>
                  <td>
                    <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                      {alert.created_at ? new Date(alert.created_at).toLocaleString() : 'Recent'}
                    </span>
                  </td>
                  <td>
                    {alert.state === 2 ? (
                      <span className="badge badge-info">Acked</span>
                    ) : alert.state === 1 ? (
                      <span className="badge badge-critical">Active Firing</span>
                    ) : (
                      <span className="badge badge-ok">Cleared</span>
                    )}
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
                      {alert.state !== 2 && (
                        <button
                          className="btn btn-secondary btn-sm"
                          onClick={() => setAckModal({ isOpen: true, alertId: alert.id, note: '' })}
                        >
                          <Check size={13} />
                          <span>ACK</span>
                        </button>
                      )}
                      <button
                        className="btn btn-primary btn-sm"
                        onClick={() =>
                          setTicketModal({
                            isOpen: true,
                            alert,
                            priority: alert.severity === 'critical' ? 'P1' : 'P2',
                            description: alert.message || '',
                          })
                        }
                      >
                        <FilePlus size={13} />
                        <span>Ticket</span>
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* ── ACK Modal ──────────────────────────────────────────────── */}
      <Modal
        isOpen={ackModal.isOpen}
        onClose={() => setAckModal({ isOpen: false, alertId: null, note: '' })}
        title={`Acknowledge Alert #${ackModal.alertId}`}
        footer={
          <>
            <button className="btn btn-secondary" onClick={() => setAckModal({ isOpen: false, alertId: null, note: '' })}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={handleAckSubmit} disabled={submitting}>
              {submitting ? 'Acknowledging...' : 'Confirm Acknowledge'}
            </button>
          </>
        }
      >
        <div className="form-group">
          <label className="form-label">Acknowledgement Note (Optional)</label>
          <textarea
            className="form-textarea"
            placeholder="e.g. Investigating switch port flap on Core-SW-01..."
            value={ackModal.note}
            onChange={(e) => setAckModal((prev) => ({ ...prev, note: e.target.value }))}
          />
        </div>
      </Modal>

      {/* ── Create Ticket Modal ────────────────────────────────────── */}
      <Modal
        isOpen={ticketModal.isOpen}
        onClose={() => setTicketModal({ isOpen: false, alert: null, priority: 'P1', description: '' })}
        title="Convert Alert to Incident Ticket"
        footer={
          <>
            <button className="btn btn-secondary" onClick={() => setTicketModal({ isOpen: false, alert: null, priority: 'P1', description: '' })}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={handleCreateTicketFromAlert} disabled={submitting}>
              {submitting ? 'Creating...' : 'Create Ticket'}
            </button>
          </>
        }
      >
        <div className="form-group">
          <label className="form-label">Priority Level</label>
          <CustomSelect
            value={ticketModal.priority}
            onChange={(e) => setTicketModal((prev) => ({ ...prev, priority: e.target.value }))}
            options={[
              { value: 'P1', label: 'P1 — Critical Outage (10m SLA)' },
              { value: 'P2', label: 'P2 — Major Degradation (20m SLA)' },
              { value: 'P3', label: 'P3 — Moderate / Normal (60m SLA)' },
              { value: 'P4', label: 'P4 — Low Severity Maintenance' },
            ]}
          />
        </div>

        <div className="form-group">
          <label className="form-label">Incident Description & Context</label>
          <textarea
            className="form-textarea"
            placeholder="Detail the failure symptoms and initial impact assessment..."
            value={ticketModal.description}
            onChange={(e) => setTicketModal((prev) => ({ ...prev, description: e.target.value }))}
          />
        </div>
      </Modal>
    </div>
  );
};
