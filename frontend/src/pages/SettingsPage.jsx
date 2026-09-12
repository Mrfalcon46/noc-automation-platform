import React, { useEffect, useState } from 'react';
import { notificationsApi, ticketsApi, engineersApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  Mail,
  MessageSquare,
  RefreshCw,
  Send,
  CheckCircle,
  AlertTriangle,
  ShieldAlert,
  FileText,
  Copy,
  Check,
  Smartphone,
  ExternalLink,
} from 'lucide-react';
import { AlertBadge } from '../components/AlertBadge';

export const SettingsPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';

  const [statusData, setStatusData] = useState(null);
  const [loading, setLoading] = useState(true);

  // Test Email state
  const [testEmail, setTestEmail] = useState('');
  const [testMessage, setTestMessage] = useState('NOC Platform test alert — Automated Incident Channel');
  const [sendingTest, setSendingTest] = useState(false);
  const [testResult, setTestResult] = useState(null);

  // Test WhatsApp state
  const [testPhone, setTestPhone] = useState('');
  const [testWaMessage, setTestWaMessage] = useState('NOC Platform test alert — Meta WhatsApp Cloud API');
  const [sendingWaTest, setSendingWaTest] = useState(false);
  const [testWaResult, setTestWaResult] = useState(null);

  // Copy helper
  const [copiedField, setCopiedField] = useState(null);

  // WhatsApp Configuration Form State
  const [waPhoneId, setWaPhoneId] = useState('');
  const [waToken, setWaToken] = useState('');
  const [waWabaId, setWaWabaId] = useState('');
  const [showWaConfig, setShowWaConfig] = useState(false);
  const [savingWaConfig, setSavingWaConfig] = useState(false);
  const [waConfigStatus, setWaConfigStatus] = useState(null);

  // Active tickets & incident dispatcher state
  const [activeTickets, setActiveTickets] = useState([]);
  const [engineers, setEngineers] = useState([]);
  const [selectedTicketId, setSelectedTicketId] = useState('');
  const [selectedEngineerId, setSelectedEngineerId] = useState('');
  const [customRecipientEmail, setCustomRecipientEmail] = useState('');
  const [dispatching, setDispatching] = useState(false);
  const [dispatchResult, setDispatchResult] = useState(null);

  const [refreshToast, setRefreshToast] = useState(false);

  const fetchStatus = async (showToast = false) => {
    setLoading(true);
    try {
      const res = await notificationsApi.getStatus();
      setStatusData(res.data);
      if (res.data?.channels?.whatsapp?.phone_number_id && !waPhoneId) {
        setWaPhoneId(res.data.channels.whatsapp.phone_number_id);
      }
      if (showToast) {
        setRefreshToast(true);
        setTimeout(() => setRefreshToast(false), 3000);
      }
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

  const copyToClipboard = (text, fieldName) => {
    navigator.clipboard.writeText(text);
    setCopiedField(fieldName);
    setTimeout(() => setCopiedField(null), 2000);
  };

  const handleSendTest = async () => {
    if (!testEmail || !testEmail.includes('@')) {
      alert('Please enter a valid email address');
      return;
    }
    setSendingTest(true);
    setTestResult(null);
    try {
      await notificationsApi.sendTest(testEmail, testMessage);
      setTestResult({ success: true, message: 'Notification email successfully dispatched!' });
    } catch (err) {
      setTestResult({ success: false, message: err.response?.data?.detail || err.message });
    } finally {
      setSendingTest(false);
    }
  };

  const handleSendWaTest = async () => {
    if (!testPhone) {
      alert('Please enter a valid phone number with country code (e.g. 919876543210)');
      return;
    }
    setSendingWaTest(true);
    setTestWaResult(null);
    try {
      const res = await notificationsApi.sendTestWhatsApp(testPhone, testWaMessage);
      setTestWaResult({
        success: true,
        message: `WhatsApp alert dispatched via ${res.data.mode || 'cloud'} mode!`,
      });
    } catch (err) {
      setTestWaResult({ success: false, message: err.response?.data?.detail || err.message });
    } finally {
      setSendingWaTest(false);
    }
  };

  const handleSaveWaConfig = async (e) => {
    if (e) e.preventDefault();
    if (!waPhoneId || !waToken) {
      alert('Please enter both Phone Number ID and Meta Access Token');
      return;
    }
    setSavingWaConfig(true);
    setWaConfigStatus(null);
    try {
      await notificationsApi.updateWhatsApp({
        phone_number_id: waPhoneId.trim(),
        api_token: waToken.trim(),
        business_account_id: waWabaId ? waWabaId.trim() : '',
        enabled: true,
      });
      setWaConfigStatus({ success: true, message: 'Meta WhatsApp credentials saved & active!' });
      setShowWaConfig(false);
      fetchStatus();
    } catch (err) {
      setWaConfigStatus({ success: false, message: err.response?.data?.detail || err.message });
    } finally {
      setSavingWaConfig(false);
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
  const waConfig = statusData?.channels?.whatsapp;
  const webhookFullUrl = typeof window !== 'undefined'
    ? `${window.location.origin}/api/v1/webhooks/whatsapp`
    : 'https://your-domain/api/v1/webhooks/whatsapp';

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Notification Channels & Incident Alerting</h1>
          <p className="page-subtitle">Configure Official Meta WhatsApp Cloud API, SMTP Email Gateway, and SLA Escalations</p>
        </div>
        <button className="btn btn-secondary" onClick={() => { fetchStatus(true); fetchTicketsAndEngineers(); }} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {refreshToast && (
        <div
          style={{
            marginBottom: '1.25rem',
            padding: '0.75rem 1.25rem',
            borderRadius: '8px',
            background: 'rgba(16, 185, 129, 0.15)',
            border: '1px solid rgba(16, 185, 129, 0.35)',
            color: '#10b981',
            fontSize: '0.85rem',
          }}
        >
          Notification channel statuses refreshed
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '1.5rem', marginBottom: '1.5rem' }}>
        {/* ── Meta WhatsApp Cloud API Card ─────────────────────────── */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div style={{ padding: '8px', background: 'rgba(37, 211, 102, 0.15)', borderRadius: '8px', color: '#25d366' }}>
                <MessageSquare size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem' }}>Meta WhatsApp Cloud API</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Official Graph API v20.0 (Interactive Buttons)</p>
              </div>
            </div>
            <AlertBadge severity={waConfig?.configured ? 'online' : 'warning'} />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '1.25rem', fontSize: '0.85rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>Integration Status:</span>
              <span style={{ fontWeight: '600', color: waConfig?.configured ? '#10b981' : '#f59e0b' }}>
                {waConfig?.configured ? 'Active (Cloud Graph API)' : 'Awaiting Meta Credentials'}
              </span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>Phone Number ID:</span>
              <span style={{ fontFamily: 'var(--font-mono)' }}>{waConfig?.phone_number_id || '(not set)'}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>Template Name:</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontWeight: '600', color: '#38bdf8' }}>
                {waConfig?.template_name || 'noc_incident_alert'}
              </span>
            </div>

            {/* Webhook Callback URL Copy */}
            <div style={{ borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                <span style={{ color: '#9ca3af' }}>Webhook Callback URL:</span>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ fontSize: '0.72rem', padding: '0.15rem 0.5rem', height: 'auto', display: 'flex', alignItems: 'center', gap: '4px' }}
                  onClick={() => copyToClipboard(webhookFullUrl, 'webhook')}
                >
                  {copiedField === 'webhook' ? <Check size={12} color="#10b981" /> : <Copy size={12} />}
                  <span>{copiedField === 'webhook' ? 'Copied' : 'Copy'}</span>
                </button>
              </div>
              <code style={{ fontSize: '0.75rem', background: 'var(--bg-input)', padding: '4px 8px', borderRadius: '4px', display: 'block', wordBreak: 'break-all' }}>
                {webhookFullUrl}
              </code>
            </div>

            {/* Verify Token Copy */}
            <div style={{ borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                <span style={{ color: '#9ca3af' }}>Verify Token:</span>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ fontSize: '0.72rem', padding: '0.15rem 0.5rem', height: 'auto', display: 'flex', alignItems: 'center', gap: '4px' }}
                  onClick={() => copyToClipboard(waConfig?.verify_token || 'noc_meta_verify_token_2026', 'token')}
                >
                  {copiedField === 'token' ? <Check size={12} color="#10b981" /> : <Copy size={12} />}
                  <span>{copiedField === 'token' ? 'Copied' : 'Copy'}</span>
                </button>
              </div>
              <code style={{ fontSize: '0.75rem', background: 'var(--bg-input)', padding: '4px 8px', borderRadius: '4px', display: 'block' }}>
                {waConfig?.verify_token || 'noc_meta_verify_token_2026'}
              </code>
            </div>

            {/* Configure Meta Credentials Toggle / Form */}
            <div style={{ paddingTop: '0.25rem' }}>
              <button
                type="button"
                className="btn btn-secondary"
                style={{ width: '100%', fontSize: '0.8rem', justifyContent: 'center' }}
                onClick={() => setShowWaConfig(!showWaConfig)}
              >
                {showWaConfig ? 'Hide Meta Credentials Form' : '⚙️ Configure / Update Meta API Credentials'}
              </button>

              {showWaConfig && (
                <form onSubmit={handleSaveWaConfig} style={{ marginTop: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.5rem', background: 'var(--bg-card)', padding: '0.75rem', borderRadius: '6px', border: '1px solid var(--border-color)' }}>
                  <div>
                    <label style={{ fontSize: '0.75rem', color: '#9ca3af', display: 'block', marginBottom: '2px' }}>Phone Number ID (Required):</label>
                    <input
                      type="text"
                      className="input-field"
                      placeholder="e.g. 1336372302895902"
                      value={waPhoneId}
                      onChange={(e) => setWaPhoneId(e.target.value)}
                      style={{ fontSize: '0.8rem' }}
                      required
                    />
                  </div>
                  <div>
                    <label style={{ fontSize: '0.75rem', color: '#9ca3af', display: 'block', marginBottom: '2px' }}>Meta Access Token (Required):</label>
                    <input
                      type="password"
                      className="input-field"
                      placeholder="EAAP2cb7k... (Temporary or Permanent Token)"
                      value={waToken}
                      onChange={(e) => setWaToken(e.target.value)}
                      style={{ fontSize: '0.8rem' }}
                      required
                    />
                  </div>
                  <div>
                    <label style={{ fontSize: '0.75rem', color: '#9ca3af', display: 'block', marginBottom: '2px' }}>WhatsApp Business Account ID (Optional):</label>
                    <input
                      type="text"
                      className="input-field"
                      placeholder="e.g. 2113836992836977"
                      value={waWabaId}
                      onChange={(e) => setWaWabaId(e.target.value)}
                      style={{ fontSize: '0.8rem' }}
                    />
                  </div>
                  <button
                    type="submit"
                    className="btn btn-primary"
                    disabled={savingWaConfig}
                    style={{ fontSize: '0.8rem', justifyContent: 'center', marginTop: '4px' }}
                  >
                    {savingWaConfig ? 'Saving...' : '💾 Save & Activate WhatsApp'}
                  </button>
                  {waConfigStatus && (
                    <div style={{
                      padding: '0.4rem 0.6rem',
                      borderRadius: '4px',
                      fontSize: '0.75rem',
                      background: waConfigStatus.success ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)',
                      color: waConfigStatus.success ? '#34d399' : '#f87171',
                    }}>
                      {waConfigStatus.message}
                    </div>
                  )}
                </form>
              )}
            </div>
          </div>

          {/* Test WhatsApp Alert Dispatcher */}
          <div style={{ background: 'var(--bg-input)', padding: '1.25rem', borderRadius: '8px' }}>
            <h4 style={{ fontSize: '0.9rem', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Smartphone size={15} /> Send Test WhatsApp Alert
            </h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <input
                type="text"
                className="input-field"
                placeholder="Phone with country code (e.g. 919876543210)"
                value={testPhone}
                onChange={(e) => setTestPhone(e.target.value)}
                style={{ fontSize: '0.85rem' }}
              />
              <button
                className="btn btn-primary"
                onClick={handleSendWaTest}
                disabled={sendingWaTest}
                style={{ justifyContent: 'center' }}
              >
                <Send size={14} className={sendingWaTest ? 'animate-spin' : ''} />
                <span>{sendingWaTest ? 'Sending via Meta...' : 'Dispatch WhatsApp Test'}</span>
              </button>
              {testWaResult && (
                <div style={{
                  padding: '0.6rem 0.75rem',
                  borderRadius: '6px',
                  fontSize: '0.8rem',
                  background: testWaResult.success ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)',
                  color: testWaResult.success ? '#34d399' : '#f87171',
                }}>
                  {testWaResult.message}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* ── SMTP Email Channel Card ──────────────────────────────── */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div style={{ padding: '8px', background: 'rgba(59, 130, 246, 0.15)', borderRadius: '8px', color: '#3b82f6' }}>
                <Mail size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem' }}>SMTP Email Alerts</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Secondary & Automatic Fallback Channel</p>
              </div>
            </div>
            <AlertBadge severity={emailConfig?.configured ? 'online' : 'warning'} />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '1.25rem', fontSize: '0.85rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>SMTP Server:</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontWeight: '600' }}>
                {emailConfig?.host ? `${emailConfig.host}:${emailConfig.port}` : 'Local log fallback (No external host)'}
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
            <div style={{ borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem', fontSize: '0.8rem', color: '#10b981', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <CheckCircle size={14} />
              <span>Automatic fallback engaged if Meta WhatsApp delivery fails</span>
            </div>
          </div>

          {/* Test Email Dispatcher */}
          <div style={{ background: 'var(--bg-input)', padding: '1.25rem', borderRadius: '8px' }}>
            <h4 style={{ fontSize: '0.9rem', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Send size={15} /> Send Test Email Alert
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
              <button
                className="btn btn-primary"
                onClick={handleSendTest}
                disabled={sendingTest}
                style={{ justifyContent: 'center' }}
              >
                <Send size={14} className={sendingTest ? 'animate-spin' : ''} />
                <span>{sendingTest ? 'Dispatching...' : 'Dispatch Email Test'}</span>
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
      </div>

      {/* ── Manual Incident Alert Dispatcher ─────────────────────── */}
      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '1.25rem' }}>
          <div style={{ padding: '8px', background: 'rgba(99, 102, 241, 0.15)', borderRadius: '8px', color: '#6366f1' }}>
            <FileText size={20} />
          </div>
          <div>
            <h3 style={{ fontSize: '1.1rem' }}>Manual Incident Notification Dispatcher</h3>
            <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Immediately trigger incident notifications across active channels for an ongoing incident</p>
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
                  {eng.name} ({eng.email}) {eng.phone ? `📱 ${eng.phone}` : ''} {eng.is_on_call ? '⭐ On-Call' : ''}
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
