import React, { useEffect, useState } from 'react';
import { engineersApi, authApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  Users,
  UserPlus,
  Phone,
  Mail,
  Award,
  RefreshCw,
  Trash2,
  Key,
  ShieldAlert,
  CheckCircle,
  Eye,
  EyeOff,
  UserCheck,
  Shield,
} from 'lucide-react';

export const EngineersPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';

  const [engineers, setEngineers] = useState([]);
  const [usersList, setUsersList] = useState([]);
  const [loading, setLoading] = useState(true);
  const [createModal, setCreateModal] = useState(false);
  const [newEngineer, setNewEngineer] = useState({ name: '', email: '', phone: '', tier: 1 });

  // Password Reset Modal State
  const [passwordModal, setPasswordModal] = useState(false);
  const [targetAccount, setTargetAccount] = useState(null);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [passwordStatus, setPasswordStatus] = useState(null);
  const [savingPassword, setSavingPassword] = useState(false);

  // Delete Confirmation Modal
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const fetchData = async () => {
    setLoading(true);
    try {
      const [engRes, usersRes] = await Promise.all([
        engineersApi.list(),
        authApi.listUsers().catch(() => ({ data: [] })),
      ]);
      setEngineers(Array.isArray(engRes.data) ? engRes.data : (engRes.data?.items || []));
      setUsersList(Array.isArray(usersRes.data) ? usersRes.data : []);
    } catch (err) {
      console.error('Failed loading roster data', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      fetchData();
    }
  }, [isAdmin]);

  const handleToggleOnCall = async (eng) => {
    try {
      await engineersApi.toggleOnCall(eng.id, !eng.is_on_call);
      fetchData();
    } catch (err) {
      alert('Failed updating on-call status: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleCreateEngineer = async () => {
    try {
      await engineersApi.create(newEngineer);
      setCreateModal(false);
      setNewEngineer({ name: '', email: '', phone: '', tier: 1 });
      fetchData();
    } catch (err) {
      alert('Failed creating engineer: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleDeleteEngineer = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await engineersApi.delete(deleteTarget.id);
      setDeleteTarget(null);
      fetchData();
    } catch (err) {
      alert('Failed to remove engineer: ' + (err.response?.data?.detail || err.message));
    } finally {
      setDeleting(false);
    }
  };

  const handleOpenPasswordModal = (eng, matchedUser) => {
    setTargetAccount({
      engineer: eng,
      user: matchedUser,
      email: eng.email,
    });
    setNewPassword('');
    setConfirmPassword('');
    setPasswordStatus(null);
    setPasswordModal(true);
  };

  const handleSavePassword = async (e) => {
    e.preventDefault();
    if (newPassword.length < 8) {
      setPasswordStatus({ success: false, message: 'Password must be at least 8 characters long.' });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordStatus({ success: false, message: 'Passwords do not match.' });
      return;
    }

    if (!targetAccount?.user?.id) {
      setPasswordStatus({
        success: false,
        message: `No system login account found for ${targetAccount.email}. Please create one under Users.`,
      });
      return;
    }

    setSavingPassword(true);
    setPasswordStatus(null);
    try {
      await authApi.updatePassword(targetAccount.user.id, newPassword);
      setPasswordStatus({ success: true, message: `Password for ${targetAccount.email} updated successfully!` });
      setTimeout(() => {
        setPasswordModal(false);
      }, 1500);
    } catch (err) {
      setPasswordStatus({
        success: false,
        message: err.response?.data?.detail || err.message,
      });
    } finally {
      setSavingPassword(false);
    }
  };

  // ── Role Guard ──────────────────────────────────────────────────
  if (!isAdmin) {
    return (
      <div className="card" style={{ maxWidth: '600px', margin: '4rem auto', textAlign: 'center', padding: '3rem 2rem' }}>
        <div style={{ display: 'inline-flex', padding: '16px', background: 'rgba(239, 68, 68, 0.15)', borderRadius: '50%', color: '#ef4444', marginBottom: '1.5rem' }}>
          <ShieldAlert size={36} />
        </div>
        <h2 style={{ fontSize: '1.5rem', marginBottom: '0.75rem' }}>Administrator Access Required</h2>
        <p style={{ color: '#9ca3af', marginBottom: '2rem', fontSize: '0.9rem' }}>
          The Engineer Roster, user credentials, and password management are restricted to system administrators.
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
          <h1 className="page-title">Engineer Roster & User Access</h1>
          <p className="page-subtitle">Manage escalation tiers, WhatsApp alert phones, login credentials, and user passwords</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <button className="btn btn-secondary" onClick={fetchData} disabled={loading}>
            <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
            <span>Refresh</span>
          </button>
          <button className="btn btn-primary" onClick={() => setCreateModal(true)}>
            <UserPlus size={16} />
            <span>Add Engineer</span>
          </button>
        </div>
      </div>

      {/* ── Engineers Grid ─────────────────────────────────────────── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: '1.25rem' }}>
        {engineers.map((eng) => {
          const matchedUser = usersList.find((u) => u.email.toLowerCase() === eng.email.toLowerCase());

          return (
            <div key={eng.id} className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1rem', position: 'relative' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <h3 style={{ fontSize: '1.1rem', color: '#ffffff' }}>{eng.name}</h3>
                  <div style={{ display: 'flex', gap: '6px', marginTop: '4px', flexWrap: 'wrap' }}>
                    <span className="badge badge-info">Tier {eng.tier}</span>
                    {eng.is_on_call && <span className="badge badge-ok">On-Call Primary</span>}
                    {matchedUser ? (
                      <span className="badge badge-ok" style={{ textTransform: 'capitalize' }}>
                        Role: {matchedUser.role}
                      </span>
                    ) : (
                      <span className="badge badge-warn">No Web Login</span>
                    )}
                  </div>
                </div>

                <div style={{ display: 'flex', gap: '6px' }}>
                  {/* Remove Button */}
                  <button
                    className="btn btn-secondary"
                    style={{ padding: '0.35rem 0.5rem', color: '#f87171' }}
                    title="Remove Engineer from Roster"
                    onClick={() => setDeleteTarget(eng)}
                  >
                    <Trash2 size={15} />
                  </button>
                  {/* Change Password Button */}
                  <button
                    className="btn btn-secondary"
                    style={{ padding: '0.35rem 0.5rem', color: '#60a5fa' }}
                    title="Set or Change User Password"
                    onClick={() => handleOpenPasswordModal(eng, matchedUser)}
                  >
                    <Key size={15} />
                  </button>
                </div>
              </div>

              {/* Contact Info & Credentials */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', fontSize: '0.85rem', color: '#9ca3af' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Phone size={14} color="#3b82f6" />
                  <span style={{ fontFamily: 'var(--font-mono)' }}>{eng.phone || 'No phone set'}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Mail size={14} color="#3b82f6" />
                  <span>{eng.email}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Award size={14} color="#3b82f6" />
                  <span>Max Capacity: {eng.max_active_tickets || 5} Active Tickets</span>
                </div>
              </div>

              {/* Login Account Box */}
              <div
                style={{
                  background: 'var(--bg-input)',
                  padding: '0.75rem',
                  borderRadius: '6px',
                  border: '1px solid rgba(255,255,255,0.06)',
                  fontSize: '0.8rem',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                  <span style={{ color: '#d1d5db', fontWeight: '600', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <UserCheck size={14} color="#10b981" /> Login Account
                  </span>
                  <button
                    style={{
                      background: 'none',
                      border: 'none',
                      color: '#3b82f6',
                      cursor: 'pointer',
                      fontSize: '0.75rem',
                      padding: 0,
                      textDecoration: 'underline',
                    }}
                    onClick={() => handleOpenPasswordModal(eng, matchedUser)}
                  >
                    Change Password
                  </button>
                </div>
                <div style={{ color: '#9ca3af', fontFamily: 'var(--font-mono)', fontSize: '0.75rem' }}>
                  Username: <strong style={{ color: '#e5e7eb' }}>{eng.email}</strong>
                </div>
                <div style={{ color: '#9ca3af', fontSize: '0.75rem', marginTop: '2px' }}>
                  Account Status: {matchedUser ? (matchedUser.is_active ? '🟢 Active' : '🔴 Disabled') : '⚪ Pending Signup'}
                </div>
              </div>

              {/* On-Call Toggle Action */}
              <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 'auto', paddingTop: '0.5rem' }}>
                <button
                  className={`btn ${eng.is_on_call ? 'btn-success' : 'btn-secondary'}`}
                  style={{ width: '100%', justifyContent: 'center', fontSize: '0.8rem' }}
                  onClick={() => handleToggleOnCall(eng)}
                >
                  {eng.is_on_call ? '✓ Primary On-Call Active' : 'Set as On-Call Primary'}
                </button>
              </div>
            </div>
          );
        })}

        {engineers.length === 0 && !loading && (
          <div className="card" style={{ gridColumn: '1 / -1', textAlign: 'center', padding: '3rem', color: '#9ca3af' }}>
            <Users size={32} style={{ margin: '0 auto 12px', opacity: 0.5 }} />
            <p>No engineers found on roster. Click "Add Engineer" to onboard your team.</p>
          </div>
        )}
      </div>

      {/* ── Add Engineer Modal ─────────────────────────────────────── */}
      {createModal && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.7)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div className="card" style={{ width: '440px', maxWidth: '90vw' }}>
            <h3 style={{ marginBottom: '1.25rem' }}>Add Engineer to Roster</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Full Name</label>
                <input
                  className="input"
                  placeholder="e.g. Alice Cisco"
                  value={newEngineer.name}
                  onChange={(e) => setNewEngineer({ ...newEngineer, name: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Email (Login Username)</label>
                <input
                  className="input"
                  placeholder="alice@noc.local"
                  value={newEngineer.email}
                  onChange={(e) => setNewEngineer({ ...newEngineer, email: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Phone Number (WhatsApp with Country Code)</label>
                <input
                  className="input"
                  placeholder="+15551234567"
                  value={newEngineer.phone}
                  onChange={(e) => setNewEngineer({ ...newEngineer, phone: e.target.value })}
                />
              </div>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Escalation Tier (1-3)</label>
                <select
                  className="select"
                  value={newEngineer.tier}
                  onChange={(e) => setNewEngineer({ ...newEngineer, tier: Number(e.target.value) })}
                >
                  <option value={1}>Tier 1 (Triage & Monitoring)</option>
                  <option value={2}>Tier 2 (Core & Switching Specialist)</option>
                  <option value={3}>Tier 3 (Principal / Architecture)</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
              <button className="btn btn-secondary" onClick={() => setCreateModal(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={handleCreateEngineer}>
                Save Engineer
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── Change Password Modal ──────────────────────────────────── */}
      {passwordModal && targetAccount && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.75)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div className="card" style={{ width: '420px', maxWidth: '92vw' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '1rem' }}>
              <div style={{ padding: '8px', background: 'rgba(59, 130, 246, 0.15)', borderRadius: '8px', color: '#3b82f6' }}>
                <Key size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem', margin: 0 }}>Change User Password</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af', margin: 0 }}>
                  Account: <strong>{targetAccount.email}</strong>
                </p>
              </div>
            </div>

            <form onSubmit={handleSavePassword} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                  New Password (min. 8 characters, 1 digit, 1 letter)
                </label>
                <div style={{ position: 'relative' }}>
                  <input
                    type={showPassword ? 'text' : 'password'}
                    className="input"
                    placeholder="Enter new strong password..."
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                    style={{ paddingRight: '2.5rem' }}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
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
                    {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
              </div>

              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                  Confirm Password
                </label>
                <input
                  type={showPassword ? 'text' : 'password'}
                  className="input"
                  placeholder="Repeat new password..."
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  required
                />
              </div>

              {passwordStatus && (
                <div
                  style={{
                    padding: '0.75rem',
                    borderRadius: '6px',
                    fontSize: '0.8rem',
                    background: passwordStatus.success ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)',
                    border: `1px solid ${passwordStatus.success ? '#10b981' : '#ef4444'}`,
                    color: passwordStatus.success ? '#34d399' : '#f87171',
                  }}
                >
                  {passwordStatus.message}
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem', marginTop: '0.5rem' }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setPasswordModal(false)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={savingPassword}
                >
                  {savingPassword ? 'Updating...' : 'Update Password'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ── Remove Engineer Confirmation Modal ─────────────────────── */}
      {deleteTarget && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.75)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
          }}
        >
          <div className="card" style={{ width: '420px', maxWidth: '90vw' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '1rem', color: '#f87171' }}>
              <Trash2 size={24} />
              <h3 style={{ margin: 0 }}>Remove from Roster?</h3>
            </div>
            <p style={{ fontSize: '0.9rem', color: '#d1d5db', marginBottom: '1.5rem', lineHeight: '1.5' }}>
              Are you sure you want to remove <strong>{deleteTarget.name}</strong> ({deleteTarget.email}) from the on-call roster?
              They will no longer receive automated alert dispatches.
            </p>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
              <button
                className="btn btn-secondary"
                onClick={() => setDeleteTarget(null)}
                disabled={deleting}
              >
                Cancel
              </button>
              <button
                className="btn btn-primary"
                style={{ background: '#ef4444', borderColor: '#ef4444' }}
                onClick={handleDeleteEngineer}
                disabled={deleting}
              >
                {deleting ? 'Removing...' : 'Confirm Removal'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
