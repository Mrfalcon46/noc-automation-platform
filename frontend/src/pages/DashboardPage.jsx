import React, { useEffect, useState } from 'react';
import { alertsApi, ticketsApi, devicesApi, engineersApi } from '../api/client';
import { StatCard } from '../components/StatCard';
import { AlertBadge } from '../components/AlertBadge';
import { AlertTriangle, FileText, Server, Users, RefreshCw, CheckCircle } from 'lucide-react';
import { Link } from 'react-router-dom';

export const DashboardPage = () => {
  const [summary, setSummary] = useState({ critical: 0, warning: 0, ok: 0 });
  const [alerts, setAlerts] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [openTicketsCount, setOpenTicketsCount] = useState(0);
  const [deviceCount, setDeviceCount] = useState(0);
  const [onCallEngineer, setOnCallEngineer] = useState(null);
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState(null);

  const fetchData = async (showToast = false) => {
    setLoading(true);
    try {
      const [sumRes, alertsRes, ticketsRes, ticketSumRes, devRes, engRes] = await Promise.all([
        alertsApi.summary().catch(() => ({ data: { critical: 0, warning: 0, ok: 0 } })),
        alertsApi.list({ limit: 5 }).catch(() => ({ data: { items: [] } })),
        ticketsApi.list({ limit: 5, status: 'open' }).catch(() => ({ data: { items: [] } })),
        ticketsApi.summary().catch(() => ({ data: { open: 0, assigned: 0, in_progress: 0, resolved: 0, closed: 0 } })),
        devicesApi.list().catch(() => ({ data: [] })),
        engineersApi.list().catch(() => ({ data: { items: [] } })),
      ]);

      setSummary({
        critical: sumRes.data?.critical_active ?? 0,
        warning: sumRes.data?.warning_active ?? 0,
        ok: sumRes.data?.cleared ?? 0,
      });
      setAlerts(Array.isArray(alertsRes.data) ? alertsRes.data : (alertsRes.data?.items || []));
      setTickets(Array.isArray(ticketsRes.data) ? ticketsRes.data : (ticketsRes.data?.items || []));

      const openCount = (ticketSumRes.data?.open ?? 0) + (ticketSumRes.data?.assigned ?? 0) + (ticketSumRes.data?.in_progress ?? 0);
      setOpenTicketsCount(openCount);

      const rawDevices = Array.isArray(devRes.data) ? devRes.data : (devRes.data?.items || []);
      setDeviceCount(devRes.data?.total ?? rawDevices.length);

      const engineers = Array.isArray(engRes.data) ? engRes.data : (engRes.data?.items || []);
      const onCall = engineers.find((e) => e.is_on_call);
      setOnCallEngineer(onCall || engineers[0]);

      if (showToast) {
        setFeedback({ type: 'success', message: 'Dashboard telemetry data updated' });
        setTimeout(() => setFeedback(null), 3000);
      }
    } catch (err) {
      console.error('Failed fetching dashboard data', err);
      setFeedback({ type: 'error', message: 'Failed fetching dashboard data' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData(false);
    const interval = setInterval(() => fetchData(false), 30000); // 30s auto-refresh
    return () => clearInterval(interval);
  }, []);

  const handleQuickAck = async (alertId) => {
    try {
      await alertsApi.acknowledge(alertId, 'Quick ACK from NOC Dashboard');
      setFeedback({ type: 'success', message: `Alert #${alertId} acknowledged` });
      setTimeout(() => setFeedback(null), 3000);
      fetchData(false);
    } catch (err) {
      setFeedback({
        type: 'error',
        message: 'Failed to acknowledge alert: ' + (err.response?.data?.detail || err.message),
      });
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">NOC Operations Center</h1>
          <p className="page-subtitle">Real-time telemetry, automated ticketing, and switch orchestration</p>
        </div>
        <button className="btn btn-secondary" onClick={() => fetchData(true)} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {/* ── Feedback Banner ────────────────────────────────────────── */}
      {feedback && (
        <div
          style={{
            marginBottom: '1.25rem',
            padding: '0.75rem 1.25rem',
            borderRadius: '8px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            background: feedback.type === 'success' ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)',
            border: `1px solid ${feedback.type === 'success' ? 'rgba(16, 185, 129, 0.35)' : 'rgba(239, 68, 68, 0.35)'}`,
            color: feedback.type === 'success' ? '#10b981' : '#ef4444',
            fontSize: '0.85rem',
          }}
        >
          <span>{feedback.message}</span>
          <button
            onClick={() => setFeedback(null)}
            style={{ background: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer' }}
          >
            ✕
          </button>
        </div>
      )}

      {/* ── Key Metrics Grid ────────────────────────────────────────── */}
      <div className="stats-grid">
        <StatCard
          title="Critical Alerts"
          value={summary.critical}
          subtitle="Requires immediate triage"
          icon={AlertTriangle}
          color="#ef4444"
          bgGlow="rgba(239, 68, 68, 0.15)"
        />
        <StatCard
          title="Active Warnings"
          value={summary.warning}
          subtitle="Minor thresholds breached"
          icon={AlertTriangle}
          color="#f59e0b"
          bgGlow="rgba(245, 158, 11, 0.15)"
        />
        <StatCard
          title="Open Tickets"
          value={openTicketsCount}
          subtitle="Automated incident queue"
          icon={FileText}
          color="#3b82f6"
          bgGlow="rgba(59, 130, 246, 0.15)"
        />
        <StatCard
          title="Switches Managed"
          value={deviceCount}
          subtitle="Inventory synchronized"
          icon={Server}
          color="#10b981"
          bgGlow="rgba(16, 185, 129, 0.15)"
        />
        <StatCard
          title="On-Call Engineer"
          value={onCallEngineer?.name || 'Unassigned'}
          subtitle={onCallEngineer?.phone || 'No on-call active'}
          icon={Users}
          color="#8b5cf6"
          bgGlow="rgba(139, 92, 246, 0.15)"
        />
      </div>

      {/* ── Live Alerts & Open Tickets Feed ─────────────────────────── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(480px, 1fr))', gap: '1.5rem' }}>
        {/* Active Alerts */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3>🚨 Active Network Alerts</h3>
            <Link to="/alerts" style={{ color: '#3b82f6', fontSize: '0.85rem', textDecoration: 'none' }}>
              View All →
            </Link>
          </div>

          <div className="table-container">
            <table className="table">
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Device / Rule</th>
                  <th>Time</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {alerts.length === 0 ? (
                  <tr>
                    <td colSpan={4} style={{ textAlign: 'center', color: '#9ca3af', padding: '2rem' }}>
                      <CheckCircle size={24} color="#10b981" style={{ margin: '0 auto 8px', display: 'block' }} />
                      All systems nominal. No active alerts.
                    </td>
                  </tr>
                ) : (
                  alerts.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <AlertBadge severity={a.severity} />
                      </td>
                      <td>
                        <div style={{ fontWeight: '600' }}>{a.rule_name}</div>
                        <div style={{ fontSize: '0.75rem', color: '#9ca3af' }}>{a.device?.hostname || 'Unknown Host'}</div>
                      </td>
                      <td style={{ fontSize: '0.75rem', color: '#9ca3af' }}>
                        {new Date(a.first_triggered_at || a.created_at || Date.now()).toLocaleTimeString()}
                      </td>
                      <td>
                        {a.status !== 'acknowledged' && (
                          <button
                            className="btn btn-secondary"
                            style={{ padding: '0.35rem 0.65rem', fontSize: '0.75rem' }}
                            onClick={() => handleQuickAck(a.id)}
                          >
                            ACK
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Open Incident Tickets */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3>🎫 Incident Tickets</h3>
            <Link to="/tickets" style={{ color: '#3b82f6', fontSize: '0.85rem', textDecoration: 'none' }}>
              Manage Tickets →
            </Link>
          </div>

          <div className="table-container">
            <table className="table">
              <thead>
                <tr>
                  <th>Ticket #</th>
                  <th>Title</th>
                  <th>Priority</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {tickets.length === 0 ? (
                  <tr>
                    <td colSpan={4} style={{ textAlign: 'center', color: '#9ca3af', padding: '2rem' }}>
                      No active incident tickets.
                    </td>
                  </tr>
                ) : (
                  tickets.map((t) => (
                    <tr key={t.id}>
                      <td style={{ fontFamily: 'var(--font-mono)', fontWeight: '600', color: '#3b82f6' }}>
                        {t.ticket_number}
                      </td>
                      <td>
                        <div style={{ fontWeight: '500' }}>{t.title}</div>
                      </td>
                      <td>
                        <AlertBadge severity={t.priority} />
                      </td>
                      <td>
                        <span style={{ textTransform: 'capitalize', fontSize: '0.8rem', color: '#9ca3af' }}>
                          {t.status}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
