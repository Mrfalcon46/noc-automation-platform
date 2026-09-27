import React, { useEffect, useState } from 'react';
import { notificationsApi, ticketsApi, engineersApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { CustomSelect } from '../components/CustomSelect';
import {
  Settings,
  Mail,
  MessageSquare,
  RefreshCw,
  Send,
  CheckCircle2,
  AlertTriangle,
  ShieldAlert,
  Shield,
  Radio,
  Save,
} from 'lucide-react';

export const SettingsPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const toast = useToast();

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

  // WhatsApp Configuration Form State
  const [waPhoneId, setWaPhoneId] = useState('');
  const [waToken, setWaToken] = useState('');
  const [waWabaId, setWaWabaId] = useState('');
  const [savingWaConfig, setSavingWaConfig] = useState(false);

  // Active tickets for manual dispatch testing
  const [activeTickets, setActiveTickets] = useState([]);
  const [engineers, setEngineers] = useState([]);
  const [selectedTicketId, setSelectedTicketId] = useState('');
  const [selectedEngineerId, setSelectedEngineerId] = useState('');
  const [dispatching, setDispatching] = useState(false);

  const fetchStatus = async (showToast = false) => {
    setLoading(true);
    try {
      const res = await notificationsApi.getStatus();
      setStatusData(res.data);
      if (res.data?.channels?.whatsapp?.phone_number_id && !waPhoneId) {
        setWaPhoneId(res.data.channels.whatsapp.phone_number_id);
      }
      if (showToast) {
        toast.success('Notification channel telemetry updated');
      }
    } catch (err) {
      toast.error('Failed to load notification status');
    } finally {
      setLoading(false);
    }
  };

  const fetchTicketsAndEngineers = async () => {
    try {
      const [ticketsRes, engRes] = await Promise.all([
        ticketsApi.list(),
        engineersApi.list(),
      ]);
      const list = Array.isArray(ticketsRes.data) ? ticketsRes.data : ticketsRes.data?.items || [];
      const openOrAssigned = list.filter((t) => t.status === 'open' || t.status === 'assigned' || t.status === 'in_progress');
      setActiveTickets(openOrAssigned);
      setEngineers(Array.isArray(engRes.data) ? engRes.data : engRes.data?.items || []);
      if (openOrAssigned.length > 0) {
        setSelectedTicketId(String(openOrAssigned[0].id));
      }
    } catch (err) {
      console.debug('Failed loading tickets for dispatch testing', err);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      fetchStatus(false);
      fetchTicketsAndEngineers();
    }
  }, [isAdmin]);

  const handleSendTestEmail = async (e) => {
    e.preventDefault();
    if (!testEmail) return;
    setSendingTest(true);
    setTestResult(null);
    try {
      const res = await notificationsApi.sendTestEmail({
        recipient_email: testEmail,
        custom_message: testMessage,
      });
      setTestResult({ success: true, message: res.data?.message || 'Test email dispatched' });
      toast.success('Test email dispatched');
    } catch (err) {
      const msg = err.response?.data?.detail || err.message;
      setTestResult({ success: false, message: msg });
      toast.error('Email test failed: ' + msg);
    } finally {
      setSendingTest(false);
    }
  };

  const handleSendTestWhatsApp = async (e) => {
    e.preventDefault();
    if (!testPhone) return;
    setSendingWaTest(true);
    setTestWaResult(null);
    try {
      const res = await notificationsApi.sendTestWhatsApp({
        recipient_phone: testPhone,
        custom_message: testWaMessage,
      });
      setTestWaResult({ success: true, message: res.data?.message || 'Meta template sent' });
      toast.success('WhatsApp alert dispatched');
    } catch (err) {
      const msg = err.response?.data?.detail || err.message;
      setTestWaResult({ success: false, message: msg });
      toast.error('WhatsApp dispatch failed: ' + msg);
    } finally {
      setSendingWaTest(false);
    }
  };

  const handleSaveWaConfig = async (e) => {
    e.preventDefault();
    setSavingWaConfig(true);
    try {
      const payload = {
        phone_number_id: waPhoneId || undefined,
        business_account_id: waWabaId || undefined,
      };
      if (waToken) payload.api_token = waToken;
      await notificationsApi.saveWhatsAppConfig(payload);
      toast.success('Meta WhatsApp Cloud API credentials saved');
      setWaToken('');
      fetchStatus(false);
    } catch (err) {
      toast.error('Failed saving WhatsApp config: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSavingWaConfig(false);
    }
  };

  const handleManualDispatch = async (e) => {
    e.preventDefault();
    if (!selectedTicketId) return;
    setDispatching(true);
    try {
      await notificationsApi.dispatchIncidentAlert({
        ticket_id: parseInt(selectedTicketId, 10),
        engineer_id: selectedEngineerId ? parseInt(selectedEngineerId, 10) : undefined,
      });
      toast.success('Incident alert dispatched across active notification channels');
    } catch (err) {
      toast.error('Incident dispatch failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setDispatching(false);
    }
  };

  if (!isAdmin) {
    return (
      <div className="card" style={{ padding: '3rem', textAlign: 'center' }}>
        <ShieldAlert size={48} color="var(--status-critical)" style={{ margin: '0 auto 1rem auto' }} />
        <h2 className="card-title" style={{ justifyContent: 'center' }}>Administrator Access Required</h2>
        <p style={{ color: 'var(--text-muted)' }}>You must be signed in with Administrator privileges to manage notification channels and API keys.</p>
      </div>
    );
  }

  const waConfigured = statusData?.channels?.whatsapp?.configured;
  const smtpConfigured = statusData?.channels?.email?.configured;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            <Settings size={24} color="var(--primary)" />
            <span>Notification & Platform Settings</span>
          </h1>
          <p className="page-subtitle">Manage Meta WhatsApp Cloud API credentials, SMTP mail relays, and incident dispatch channels</p>
        </div>
        <button className="btn btn-secondary" onClick={() => fetchStatus(true)} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {/* ── Status Bento Grid ──────────────────────────────────────── */}
      <div className="bento-grid" style={{ marginBottom: '1.5rem' }}>
        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Meta WhatsApp Cloud</span>
            <MessageSquare size={18} color={waConfigured ? 'var(--status-ok)' : 'var(--status-warning)'} />
          </div>
          <div className="stat-value" style={{ fontSize: '1.5rem', color: waConfigured ? 'var(--status-ok)' : 'var(--status-warning)' }}>
            {waConfigured ? 'ACTIVE' : 'INCOMPLETE'}
          </div>
          <div className="stat-footer">
            <span>{waConfigured ? 'Graph API v20.0 Verified' : 'Missing Phone ID or Token'}</span>
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">SMTP Email Relay</span>
            <Mail size={18} color={smtpConfigured ? 'var(--status-ok)' : 'var(--status-warning)'} />
          </div>
          <div className="stat-value" style={{ fontSize: '1.5rem', color: smtpConfigured ? 'var(--status-ok)' : 'var(--status-warning)' }}>
            {smtpConfigured ? 'READY' : 'STANDBY'}
          </div>
          <div className="stat-footer">
            <span>{smtpConfigured ? `${statusData.channels.email.host}:${statusData.channels.email.port}` : 'Local sendmail fallback'}</span>
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Security & Access</span>
            <Shield size={18} color="var(--accent-cyan)" />
          </div>
          <div className="stat-value" style={{ fontSize: '1.5rem' }}>STRICT</div>
          <div className="stat-footer">
            <span>Registration Disabled • 30m JWT Lifetime</span>
          </div>
        </div>
      </div>

      {/* ── Main Settings Bento Grid ───────────────────────────────── */}
      <div className="bento-grid-2">
        {/* WhatsApp Cloud API Configuration */}
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">
              <MessageSquare size={18} color="var(--status-ok)" />
              <span>Meta WhatsApp Cloud API</span>
            </h2>
          </div>

          <form onSubmit={handleSaveWaConfig}>
            <div className="form-group">
              <label className="form-label">Phone Number ID *</label>
              <input
                type="text"
                className="form-input"
                placeholder="e.g. 104829384729182"
                value={waPhoneId}
                onChange={(e) => setWaPhoneId(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">WhatsApp Business Account ID (WABA)</label>
              <input
                type="text"
                className="form-input"
                placeholder="e.g. 293847192847192"
                value={waWabaId}
                onChange={(e) => setWaWabaId(e.target.value)}
              />
            </div>

            <div className="form-group">
              <label className="form-label">System User Permanent Token</label>
              <input
                type="password"
                className="form-input"
                placeholder="Enter Bearer Token (EAAG...)"
                value={waToken}
                onChange={(e) => setWaToken(e.target.value)}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={savingWaConfig}>
              <Save size={15} />
              <span>{savingWaConfig ? 'Saving...' : 'Save Meta Credentials'}</span>
            </button>
          </form>

          {/* Test WhatsApp Dispatch */}
          <div style={{ marginTop: '1.5rem', paddingTop: '1.25rem', borderTop: '1px solid var(--border-subtle)' }}>
            <div className="form-label" style={{ fontWeight: 700, color: 'var(--text-main)', marginBottom: '0.75rem' }}>
              Send Test WhatsApp Alert
            </div>
            <form onSubmit={handleSendTestWhatsApp} style={{ display: 'flex', gap: '0.5rem' }}>
              <input
                type="text"
                className="form-input"
                placeholder="+14155552671"
                value={testPhone}
                onChange={(e) => setTestPhone(e.target.value)}
              />
              <button type="submit" className="btn btn-success" disabled={sendingWaTest || !testPhone}>
                <Send size={14} />
                <span>{sendingWaTest ? 'Sending...' : 'Test'}</span>
              </button>
            </form>
          </div>
        </div>

        {/* Email SMTP & Incident Dispatch Test */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <Mail size={18} color="var(--primary)" />
                <span>SMTP Email Relay Test</span>
              </h2>
            </div>

            <form onSubmit={handleSendTestEmail}>
              <div className="form-group">
                <label className="form-label">Recipient Email *</label>
                <input
                  type="email"
                  className="form-input"
                  placeholder="operator@company.com"
                  value={testEmail}
                  onChange={(e) => setTestEmail(e.target.value)}
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label">Test Message Content</label>
                <input
                  type="text"
                  className="form-input"
                  value={testMessage}
                  onChange={(e) => setTestMessage(e.target.value)}
                />
              </div>

              <button type="submit" className="btn btn-primary" disabled={sendingTest}>
                <Send size={15} />
                <span>{sendingTest ? 'Dispatching...' : 'Send Test Email'}</span>
              </button>
            </form>
          </div>

          {/* Manual Incident Alert Dispatcher */}
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <Radio size={18} color="var(--accent-cyan)" />
                <span>Manual Incident Dispatcher</span>
              </h2>
            </div>

            <form onSubmit={handleManualDispatch}>
              <div className="form-group">
                <label className="form-label">Select Active Ticket</label>
                <CustomSelect
                  value={selectedTicketId}
                  onChange={(e) => setSelectedTicketId(e.target.value)}
                  placeholder={activeTickets.length === 0 ? 'No open incident tickets' : 'Choose incident ticket...'}
                  options={
                    activeTickets.length === 0
                      ? [{ value: '', label: 'No open incident tickets', disabled: true }]
                      : [
                          { value: '', label: 'Select ticket to dispatch...' },
                          ...activeTickets.map((t) => ({
                            value: t.id,
                            label: `${t.ticket_number} — ${t.title} (${t.priority})`,
                          })),
                        ]
                  }
                />
              </div>

              <button type="submit" className="btn btn-secondary" disabled={dispatching || !selectedTicketId}>
                <Send size={15} />
                <span>{dispatching ? 'Dispatching...' : 'Dispatch to On-Call Roster'}</span>
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
};
