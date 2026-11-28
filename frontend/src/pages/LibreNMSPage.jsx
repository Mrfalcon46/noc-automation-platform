import React, { useEffect, useState } from 'react';
import { librenmsApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import {
  Radio,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Save,
  Server,
  Eye,
  EyeOff,
  Clock,
  ShieldAlert,
  Activity,
  Zap,
} from 'lucide-react';

export const LibreNMSPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const toast = useToast();

  const [config, setConfig] = useState({
    url: '',
    token: '',
    token_masked: '',
    poll_interval_seconds: 60,
    sync_interval_seconds: 300,
    is_configured: false,
    managed_device_count: 0,
  });
  const [connectionStatus, setConnectionStatus] = useState('checking'); // 'connected' | 'disconnected' | 'checking' | 'unconfigured'
  const [connectionError, setConnectionError] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [showToken, setShowToken] = useState(false);

  const fetchConfig = async (showToast = false) => {
    setLoading(true);
    try {
      const res = await librenmsApi.getConfig();
      const cfg = res.data;
      setConfig((prev) => ({
        ...prev,
        ...cfg,
        token: '',
      }));

      if (!cfg.is_configured || !cfg.url) {
        setConnectionStatus('unconfigured');
        setConnectionError('');
      } else {
        setConnectionStatus('checking');
        try {
          const testRes = await librenmsApi.testConnection({ url: cfg.url });
          if (testRes.data?.connected) {
            setConnectionStatus('connected');
            setConnectionError('');
          } else {
            setConnectionStatus('disconnected');
            setConnectionError(testRes.data?.error || 'Connection failed');
          }
        } catch (connErr) {
          setConnectionStatus('disconnected');
          setConnectionError(connErr.response?.data?.detail || connErr.message || 'API unreachable');
        }
      }

      if (showToast) {
        toast.success('LibreNMS configuration loaded');
      }
    } catch (err) {
      console.error('Failed fetching LibreNMS config', err);
      toast.error('Failed to load LibreNMS configuration');
      setConnectionStatus('disconnected');
      setConnectionError(err.response?.data?.detail || err.message || 'Failed loading config');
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
        setConnectionStatus('connected');
        setConnectionError('');
        setTestResult({
          success: true,
          message: res.data.message || 'LibreNMS REST API v0 Handshake Verified',
          system: res.data.system,
        });
        toast.success('LibreNMS API connected successfully');
      } else {
        setConnectionStatus('disconnected');
        setConnectionError(res.data.error || 'Connection failed');
        setTestResult({
          success: false,
          message: res.data.error || 'Connection failed or token rejected',
        });
        toast.error('LibreNMS handshake failed');
      }
    } catch (err) {
      const msg = err.response?.data?.detail || err.message;
      setConnectionStatus('disconnected');
      setConnectionError(msg);
      setTestResult({ success: false, message: msg });
      toast.error('Connection test error: ' + msg);
    } finally {
      setTesting(false);
    }
  };

  const handleSaveConfig = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        url: config.url,
        poll_interval_seconds: parseInt(config.poll_interval_seconds, 10),
        sync_interval_seconds: parseInt(config.sync_interval_seconds, 10),
      };
      if (config.token) {
        payload.token = config.token;
      }
      const res = await librenmsApi.updateConfig(payload);
      setConfig((prev) => ({
        ...prev,
        ...res.data,
        token: '',
      }));
      toast.success('LibreNMS integration settings saved');
      // Re-verify live connection
      fetchConfig(false);
    } catch (err) {
      toast.error('Failed saving settings: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSaving(false);
    }
  };

  const handleRunSync = async () => {
    if (!config.is_configured || !config.url) {
      toast.warning('LibreNMS API is not configured. Please specify the LibreNMS URL and API token, test connection, and save before syncing.');
      return;
    }

    setSyncing(true);
    try {
      // Pre-flight check: Verify live connectivity
      const testRes = await librenmsApi.testConnection({
        url: config.url,
      }).catch((err) => ({
        data: { connected: false, error: err.response?.data?.detail || err.message }
      }));

      if (!testRes.data?.connected) {
        setConnectionStatus('disconnected');
        setConnectionError(testRes.data?.error || 'Connection failed');
        toast.error(`Cannot sync: LibreNMS API is unreachable (${testRes.data?.error || 'Connection failed'}).`);
        setSyncing(false);
        return;
      }

      setConnectionStatus('connected');
      setConnectionError('');
      const res = await librenmsApi.syncNow();
      toast.success(res.data?.message || 'LibreNMS synchronization job dispatched successfully');
      fetchConfig(false);
    } catch (err) {
      toast.error('Sync failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSyncing(false);
    }
  };

  if (!isAdmin) {
    return (
      <div className="card" style={{ padding: '3rem', textAlign: 'center' }}>
        <ShieldAlert size={48} color="var(--status-critical)" style={{ margin: '0 auto 1rem auto' }} />
        <h2 className="card-title" style={{ justifyContent: 'center' }}>Administrator Privilege Required</h2>
        <p style={{ color: 'var(--text-muted)' }}>You need Administrator permissions to modify LibreNMS API tokens and poller settings.</p>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            <Radio size={24} color="var(--accent-cyan)" />
            <span>LibreNMS Telemetry & Poller Integration</span>
          </h1>
          <p className="page-subtitle">Configure network monitoring hooks, API authentication, and automated inventory sync</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={() => fetchConfig(true)} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? 'Polling...' : 'Refresh'}</span>
          </button>
          <button className="btn btn-primary" onClick={handleRunSync} disabled={syncing}>
            <Zap size={15} className={syncing ? 'animate-spin' : ''} />
            <span>{syncing ? 'Syncing...' : 'Trigger Full Sync'}</span>
          </button>
        </div>
      </div>

      {/* ── Status Bento Cards ─────────────────────────────────────── */}
      <div className="bento-grid" style={{ marginBottom: '1.5rem' }}>
        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Integration Status</span>
            <Activity
              size={18}
              color={
                connectionStatus === 'connected'
                  ? 'var(--status-ok)'
                  : connectionStatus === 'disconnected'
                  ? 'var(--status-critical)'
                  : connectionStatus === 'checking'
                  ? 'var(--primary)'
                  : 'var(--status-warning)'
              }
            />
          </div>
          <div
            className="stat-value"
            style={{
              fontSize: '1.5rem',
              color:
                connectionStatus === 'connected'
                  ? 'var(--status-ok)'
                  : connectionStatus === 'disconnected'
                  ? 'var(--status-critical)'
                  : connectionStatus === 'checking'
                  ? 'var(--primary)'
                  : 'var(--status-warning)',
            }}
          >
            {connectionStatus === 'connected'
              ? 'CONNECTED'
              : connectionStatus === 'disconnected'
              ? 'DISCONNECTED'
              : connectionStatus === 'checking'
              ? 'CHECKING...'
              : 'NOT CONFIGURED'}
          </div>
          <div className="stat-footer">
            <span>
              {connectionStatus === 'connected'
                ? 'Live REST API v0 Handshake Verified'
                : connectionStatus === 'disconnected'
                ? connectionError || 'API endpoint unreachable or token rejected'
                : connectionStatus === 'checking'
                ? 'Validating live API handshake...'
                : 'API token & server URL required'}
            </span>
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Alert Poller Interval</span>
            <Clock size={18} color="var(--primary)" />
          </div>
          <div className="stat-value">{config.poll_interval_seconds}s</div>
          <div className="stat-footer">
            <span>Automated Celery Beat alert sweep</span>
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Device Discovery Interval</span>
            <Server size={18} color="var(--accent-cyan)" />
          </div>
          <div className="stat-value">{config.sync_interval_seconds}s</div>
          <div className="stat-footer">
            <span>Periodic switch & chassis inventory sync</span>
          </div>
        </div>
      </div>

      {/* ── Configuration Form & Test Panel ────────────────────────── */}
      <div className="bento-grid-2">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">API Connection Parameters</h2>
          </div>

          <form onSubmit={handleSaveConfig}>
            <div className="form-group">
              <label className="form-label">LibreNMS Server Base URL *</label>
              <input
                type="text"
                className="form-input"
                placeholder="http://librenms.corp.local or http://10.0.0.15"
                value={config.url}
                onChange={(e) => setConfig((prev) => ({ ...prev, url: e.target.value }))}
                required
              />
            </div>

            <div className="form-group">
              <label className="form-label">API Authentication Token (X-Auth-Token)</label>
              <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                <input
                  type={showToken ? 'text' : 'password'}
                  className="form-input"
                  style={{ paddingRight: '2.5rem', fontFamily: 'var(--font-mono)' }}
                  placeholder={config.token_masked ? `Masked: ${config.token_masked}` : 'Enter 32-char API Token'}
                  value={config.token}
                  onChange={(e) => setConfig((prev) => ({ ...prev, token: e.target.value }))}
                />
                <button
                  type="button"
                  onClick={() => setShowToken(!showToken)}
                  style={{ position: 'absolute', right: '0.75rem', background: 'transparent', border: 'none', color: 'var(--text-dim)', cursor: 'pointer' }}
                >
                  {showToken ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
              <div className="form-group">
                <label className="form-label">Alert Polling Cadence (sec)</label>
                <input
                  type="number"
                  className="form-input"
                  min={10}
                  max={3600}
                  value={config.poll_interval_seconds}
                  onChange={(e) => setConfig((prev) => ({ ...prev, poll_interval_seconds: e.target.value }))}
                />
              </div>

              <div className="form-group">
                <label className="form-label">Device Sync Cadence (sec)</label>
                <input
                  type="number"
                  className="form-input"
                  min={30}
                  max={86400}
                  value={config.sync_interval_seconds}
                  onChange={(e) => setConfig((prev) => ({ ...prev, sync_interval_seconds: e.target.value }))}
                />
              </div>
            </div>

            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '0.5rem' }}>
              <button type="submit" className="btn btn-primary" disabled={saving}>
                <Save size={15} />
                <span>{saving ? 'Saving...' : 'Save Parameters'}</span>
              </button>
              <button type="button" className="btn btn-secondary" onClick={handleTestConnection} disabled={testing || !config.url}>
                <Radio size={15} className={testing ? 'animate-spin' : ''} />
                <span>{testing ? 'Testing...' : 'Test Handshake'}</span>
              </button>
            </div>
          </form>
        </div>

        {/* Diagnostic Results Card */}
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Handshake Diagnostics</h2>
          </div>

          {testResult ? (
            <div
              style={{
                padding: '1.25rem',
                borderRadius: 'var(--radius-md)',
                background: testResult.success ? 'var(--status-ok-bg)' : 'var(--status-critical-bg)',
                border: `1px solid ${testResult.success ? 'var(--status-ok-border)' : 'var(--status-critical-border)'}`,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', marginBottom: '0.5rem', fontWeight: 700, color: testResult.success ? 'var(--status-ok)' : 'var(--status-critical)' }}>
                {testResult.success ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}
                <span>{testResult.success ? 'Handshake Successful' : 'Connection Failed'}</span>
              </div>
              <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>
                {testResult.message}
              </div>
              {testResult.system && (
                <pre style={{ background: '#04070d', padding: '0.75rem', borderRadius: '4px', fontSize: '0.75rem', color: '#38bdf8', overflowX: 'auto' }}>
                  {JSON.stringify(testResult.system, null, 2)}
                </pre>
              )}
            </div>
          ) : (
            <div style={{ padding: '3rem 1rem', textAlign: 'center', color: 'var(--text-dim)', fontSize: '0.85rem' }}>
              Click "Test Handshake" to verify network reachability and API credentials.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
