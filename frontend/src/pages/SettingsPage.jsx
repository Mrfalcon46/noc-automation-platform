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

  const fetchQrCode = async () => {
    setFetchingQr(true);
    setQrError(null);
    setQrDataUrl('');
    try {
      const res = await notificationsApi.getQrCode();
      const data = res.data || {};
      setQrCodeData(data);

      if (data.status === 'error') {
        setQrError(data.detail || data.error || data.message || 'Evolution API gateway returned an error.');
        return;
      }

      if (data.base64) {
        setQrDataUrl(data.base64);
      } else if (data.code || data.pairingCode) {
        const codeToRender = data.code || data.pairingCode;
        const generatedUrl = await QRCode.toDataURL(codeToRender, {
          width: 260,
          margin: 2,
          color: { dark: '#000000', light: '#ffffff' },
        });
        setQrDataUrl(generatedUrl);
      } else {
        setQrError('No QR code returned. WhatsApp session may already be connected or initializing.');
      }

      // Start status polling while scanning
      const pollTimer = setInterval(async () => {
        try {
          const pollRes = await notificationsApi.getStatus();
          if (pollRes.data?.state === 'open') {
            setStatusData(pollRes.data);
            setQrCodeData(null);
            setQrDataUrl('');
            clearInterval(pollTimer);
          }
        } catch {}
      }, 4000);

      setTimeout(() => clearInterval(pollTimer), 120000);
    } catch (err) {
      setQrError(err.response?.data?.detail || err.message || 'Failed connecting to WhatsApp gateway');
    } finally {
      setFetchingQr(false);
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
            <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border-color)', paddingBottom: '0.5rem' }}>
              <span style={{ color: '#9ca3af' }}>Session State:</span>
              <span style={{ textTransform: 'uppercase', fontWeight: '600', color: statusData.state === 'open' ? '#34d399' : '#f87171' }}>
                {statusData.state}
              </span>
            </div>
            {statusData.error && (
              <div style={{ padding: '0.5rem 0.75rem', background: 'rgba(239, 68, 68, 0.1)', border: '1px solid rgba(239, 68, 68, 0.25)', borderRadius: '6px', color: '#fca5a5', fontSize: '0.75rem', wordBreak: 'break-word' }}>
                <strong>Gateway Error:</strong> {statusData.error}
              </div>
            )}
          </div>

          <button
            className="btn btn-primary"
            style={{ width: '100%', justifyContent: 'center' }}
            onClick={fetchQrCode}
            disabled={fetchingQr}
          >
            <QrCode size={16} className={fetchingQr ? 'animate-spin' : ''} />
            <span>{fetchingQr ? 'Generating QR Code...' : 'Scan Pairing QR Code'}</span>
          </button>

          {/* QR Code and Diagnostic Display */}
          {qrError && (
            <div style={{ marginTop: '1.25rem', padding: '1rem', background: 'rgba(239, 68, 68, 0.12)', border: '1px solid #ef4444', borderRadius: '8px', color: '#f87171', fontSize: '0.82rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: '600', marginBottom: '4px' }}>
                <AlertTriangle size={16} /> Gateway Communication Alert
              </div>
              <p style={{ margin: 0, lineHeight: 1.4 }}>{qrError}</p>
              <div style={{ marginTop: '8px', fontSize: '0.75rem', color: '#9ca3af' }}>
                Tip: Run <code style={{ color: '#ffffff' }}>docker compose up -d whatsapp-gateway</code> on your server to verify the Evolution API container is running.
              </div>
            </div>
          )}

          {qrDataUrl && (
            <div style={{ marginTop: '1.5rem', textAlign: 'center', background: '#ffffff', padding: '1.5rem', borderRadius: '12px', boxShadow: '0 8px 24px rgba(0,0,0,0.4)', border: '2px solid #22c55e' }}>
              <img
                src={qrDataUrl}
                alt="WhatsApp Pairing QR Code"
                style={{ maxWidth: '240px', width: '100%', height: 'auto', margin: '0 auto', display: 'block', imageRendering: 'pixelated', borderRadius: '4px' }}
              />
              {qrCodeData?.pairingCode && (
                <div style={{ marginTop: '0.75rem', padding: '0.4rem 0.75rem', background: '#f3f4f6', borderRadius: '6px', display: 'inline-block' }}>
                  <span style={{ color: '#4b5563', fontSize: '0.75rem' }}>Numeric Pairing Code: </span>
                  <strong style={{ color: '#111827', fontFamily: 'var(--font-mono)', fontSize: '0.95rem' }}>{qrCodeData.pairingCode}</strong>
                </div>
              )}
              <p style={{ color: '#1f2937', fontSize: '0.85rem', marginTop: '0.75rem', fontWeight: '600' }}>
                Open WhatsApp on Phone → Linked Devices → Link a Device
              </p>
              <div style={{ fontSize: '0.75rem', color: '#16a34a', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '6px', marginTop: '4px' }}>
                <span className="pulse-dot"></span> Point camera at QR code to pair...
              </div>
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
