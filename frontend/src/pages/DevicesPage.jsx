import React, { useEffect, useState } from 'react';
import { credentialsApi, devicesApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { AlertBadge } from '../components/AlertBadge';
import { Modal } from '../components/Modal';
import { useToast } from '../context/ToastContext';
import { Link } from 'react-router-dom';
import {
  Server,
  RefreshCw,
  Search,
  Archive,
  Terminal,
  Zap,
  Check,
  Copy,
  ExternalLink,
  Shield,
  Radio,
  FileCode,
} from 'lucide-react';

export const DevicesPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [devices, setDevices] = useState([]);
  const [credentials, setCredentials] = useState([]);
  const [defaultCredId, setDefaultCredId] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [bulkCredId, setBulkCredId] = useState('');
  const [assigningCred, setAssigningCred] = useState(false);
  const [credModalOpen, setCredModalOpen] = useState(false);
  const [savingCred, setSavingCred] = useState(false);
  const [newCred, setNewCred] = useState({
    name: '',
    username: '',
    password: '',
    enable_secret: '',
    set_as_default: false,
  });
  const [reviewFilter, setReviewFilter] = useState('');
  const [policyModalOpen, setPolicyModalOpen] = useState(false);
  const [policyCidrs, setPolicyCidrs] = useState('');
  const [policyOsTypes, setPolicyOsTypes] = useState('');
  const [savingPolicy, setSavingPolicy] = useState(false);
  const [hostKeyPolicy, setHostKeyPolicy] = useState({ ssh_verify_host_keys: true, ssh_host_key_mode: 'enforce' });
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [search, setSearch] = useState('');
  const [vendorFilter, setVendorFilter] = useState('');
  const [copiedIp, setCopiedIp] = useState(null);
  const [backupModal, setBackupModal] = useState({
    isOpen: false,
    device: null,
    backups: [],
    loading: false,
    selectedBackup: null,
  });
  const toast = useToast();

  const fetchDevices = async (showToast = false) => {
    setLoading(true);
    try {
      const res = await devicesApi.list();
      const list = Array.isArray(res.data) ? res.data : res.data?.items || [];
      setDevices(list);
      if (showToast) {
        toast.success(`Loaded ${list.length} managed devices`);
      }
    } catch (err) {
      console.error('Failed to load switches', err);
      toast.error('Failed to load switch inventory');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDevices(false);
    Promise.all([
      credentialsApi.list().catch(() => ({ data: [] })),
      credentialsApi.getDefault().catch(() => ({ data: { credential_id: null } })),
      isAdmin ? devicesApi.getSyncPolicy().catch(() => ({ data: null })) : Promise.resolve({ data: null }),
    ]).then(([credRes, defRes, polRes]) => {
      const creds = Array.isArray(credRes.data) ? credRes.data : [];
      setCredentials(creds);
      const defId = defRes.data?.credential_id ? String(defRes.data.credential_id) : '';
      setDefaultCredId(defId);
      if (creds.length > 0) setBulkCredId(String(creds[0].id));
      if (polRes.data) {
        setHostKeyPolicy({
          ssh_verify_host_keys: polRes.data.ssh_verify_host_keys !== false,
          ssh_host_key_mode: polRes.data.ssh_host_key_mode || 'enforce',
        });
      }
    });
  }, [isAdmin]);

  const toggleSelectDevice = (id) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const toggleSelectAll = () => {
    if (selectedIds.length === filteredDevices.length && filteredDevices.length > 0) {
      setSelectedIds([]);
    } else {
      setSelectedIds(filteredDevices.map((d) => d.id));
    }
  };

  const handleBulkAssignCredential = async () => {
    if (!isAdmin || selectedIds.length === 0 || !bulkCredId) return;
    setAssigningCred(true);
    try {
      const dryRes = await devicesApi.bulkAssignCredential(selectedIds, Number(bulkCredId), { dry_run: true });
      const warning = dryRes.data?.vendor_mismatch_warning;
      if (warning && !window.confirm(`${warning}\n\nProceed with bulk assignment to ${dryRes.data.count} switch(es)?`)) {
        setAssigningCred(false);
        return;
      }
      const res = await devicesApi.bulkAssignCredential(selectedIds, Number(bulkCredId), { confirm: Boolean(warning) });
      toast.success(`Assigned SSH credential to ${res.data?.updated ?? selectedIds.length} switch(es)`);
      setSelectedIds([]);
      await fetchDevices(false);
    } catch (err) {
      toast.error('Bulk assign failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setAssigningCred(false);
    }
  };

  const handleDefaultCredChange = async (newId) => {
    if (!isAdmin) return;
    const label = newId
      ? credentials.find((c) => String(c.id) === String(newId))?.name || `Credential #${newId}`
      : 'None';
    if (!window.confirm(`Change Global Default Fallback SSH Credential to "${label}"?`)) {
      return;
    }
    setDefaultCredId(newId);
    try {
      await credentialsApi.setDefault(newId ? Number(newId) : null);
      toast.success(newId ? 'Default fallback SSH credential updated' : 'Default fallback SSH credential cleared');
    } catch (err) {
      toast.error('Failed updating default credential: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleScanHostKey = async (device) => {
    try {
      await devicesApi.scanHostKey(device.id);
      toast.success(`Scanned SSH host key for ${device.hostname} (pending approval)`);
      await fetchDevices(false);
    } catch (err) {
      toast.error('Host key scan failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleApproveHostKey = async (device) => {
    if (!window.confirm(`Approve SSH host key (${device.ssh_host_key_pending_fingerprint}) for ${device.hostname}?`)) return;
    try {
      await devicesApi.approveHostKey(device.id);
      toast.success(`Approved SSH host key for ${device.hostname}`);
      await fetchDevices(false);
    } catch (err) {
      toast.error('Host key approval failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleApproveReview = async (device) => {
    try {
      await devicesApi.approveReview(device.id);
      toast.success(`Approved ${device.hostname}`);
      await fetchDevices(false);
    } catch (err) {
      toast.error('Approve failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleAcceptNewIp = async (device) => {
    if (!window.confirm(`Accept new IP ${device.pending_new_ip} for ${device.hostname}? Host key approval will be cleared and must be rescanned.`)) return;
    try {
      await devicesApi.acceptNewIp(device.id);
      toast.success(`Accepted new IP ${device.pending_new_ip} for ${device.hostname} (host key rescan required)`);
      await fetchDevices(false);
    } catch (err) {
      toast.error('Accept new IP failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleRejectNewIp = async (device) => {
    try {
      await devicesApi.rejectNewIp(device.id);
      toast.success(`Rejected IP ${device.pending_new_ip} for ${device.hostname}`);
      await fetchDevices(false);
    } catch (err) {
      toast.error('Reject new IP failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleBackupNow = async (device) => {
    try {
      const res = await devicesApi.backupNow(device.id);
      toast.success(`Baseline backup #${res.data?.backup_id} saved for ${device.hostname}`);
    } catch (err) {
      toast.error('Backup failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  const openSyncPolicyModal = async () => {
    try {
      const res = await devicesApi.getSyncPolicy();
      setPolicyCidrs((res.data?.default_cred_eligible_cidrs || []).join(', '));
      setPolicyOsTypes((res.data?.sync_allowed_os_types || []).join(', '));
      setPolicyModalOpen(true);
    } catch (err) {
      toast.error('Failed loading sync policy: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleSaveSyncPolicy = async (e) => {
    e.preventDefault();
    setSavingPolicy(true);
    try {
      const cidrs = policyCidrs.split(',').map((s) => s.trim()).filter(Boolean);
      const osTypes = policyOsTypes.split(',').map((s) => s.trim()).filter(Boolean);
      await devicesApi.updateSyncPolicy({ default_cred_eligible_cidrs: cidrs, sync_allowed_os_types: osTypes });
      toast.success('Sync & eligibility policy saved');
      setPolicyModalOpen(false);
    } catch (err) {
      toast.error('Policy save failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSavingPolicy(false);
    }
  };

  const handleCreateCredential = async (e) => {
    e.preventDefault();
    if (!newCred.name.trim() || !newCred.username.trim() || !newCred.password) {
      toast.error('Name, SSH Username, and SSH Password are required');
      return;
    }
    setSavingCred(true);
    try {
      const res = await credentialsApi.create({
        name: newCred.name.trim(),
        username: newCred.username.trim(),
        password: newCred.password,
        enable_secret: newCred.enable_secret || null,
      });
      const created = res.data;
      if (newCred.set_as_default && created?.id) {
        await credentialsApi.setDefault(created.id);
        setDefaultCredId(String(created.id));
      }
      const credListRes = await credentialsApi.list();
      const creds = Array.isArray(credListRes.data) ? credListRes.data : [];
      setCredentials(creds);
      if (created?.id) setBulkCredId(String(created.id));
      toast.success(`SSH Credential '${created.name}' saved to Vault`);
      setCredModalOpen(false);
      setNewCred({ name: '', username: '', password: '', enable_secret: '', set_as_default: false });
    } catch (err) {
      toast.error('Failed creating credential: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSavingCred(false);
    }
  };

  const handleSyncLibreNMS = async () => {
    setSyncing(true);
    try {
      const res = await devicesApi.sync();
      const result = res.data?.result || {};
      const msg = res.data?.message || `Sync complete: ${result.created ?? 0} added, ${result.updated ?? 0} updated`;
      toast.success(msg);
      await fetchDevices(false);
    } catch (err) {
      toast.error('LibreNMS sync failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSyncing(false);
    }
  };

  const handleCopy = (text) => {
    navigator.clipboard.writeText(text);
    setCopiedIp(text);
    toast.success(`Copied ${text} to clipboard`, 2000);
    setTimeout(() => setCopiedIp(null), 2000);
  };

  const openBackups = async (device) => {
    setBackupModal({ isOpen: true, device, backups: [], loading: true, selectedBackup: null });
    try {
      const res = await devicesApi.getBackups(device.id);
      const backups = res.data || [];
      setBackupModal({
        isOpen: true,
        device,
        backups,
        loading: false,
        selectedBackup: backups[0] || null,
      });
    } catch (err) {
      toast.error('Failed to retrieve backups');
      setBackupModal((prev) => ({ ...prev, loading: false }));
    }
  };

  const filteredDevices = devices.filter((d) => {
    if (reviewFilter && d.review_state !== reviewFilter) return false;
    if (vendorFilter && d.vendor !== vendorFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      const matchHost = (d.hostname || '').toLowerCase().includes(q);
      const matchIp = (d.ip_address || '').toLowerCase().includes(q);
      const matchVendor = (d.vendor || '').toLowerCase().includes(q);
      return matchHost || matchIp || matchVendor;
    }
    return true;
  });

  const ciscoCount = devices.filter((d) => (d.vendor || '').includes('cisco')).length;
  const juniperCount = devices.filter((d) => (d.vendor || '').includes('juniper')).length;
  const aristaCount = devices.filter((d) => (d.vendor || '').includes('arista') || (d.vendor || '').includes('eos')).length;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            <Server size={24} color="var(--accent-cyan)" />
            <span>Switch & Device Inventory</span>
          </h1>
          <p className="page-subtitle">Discovered switches, Netmiko driver credentials, and configuration backups</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={() => fetchDevices(true)} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
          </button>
          <button className="btn btn-primary" onClick={handleSyncLibreNMS} disabled={syncing}>
            <Radio size={15} className={syncing ? 'animate-spin' : ''} />
            <span>{syncing ? 'Syncing...' : 'Sync LibreNMS'}</span>
          </button>
        </div>
      </div>

      {/* ── Vendor Bento Overview ──────────────────────────────────── */}
      <div className="bento-grid" style={{ marginBottom: '1.5rem' }}>
        <div className="stat-card" style={{ cursor: 'pointer' }} onClick={() => setVendorFilter(vendorFilter === 'cisco_ios' ? '' : 'cisco_ios')}>
          <div className="stat-card-top">
            <span className="stat-label">Cisco Switches</span>
            <Server size={18} color="#3b82f6" />
          </div>
          <div className="stat-value">{ciscoCount}</div>
          <div className="stat-footer">
            <span>IOS-XE & Nexus Network Switches</span>
          </div>
        </div>

        <div className="stat-card" style={{ cursor: 'pointer' }} onClick={() => setVendorFilter(vendorFilter === 'juniper_junos' ? '' : 'juniper_junos')}>
          <div className="stat-card-top">
            <span className="stat-label">Juniper Devices</span>
            <Server size={18} color="#a855f7" />
          </div>
          <div className="stat-value">{juniperCount}</div>
          <div className="stat-footer">
            <span>Junos OS Routers & Edge Gateways</span>
          </div>
        </div>

        <div className="stat-card" style={{ cursor: 'pointer' }} onClick={() => setVendorFilter(vendorFilter === 'arista_eos' ? '' : 'arista_eos')}>
          <div className="stat-card-top">
            <span className="stat-label">Arista EOS</span>
            <Server size={18} color="#06b6d4" />
          </div>
          <div className="stat-value">{aristaCount}</div>
          <div className="stat-footer">
            <span>Spine-Leaf Data Center Switches</span>
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Total Inventory</span>
            <Shield size={18} color="var(--status-ok)" />
          </div>
          <div className="stat-value">{devices.length}</div>
          <div className="stat-footer">
            <span>Monitored & Automated Nodes</span>
          </div>
        </div>
      </div>

      {/* ── Search & Filter Controls ───────────────────────────────── */}
      <div
        className="card"
        style={{
          padding: '1rem',
          marginBottom: '1.5rem',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '1rem',
        }}
      >
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <button
            className={`btn btn-sm ${!vendorFilter ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setVendorFilter('')}
          >
            All Vendors ({devices.length})
          </button>
          <button
            className={`btn btn-sm ${vendorFilter === 'cisco_ios' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setVendorFilter('cisco_ios')}
          >
            Cisco ({ciscoCount})
          </button>
          <button
            className={`btn btn-sm ${vendorFilter === 'juniper_junos' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setVendorFilter('juniper_junos')}
          >
            Juniper ({juniperCount})
          </button>
          <button
            className={`btn btn-sm ${vendorFilter === 'arista_eos' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setVendorFilter('arista_eos')}
          >
            Arista ({aristaCount})
          </button>
          <button
            className={`btn btn-sm ${reviewFilter === 'needs_review' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setReviewFilter(reviewFilter === 'needs_review' ? '' : 'needs_review')}
          >
            Needs Review ({devices.filter((d) => d.review_state === 'needs_review').length})
          </button>
        </div>

        <div className="search-bar-wrapper" style={{ width: '280px' }}>
          <Search size={15} className="search-bar-icon" />
          <input
            type="text"
            className="search-bar-input"
            placeholder="Search hostname, IP address..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </div>

      {/* ── Host Key Report-Only / Disabled Warning Banner (Admin) ──── */}
      {isAdmin && (!hostKeyPolicy.ssh_verify_host_keys || hostKeyPolicy.ssh_host_key_mode === 'report_only') && (
        <div
          style={{
            marginBottom: '1rem',
            padding: '0.85rem 1.1rem',
            borderRadius: '8px',
            background: 'var(--status-warn-bg, #fef3c7)',
            border: '1px solid var(--status-warn-border, #f59e0b)',
            color: 'var(--status-warn, #92400e)',
            fontSize: '0.85rem',
            fontWeight: 600,
          }}
        >
          Warning: SSH Host Key Verification is currently in{' '}
          {!hostKeyPolicy.ssh_verify_host_keys ? 'DISABLED' : 'REPORT-ONLY'} mode. Scan and approve device host keys below, then switch SSH_HOST_KEY_MODE to enforce.
        </div>
      )}

      {/* ── Bulk SSH Credential Bar & Default Fallback (Admin only) ── */}
      {isAdmin && (
      <div
        className="card"
        style={{
          marginBottom: '1rem',
          padding: '0.85rem 1.1rem',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.75rem',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', flexWrap: 'wrap' }}>
          <Shield size={16} color="var(--primary)" />
          <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-main)' }}>
            Default Fallback SSH Credential:
          </span>
          <select
            className="input"
            style={{ width: '220px', padding: '0.35rem 0.6rem', fontSize: '0.82rem' }}
            value={defaultCredId}
            onChange={(e) => handleDefaultCredChange(e.target.value)}
          >
            <option value="">None (Require per-device)</option>
            {credentials.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.username})
              </option>
            ))}
          </select>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => setCredModalOpen(true)}
            title="Add a new SSH credential to the encrypted Vault"
          >
            + Add SSH Credential
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={openSyncPolicyModal}
            title="Configure CIDR allowlist and allowed OS types for LibreNMS sync"
          >
            Sync Policy
          </button>
        </div>

        {selectedIds.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--primary)' }}>
              {selectedIds.length} selected:
            </span>
            <select
              className="input"
              style={{ width: '200px', padding: '0.35rem 0.6rem', fontSize: '0.82rem' }}
              value={bulkCredId}
              onChange={(e) => setBulkCredId(e.target.value)}
            >
              {credentials.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.username})
                </option>
              ))}
            </select>
            <button
              className="btn btn-primary btn-sm"
              onClick={handleBulkAssignCredential}
              disabled={assigningCred || !bulkCredId}
            >
              {assigningCred ? 'Assigning...' : 'Bulk Assign SSH'}
            </button>
          </div>
        )}
      </div>
      )}

      {/* ── Devices Table ──────────────────────────────────────────── */}
      <div className="table-container">
        <table className="table">
          <thead>
            <tr>
              <th style={{ width: '36px' }}>
                <input
                  type="checkbox"
                  checked={filteredDevices.length > 0 && selectedIds.length === filteredDevices.length}
                  onChange={toggleSelectAll}
                  title="Select all visible devices"
                />
              </th>
              <th>Hostname & ID</th>
              <th>IP Address</th>
              <th>Vendor Driver</th>
              <th>SSH Credential</th>
              <th>Hardware / OS</th>
              <th>Status</th>
              <th>Last Seen</th>
              <th style={{ textAlign: 'right' }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filteredDevices.length === 0 ? (
              <tr>
                <td colSpan={9} style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-dim)' }}>
                  {loading ? 'Loading switches from database...' : 'No devices found matching filters'}
                </td>
              </tr>
            ) : (
              filteredDevices.map((d) => {
                const assignedCred = credentials.find((c) => c.id === d.credential_id);
                const fallbackCred = !assignedCred && defaultCredId ? credentials.find((c) => String(c.id) === String(defaultCredId)) : null;
                return (
                <tr key={d.id}>
                  <td>
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(d.id)}
                      onChange={() => toggleSelectDevice(d.id)}
                    />
                  </td>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem' }}>
                      <Server size={16} color="var(--primary)" />
                      <div>
                        <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>{d.hostname}</div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-dim)' }}>ID: {d.id} {d.librenms_id ? `• LibreNMS #${d.librenms_id}` : ''}</div>
                      </div>
                    </div>
                  </td>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                      <span className="code-pill">{d.ip_address}</span>
                      <button
                        onClick={() => handleCopy(d.ip_address)}
                        style={{ background: 'transparent', border: 'none', cursor: 'pointer', color: 'var(--text-dim)', padding: '2px' }}
                        title="Copy IP"
                      >
                        {copiedIp === d.ip_address ? <Check size={13} color="var(--status-ok)" /> : <Copy size={13} />}
                      </button>
                    </div>
                  </td>
                  <td>
                    <span className="badge badge-info" style={{ textTransform: 'none' }}>
                      {d.vendor}
                    </span>
                  </td>
                  <td>
                    {assignedCred ? (
                      <span className="badge badge-ok" style={{ textTransform: 'none' }}>
                        {assignedCred.name}
                      </span>
                    ) : fallbackCred ? (
                      <span className="badge badge-info" style={{ textTransform: 'none' }} title="Using Global Default Fallback">
                        Default: {fallbackCred.name}
                      </span>
                    ) : (
                      <span className="badge badge-warn" style={{ textTransform: 'none' }}>
                        Not Assigned
                      </span>
                    )}
                  </td>
                  <td>
                    <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>
                      {d.hardware || 'Standard Chassis'}
                    </div>
                    {d.os_version && (
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-dim)' }}>{d.os_version}</div>
                    )}
                  </td>
                  <td>
                    <AlertBadge severity={d.status || 'active'} />
                    {d.review_state === 'needs_review' && (
                      <span className="badge badge-warn" style={{ marginLeft: '4px' }}>
                        {d.pending_new_ip ? `Needs Review (New IP: ${d.pending_new_ip})` : 'Needs Review'}
                      </span>
                    )}
                    {d.ssh_host_key_status === 'approved' ? (
                      <span className="badge badge-ok" style={{ marginLeft: '4px' }} title={d.ssh_host_key_fingerprint || ''}>Key Pinned</span>
                    ) : d.ssh_host_key_status === 'pending' ? (
                      <span className="badge badge-warn" style={{ marginLeft: '4px' }} title={d.ssh_host_key_pending_fingerprint || ''}>Key Pending</span>
                    ) : null}
                  </td>
                  <td>
                    <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                      {d.last_seen_at ? new Date(d.last_seen_at).toLocaleDateString() : 'Active'}
                    </span>
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.4rem', flexWrap: 'wrap' }}>
                      {isAdmin && d.pending_new_ip && (
                        <>
                          <button className="btn btn-primary btn-sm" onClick={() => handleAcceptNewIp(d)}>
                            Accept new IP
                          </button>
                          <button className="btn btn-secondary btn-sm" onClick={() => handleRejectNewIp(d)}>
                            Reject
                          </button>
                        </>
                      )}
                      {isAdmin && d.review_state === 'needs_review' && !d.pending_new_ip && (
                        <button className="btn btn-secondary btn-sm" onClick={() => handleApproveReview(d)}>
                          Approve Review
                        </button>
                      )}
                      {isAdmin && (
                        <button className="btn btn-secondary btn-sm" onClick={() => handleScanHostKey(d)}>
                          {d.ssh_host_key_status === 'approved' ? 'Replace Key' : 'Scan Key'}
                        </button>
                      )}
                      {isAdmin && d.ssh_host_key_pending_fingerprint && (
                        <button className="btn btn-primary btn-sm" onClick={() => handleApproveHostKey(d)}>
                          Approve Key
                        </button>
                      )}
                      {user?.role !== 'viewer' && (
                        <button className="btn btn-secondary btn-sm" onClick={() => handleBackupNow(d)} title="Take read-only baseline backup now">
                          Backup now
                        </button>
                      )}
                      <button
                        className="btn btn-secondary btn-sm"
                        onClick={() => openBackups(d)}
                        title="View Config Backups"
                      >
                        <Archive size={13} />
                        <span>Backups</span>
                      </button>
                      <Link
                        to={`/config-wizard?target=${d.id}`}
                        className="btn btn-primary btn-sm"
                        title="Push Configuration"
                      >
                        <Zap size={13} />
                        <span>Config</span>
                      </Link>
                    </div>
                  </td>
                </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* ── Sync & Eligibility Policy Modal (Admin) ────────────────── */}
      <Modal
        isOpen={policyModalOpen}
        onClose={() => setPolicyModalOpen(false)}
        title="LibreNMS Sync & Default Credential Policy"
        maxWidth="520px"
      >
        <form onSubmit={handleSaveSyncPolicy} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div>
            <label style={{ fontSize: '0.8rem', fontWeight: 600, display: 'block', marginBottom: '4px' }}>
              Eligible Management CIDRs (comma-separated, /16 or narrower)
            </label>
            <input
              className="input"
              placeholder="e.g. 192.168.1.0/24, 10.10.0.0/16"
              value={policyCidrs}
              onChange={(e) => setPolicyCidrs(e.target.value)}
            />
          </div>
          <div>
            <label style={{ fontSize: '0.8rem', fontWeight: 600, display: 'block', marginBottom: '4px' }}>
              Explicitly Allowed Non-Switch OS Types (comma-separated)
            </label>
            <input
              className="input"
              placeholder="e.g. vyos, fortios"
              value={policyOsTypes}
              onChange={(e) => setPolicyOsTypes(e.target.value)}
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
            <button type="button" className="btn btn-secondary" onClick={() => setPolicyModalOpen(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={savingPolicy}>
              {savingPolicy ? 'Saving...' : 'Save Policy'}
            </button>
          </div>
        </form>
      </Modal>

      {/* ── Add SSH Credential Modal ───────────────────────────────── */}
      <Modal
        isOpen={credModalOpen}
        onClose={() => setCredModalOpen(false)}
        title="Add SSH Credential to Vault"
        maxWidth="460px"
      >
        <form onSubmit={handleCreateCredential} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div>
            <label style={{ fontSize: '0.8rem', fontWeight: 600, display: 'block', marginBottom: '4px' }}>
              Credential Name *
            </label>
            <input
              className="input"
              placeholder="e.g. Huawei-10G-SSH or Campus-Switches"
              value={newCred.name}
              onChange={(e) => setNewCred({ ...newCred, name: e.target.value })}
              required
            />
          </div>
          <div>
            <label style={{ fontSize: '0.8rem', fontWeight: 600, display: 'block', marginBottom: '4px' }}>
              SSH Username *
            </label>
            <input
              className="input"
              placeholder="e.g. nocadmin"
              value={newCred.username}
              onChange={(e) => setNewCred({ ...newCred, username: e.target.value })}
              required
            />
          </div>
          <div>
            <label style={{ fontSize: '0.8rem', fontWeight: 600, display: 'block', marginBottom: '4px' }}>
              SSH Password *
            </label>
            <input
              type="password"
              className="input"
              placeholder="Switch SSH password"
              value={newCred.password}
              onChange={(e) => setNewCred({ ...newCred, password: e.target.value })}
              required
            />
          </div>
          <div>
            <label style={{ fontSize: '0.8rem', fontWeight: 600, display: 'block', marginBottom: '4px' }}>
              Enable Secret (Optional — Cisco IOS)
            </label>
            <input
              type="password"
              className="input"
              placeholder="Leave blank for Huawei / modern switches"
              value={newCred.enable_secret}
              onChange={(e) => setNewCred({ ...newCred, enable_secret: e.target.value })}
            />
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.85rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={newCred.set_as_default}
              onChange={(e) => setNewCred({ ...newCred, set_as_default: e.target.checked })}
            />
            <span>Set as Default Fallback SSH Credential for all unassigned switches</span>
          </label>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', marginTop: '0.5rem' }}>
            <button type="button" className="btn btn-secondary" onClick={() => setCredModalOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={savingCred}>
              {savingCred ? 'Saving...' : 'Save Credential'}
            </button>
          </div>
        </form>
      </Modal>

      {/* ── Backups Drawer / Modal ─────────────────────────────────── */}
      <Modal
        isOpen={backupModal.isOpen}
        onClose={() => setBackupModal({ isOpen: false, device: null, backups: [], loading: false, selectedBackup: null })}
        title={`Configuration Backups — ${backupModal.device?.hostname || 'Switch'}`}
        maxWidth="750px"
      >
        {backupModal.loading ? (
          <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-dim)' }}>
            Loading archived backups...
          </div>
        ) : backupModal.backups.length === 0 ? (
          <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-dim)' }}>
            No configuration snapshots archived for this device.
          </div>
        ) : (
          <div>
            <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '1rem', overflowX: 'auto', paddingBottom: '0.5rem' }}>
              {backupModal.backups.map((b) => (
                <button
                  key={b.id}
                  className={`btn btn-sm ${backupModal.selectedBackup?.id === b.id ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => setBackupModal((prev) => ({ ...prev, selectedBackup: b }))}
                >
                  <FileCode size={13} />
                  <span>{new Date(b.created_at).toLocaleString()} ({b.backup_type})</span>
                </button>
              ))}
            </div>

            {backupModal.selectedBackup && (
              <pre
                style={{
                  background: '#04070d',
                  padding: '1rem',
                  borderRadius: 'var(--radius-md)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '0.8rem',
                  color: '#38bdf8',
                  maxHeight: '380px',
                  overflowY: 'auto',
                  border: '1px solid var(--border-subtle)',
                  lineHeight: 1.4,
                }}
              >
                {backupModal.selectedBackup.config_text}
              </pre>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
};
