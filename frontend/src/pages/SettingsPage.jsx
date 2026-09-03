import React, { useEffect, useState } from 'react';
import { notificationsApi, ticketsApi, engineersApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  Mail,
  RefreshCw,
  Send,
  CheckCircle,
  AlertTriangle,
  ShieldAlert,
  FileText,
  User,
  Radio,
  Clock,
  Layers,
  Check,
} from 'lucide-react';
import { AlertBadge } from '../components/AlertBadge';

export const SettingsPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';

  const [statusData, setStatusData] = useState(null);
  const [loading, setLoading] = useState(true);

  // Test notification state
  const [testEmail, setTestEmail] = useState('');
  const [testMessage, setTestMessage] = useState('NOC Platform test alert — Automated Incident Channel');
  const [sendingTest, setSendingTest] = useState(false);
  const [testResult, setTestResult] = useState(null);

  // Active tickets & incident dispatcher state
  const [activeTickets, setActiveTickets] = useState([]);
  const [engineers, setEngineers] = useState([]);
  const [selectedTicketId, setSelectedTicketId] = useState('');
  const [selectedEngineerId, setSelectedEngineerId] = useState('');
  const [customRecipientEmail, setCustomRecipientEmail] = useState('');
  const [dispatching, setDispatching] = useState(false);
  const [dispatchResult, setDispatchResult] = useState(null);

  const fetchStatus = async () => {
    setLoading(true);
    try {
      const res = await notificationsApi.getStatus();
      setStatusData(res.data);
    } catch (err) {
      setStatusData({ error: err.message });
    } finally {
      setLoading(false);
    }
  };

  const fetchTicketsAndEngineers = async () => {
    try {
      const [ticketsRes, engRes] = await Promise.all([
        ticketsApi.list({ limit: 50 }),
        engineersApi.list(),
      ]);
      const openOrAssigned = (ticketsRes.data.items || []).filter(
        (t) => t.status === 'open' || t.status === 'assigned' || t.status === 'in_progress'
      );
      setActiveTickets(openOrAssigned);
      setEngineers(engRes.data || []);
      if (openOrAssigned.length > 0) {
        setSelectedTicketId(String(openOrAssigned[0].id));
      }
    } catch (err) {
      console.error('Failed loading tickets or engineers:', err);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      fetchStatus();
      fetchTicketsAndEngineers();
    }
  }, [isAdmin]);

  const handleSendTest = async () => {
    if (!testEmail || !testEmail.includes('@')) {
      alert('Please enter a valid email address');
      return;
    }
    setSendingTest(true);
    setTestResult(null);
    try {
      await notificationsApi.sendTest(testEmail, testMessage);
      setTestResult({ success: true, message: 'Notification successfully dispatched!' });
    } catch (err) {
      setTestResult({ success: false, message: err.response?.data?.detail || err.message });
    } finally {
      setSendingTest(false);
    }
  };

  const handleDispatchTicket = async () => {
    if (!selectedTicketId) {
      alert('Please select an active ticket');
      return;
    }

    setDispatching(true);
    setDispatchResult(null);
    try {
      const payload = {
        ticket_id: parseInt(selectedTicketId, 10),
        engineer_id: selectedEngineerId ? parseInt(selectedEngineerId, 10) : undefined,
        recipient_email: customRecipientEmail || undefined,
      };

      await notificationsApi.dispatchTicketAlert(payload);
      setDispatchResult({ success: true, message: 'Incident alert successfully dispatched!' });
    } catch (err) {
      setDispatchResult({ success: false, message: err.response?.data?.detail || err.message });
    } finally {
      setDispatching(false);
    }
  };

  if (!isAdmin) {
    return (
      <div className="card" style={{ maxWidth: '600px', margin: '4rem auto', textAlign: 'center', padding: '3rem 2rem' }}>
        <div style={{ display: 'inline-flex', padding: '16px', background: 'rgba(239, 68, 68, 0.15)', borderRadius: '50%', color: '#ef4444', marginBottom: '1.5rem' }}>
          <ShieldAlert size={36} />
        </div>
        <h2 style={{ fontSize: '1.5rem', marginBottom: '0.75rem' }}>Administrator Access Required</h2>
        <p style={{ color: '#9ca3af', marginBottom: '2rem', fontSize: '0.9rem' }}>
          Notification configuration and incident dispatching are restricted to system administrators.
        </p>
        <a href="/" className="btn btn-primary" style={{ display: 'inline-flex', justifyContent: 'center' }}>
          Return to Dashboard
        </a>
      </div>
    );
  }

  const emailConfig = statusData?.channels?.email;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Notification Channels & Incident Alerting</h1>
          <p className="page-subtitle">Manage automated alert dispatching, SMTP email gateways, and incident escalation policies</p>
        </div>
        <button className="btn btn-secondary" onClick={() => { fetchStatus(); fetchTicketsAndEngineers(); }} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '1.5rem', marginBottom: '1.5rem' }}>
        {/* ── Primary Email Notification Channel ───────────────────── */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div style={{ padding: '8px', background: 'rgba(59, 130, 246, 0.15)', borderRadius: '8px', color: '#3b82f6' }}>
                <Mail size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem' }}>SMTP Email Alerts</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Primary Incident Notification Channel</p>
              </div>
            </div>
            <AlertBadge severity={emailConfig?.configured ? 'online' : 'warning'} />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '1.5rem', fontSize: '0.85rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>SMTP Server:</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontWeight: '600' }}>
                {emailConfig?.host ? `${emailConfig.host}:${emailConfig.port}` : 'Not configured (Local log fallback)'}
              </span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>Sender Email:</span>
              <span style={{ fontFamily: 'var(--font-mono)' }}>{emailConfig?.from_email || 'noc@localhost'}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>TLS Encryption:</span>
              <span style={{ fontWeight: '600', color: emailConfig?.tls ? '#10b981' : '#9ca3af' }}>
                {emailConfig?.tls ? 'Enabled (STARTTLS)' : 'Disabled'}
              </span>
            </div>
          </div>

          <div style={{ background: 'var(--bg-input)', padding: '1.25rem', borderRadius: '8px' }}>
            <h4 style={{ fontSize: '0.9rem', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Send size={15} /> Send Test Incident Alert
            </h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <input
                type="email"
                className="input-field"
                placeholder="recipient@domain.com"
                value={testEmail}
                onChange={(e) => setTestEmail(e.target.value)}
                style={{ fontSize: '0.85rem' }}
              />
              <textarea
                className="input-field"
                rows={2}
                value={testMessage}
                onChange={(e) => setTestMessage(e.target.value)}
                style={{ fontSize: '0.82rem', resize: 'vertical' }}
              />
              <button
                className="btn btn-primary"
                onClick={handleSendTest}
                disabled={sendingTest}
                style={{ justifyContent: 'center' }}
              >
                <Send size={14} className={sendingTest ? 'animate-spin' : ''} />
                <span>{sendingTest ? 'Dispatching...' : 'Dispatch Test Alert'}</span>
              </button>
              {testResult && (
                <div style={{
                  padding: '0.6rem 0.75rem',
                  borderRadius: '6px',
                  fontSize: '0.8rem',
                  background: testResult.success ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)',
                  color: testResult.success ? '#34d399' : '#f87171',
                }}>
                  {testResult.message}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* ── Secondary / Replan Status Card ───────────────────────── */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div style={{ padding: '8px', background: 'rgba(245, 158, 11, 0.15)', borderRadius: '8px', color: '#f59e0b' }}>
                <Layers size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem' }}>WhatsApp & ChatOps Channel</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Architecture Replanning in Progress</p>
              </div>
            </div>
            <span style={{ fontSize: '0.75rem', padding: '0.2rem 0.6rem', borderRadius: '999px', background: 'rgba(245, 158, 11, 0.15)', color: '#f59e0b', fontWeight: '600' }}>
              REPLANNING
            </span>
          </div>

          <div style={{ fontSize: '0.85rem', color: '#9ca3af', lineHeight: 1.5, marginBottom: '1.5rem' }}>
            <p style={{ marginBottom: '0.75rem' }}>
              The legacy WhatsApp Web Gateway (Evolution API) has been cleanly decommissioned to prevent connection drops, session timeouts, and database contention.
            </p>
            <div style={{ background: 'rgba(245, 158, 11, 0.1)', border: '1px solid rgba(245, 158, 11, 0.25)', borderRadius: '8px', padding: '1rem', color: '#fbbf24' }}>
              <strong style={{ display: 'block', marginBottom: '4px' }}>Phase 2 Candidate Architectures:</strong>
              <ul style={{ margin: 0, paddingLeft: '1.2rem', fontSize: '0.8rem', lineHeight: 1.6 }}>
                <li><strong>Official Meta WhatsApp Cloud API:</strong> High-throughput Graph API, zero local containers, interactive action buttons.</li>
                <li><strong>Twilio WhatsApp:</strong> Managed SaaS gateway with sandbox prototyping.</li>
                <li><strong>Pluggable Provider Interface:</strong> Multi-channel dispatch (Email, WhatsApp, Slack, Telegram).</li>
              </ul>
            </div>
          </div>

          <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: '1rem', display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.8rem', color: '#10b981' }}>
            <CheckCircle size={16} />
            <span>SLA automated escalation policy remains active via SMTP email.</span>
          </div>
        </div>
      </div>

      {/* ── Manual Incident Alert Dispatcher ─────────────────────── */}
      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '1.25rem' }}>
          <div style={{ padding: '8px', background: 'rgba(99, 102, 241, 0.15)', borderRadius: '8px', color: '#6366f1' }}>
            <FileText size={20} />
          </div>
          <div>
            <h3 style={{ fontSize: '1.1rem' }}>Manual Incident Notification Dispatcher</h3>
            <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Select any active ticket and immediately trigger an incident notification email</p>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1.25rem', marginBottom: '1.5rem' }}>
          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: '#9ca3af', marginBottom: '0.4rem' }}>Select Incident Ticket</label>
            <select
              className="input-field"
              value={selectedTicketId}
              onChange={(e) => setSelectedTicketId(e.target.value)}
              style={{ fontSize: '0.85rem' }}
            >
              {activeTickets.length === 0 ? (
                <option value="">No open or in-progress tickets found</option>
              ) : (
                activeTickets.map((t) => (
                  <option key={t.id} value={t.id}>
                    #{t.id} - {t.ticket_number} ({t.priority}) - {t.title}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '0.8rem', color: '#9ca3af', marginBottom: '0.4rem' }}>Target Engineer</label>
            <select
              className="input-field"
              value={selectedEngineerId}
              onChange={(e) => {
                setSelectedEngineerId(e.target.value);
                const eng = engineers.find((x) => String(x.id) === e.target.value);
                if (eng) setCustomRecipientEmail(eng.email);
              }}
              style={{ fontSize: '0.85rem' }}
            >
              <option value="">Assigned On-Call Engineer (Automatic)</option>
              {engineers.map((eng) => (
                <option key={eng.id} value={eng.id}>
                  {eng.name} ({eng.email}) {eng.is_on_call ? '⭐ On-Call' : ''}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
          <button
            className="btn btn-primary"
            onClick={handleDispatchTicket}
            disabled={dispatching || !selectedTicketId}
          >
            <Send size={15} className={dispatching ? 'animate-spin' : ''} />
            <span>{dispatching ? 'Dispatching...' : 'Dispatch Incident Alert'}</span>
          </button>
        </div>

        {dispatchResult && (
          <div style={{
            marginTop: '1rem',
            padding: '0.75rem',
            borderRadius: '6px',
            fontSize: '0.85rem',
            background: dispatchResult.success ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)',
            color: dispatchResult.success ? '#34d399' : '#f87171',
          }}>
            {dispatchResult.message}
          </div>
        )}
      </div>
    </div>
  );
};
