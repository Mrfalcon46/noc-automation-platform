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
  Copy,
  Check,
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

const generateRandomUsername = (name) => {
  const cleanName = (name || '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const randSuffix = Math.floor(100 + Math.random() * 900);
  return (cleanName ? `${cleanName}${randSuffix}` : `eng${randSuffix}`) + '@noc.local';
};

export const EngineersPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';

  const [engineers, setEngineers] = useState([]);
  const [usersList, setUsersList] = useState([]);
  const [loading, setLoading] = useState(true);

  // Add Engineer & User State
  const [createModal, setCreateModal] = useState(false);
  const [newEngineer, setNewEngineer] = useState({
    name: '',
    email: '',
    phone: '',
    tier: 1,
    role: 'engineer',
    password: '',
  });
  const [showNewPassword, setShowNewPassword] = useState(true);
  const [createdCredentials, setCreatedCredentials] = useState(null);
  const [copied, setCopied] = useState(false);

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

  const handleOpenCreateModal = () => {
    const defaultPw = generateRandomPassword();
    setNewEngineer({
      name: '',
      email: '',
      phone: '',
      tier: 1,
      role: 'engineer',
      password: defaultPw,
    });
    setShowNewPassword(true);
    setCreateModal(true);
  };

  const handleAutoGenerateCredentials = () => {
    const autoUser = generateRandomUsername(newEngineer.name);
    const autoPw = generateRandomPassword();
    setNewEngineer({
      ...newEngineer,
      email: autoUser,
      password: autoPw,
    });
  };

  const handleCreateEngineer = async () => {
    if (!newEngineer.name || !newEngineer.email) {
      alert('Please fill in Name and Email (Username)');
      return;
    }

    try {
      const res = await engineersApi.create({
        ...newEngineer,
        email: newEngineer.email.trim(),
        password: newEngineer.password || generateRandomPassword(),
      });

      const responseData = res.data;
      setCreateModal(false);
      fetchData();

      // Show confirmation dialog with generated credentials
      setCreatedCredentials({
        name: responseData.name,
        email: responseData.email,
        password: responseData.generated_password || newEngineer.password,
        role: responseData.role || newEngineer.role,
      });
      setCopied(false);
    } catch (err) {
      alert('Failed creating user: ' + (err.response?.data?.detail || err.message));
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
      role: matchedUser?.role || 'engineer',
    });
    setNewPassword(generateRandomPassword());
    setConfirmPassword('');
    setPasswordStatus(null);
    setShowPassword(true);
    setPasswordModal(true);
  };

  const handleSavePassword = async (e) => {
    e.preventDefault();
    if (newPassword.length < 8) {
      setPasswordStatus({ success: false, message: 'Password must be at least 8 characters long.' });
      return;
    }
    if (confirmPassword && newPassword !== confirmPassword) {
      setPasswordStatus({ success: false, message: 'Passwords do not match.' });
      return;
    }

    setSavingPassword(true);
    setPasswordStatus(null);
    try {
      // Calls setPassword which auto-provisions the user account if missing
      await authApi.setPassword(targetAccount.email, newPassword, targetAccount.role || 'engineer');
      setPasswordStatus({ success: true, message: `Password for ${targetAccount.email} updated successfully!` });
      setTimeout(() => {
        setPasswordModal(false);
        fetchData();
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

  const handleCopyCredentials = (creds) => {
    const text = `NOC Portal Credentials:\nURL: ${window.location.origin}\nUsername: ${creds.email}\nPassword: ${creds.password}\nRole: ${creds.role}`;
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 3000);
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
          <button className="btn btn-primary" onClick={handleOpenCreateModal}>
            <UserPlus size={16} />
            <span>Add Engineer / User</span>
          </button>
        </div>
      </div>

      {/* ── Engineers Grid ─────────────────────────────────────────── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: '1.25rem' }}>
        {engineers.map((eng) => {
          const matchedUser = usersList.find((u) => u.email.toLowerCase() === eng.email.toLowerCase());
          const displayRole = matchedUser ? matchedUser.role : 'engineer';

          return (
            <div key={eng.id} className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1rem', position: 'relative' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div>
                  <h3 style={{ fontSize: '1.1rem', color: '#ffffff' }}>{eng.name}</h3>
                  <div style={{ display: 'flex', gap: '6px', marginTop: '4px', flexWrap: 'wrap' }}>
                    <span className="badge badge-info">Tier {eng.tier}</span>
                    <span className="badge badge-ok" style={{ textTransform: 'capitalize' }}>
                      Role: {displayRole}
                    </span>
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

              {/* Contact Info & Details */}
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

              {/* Login Credentials Box */}
              <div
                style={{
                  background: 'var(--bg-input)',
                  padding: '0.75rem',
                  borderRadius: '6px',
                  border: '1px solid rgba(255,255,255,0.06)',
                  fontSize: '0.8rem',
                  marginTop: 'auto',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                  <span style={{ color: '#d1d5db', fontWeight: '600', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <UserCheck size={14} color="#10b981" /> System Login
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
                  Server Role: <strong style={{ color: '#60a5fa', textTransform: 'capitalize' }}>{displayRole}</strong>
                </div>
              </div>
            </div>
          );
        })}

        {engineers.length === 0 && !loading && (
          <div className="card" style={{ gridColumn: '1 / -1', textAlign: 'center', padding: '3rem', color: '#9ca3af' }}>
            <Users size={32} style={{ margin: '0 auto 12px', opacity: 0.5 }} />
            <p>No engineers found on roster. Click "Add Engineer / User" to onboard your team.</p>
          </div>
        )}
      </div>

      {/* ── Add Engineer / User Modal ───────────────────────────────── */}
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
          <div className="card" style={{ width: '480px', maxWidth: '92vw' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
              <h3 style={{ margin: 0 }}>Add Engineer & User Account</h3>
              <button
                className="btn btn-secondary"
                style={{ fontSize: '0.75rem', padding: '0.35rem 0.65rem' }}
                onClick={handleAutoGenerateCredentials}
              >
                <Sparkles size={14} color="#60a5fa" /> Auto-Generate
              </button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Full Name *</label>
                <input
                  className="input"
                  placeholder="e.g. Gopi Network"
                  value={newEngineer.name}
                  onChange={(e) => setNewEngineer({ ...newEngineer, name: e.target.value })}
                />
              </div>

              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Username / Email *</label>
                <input
                  className="input"
                  placeholder="e.g. gopi@noc.local"
                  value={newEngineer.email}
                  onChange={(e) => setNewEngineer({ ...newEngineer, email: e.target.value })}
                />
              </div>

              <div>
                <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>Server Role *</label>
                <select
                  className="select"
                  value={newEngineer.role}
                  onChange={(e) => setNewEngineer({ ...newEngineer, role: e.target.value })}
                >
                  <option value="engineer">Engineer (Tickets, Switch Config Push, Alert Ack)</option>
                  <option value="admin">Administrator (Full Access & User Management)</option>
                  <option value="viewer">Viewer (Read-Only Telemetry Dashboard)</option>
                </select>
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

              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                  <label style={{ fontSize: '0.8rem', color: '#9ca3af' }}>Login Password *</label>
                  <button
                    type="button"
                    style={{ background: 'none', border: 'none', color: '#60a5fa', cursor: 'pointer', fontSize: '0.75rem', padding: 0 }}
                    onClick={() => setNewEngineer({ ...newEngineer, password: generateRandomPassword() })}
                  >
                    🎲 Regenerate Random
                  </button>
                </div>
                <div style={{ position: 'relative' }}>
                  <input
                    type={showNewPassword ? 'text' : 'password'}
                    className="input"
                    value={newEngineer.password}
                    onChange={(e) => setNewEngineer({ ...newEngineer, password: e.target.value })}
                    style={{ paddingRight: '2.5rem', fontFamily: 'var(--font-mono)' }}
                  />
                  <button
                    type="button"
                    onClick={() => setShowNewPassword(!showNewPassword)}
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
                    {showNewPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem' }}>
              <button className="btn btn-secondary" onClick={() => setCreateModal(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={handleCreateEngineer}>
                Save Engineer & User
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── Created Credentials Dialog ─────────────────────────────── */}
      {createdCredentials && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.8)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1100,
          }}
        >
          <div className="card" style={{ width: '440px', maxWidth: '92vw', textAlign: 'center', padding: '2rem' }}>
            <div style={{ display: 'inline-flex', padding: '12px', background: 'rgba(16, 185, 129, 0.15)', borderRadius: '50%', color: '#10b981', marginBottom: '1rem' }}>
              <CheckCircle size={32} />
            </div>
            <h3 style={{ fontSize: '1.25rem', marginBottom: '0.5rem' }}>User Account Provisioned!</h3>
            <p style={{ fontSize: '0.85rem', color: '#9ca3af', marginBottom: '1.5rem' }}>
              Share these credentials with <strong>{createdCredentials.name}</strong> to log into the NOC platform:
            </p>

            <div style={{ background: '#0b141a', padding: '1rem', borderRadius: '8px', textAlign: 'left', fontFamily: 'var(--font-mono)', fontSize: '0.85rem', lineHeight: 1.6, marginBottom: '1.5rem', border: '1px solid rgba(255,255,255,0.1)' }}>
              <div><span style={{ color: '#9ca3af' }}>Username: </span><strong style={{ color: '#60a5fa' }}>{createdCredentials.email}</strong></div>
              <div><span style={{ color: '#9ca3af' }}>Password: </span><strong style={{ color: '#34d399' }}>{createdCredentials.password}</strong></div>
              <div><span style={{ color: '#9ca3af' }}>Server Role: </span><strong style={{ color: '#fbbf24', textTransform: 'capitalize' }}>{createdCredentials.role}</strong></div>
            </div>

            <div style={{ display: 'flex', gap: '0.75rem', justifyContent: 'center' }}>
              <button
                className="btn btn-secondary"
                onClick={() => handleCopyCredentials(createdCredentials)}
              >
                {copied ? <Check size={16} color="#10b981" /> : <Copy size={16} />}
                <span>{copied ? 'Copied to Clipboard!' : 'Copy Credentials'}</span>
              </button>
              <button className="btn btn-primary" onClick={() => setCreatedCredentials(null)}>
                Done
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
          <div className="card" style={{ width: '440px', maxWidth: '92vw' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '1rem' }}>
              <div style={{ padding: '8px', background: 'rgba(59, 130, 246, 0.15)', borderRadius: '8px', color: '#3b82f6' }}>
                <Key size={20} />
              </div>
              <div>
                <h3 style={{ fontSize: '1.1rem', margin: 0 }}>Set / Change User Password</h3>
                <p style={{ fontSize: '0.75rem', color: '#9ca3af', margin: 0 }}>
                  Account: <strong>{targetAccount.email}</strong>
                </p>
              </div>
            </div>

            <form onSubmit={handleSavePassword} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                  <label style={{ fontSize: '0.8rem', color: '#9ca3af' }}>
                    New Password (min. 8 chars, 1 digit, 1 letter)
                  </label>
                  <button
                    type="button"
                    style={{ background: 'none', border: 'none', color: '#60a5fa', cursor: 'pointer', fontSize: '0.75rem', padding: 0 }}
                    onClick={() => {
                      const rand = generateRandomPassword();
                      setNewPassword(rand);
                      setConfirmPassword(rand);
                    }}
                  >
                    🎲 Generate
                  </button>
                </div>
                <div style={{ position: 'relative' }}>
                  <input
                    type={showPassword ? 'text' : 'password'}
                    className="input"
                    placeholder="Enter new password..."
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                    style={{ paddingRight: '2.5rem', fontFamily: 'var(--font-mono)' }}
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
                  style={{ fontFamily: 'var(--font-mono)' }}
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
                  {savingPassword ? 'Updating...' : 'Set Password'}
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
              Are you sure you want to remove <strong>{deleteTarget.name}</strong> ({deleteTarget.email}) from the roster?
              Their system login access will also be revoked.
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
