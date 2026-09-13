import React, { useEffect, useState } from 'react';
import { alertsApi, ticketsApi, devicesApi, engineersApi, configJobsApi } from '../api/client';
import { StatCard } from '../components/StatCard';
import { AlertBadge } from '../components/AlertBadge';
import { useToast } from '../context/ToastContext';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  FileText,
  Server,
  Users,
  RefreshCw,
  CheckCircle2,
  ArrowUpRight,
  Radio,
  Sliders,
  ShieldAlert,
  Clock,
  ExternalLink,
  MessageSquare,
  Mail,
  Zap,
} from 'lucide-react';

export const DashboardPage = () => {
  const [summary, setSummary] = useState({ critical: 0, warning: 0, ok: 0 });
  const [alerts, setAlerts] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [recentJobs, setRecentJobs] = useState([]);
  const [openTicketsCount, setOpenTicketsCount] = useState(0);
  const [deviceCount, setDeviceCount] = useState(0);
  const [onCallEngineer, setOnCallEngineer] = useState(null);
  const [loading, setLoading] = useState(true);
  const [ackLoading, setAckLoading] = useState({});
  const toast = useToast();

  const fetchData = async (showToast = false) => {
    setLoading(true);
    try {
      const [sumRes, alertsRes, ticketsRes, ticketSumRes, devRes, engRes, jobsRes] = await Promise.all([
        alertsApi.summary().catch(() => ({ data: { critical_active: 0, warning_active: 0, cleared: 0 } })),
        alertsApi.list({ limit: 6 }).catch(() => ({ data: { items: [] } })),
        ticketsApi.list({ limit: 5, status: 'open' }).catch(() => ({ data: { items: [] } })),
        ticketsApi.summary().catch(() => ({ data: { open: 0, assigned: 0, in_progress: 0 } })),
        devicesApi.list().catch(() => ({ data: [] })),
        engineersApi.list().catch(() => ({ data: { items: [] } })),
        configJobsApi.list({ limit: 4 }).catch(() => ({ data: { items: [] } })),
      ]);

      setSummary({
        critical: sumRes.data?.critical_active ?? 0,
        warning: sumRes.data?.warning_active ?? 0,
        ok: sumRes.data?.cleared ?? 0,
      });

      setAlerts(Array.isArray(alertsRes.data) ? alertsRes.data : alertsRes.data?.items || []);
      setTickets(Array.isArray(ticketsRes.data) ? ticketsRes.data : ticketsRes.data?.items || []);
      setRecentJobs(Array.isArray(jobsRes.data) ? jobsRes.data : jobsRes.data?.items || []);

      const openCount = (ticketSumRes.data?.open ?? 0) + (ticketSumRes.data?.assigned ?? 0) + (ticketSumRes.data?.in_progress ?? 0);
      setOpenTicketsCount(openCount);

      const rawDevices = Array.isArray(devRes.data) ? devRes.data : devRes.data?.items || [];
      setDeviceCount(devRes.data?.total ?? rawDevices.length);

      const engineers = Array.isArray(engRes.data) ? engRes.data : engRes.data?.items || [];
      const onCall = engineers.find((e) => e.is_on_call);
      setOnCallEngineer(onCall || engineers[0] || null);

      if (showToast) {
        toast.success('Dashboard telemetry updated');
      }
    } catch (err) {
      console.error('Failed fetching dashboard data', err);
      toast.error('Failed to load telemetry feed');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData(false);
    const interval = setInterval(() => fetchData(false), 25000);
    return () => clearInterval(interval);
  }, []);

  const handleQuickAck = async (alertId) => {
    setAckLoading((prev) => ({ ...prev, [alertId]: true }));
    try {
      await alertsApi.acknowledge(alertId, 'Quick ACK from NOC Operations Overview');
      toast.success(`Alert #${alertId} acknowledged`);
      fetchData(false);
    } catch (err) {
      toast.error('Failed to acknowledge: ' + (err.response?.data?.detail || err.message));
    } finally {
      setAckLoading((prev) => ({ ...prev, [alertId]: false }));
    }
  };

  return (
    <div>
      {/* ── Page Header ────────────────────────────────────────────── */}
      <div className="page-header">
        <div>
          <h1 className="page-title">
            <Radio size={24} color="var(--primary)" />
            <span>NOC Operations Center</span>
          </h1>
          <p className="page-subtitle">Real-time telemetry, automated ticketing, and switch orchestration</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={() => fetchData(true)} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? 'Polling...' : 'Sync Now'}</span>
          </button>
          <Link to="/config-wizard" className="btn btn-primary">
            <Zap size={15} />
            <span>Push Switch Config</span>
          </Link>
        </div>
      </div>

      {/* ── Emergency Outage Banner if Critical Alerts Active ─────── */}
      {summary.critical > 0 && (
        <div
          style={{
            marginBottom: '1.75rem',
            padding: '1rem 1.5rem',
            borderRadius: 'var(--radius-lg)',
            background: 'linear-gradient(90deg, rgba(244, 63, 94, 0.15), rgba(244, 63, 94, 0.05))',
            border: '1px solid var(--status-critical-border)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            boxShadow: 'var(--shadow-glow-crimson)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '1rem' }}>
            <div
              style={{
                width: '40px',
                height: '40px',
                borderRadius: 'var(--radius-md)',
                background: 'var(--status-critical-bg)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'var(--status-critical)',
              }}
            >
              <ShieldAlert size={22} />
            </div>
            <div>
              <div style={{ fontWeight: 700, color: '#fff', fontSize: '1rem' }}>
                {summary.critical} High-Severity Incident{summary.critical > 1 ? 's' : ''} Require Immediate Attention
              </div>
              <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                Active outages detected in LibreNMS monitoring feed. Automated SLA countdowns are active.
              </div>
            </div>
          </div>
          <Link to="/alerts" className="btn btn-danger btn-sm">
            <span>Triage Outages</span>
            <ArrowUpRight size={14} />
          </Link>
        </div>
      )}

      {/* ── KPI Bento Grid ─────────────────────────────────────────── */}
      <div className="bento-grid">
        <StatCard
          title="Critical Outages"
          value={summary.critical}
          subtitle={summary.critical === 0 ? 'No active outages' : 'Requires immediate ACK'}
          icon={AlertTriangle}
          color="var(--status-critical)"
          bg="var(--status-critical-bg)"
        />
        <StatCard
          title="Active Tickets"
          value={openTicketsCount}
          subtitle="Open, assigned & in-progress"
          icon={FileText}
          color="var(--status-warning)"
          bg="var(--status-warning-bg)"
        />
        <StatCard
          title="Switches & Devices"
          value={deviceCount}
          subtitle="Managed network inventory"
          icon={Server}
          color="var(--accent-cyan)"
          bg="var(--accent-cyan-light)"
        />
        <StatCard
          title="Resolved Alerts"
          value={summary.ok}
          subtitle="Cleared from network monitor"
          icon={CheckCircle2}
          color="var(--status-ok)"
          bg="var(--status-ok-bg)"
        />
      </div>

      {/* ── Main Operations Bento Layout (2-Columns) ───────────────── */}
      <div className="bento-grid-2">
        {/* Left Column: Live Alerts Stream */}
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">
              <AlertTriangle size={18} color="var(--status-critical)" />
              <span>Live Alerts Feed</span>
            </h2>
            <Link to="/alerts" className="btn btn-secondary btn-sm">
              <span>View All</span>
              <ArrowUpRight size={14} />
            </Link>
          </div>

          {alerts.length === 0 ? (
            <div style={{ padding: '3rem 1rem', textAlign: 'center', color: 'var(--text-dim)' }}>
              <CheckCircle2 size={36} color="var(--status-ok)" style={{ margin: '0 auto 0.75rem auto', opacity: 0.8 }} />
              <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>No Active Alerts</div>
              <div style={{ fontSize: '0.85rem' }}>All network nodes and switch ports are operational</div>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              {alerts.slice(0, 5).map((alert) => (
                <div
                  key={alert.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '0.85rem 1rem',
                    borderRadius: 'var(--radius-md)',
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-card)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem', flex: 1, minWidth: 0 }}>
                    <AlertBadge severity={alert.severity || (alert.state === 1 ? 'critical' : 'warning')} />
                    <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      <div style={{ fontWeight: 600, fontSize: '0.88rem', color: 'var(--text-main)' }}>
                        {alert.rule_name || alert.device_hostname || `Alert #${alert.id}`}
                      </div>
                      <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                        {alert.device_hostname ? `${alert.device_hostname} • ` : ''}
                        {alert.created_at ? new Date(alert.created_at).toLocaleTimeString() : 'Recent'}
                      </div>
                    </div>
                  </div>

                  <div style={{ display: 'flex', gap: '0.5rem', marginLeft: '0.75rem' }}>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => handleQuickAck(alert.id)}
                      disabled={ackLoading[alert.id] || alert.state === 2}
                    >
                      {alert.state === 2 ? 'Acked' : ackLoading[alert.id] ? 'Saving...' : 'ACK'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right Column: Active Tickets & On-Call Dispatch */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          {/* Active Incident Tickets Card */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <FileText size={18} color="var(--primary)" />
                <span>Incident Queue</span>
              </h2>
              <Link to="/tickets" className="btn btn-secondary btn-sm">
                <span>All Tickets</span>
                <ArrowUpRight size={14} />
              </Link>
            </div>

            {tickets.length === 0 ? (
              <div style={{ padding: '2rem 1rem', textAlign: 'center', color: 'var(--text-dim)' }}>
                <FileText size={32} style={{ margin: '0 auto 0.5rem auto', opacity: 0.5 }} />
                <div style={{ fontSize: '0.85rem' }}>No open incident tickets in queue</div>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                {tickets.slice(0, 4).map((ticket) => (
                  <Link
                    key={ticket.id}
                    to="/tickets"
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '0.75rem 1rem',
                      borderRadius: 'var(--radius-md)',
                      background: 'var(--bg-input)',
                      border: '1px solid var(--border-card)',
                      textDecoration: 'none',
                      color: 'inherit',
                      transition: 'border-color 0.15s ease',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                      <span className="code-pill">{ticket.ticket_number}</span>
                      <div>
                        <div style={{ fontWeight: 600, fontSize: '0.85rem', color: 'var(--text-main)' }}>
                          {ticket.title}
                        </div>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>
                          Priority: <strong style={{ color: ticket.priority === 'P1' ? 'var(--status-critical)' : 'var(--status-warning)' }}>{ticket.priority}</strong>
                          {ticket.status && ` • Status: ${ticket.status}`}
                        </div>
                      </div>
                    </div>
                    <AlertBadge severity={ticket.priority === 'P1' ? 'critical' : ticket.priority === 'P2' ? 'warning' : 'info'} />
                  </Link>
                ))}
              </div>
            )}
          </div>

          {/* On-Call & Automation Quick Panel */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <Users size={18} color="var(--accent-cyan)" />
                <span>On-Call Operations</span>
              </h2>
              <Link to="/engineers" className="btn btn-secondary btn-sm">
                <span>Roster</span>
              </Link>
            </div>

            {onCallEngineer ? (
              <div
                style={{
                  padding: '1rem',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--bg-input)',
                  border: '1px solid var(--border-card)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
                  <div
                    style={{
                      width: '40px',
                      height: '40px',
                      borderRadius: '50%',
                      background: 'linear-gradient(135deg, #3b82f6, #06b6d4)',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontWeight: 700,
                      color: '#fff',
                    }}
                  >
                    {onCallEngineer.name?.charAt(0) || 'E'}
                  </div>
                  <div>
                    <div style={{ fontWeight: 600, color: 'var(--text-main)', fontSize: '0.9rem' }}>
                      {onCallEngineer.name}
                    </div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>
                      Tier {onCallEngineer.tier} Primary On-Call • {onCallEngineer.phone || 'No phone'}
                    </div>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: '0.4rem' }}>
                  {onCallEngineer.phone && (
                    <a
                      href={`https://wa.me/${onCallEngineer.phone.replace(/\D/g, '')}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-success btn-sm"
                      title="Open WhatsApp chat"
                    >
                      <MessageSquare size={13} />
                      <span>WhatsApp</span>
                    </a>
                  )}
                  {onCallEngineer.email && (
                    <a
                      href={`mailto:${onCallEngineer.email}`}
                      className="btn btn-secondary btn-sm"
                      title="Send email"
                    >
                      <Mail size={13} />
                    </a>
                  )}
                </div>
              </div>
            ) : (
              <div style={{ padding: '1rem', textAlign: 'center', color: 'var(--text-dim)', fontSize: '0.85rem' }}>
                No active on-call engineer assigned
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
