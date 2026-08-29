import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { notificationsApi, ticketsApi, engineersApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  MessageSquare,
  QrCode,
  RefreshCw,
  Send,
  CheckCircle,
  AlertTriangle,
  ShieldAlert,
  FileText,
  User,
  Phone,
  Radio,
  Check,
} from 'lucide-react';
import { AlertBadge } from '../components/AlertBadge';

export const SettingsPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';

  const [statusData, setStatusData] = useState({ state: 'checking', instance: '' });
  const [qrCodeData, setQrCodeData] = useState(null);
  const [qrDataUrl, setQrDataUrl] = useState('');
  const [qrError, setQrError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [fetchingQr, setFetchingQr] = useState(false);

  // Test notification state
  const [testPhone, setTestPhone] = useState('');
  const [testMessage, setTestMessage] = useState('NOC Platform test alert — WhatsApp Gateway Operational');
  const [sendingTest, setSendingTest] = useState(false);
  const [testResult, setTestResult] = useState(null);

  // Active tickets & incident dispatcher state
  const [activeTickets, setActiveTickets] = useState([]);
  const [engineers, setEngineers] = useState([]);
  const [selectedTicketId, setSelectedTicketId] = useState('');
  const [recipientType, setRecipientType] = useState('engineer'); // 'engineer' or 'custom'
  const [selectedEngineerId, setSelectedEngineerId] = useState('');
  const [customRecipientPhone, setCustomRecipientPhone] = useState('');
  const [customNote, setCustomNote] = useState('');
  const [dispatching, setDispatching] = useState(false);
  const [dispatchResult, setDispatchResult] = useState(null);

  const [pairingPhone, setPairingPhone] = useState('');
  const [fetchingPairingCode, setFetchingPairingCode] = useState(false);
  const [phonePairingCode, setPhonePairingCode] = useState(null);
  const [activeTab, setActiveTab] = useState('qr'); // 'qr' or 'phone'
  const [resetting, setResetting] = useState(false);

  const handleResetSession = async () => {
    if (!window.confirm('Reset WhatsApp session? This recreates the instance in Evolution API to unblock any stuck sessions and issue a fresh pairing QR code.')) {
      return;
    }
    setResetting(true);
    setQrError(null);
    setQrDataUrl('');
    setPhonePairingCode(null);
    try {
      await notificationsApi.resetSession();
      await fetchStatus();
      if (activeTab === 'qr') {
        await fetchQrCode();
      }
    } catch (err) {
      setQrError(err.response?.data?.detail || err.message || 'Failed resetting WhatsApp session.');
    } finally {
      setResetting(false);
    }
  };

  const fetchStatus = async () => {
    setLoading(true);
    try {
      const res = await notificationsApi.getStatus();
      setStatusData(res.data || { state: 'disconnected' });
    } catch (err) {
      setStatusData({ state: 'error', error: err.message });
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
      const ticketList = Array.isArray(ticketsRes.data)
        ? ticketsRes.data
        : (ticketsRes.data?.items || []);
      const unresolved = ticketList.filter(
        (t) => t.status !== 'resolved' && t.status !== 'closed'
      );
      setActiveTickets(unresolved);
      if (unresolved.length > 0) {
        setSelectedTicketId(String(unresolved[0].id));
      }

      const engList = Array.isArray(engRes.data)
        ? engRes.data
        : (engRes.data?.items || []);
      setEngineers(engList);
      if (engList.length > 0) {
        setSelectedEngineerId(String(engList[0].id));
      }
    } catch (err) {
      console.error('Failed loading active tickets/engineers', err);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      fetchStatus();
      fetchTicketsAndEngineers();
    }
  }, [isAdmin]);

  const fetchQrCode = async (silent = false) => {
    if (!silent) setFetchingQr(true);
    setQrError(null);
    try {
      const res = await notificationsApi.getQrCode();
      const data = res.data || {};
      setQrCodeData(data);

      if (data.status === 'error') {
        setQrError(data.detail || data.error || data.message || 'Evolution API gateway returned an error.');
        return;
      }

      // 1. Genuine WhatsApp Web QR image directly from Evolution API
      if (data.base64 && data.base64.startsWith('data:image/')) {
        setQrDataUrl(data.base64);
      } else if (data.code && String(data.code).includes('@')) {
        // Real Baileys protocol string
        const generatedUrl = await QRCode.toDataURL(String(data.code), {
          width: 260,
          margin: 2,
          color: { dark: '#000000', light: '#ffffff' },
        });
        setQrDataUrl(generatedUrl);
      } else {
        // Neither valid base64 nor Baileys string
        setQrError('Session is initializing or already connected. Please wait a few seconds and refresh.');
      }

      // Status polling
      const pollRes = await notificationsApi.getStatus();
      if (pollRes.data?.state === 'open') {
        setStatusData(pollRes.data);
        setQrCodeData(null);
        setQrDataUrl('');
      }
    } catch (err) {
      if (!silent) {
        setQrError(err.response?.data?.detail || err.message || 'Failed connecting to WhatsApp gateway');
      }
    } finally {
      if (!silent) setFetchingQr(false);
    }
  };

  const handleGetPhonePairingCode = async () => {
    if (!pairingPhone) {
      alert('Please enter your phone number with country code (e.g. +919876543210)');
      return;
    }
    setFetchingPairingCode(true);
    setQrError(null);
    setPhonePairingCode(null);
    try {
      const res = await notificationsApi.getQrCode(pairingPhone);
      const data = res.data || {};
      if (data.status === 'error') {
        setQrError(data.detail || data.error || 'Failed generating phone pairing code');
      } else if (data.pairingCode) {
        setPhonePairingCode(data.pairingCode);
      } else {
        setQrError('Gateway did not return a pairing code. Make sure phone number includes country code.');
      }
    } catch (err) {
      setQrError(err.response?.data?.detail || err.message || 'Failed retrieving pairing code');
    } finally {
      setFetchingPairingCode(false);
    }
  };

  const handleSendTest = async () => {
    if (!testPhone) {
      alert('Please enter a phone number with country code');
      return;
    }
    setSendingTest(true);
    setTestResult(null);
    try {
      await notificationsApi.sendTest(testPhone, testMessage);
      setTestResult({ success: true, message: 'Message successfully dispatched!' });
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
        ticket_id: Number(selectedTicketId),
        engineer_id: recipientType === 'engineer' ? Number(selectedEngineerId) : undefined,
        recipient_phone: recipientType === 'custom' ? customRecipientPhone : undefined,
        custom_note: customNote || undefined,
      };

      const res = await notificationsApi.dispatchTicketAlert(payload);
      setDispatchResult({
        success: true,
        message: `Ticket alert ${res.data.ticket_number} dispatched to ${res.data.recipient}!`,
      });
      setCustomNote('');
    } catch (err) {
      setDispatchResult({
        success: false,
        message: err.response?.data?.detail || err.message,
      });
    } finally {
      setDispatching(false);
    }
  };

  const selectedTicket = activeTickets.find((t) => t.id === Number(selectedTicketId));
  const selectedEngineer = engineers.find((e) => e.id === Number(selectedEngineerId));

  // ── Role Guard ──────────────────────────────────────────────────
  if (!isAdmin) {
    return (
      <div className="card" style={{ maxWidth: '600px', margin: '4rem auto', textAlign: 'center', padding: '3rem 2rem' }}>
        <div style={{ display: 'inline-flex', padding: '16px', background: 'rgba(239, 68, 68, 0.15)', borderRadius: '50%', color: '#ef4444', marginBottom: '1.5rem' }}>
          <ShieldAlert size={36} />
        </div>
        <h2 style={{ fontSize: '1.5rem', marginBottom: '0.75rem' }}>Administrator Access Required</h2>
        <p style={{ color: '#9ca3af', marginBottom: '2rem', fontSize: '0.9rem' }}>
          WhatsApp Gateway configuration and manual alert dispatching are restricted to system administrators.
        </p>
        <a href="/" className="btn btn-primary" style={{ display: 'inline-flex', justifyContent: 'center' }}>
          Return to Dashboard
        </a>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">WhatsApp Gateway & Incident Dispatch</h1>
          <p className="page-subtitle">Configure self-hosted Evolution API integration, pair session QR code, and dispatch incident alerts</p>
        </div>
        <button className="btn btn-secondary" onClick={() => { fetchStatus(); fetchTicketsAndEngineers(); }} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '1.5rem', marginBottom: '1.5rem' }}>
        {/* ── WhatsApp Connection Status Card ──────────────────────── */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div style={{ padding: '8px', background: 'rgba(16, 185, 129, 0.15)', borderRadius: '8px', color: '#10b981' }}>
                <MessageSquare size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem' }}>Evolution API Gateway</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>WhatsApp Multi-Device Session</p>
              </div>
            </div>
            <AlertBadge severity={statusData.state === 'open' ? 'online' : 'critical'} />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '1.5rem', fontSize: '0.85rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>Instance Name:</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontWeight: '600' }}>{statusData.instance || 'noc-alerts'}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>Session State:</span>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ textTransform: 'uppercase', fontWeight: '600', color: statusData.state === 'open' ? '#34d399' : '#f87171' }}>
                  {statusData.state}
                </span>
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ fontSize: '0.72rem', padding: '0.2rem 0.6rem', height: 'auto', display: 'flex', alignItems: 'center', gap: '4px' }}
                  onClick={handleResetSession}
                  disabled={resetting}
                  title="Unblock stuck session and regenerate fresh QR code"
                >
                  <RefreshCw size={12} className={resetting ? 'animate-spin' : ''} />
                  <span>{resetting ? 'Resetting...' : 'Reset Session'}</span>
                </button>
              </div>
            </div>
            {statusData.error && (
              <div style={{ padding: '0.5rem 0.75rem', background: 'rgba(239, 68, 68, 0.1)', border: '1px solid rgba(239, 68, 68, 0.25)', borderRadius: '6px', color: '#fca5a5', fontSize: '0.75rem', wordBreak: 'break-word' }}>
                <strong>Gateway Error:</strong> {statusData.error}
              </div>
            )}
          </div>

          {/* Pairing Method Tabs */}
          <div style={{ display: 'flex', gap: '8px', marginBottom: '1.25rem', background: 'var(--bg-input)', padding: '4px', borderRadius: '8px' }}>
            <button
              type="button"
              className={`btn ${activeTab === 'qr' ? 'btn-primary' : 'btn-secondary'}`}
              style={{ flex: 1, justifyContent: 'center', fontSize: '0.8rem', padding: '0.45rem' }}
              onClick={() => { setActiveTab('qr'); fetchQrCode(); }}
            >
              <QrCode size={15} /> 1. Scan QR Code
            </button>
            <button
              type="button"
              className={`btn ${activeTab === 'phone' ? 'btn-primary' : 'btn-secondary'}`}
              style={{ flex: 1, justifyContent: 'center', fontSize: '0.8rem', padding: '0.45rem' }}
              onClick={() => setActiveTab('phone')}
            >
              <Phone size={15} /> 2. Link with Phone #
            </button>
          </div>

          {/* Diagnostic Alert */}
          {qrError && (
            <div style={{ marginBottom: '1.25rem', padding: '1rem', background: 'rgba(239, 68, 68, 0.12)', border: '1px solid #ef4444', borderRadius: '8px', color: '#f87171', fontSize: '0.82rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: '600', marginBottom: '4px' }}>
                <AlertTriangle size={16} /> Gateway Alert
              </div>
              <p style={{ margin: 0, lineHeight: 1.4 }}>{qrError}</p>
            </div>
          )}

          {/* TAB 1: QR Code Scanner */}
          {activeTab === 'qr' && (
            <div>
              <button
                className="btn btn-primary"
                style={{ width: '100%', justifyContent: 'center' }}
                onClick={() => fetchQrCode()}
                disabled={fetchingQr}
              >
                <RefreshCw size={16} className={fetchingQr ? 'animate-spin' : ''} />
                <span>{fetchingQr ? 'Loading Fresh QR Code...' : '🔄 Reload Fresh QR Code'}</span>
              </button>

              {qrDataUrl && (
                <div style={{ marginTop: '1.25rem', textAlign: 'center', background: '#ffffff', padding: '1.5rem', borderRadius: '12px', boxShadow: '0 8px 24px rgba(0,0,0,0.4)', border: '2px solid #22c55e' }}>
                  <img
                    src={qrDataUrl}
                    alt="WhatsApp Pairing QR Code"
                    style={{ maxWidth: '240px', width: '100%', height: 'auto', margin: '0 auto', display: 'block', imageRendering: 'pixelated', borderRadius: '4px' }}
                  />
                  <p style={{ color: '#1f2937', fontSize: '0.85rem', marginTop: '0.75rem', fontWeight: '600' }}>
                    Open WhatsApp → Linked Devices → Link a Device
                  </p>
                  <p style={{ color: '#6b7280', fontSize: '0.75rem', margin: '4px 0 0 0' }}>
                    ⏱️ Scan immediately. WhatsApp QR codes expire every 20 seconds.
                  </p>
                  <div style={{ fontSize: '0.75rem', color: '#16a34a', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '6px', marginTop: '8px' }}>
                    <span className="pulse-dot"></span> Waiting for camera scan...
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 2: Link with Phone Number (Pairing Code) */}
          {activeTab === 'phone' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              <p style={{ fontSize: '0.82rem', color: '#9ca3af', margin: 0, lineHeight: 1.4 }}>
                If your camera says <em>"Invalid QR code"</em>, pair directly via 8-digit code without scanning!
              </p>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                  WhatsApp Phone Number with Country Code (e.g. +919876543210)
                </label>
                <input
                  className="input"
                  placeholder="+919876543210"
                  value={pairingPhone}
                  onChange={(e) => setPairingPhone(e.target.value)}
                />
              </div>

              <button
                className="btn btn-primary"
                style={{ width: '100%', justifyContent: 'center' }}
                onClick={handleGetPhonePairingCode}
                disabled={fetchingPairingCode}
              >
                <Phone size={16} />
                <span>{fetchingPairingCode ? 'Requesting Code from WhatsApp...' : '📱 Get 8-Digit Pairing Code'}</span>
              </button>

              {phonePairingCode && (
                <div style={{ padding: '1.25rem', background: '#0b141a', border: '1px solid #10b981', borderRadius: '8px', textAlign: 'center' }}>
                  <div style={{ color: '#9ca3af', fontSize: '0.8rem', marginBottom: '6px' }}>
                    Your WhatsApp 8-Digit Pairing Code:
                  </div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: '2rem', fontWeight: '800', color: '#34d399', letterSpacing: '6px' }}>
                    {phonePairingCode}
                  </div>
                  <div style={{ color: '#d1d5db', fontSize: '0.82rem', marginTop: '12px', lineHeight: 1.5, background: 'rgba(255,255,255,0.05)', padding: '0.75rem', borderRadius: '6px', textAlign: 'left' }}>
                    <strong>📱 How to link on your mobile:</strong><br />
                    1. In WhatsApp, tap <strong>"Link with phone number instead"</strong> (at the bottom of your screen).<br />
                    2. Type your phone number, then enter this 8-character code: <strong style={{ color: '#34d399' }}>{phonePairingCode}</strong>.<br />
                    3. WhatsApp connects immediately! (A pairing code is 8 digits/letters and valid for ~60 seconds).
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    style={{ marginTop: '10px', fontSize: '0.75rem', padding: '0.35rem 0.75rem' }}
                    onClick={handleGetPhonePairingCode}
                    disabled={fetchingPairingCode}
                  >
                    🔄 Request Another Code
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {/* ── Test Message Dispatcher ──────────────────────────────── */}
        <div className="card">
          <h3 style={{ marginBottom: '0.5rem' }}>Send Diagnostic WhatsApp Alert</h3>
          <p style={{ fontSize: '0.85rem', color: '#9ca3af', marginBottom: '1.25rem' }}>
            Verify that outbound alerts reach the intended engineer's mobile device via WhatsApp.
          </p>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
            <div>
              <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                Recipient Phone Number (e.g. +15551234567)
              </label>
              <input
                className="input"
                placeholder="+15551234567"
                value={testPhone}
                onChange={(e) => setTestPhone(e.target.value)}
              />
            </div>
            <div>
              <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                Test Message Content
              </label>
              <textarea
                className="textarea"
                rows={3}
                value={testMessage}
                onChange={(e) => setTestMessage(e.target.value)}
              />
            </div>
          </div>

          <button
            className="btn btn-secondary"
            style={{ width: '100%', justifyContent: 'center' }}
            disabled={sendingTest}
            onClick={handleSendTest}
          >
            <Send size={16} /> {sendingTest ? 'Sending...' : 'Dispatch Test Alert'}
          </button>

          {testResult && (
            <div
              style={{
                marginTop: '1rem',
                padding: '0.75rem',
                borderRadius: '8px',
                background: testResult.success ? 'var(--status-ok-bg)' : 'var(--status-critical-bg)',
                border: `1px solid ${testResult.success ? 'var(--status-ok)' : 'var(--status-critical)'}`,
                color: testResult.success ? '#34d399' : '#f87171',
                fontSize: '0.85rem',
              }}
            >
              {testResult.message}
            </div>
          )}
        </div>
      </div>

      {/* ── Active Incident Ticket Alert Dispatcher ──────────────────── */}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
          <div>
            <h3 style={{ fontSize: '1.15rem' }}>Manual Incident Ticket Dispatcher</h3>
            <p style={{ fontSize: '0.85rem', color: '#9ca3af' }}>
              Broadcast full ticket details directly to on-call personnel or specific field engineers
            </p>
          </div>
          <span className="badge badge-info">{activeTickets.length} Active Tickets</span>
        </div>

        {activeTickets.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '2.5rem', color: '#9ca3af' }}>
            <CheckCircle size={32} color="#10b981" style={{ margin: '0 auto 10px' }} />
            <p>No active unresolved tickets at this time. All clear!</p>
          </div>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '1.5rem' }}>
            {/* Form Column */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
              <div>
                <label style={{ fontSize: '0.85rem', fontWeight: '600', color: '#f3f4f6', display: 'block', marginBottom: '6px' }}>
                  1. Select Active Incident Ticket
                </label>
                <select
                  className="select"
                  value={selectedTicketId}
                  onChange={(e) => setSelectedTicketId(e.target.value)}
                >
                  {activeTickets.map((t) => (
                    <option key={t.id} value={t.id}>
                      [{t.priority}] {t.ticket_number} — {t.title} ({t.status})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label style={{ fontSize: '0.85rem', fontWeight: '600', color: '#f3f4f6', display: 'block', marginBottom: '6px' }}>
                  2. Select Recipient
                </label>
                <div style={{ display: 'flex', gap: '1rem', marginBottom: '0.75rem' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.85rem', cursor: 'pointer' }}>
                    <input
                      type="radio"
                      name="recipientType"
                      checked={recipientType === 'engineer'}
                      onChange={() => setRecipientType('engineer')}
                    />
                    Roster Engineer
                  </label>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.85rem', cursor: 'pointer' }}>
                    <input
                      type="radio"
                      name="recipientType"
                      checked={recipientType === 'custom'}
                      onChange={() => setRecipientType('custom')}
                    />
                    Custom Phone Number
                  </label>
                </div>

                {recipientType === 'engineer' ? (
                  <select
                    className="select"
                    value={selectedEngineerId}
                    onChange={(e) => setSelectedEngineerId(e.target.value)}
                  >
                    {engineers.map((eng) => (
                      <option key={eng.id} value={eng.id}>
                        {eng.name} ({eng.phone}) {eng.is_on_call ? '⭐ Primary On-Call' : `(Tier ${eng.tier})`}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    className="input"
                    placeholder="Enter phone with country code: e.g. +15551234567"
                    value={customRecipientPhone}
                    onChange={(e) => setCustomRecipientPhone(e.target.value)}
                  />
                )}
              </div>

              <div>
                <label style={{ fontSize: '0.85rem', fontWeight: '600', color: '#f3f4f6', display: 'block', marginBottom: '6px' }}>
                  3. Optional Admin Note / Dispatch Instructions
                </label>
                <input
                  className="input"
                  placeholder="e.g. Please check core fiber uplink in Rack B-04 immediately"
                  value={customNote}
                  onChange={(e) => setCustomNote(e.target.value)}
                />
              </div>

              <button
                className="btn btn-primary"
                style={{ justifyContent: 'center', marginTop: '0.5rem' }}
                onClick={handleDispatchTicket}
                disabled={dispatching}
              >
                <Send size={16} className={dispatching ? 'animate-spin' : ''} />
                <span>{dispatching ? 'Dispatching WhatsApp Card...' : 'Dispatch Ticket Alert to Engineer'}</span>
              </button>

              {dispatchResult && (
                <div
                  style={{
                    padding: '0.75rem',
                    borderRadius: '8px',
                    background: dispatchResult.success ? 'var(--status-ok-bg)' : 'var(--status-critical-bg)',
                    border: `1px solid ${dispatchResult.success ? 'var(--status-ok)' : 'var(--status-critical)'}`,
                    color: dispatchResult.success ? '#34d399' : '#f87171',
                    fontSize: '0.85rem',
                  }}
                >
                  {dispatchResult.message}
                </div>
              )}
            </div>

            {/* Preview Column */}
            <div style={{ background: 'var(--bg-input)', padding: '1.25rem', borderRadius: '8px', border: '1px solid rgba(255,255,255,0.06)' }}>
              <h4 style={{ fontSize: '0.9rem', color: '#3b82f6', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <MessageSquare size={16} /> WhatsApp Message Preview
              </h4>
              {selectedTicket ? (
                <div style={{ background: '#0b141a', color: '#e9edef', padding: '1rem', borderRadius: '8px', fontFamily: 'var(--font-mono)', fontSize: '0.8rem', whiteSpace: 'pre-wrap', lineHeight: 1.5, borderLeft: '4px solid #25d366' }}>
                  <div>🚨 <strong>*NOC INCIDENT ALERT*</strong> 🚨</div>
                  <div style={{ marginTop: '6px' }}><strong>*Ticket:*</strong> {selectedTicket.ticket_number}</div>
                  <div><strong>*Priority:*</strong> {selectedTicket.priority}</div>
                  <div><strong>*Title:*</strong> {selectedTicket.title}</div>
                  <div><strong>*Status:*</strong> {selectedTicket.status?.toUpperCase()}</div>
                  <div style={{ marginTop: '6px' }}>
                    <strong>*Recipient:*</strong> {recipientType === 'engineer' ? `${selectedEngineer?.name || 'Engineer'} (${selectedEngineer?.phone || 'N/A'})` : customRecipientPhone}
                  </div>
                  {customNote && (
                    <div style={{ marginTop: '6px', color: '#60a5fa' }}>
                      💬 <strong>*Admin Note:*</strong> {customNote}
                    </div>
                  )}
                  <div style={{ marginTop: '8px', color: '#8696a0', fontSize: '0.75rem' }}>
                    Reply: <strong>ACK</strong> to accept | <strong>RESOLVE</strong> to close
                  </div>
                </div>
              ) : (
                <div style={{ color: '#9ca3af', fontSize: '0.85rem' }}>Select a ticket to preview alert message</div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
