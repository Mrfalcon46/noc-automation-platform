import React, { useEffect, useState } from 'react';
import { notificationsApi } from '../api/client';
import { MessageSquare, QrCode, RefreshCw, Send, CheckCircle, AlertTriangle } from 'lucide-react';
import { AlertBadge } from '../components/AlertBadge';

export const SettingsPage = () => {
  const [statusData, setStatusData] = useState({ state: 'checking', instance: '' });
  const [qrCodeData, setQrCodeData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [testPhone, setTestPhone] = useState('');
  const [testMessage, setTestMessage] = useState('NOC Automation Platform test alert');
  const [sendingTest, setSendingTest] = useState(false);
  const [testResult, setTestResult] = useState(null);

  const fetchStatus = async () => {
    setLoading(true);
    try {
      const res = await notificationsApi.getStatus();
      setStatusData(res.data || { state: 'disconnected' });
    } catch {
      setStatusData({ state: 'disconnected', instance: 'noc-alerts' });
    } finally {
      setLoading(false);
    }
  };

  const fetchQrCode = async () => {
    try {
      const res = await notificationsApi.getQrCode();
      setQrCodeData(res.data);
    } catch (err) {
      alert('Failed to retrieve QR code: ' + (err.response?.data?.detail || err.message));
    }
  };

  useEffect(() => {
    fetchStatus();
  }, []);

  const handleSendTest = async () => {
    if (!testPhone) {
      alert('Please enter a phone number');
      return;
    }
    setSendingTest(true);
    setTestResult(null);
    try {
      const res = await notificationsApi.sendTest(testPhone, testMessage);
      setTestResult({ success: true, message: 'Message successfully dispatched!' });
    } catch (err) {
      setTestResult({ success: false, message: err.response?.data?.detail || err.message });
    } finally {
      setSendingTest(false);
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Platform & WhatsApp Gateway Settings</h1>
          <p className="page-subtitle">Configure self-hosted Evolution API integration and session pairing</p>
        </div>
        <button className="btn btn-secondary" onClick={fetchStatus} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          <span>Refresh Status</span>
        </button>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '1.5rem' }}>
        {/* ── WhatsApp Connection Status Card ──────────────────────── */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div style={{ padding: '8px', background: 'rgba(16, 185, 129, 0.15)', borderRadius: '8px', color: '#10b981' }}>
                <MessageSquare size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem' }}>Evolution API Gateway</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Self-hosted container (Free tier, zero per-message cost)</p>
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
          </div>

          <button className="btn btn-primary" style={{ width: '100%', justifyContent: 'center' }} onClick={fetchQrCode}>
            <QrCode size={16} /> Scan Pairing QR Code
          </button>

          {/* QR Code display */}
          {qrCodeData && (
            <div style={{ marginTop: '1.5rem', textAlign: 'center', background: '#ffffff', padding: '1.5rem', borderRadius: '8px' }}>
              {qrCodeData.base64 ? (
                <img src={qrCodeData.base64} alt="Evolution API QR Code" style={{ maxWidth: '240px', margin: '0 auto' }} />
              ) : (
                <div style={{ color: '#111827', fontFamily: 'var(--font-mono)', fontSize: '0.85rem' }}>
                  Pairing Code: <strong>{qrCodeData.pairingCode || 'N/A'}</strong>
                </div>
              )}
              <p style={{ color: '#4b5563', fontSize: '0.8rem', marginTop: '0.5rem' }}>
                Scan with WhatsApp on your phone (Linked Devices)
              </p>
            </div>
          )}
        </div>

        {/* ── Test Message Dispatcher ──────────────────────────────── */}
        <div className="card">
          <h3 style={{ marginBottom: '0.5rem' }}>Send Test WhatsApp Alert</h3>
          <p style={{ fontSize: '0.85rem', color: '#9ca3af', marginBottom: '1.25rem' }}>
            Verify that outbound alerts reach the intended engineer's mobile device.
          </p>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
            <div>
              <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                Recipient Phone Number (with Country Code)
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
                Test Message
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
            className="btn btn-primary"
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
    </div>
  );
};
