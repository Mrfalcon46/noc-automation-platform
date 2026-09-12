import React, { useEffect, useState } from 'react';
import { librenmsApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  Activity,
  CheckCircle,
  AlertTriangle,
  RefreshCw,
  Save,
  Server,
  Eye,
  EyeOff,
  Radio,
  Clock,
  ShieldAlert,
} from 'lucide-react';

export const LibreNMSPage = () => {
  const { user } = useAuth();
  const [config, setConfig] = useState({
    url: '',
    token: '',
    token_masked: '',
    poll_interval_seconds: 60,
    sync_interval_seconds: 300,
    is_configured: false,
    managed_device_count: 0,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [syncResult, setSyncResult] = useState(null);
  const [showToken, setShowToken] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  // Admin access check
  const isAdmin = user?.role === 'admin';

  const [refreshToast, setRefreshToast] = useState(false);

  const fetchConfig = async (showToast = false) => {
    setLoading(true);
    try {
      const res = await librenmsApi.getConfig();
      setConfig((prev) => ({
        ...prev,
        ...res.data,
        token: '', // Don't prefill token for security, display masked
      }));
      if (showToast) {
        setRefreshToast(true);
        setTimeout(() => setRefreshToast(false), 3000);
      }
    } catch (err) {
      console.error('Failed fetching LibreNMS config', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      fetchConfig(false);
    }
  }, [isAdmin]);

  const handleTestConnection = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const payload = {
        url: config.url || undefined,
        token: config.token || undefined,
      };
      const res = await librenmsApi.testConnection(payload);
      if (res.data.connected) {
        setTestResult({
          success: true,
          message: res.data.message || 'Successfully connected to LibreNMS API!',
          system: res.data.system,
        });
      } else {
        setTestResult({
          success: false,
          message: res.data.error || 'Connection refused or token invalid',
        });
      }
    } catch (err) {
      setTestResult({
        success: false,
        message: err.response?.data?.detail || err.message,
      });
    } finally {
      setTesting(false);
    }
  };

  const handleSaveConfig = async (e) => {
    e.preventDefault();
    setSaving(true);
    setSaveSuccess(false);
    try {
      await librenmsApi.updateConfig({
        url: config.url,
        token: config.token || undefined,
        poll_interval_seconds: Number(config.poll_interval_seconds),
        sync_interval_seconds: Number(config.sync_interval_seconds),
      });
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 4000);
      fetchConfig();
    } catch (err) {
      alert('Failed to save settings: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSaving(false);
    }
  };

  const handleSyncNow = async () => {
    setSyncing(true);
    setSyncResult(null);
    try {
      const res = await librenmsApi.syncNow();
      const summary = res.data?.result || {};
      setSyncResult({
        success: true,
        message: `Sync completed! Created: ${summary.created ?? 0}, Updated: ${summary.updated ?? 0}, Total in LibreNMS: ${summary.total_librenms ?? 0}`,
      });
      fetchConfig();
    } catch (err) {
      setSyncResult({
        success: false,
        message: err.response?.data?.detail || err.message,
      });
    } finally {
      setSyncing(false);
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
          LibreNMS API configuration is restricted to system administrators. Contact your NOC Administrator for credentials or role upgrades.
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
          <h1 className="page-title">LibreNMS API Configuration</h1>
          <p className="page-subtitle">Configure real-time SNMP monitoring server handshake, token, and device discovery</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={() => fetchConfig(true)} disabled={loading}>
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
          </button>
          <button className="btn btn-primary" onClick={handleSyncNow} disabled={syncing}>
            <RefreshCw size={16} className={syncing ? 'animate-spin' : ''} />
            <span>{syncing ? 'Syncing Devices...' : 'Sync Devices Now'}</span>
          </button>
        </div>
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
          LibreNMS configuration status refreshed
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '1.5rem' }}>
        {/* ── Server Connection Card ──────────────────────────────── */}
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <div style={{ padding: '8px', background: 'rgba(59, 130, 246, 0.15)', borderRadius: '8px', color: '#3b82f6' }}>
                <Radio size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem' }}>LibreNMS Core Gateway</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af' }}>REST API v0 Telemetry Ingestion</p>
              </div>
            </div>
            <span className={`badge ${config.is_configured ? 'badge-ok' : 'badge-warn'}`}>
              {config.is_configured ? 'Configured' : 'Needs Token'}
            </span>
          </div>

          <form onSubmit={handleSaveConfig} style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
            <div>
              <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                LibreNMS Base URL
              </label>
              <input
                className="input"
                placeholder="http://192.168.1.50:8000"
                value={config.url}
                onChange={(e) => setConfig({ ...config, url: e.target.value })}
                required
              />
              <span style={{ fontSize: '0.75rem', color: '#6b7280', marginTop: '4px', display: 'block' }}>
                Hostname or IP address with port where LibreNMS Web UI is accessible
              </span>
            </div>

            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af' }}>
                  API Token (X-Auth-Token)
                </label>
                {config.token_masked && (
                  <span style={{ fontSize: '0.75rem', color: '#3b82f6', fontFamily: 'var(--font-mono)' }}>
                    Current: {config.token_masked}
                  </span>
                )}
              </div>
              <div style={{ position: 'relative' }}>
                <input
                  type={showToken ? 'text' : 'password'}
                  className="input"
                  placeholder="Enter new token to replace existing..."
                  value={config.token}
                  onChange={(e) => setConfig({ ...config, token: e.target.value })}
                  style={{ paddingRight: '2.5rem' }}
                />
                <button
                  type="button"
                  onClick={() => setShowToken(!showToken)}
                  style={{
                    position: 'absolute',
                    right: '8px',
                    top: '50%',
                    transform: 'translateY(-50%)',
                    background: 'transparent',
                    border: 'none',
                    color: '#9ca3af',
                    cursor: 'pointer',
                  }}
                >
                  {showToken ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
              <span style={{ fontSize: '0.75rem', color: '#6b7280', marginTop: '4px', display: 'block' }}>
                Generated in LibreNMS under <em>Settings → API Settings → API Tokens</em>
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                  Alert Polling (seconds)
                </label>
                <input
                  type="number"
                  min="10"
                  max="3600"
                  className="input"
                  value={config.poll_interval_seconds}
                  onChange={(e) => setConfig({ ...config, poll_interval_seconds: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                  Device Sync (seconds)
                </label>
                <input
                  type="number"
                  min="30"
                  max="86400"
                  className="input"
                  value={config.sync_interval_seconds}
                  onChange={(e) => setConfig({ ...config, sync_interval_seconds: e.target.value })}
                />
              </div>
            </div>

            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '0.5rem' }}>
              <button
                type="button"
                className="btn btn-secondary"
                style={{ flex: 1, justifyContent: 'center' }}
                onClick={handleTestConnection}
                disabled={testing}
              >
                <Activity size={16} className={testing ? 'animate-spin' : ''} />
                <span>{testing ? 'Testing...' : 'Test Connection'}</span>
              </button>

              <button
                type="submit"
                className="btn btn-primary"
                style={{ flex: 1, justifyContent: 'center' }}
                disabled={saving}
              >
                <Save size={16} />
                <span>{saving ? 'Saving...' : 'Save Settings'}</span>
              </button>
            </div>
          </form>

          {saveSuccess && (
            <div style={{ marginTop: '1rem', padding: '0.75rem', background: 'var(--status-ok-bg)', border: '1px solid var(--status-ok)', color: '#34d399', borderRadius: '8px', fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <CheckCircle size={16} /> Settings saved successfully!
            </div>
          )}

          {testResult && (
            <div
              style={{
                marginTop: '1rem',
                padding: '0.85rem',
                borderRadius: '8px',
                background: testResult.success ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)',
                border: `1px solid ${testResult.success ? '#10b981' : '#ef4444'}`,
                fontSize: '0.85rem',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: testResult.success ? '#34d399' : '#f87171', fontWeight: '600', marginBottom: '4px' }}>
                {testResult.success ? <CheckCircle size={16} /> : <AlertTriangle size={16} />}
                <span>{testResult.success ? 'Handshake Successful' : 'Connection Failed'}</span>
              </div>
              <p style={{ color: '#d1d5db', margin: 0 }}>{testResult.message}</p>
            </div>
          )}
        </div>

        {/* ── Status & Device Discovery Overview ───────────────────── */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <div className="card">
            <h3 style={{ fontSize: '1.1rem', marginBottom: '0.5rem' }}>Monitoring Engine Health</h3>
            <p style={{ fontSize: '0.85rem', color: '#9ca3af', marginBottom: '1.25rem' }}>
              Automatic synchronization pulls switches, hostnames, IPs, and hardware versions from LibreNMS.
            </p>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem', marginBottom: '1.5rem' }}>
              <div style={{ background: 'var(--bg-input)', padding: '1rem', borderRadius: '8px', textAlign: 'center' }}>
                <Server size={22} color="#3b82f6" style={{ margin: '0 auto 6px' }} />
                <div style={{ fontSize: '1.5rem', fontWeight: '700', color: '#ffffff' }}>
                  {config.managed_device_count}
                </div>
                <div style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Managed Switches</div>
              </div>

              <div style={{ background: 'var(--bg-input)', padding: '1rem', borderRadius: '8px', textAlign: 'center' }}>
                <Clock size={22} color="#10b981" style={{ margin: '0 auto 6px' }} />
                <div style={{ fontSize: '1.5rem', fontWeight: '700', color: '#ffffff' }}>
                  {config.poll_interval_seconds}s
                </div>
                <div style={{ fontSize: '0.75rem', color: '#9ca3af' }}>Alert Frequency</div>
              </div>
            </div>

            <button
              className="btn btn-secondary"
              style={{ width: '100%', justifyContent: 'center' }}
              onClick={handleSyncNow}
              disabled={syncing}
            >
              <RefreshCw size={16} className={syncing ? 'animate-spin' : ''} />
              <span>{syncing ? 'Synchronizing Device Inventory...' : 'Trigger Inventory Discovery'}</span>
            </button>

            {syncResult && (
              <div
                style={{
                  marginTop: '1rem',
                  padding: '0.75rem',
                  borderRadius: '8px',
                  background: syncResult.success ? 'var(--status-ok-bg)' : 'var(--status-critical-bg)',
                  border: `1px solid ${syncResult.success ? 'var(--status-ok)' : 'var(--status-critical)'}`,
                  color: syncResult.success ? '#34d399' : '#f87171',
                  fontSize: '0.85rem',
                }}
              >
                {syncResult.message}
              </div>
            )}
          </div>

          <div className="card" style={{ background: 'rgba(59, 130, 246, 0.04)', borderColor: 'rgba(59, 130, 246, 0.2)' }}>
            <h4 style={{ fontSize: '0.9rem', color: '#60a5fa', marginBottom: '0.5rem' }}>💡 Quick LibreNMS Setup Tip</h4>
            <p style={{ fontSize: '0.8rem', color: '#9ca3af', lineHeight: '1.5' }}>
              Ensure your switches have SNMP enabled and are added into LibreNMS. Once added, click <strong>Sync Devices Now</strong> to automatically import them into your NOC Switch Inventory with encrypted SSH credentials.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
