import React, { useEffect, useState } from 'react';
import { engineersApi, authApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { Modal } from '../components/Modal';
import { CustomSelect } from '../components/CustomSelect';
import { useToast } from '../context/ToastContext';
import {
  Users,
  UserPlus,
  Phone,
  Mail,
  RefreshCw,
  Trash2,
  Key,
  Shield,
  MessageSquare,
  Copy,
  Check,
  UserCheck,
  Radio,
  Eye,
  EyeOff,
  Sparkles,
} from 'lucide-react';

const generateRandomPassword = () => {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%';
  let pw = 'Noc!';
  for (let i = 0; i < 8; i++) {
    pw += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return pw;
};

export const EngineersPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [engineers, setEngineers] = useState([]);
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  // Provisioning Modal State
  const [createModal, setCreateModal] = useState(false);
  const [newEngineer, setNewEngineer] = useState({
    name: '',
    email: '',
    phone: '',
    tier: 1,
    role: 'engineer',
    password: '',
  });
  const [createdCredentials, setCreatedCredentials] = useState(null);
  const [copied, setCopied] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // Password Reset Modal State
  const [passwordModal, setPasswordModal] = useState(false);
  const [targetAccount, setTargetAccount] = useState(null);
  const [newPassword, setNewPassword] = useState('');

  // Delete Confirmation Modal
  const [deleteTarget, setDeleteTarget] = useState(null);

  const fetchData = async (showToast = false) => {
    setLoading(true);
    try {
      const res = await engineersApi.list();
      const list = Array.isArray(res.data) ? res.data : res.data?.items || [];
      setEngineers(list);
      if (showToast) {
        toast.success(`Loaded ${list.length} engineers`);
      }
    } catch (err) {
      console.error('Failed loading roster data', err);
      toast.error('Failed to load engineer roster');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData(false);
  }, []);

  const handleToggleOnCall = async (eng) => {
    try {
      await engineersApi.update(eng.id, { is_on_call: !eng.is_on_call });
      toast.success(`${eng.name} is now ${!eng.is_on_call ? 'ON CALL' : 'off-call'}`);
      fetchData(false);
    } catch (err) {
      toast.error('Failed toggling on-call status: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleCreateEngineer = async () => {
    if (!newEngineer.name.trim() || !newEngineer.email.trim()) {
      toast.error('Name and Email are required');
      return;
    }
    setSubmitting(true);
    try {
      const payload = {
        name: newEngineer.name,
        email: newEngineer.email,
        phone: newEngineer.phone || null,
        tier: parseInt(newEngineer.tier, 10),
      };
      await engineersApi.create(payload);

      // Also provision user account if password provided
      if (newEngineer.password) {
        try {
          await authApi.register({
            email: newEngineer.email,
            password: newEngineer.password,
            full_name: newEngineer.name,
            role: newEngineer.role,
          });
        } catch (authErr) {
          console.debug('User creation note:', authErr);
        }
      }

      setCreatedCredentials({
        email: newEngineer.email,
        password: newEngineer.password || 'N/A',
        role: newEngineer.role,
      });
      toast.success(`Engineer ${newEngineer.name} provisioned`);
      fetchData(false);
    } catch (err) {
      toast.error('Failed provisioning: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSubmitting(false);
    }
  };

  const handleResetPassword = async () => {
    if (!newPassword || newPassword.length < 8) {
      toast.error('Password must be at least 8 characters');
      return;
    }
    setSubmitting(true);
    try {
      await authApi.setPassword(targetAccount.email, newPassword, targetAccount.role || 'engineer');
      toast.success(`Password reset for ${targetAccount.email}`);
      setPasswordModal(false);
      setNewPassword('');
    } catch (err) {
      const detail = err.response?.data?.detail;
      const msg = Array.isArray(detail)
        ? detail.map((d) => d.msg || JSON.stringify(d)).join(', ')
        : detail || err.message;
      toast.error('Password reset failed: ' + msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setSubmitting(true);
    try {
      await engineersApi.delete(deleteTarget.id);
      toast.success(`Engineer ${deleteTarget.name} removed from roster`);
      setDeleteTarget(null);
      fetchData(false);
    } catch (err) {
      toast.error('Failed deleting engineer: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSubmitting(false);
    }
  };

  const tier1Count = engineers.filter((e) => e.tier === 1).length;
  const tier2Count = engineers.filter((e) => e.tier === 2).length;
  const tier3Count = engineers.filter((e) => e.tier === 3).length;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            <Users size={24} color="var(--primary)" />
            <span>Engineer Roster & On-Call Dispatch</span>
          </h1>
          <p className="page-subtitle">Tier-based SLA incident response team, contact routing, and operator credentials</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={() => fetchData(true)} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
          </button>
          {isAdmin && (
            <button
              className="btn btn-primary"
              onClick={() => {
                setNewEngineer({
                  name: '',
                  email: '',
                  phone: '',
                  tier: 1,
                  role: 'engineer',
                  password: generateRandomPassword(),
                });
                setCreatedCredentials(null);
                setCreateModal(true);
              }}
            >
              <UserPlus size={15} />
              <span>Provision Engineer</span>
            </button>
          )}
        </div>
      </div>

      {/* ── Tier Overview Bento Cards ──────────────────────────────── */}
      <div className="bento-grid" style={{ marginBottom: '1.5rem' }}>
        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Tier 1 — Frontline</span>
            <Users size={18} color="var(--accent-cyan)" />
          </div>
          <div className="stat-value">{tier1Count}</div>
          <div className="stat-footer">
            <span>First-response triage & initial diagnostics</span>
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Tier 2 — Systems & SLA</span>
            <Shield size={18} color="var(--primary)" />
          </div>
          <div className="stat-value">{tier2Count}</div>
          <div className="stat-footer">
            <span>Automated P1/P2 SLA escalation target</span>
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-card-top">
            <span className="stat-label">Tier 3 — Architects</span>
            <Sparkles size={18} color="var(--accent-purple)" />
          </div>
          <div className="stat-value">{tier3Count}</div>
          <div className="stat-footer">
            <span>Core network & switch infrastructure lead</span>
          </div>
        </div>
      </div>

      {/* ── Engineers Data Table ───────────────────────────────────── */}
      <div className="table-container">
        <table className="table">
          <thead>
            <tr>
              <th>Engineer Name</th>
              <th>Tier & Responsibility</th>
              <th>On-Call Status</th>
              <th>Contact Channels</th>
              <th>Active Tickets</th>
              <th style={{ textAlign: 'right' }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {engineers.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-dim)' }}>
                  {loading ? 'Loading team roster...' : 'No engineers currently registered in platform'}
                </td>
              </tr>
            ) : (
              engineers.map((eng) => (
                <tr key={eng.id}>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                      <div
                        style={{
                          width: '36px',
                          height: '36px',
                          borderRadius: '50%',
                          background: eng.is_on_call ? 'var(--status-ok-bg)' : 'var(--primary-light)',
                          border: `1.5px solid ${eng.is_on_call ? 'var(--status-ok-border)' : 'var(--border-card)'}`,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontWeight: 700,
                          fontSize: '0.9rem',
                          color: eng.is_on_call ? 'var(--status-ok)' : 'var(--primary)',
                        }}
                      >
                        {eng.name.charAt(0).toUpperCase()}
                      </div>
                      <div>
                        <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>{eng.name}</div>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{eng.email}</div>
                      </div>
                    </div>
                  </td>
                  <td>
                    <span className={`badge ${eng.tier === 3 ? 'badge-ok' : eng.tier === 2 ? 'badge-info' : 'badge-neutral'}`}>
                      Tier {eng.tier}
                    </span>
                  </td>
                  <td>
                    <button
                      className={`btn btn-sm ${eng.is_on_call ? 'btn-success' : 'btn-secondary'}`}
                      onClick={() => handleToggleOnCall(eng)}
                      title="Click to toggle on-call shift"
                    >
                      <Radio size={12} className={eng.is_on_call ? 'pulse-dot' : ''} />
                      <span>{eng.is_on_call ? 'ON CALL' : 'Standby'}</span>
                    </button>
                  </td>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                      {eng.phone && (
                        <a
                          href={`https://wa.me/${eng.phone.replace(/\D/g, '')}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn btn-success btn-sm btn-icon"
                          title={`WhatsApp: ${eng.phone}`}
                        >
                          <MessageSquare size={13} />
                        </a>
                      )}
                      {eng.email && (
                        <a
                          href={`mailto:${eng.email}`}
                          className="btn btn-secondary btn-sm btn-icon"
                          title={`Email: ${eng.email}`}
                        >
                          <Mail size={13} />
                        </a>
                      )}
                      <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{eng.phone || 'No phone'}</span>
                    </div>
                  </td>
                  <td>
                    <span className="code-pill">{eng.active_tickets_count || 0} active</span>
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    {isAdmin && (
                      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.4rem' }}>
                        <button
                          className="btn btn-secondary btn-sm btn-icon"
                          onClick={() => {
                            setTargetAccount(eng);
                            setNewPassword(generateRandomPassword());
                            setPasswordModal(true);
                          }}
                          title="Reset Password"
                        >
                          <Key size={13} />
                        </button>
                        <button
                          className="btn btn-danger btn-sm btn-icon"
                          onClick={() => setDeleteTarget(eng)}
                          title="Remove Engineer"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* ── Provisioning Modal ─────────────────────────────────────── */}
      <Modal
        isOpen={createModal}
        onClose={() => setCreateModal(false)}
        title="Provision Network Engineer & Operator"
        footer={
          createdCredentials ? (
            <button className="btn btn-primary" onClick={() => setCreateModal(false)}>
              Done
            </button>
          ) : (
            <>
              <button className="btn btn-secondary" onClick={() => setCreateModal(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={handleCreateEngineer} disabled={submitting}>
                {submitting ? 'Provisioning...' : 'Provision Account'}
              </button>
            </>
          )
        }
      >
        {createdCredentials ? (
          <div style={{ padding: '1rem', background: 'var(--bg-input)', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-card)' }}>
            <div style={{ fontWeight: 700, color: 'var(--status-ok)', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <Check size={18} />
              <span>Operator Account Successfully Provisioned</span>
            </div>
            <div style={{ fontSize: '0.85rem', color: 'var(--text-secondary)', marginBottom: '1rem' }}>
              Share these credentials securely with the operator:
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', fontFamily: 'var(--font-sans)', fontSize: '0.875rem', background: '#faf9f6', padding: '0.85rem', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-card)', color: 'var(--text-main)' }}>
              <div><strong>Email:</strong> {createdCredentials.email}</div>
              <div><strong>Password:</strong> <span style={{ color: 'var(--primary)', fontWeight: 600 }}>{createdCredentials.password}</span></div>
              <div><strong>Role:</strong> <span className="badge badge-info" style={{ marginLeft: '4px' }}>{createdCredentials.role}</span></div>
            </div>
          </div>
        ) : (
          <>
            <div className="form-group">
              <label className="form-label">Full Name *</label>
              <input
                type="text"
                className="form-input"
                placeholder="e.g. Alex Rivera"
                value={newEngineer.name}
                onChange={(e) => setNewEngineer((prev) => ({ ...prev, name: e.target.value }))}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Email Address *</label>
              <input
                type="email"
                className="form-input"
                placeholder="e.g. alex.rivera@noc.local"
                value={newEngineer.email}
                onChange={(e) => setNewEngineer((prev) => ({ ...prev, email: e.target.value }))}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Phone Number (E.164 with Country Code)</label>
              <input
                type="text"
                className="form-input"
                placeholder="e.g. +14155552671"
                value={newEngineer.phone}
                onChange={(e) => setNewEngineer((prev) => ({ ...prev, phone: e.target.value }))}
              />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
              <div className="form-group">
                <label className="form-label">SLA Tier</label>
                <CustomSelect
                  value={newEngineer.tier}
                  onChange={(e) => setNewEngineer((prev) => ({ ...prev, tier: Number(e.target.value) }))}
                  options={[
                    { value: 1, label: 'Tier 1 (Frontline Triage)' },
                    { value: 2, label: 'Tier 2 (SLA Escalation Target)' },
                    { value: 3, label: 'Tier 3 (Principal / Architect)' },
                  ]}
                />
              </div>

              <div className="form-group">
                <label className="form-label">Portal Access Role</label>
                <CustomSelect
                  value={newEngineer.role}
                  onChange={(e) => setNewEngineer((prev) => ({ ...prev, role: e.target.value }))}
                  options={[
                    { value: 'engineer', label: 'Engineer' },
                    { value: 'admin', label: 'Administrator' },
                    { value: 'viewer', label: 'Viewer' },
                  ]}
                />
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">Initial Generated Password</label>
              <input
                type="text"
                className="form-input"
                style={{ fontFamily: 'var(--font-mono)' }}
                value={newEngineer.password}
                onChange={(e) => setNewEngineer((prev) => ({ ...prev, password: e.target.value }))}
              />
            </div>
          </>
        )}
      </Modal>

      {/* ── Password Reset Modal ───────────────────────────────────── */}
      <Modal
        isOpen={passwordModal}
        onClose={() => setPasswordModal(false)}
        title={`Reset Password for ${targetAccount?.name || 'Engineer'}`}
        footer={
          <>
            <button className="btn btn-secondary" onClick={() => setPasswordModal(false)}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={handleResetPassword} disabled={submitting}>
              {submitting ? 'Saving...' : 'Set Password'}
            </button>
          </>
        }
      >
        <div className="form-group">
          <label className="form-label">New Password</label>
          <input
            type="text"
            className="form-input"
            style={{ fontFamily: 'var(--font-mono)' }}
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
          />
        </div>
      </Modal>

      {/* ── Delete Confirmation Modal ──────────────────────────────── */}
      <Modal
        isOpen={!!deleteTarget}
        onClose={() => setDeleteTarget(null)}
        title="Confirm Removal from Roster"
        footer={
          <>
            <button className="btn btn-secondary" onClick={() => setDeleteTarget(null)}>
              Cancel
            </button>
            <button className="btn btn-danger" onClick={handleDelete} disabled={submitting}>
              {submitting ? 'Removing...' : 'Confirm Remove'}
            </button>
          </>
        }
      >
        <div style={{ color: 'var(--text-secondary)', fontSize: '0.9rem' }}>
          Are you sure you want to remove <strong>{deleteTarget?.name}</strong> from the NOC roster?
          Any open tickets currently assigned will be marked unassigned.
        </div>
      </Modal>
    </div>
  );
};
