import React, { useEffect, useState } from 'react';
import { ticketsApi, engineersApi } from '../api/client';
import { AlertBadge } from '../components/AlertBadge';
import { Modal } from '../components/Modal';
import { useToast } from '../context/ToastContext';
import {
  FileText,
  MessageSquare,
  UserCheck,
  RefreshCw,
  Send,
  Kanban,
  List,
  Clock,
  CheckCircle2,
  AlertTriangle,
  Plus,
  ArrowRight,
  ShieldAlert,
  Server,
  X,
} from 'lucide-react';

export const TicketsPage = () => {
  const [tickets, setTickets] = useState([]);
  const [engineers, setEngineers] = useState([]);
  const [viewMode, setViewMode] = useState('list'); // 'list' as default or 'kanban'
  const [selectedTicket, setSelectedTicket] = useState(null);
  const [newComment, setNewComment] = useState('');
  const [createModal, setCreateModal] = useState({ isOpen: false, title: '', description: '', priority: 'P1', engineer_id: '' });
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const toast = useToast();

  const fetchData = async (showToast = false) => {
    setLoading(true);
    try {
      const [tRes, eRes] = await Promise.all([
        ticketsApi.list(),
        engineersApi.list(),
      ]);
      const list = Array.isArray(tRes.data) ? tRes.data : tRes.data?.items || [];
      setTickets(list);
      setEngineers(Array.isArray(eRes.data) ? eRes.data : eRes.data?.items || []);

      if (selectedTicket) {
        const refreshed = await ticketsApi.get(selectedTicket.id);
        setSelectedTicket(refreshed.data);
      }

      if (showToast) {
        toast.success(`Loaded ${list.length} tickets`);
      }
    } catch (err) {
      console.error('Failed fetching tickets', err);
      toast.error('Failed to load tickets');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData(false);
  }, []);

  const handleStatusChange = async (ticketId, newStatus) => {
    try {
      const res = await ticketsApi.update(ticketId, { status: newStatus });
      toast.success(`Ticket status updated to ${newStatus.toUpperCase()}`);
      if (selectedTicket && selectedTicket.id === ticketId) {
        setSelectedTicket(res.data);
      }
      fetchData(false);
    } catch (err) {
      toast.error('Failed updating ticket status: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleAssignEngineer = async (ticketId, engineerId) => {
    try {
      const res = await ticketsApi.assign(ticketId, engineerId ? parseInt(engineerId, 10) : null);
      toast.success(engineerId ? 'Engineer assigned successfully' : 'Ticket unassigned');
      if (selectedTicket && selectedTicket.id === ticketId) {
        setSelectedTicket(res.data);
      }
      fetchData(false);
    } catch (err) {
      toast.error('Assignment failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleAddComment = async () => {
    if (!newComment.trim() || !selectedTicket) return;
    setSubmitting(true);
    try {
      await ticketsApi.addComment(selectedTicket.id, newComment, false);
      setNewComment('');
      const refreshed = await ticketsApi.get(selectedTicket.id);
      setSelectedTicket(refreshed.data);
      toast.success('Comment logged');
    } catch (err) {
      toast.error('Failed to post comment');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCreateTicket = async () => {
    if (!createModal.title.trim()) {
      toast.error('Ticket title is required');
      return;
    }
    setSubmitting(true);
    try {
      const payload = {
        title: createModal.title,
        description: createModal.description || 'Manual incident dispatch',
        priority: createModal.priority,
        engineer_id: createModal.engineer_id ? parseInt(createModal.engineer_id, 10) : null,
      };
      const res = await ticketsApi.create(payload);
      toast.success(`Created incident ${res.data.ticket_number}`);
      setCreateModal({ isOpen: false, title: '', description: '', priority: 'P1', engineer_id: '' });
      fetchData(false);
    } catch (err) {
      toast.error('Failed creating ticket: ' + (err.response?.data?.detail || err.message));
    } finally {
      setSubmitting(false);
    }
  };

  const COLUMNS = [
    { id: 'open', title: 'Open & Unassigned', color: 'var(--status-critical)' },
    { id: 'assigned', title: 'Assigned', color: 'var(--status-warning)' },
    { id: 'in_progress', title: 'In Progress', color: 'var(--primary)' },
    { id: 'resolved', title: 'Resolved', color: 'var(--status-ok)' },
  ];

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            <FileText size={24} color="var(--primary)" />
            <span>Incident Response & SLA Queue</span>
          </h1>
          <p className="page-subtitle">SLA-monitored incident triage with automated tier escalation</p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem' }}>
          <div style={{ display: 'flex', background: 'var(--bg-input)', borderRadius: 'var(--radius-md)', padding: '0.2rem', border: '1px solid var(--border-card)' }}>
            <button
              className={`btn btn-sm ${viewMode === 'kanban' ? 'btn-primary' : ''}`}
              style={{ background: viewMode === 'kanban' ? 'var(--primary)' : 'transparent', border: 'none' }}
              onClick={() => setViewMode('kanban')}
            >
              <Kanban size={14} />
              <span>Kanban</span>
            </button>
            <button
              className={`btn btn-sm ${viewMode === 'list' ? 'btn-primary' : ''}`}
              style={{ background: viewMode === 'list' ? 'var(--primary)' : 'transparent', border: 'none' }}
              onClick={() => setViewMode('list')}
            >
              <List size={14} />
              <span>List</span>
            </button>
          </div>

          <button className="btn btn-secondary" onClick={() => fetchData(true)} disabled={loading}>
            <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
            <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
          </button>

          <button
            className="btn btn-primary"
            onClick={() => setCreateModal({ isOpen: true, title: '', description: '', priority: 'P1', engineer_id: '' })}
          >
            <Plus size={15} />
            <span>New Incident</span>
          </button>
        </div>
      </div>

      {/* ── Main View Area (Kanban or Table) ────────────────────────── */}
      {viewMode === 'kanban' ? (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '1.25rem', alignItems: 'start' }}>
          {COLUMNS.map((col) => {
            const colTickets = tickets.filter((t) => t.status === col.id);
            return (
              <div
                key={col.id}
                className="card"
                style={{
                  padding: '1rem',
                  minHeight: '600px',
                  background: 'rgba(15, 23, 38, 0.45)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.75rem',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingBottom: '0.5rem', borderBottom: '1px solid var(--border-subtle)' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 700, fontSize: '0.9rem', color: 'var(--text-main)' }}>
                    <span style={{ width: '8px', height: '8px', borderRadius: '50%', background: col.color }} />
                    <span>{col.title}</span>
                  </div>
                  <span className="sidebar-counter neutral">{colTickets.length}</span>
                </div>

                {colTickets.length === 0 ? (
                  <div style={{ padding: '2rem 1rem', textAlign: 'center', color: 'var(--text-dim)', fontSize: '0.8rem' }}>
                    No tickets
                  </div>
                ) : (
                  colTickets.map((ticket) => {
                    const assignedEng = ticket.assignments?.[0]?.engineer?.name ||
                      engineers.find((e) => e.id === ticket.assignments?.[0]?.engineer_id)?.name;
                    return (
                      <div
                        key={ticket.id}
                        onClick={() => setSelectedTicket(ticket)}
                        style={{
                          padding: '1rem',
                          borderRadius: 'var(--radius-md)',
                          background: 'var(--bg-input)',
                          border: '1px solid var(--border-card)',
                          cursor: 'pointer',
                          transition: 'all 0.15s ease',
                        }}
                        onMouseEnter={(e) => (e.currentTarget.style.borderColor = 'var(--border-focus)')}
                        onMouseLeave={(e) => (e.currentTarget.style.borderColor = 'var(--border-card)')}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                          <span className="code-pill">{ticket.ticket_number}</span>
                          <AlertBadge severity={ticket.priority === 'P1' ? 'critical' : ticket.priority === 'P2' ? 'warning' : 'info'} />
                        </div>

                        <div style={{ fontWeight: 600, fontSize: '0.88rem', color: 'var(--text-main)', marginBottom: '0.5rem' }}>
                          {ticket.title}
                        </div>

                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '0.75rem', color: 'var(--text-dim)' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                            <Clock size={12} />
                            <span>{ticket.created_at ? new Date(ticket.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : 'Recent'}</span>
                          </div>
                          {assignedEng && ticket.status !== 'open' ? (
                            <span style={{ color: 'var(--text-secondary)', fontWeight: 600 }}>👤 {assignedEng}</span>
                          ) : (
                            <span style={{ color: 'var(--status-critical)' }}>Unassigned</span>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            );
          })}
        </div>
      ) : (
        /* List View */
        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                <th>Ticket ID</th>
                <th>Incident Details</th>
                <th>Priority</th>
                <th>Status</th>
                <th>Assignee</th>
                <th>Created At</th>
                <th style={{ textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {tickets.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-dim)' }}>
                    No incident tickets in queue
                  </td>
                </tr>
              ) : (
                tickets.map((ticket) => {
                  const assignedEng = ticket.assignments?.[0]?.engineer?.name ||
                    engineers.find((e) => e.id === ticket.assignments?.[0]?.engineer_id)?.name;
                  const isClosed = ticket.status === 'closed';
                  return (
                    <tr key={ticket.id} onClick={() => setSelectedTicket(ticket)} style={{ cursor: 'pointer' }}>
                      <td><span className="code-pill">{ticket.ticket_number}</span></td>
                      <td>
                        <div style={{ fontWeight: 600, color: 'var(--text-main)' }}>{ticket.title}</div>
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{ticket.description?.substring(0, 60)}...</div>
                      </td>
                      <td><AlertBadge severity={ticket.priority === 'P1' ? 'critical' : ticket.priority === 'P2' ? 'warning' : 'info'} /></td>
                      <td>
                        <span className={`badge ${ticket.status === 'closed' ? 'badge-neutral' : ticket.status === 'resolved' ? 'badge-ok' : ticket.status === 'in_progress' ? 'badge-info' : ticket.status === 'assigned' ? 'badge-warning' : 'badge-danger'}`}>
                          {ticket.status}
                        </span>
                      </td>
                      <td>
                        <span style={{ fontSize: '0.85rem', color: assignedEng && ticket.status !== 'open' ? 'var(--text-main)' : 'var(--status-critical)', fontWeight: assignedEng && ticket.status !== 'open' ? 600 : 400 }}>
                          {assignedEng && ticket.status !== 'open' ? assignedEng : 'Unassigned'}
                        </span>
                      </td>
                      <td><span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{new Date(ticket.created_at).toLocaleString()}</span></td>
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.4rem' }}>
                          {!isClosed && (
                            <button
                              className="btn btn-sm btn-secondary"
                              onClick={(e) => {
                                e.stopPropagation();
                                handleStatusChange(ticket.id, 'closed');
                              }}
                              title="Close Ticket on Server"
                            >
                              <CheckCircle2 size={13} color="var(--status-ok)" />
                              <span>Close</span>
                            </button>
                          )}
                          <button className="btn btn-secondary btn-sm" onClick={(e) => { e.stopPropagation(); setSelectedTicket(ticket); }}>
                            Inspect
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* ── Slide-Over / Modal: Selected Ticket Detail & Comments ──── */}
      <Modal
        isOpen={!!selectedTicket}
        onClose={() => setSelectedTicket(null)}
        title={selectedTicket ? `Incident ${selectedTicket.ticket_number} — ${selectedTicket.title}` : 'Ticket Details'}
        maxWidth="750px"
      >
        {selectedTicket && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
            {/* Quick Status & Assignee Bar */}
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '0.75rem',
                padding: '0.85rem 1rem',
                borderRadius: 'var(--radius-md)',
                background: 'var(--bg-input)',
                border: '1px solid var(--border-card)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                <span className="form-label" style={{ margin: 0 }}>Status:</span>
                <select
                  className="form-select"
                  style={{ width: 'auto', minWidth: '160px', padding: '0.4rem 2rem 0.4rem 0.8rem' }}
                  value={selectedTicket.status}
                  onChange={(e) => handleStatusChange(selectedTicket.id, e.target.value)}
                >
                  <option value="open">Open (Unassigned)</option>
                  <option value="assigned">Assigned</option>
                  <option value="in_progress">In Progress</option>
                  <option value="resolved">Resolved</option>
                  <option value="closed">Closed</option>
                </select>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                <span className="form-label" style={{ margin: 0 }}>Assignee:</span>
                <select
                  className="form-select"
                  style={{ width: 'auto', minWidth: '180px', padding: '0.4rem 2rem 0.4rem 0.8rem' }}
                  value={selectedTicket.assignments?.[0]?.engineer_id || ''}
                  onChange={(e) => handleAssignEngineer(selectedTicket.id, e.target.value)}
                >
                  <option value="">Unassigned</option>
                  {engineers.map((eng) => (
                    <option key={eng.id} value={eng.id}>
                      {eng.name} (Tier {eng.tier}) {eng.is_on_call ? '— ON CALL' : ''} ({eng.active_tickets_count || 0} active)
                    </option>
                  ))}
                </select>
              </div>

              {/* Quick Workflow Buttons */}
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                {selectedTicket.status !== 'in_progress' && selectedTicket.status !== 'resolved' && selectedTicket.status !== 'closed' && (
                  <button
                    className="btn btn-sm btn-secondary"
                    onClick={() => handleStatusChange(selectedTicket.id, 'in_progress')}
                    title="Mark In Progress"
                  >
                    <span>In Progress</span>
                  </button>
                )}
                {selectedTicket.status !== 'resolved' && selectedTicket.status !== 'closed' && (
                  <button
                    className="btn btn-sm btn-secondary"
                    onClick={() => handleStatusChange(selectedTicket.id, 'resolved')}
                    title="Mark Resolved"
                  >
                    <CheckCircle2 size={13} color="var(--status-ok)" />
                    <span>Resolve</span>
                  </button>
                )}
                {selectedTicket.status !== 'closed' && (
                  <button
                    className="btn btn-sm btn-primary"
                    onClick={() => handleStatusChange(selectedTicket.id, 'closed')}
                    title="Close Ticket"
                  >
                    <CheckCircle2 size={13} />
                    <span>Close Ticket</span>
                  </button>
                )}
              </div>
            </div>

            {/* Description */}
            <div>
              <div className="form-label">Incident Context & Symptoms</div>
              <div
                style={{
                  padding: '0.85rem 1rem',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--bg-app)',
                  border: '1px solid var(--border-subtle)',
                  fontSize: '0.88rem',
                  color: 'var(--text-secondary)',
                  lineHeight: 1.6,
                }}
              >
                {selectedTicket.description || 'No description provided.'}
              </div>
            </div>

            {/* Comments & Escalation Timeline */}
            <div>
              <div className="form-label">Activity & SLA Escalation Timeline</div>
              <div
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.65rem',
                  maxHeight: '260px',
                  overflowY: 'auto',
                  paddingRight: '0.5rem',
                }}
              >
                {selectedTicket.comments?.length === 0 ? (
                  <div style={{ textAlign: 'center', padding: '1.5rem', color: 'var(--text-dim)', fontSize: '0.85rem' }}>
                    No comments logged yet
                  </div>
                ) : (
                  selectedTicket.comments?.map((c) => (
                    <div
                      key={c.id}
                      style={{
                        padding: '0.75rem 1rem',
                        borderRadius: 'var(--radius-md)',
                        background: c.comment?.includes('[SLA Escalation') ? 'var(--status-critical-bg)' : 'var(--bg-input)',
                        border: `1px solid ${c.comment?.includes('[SLA Escalation') ? 'var(--status-critical-border)' : 'var(--border-card)'}`,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.25rem', fontSize: '0.75rem', color: 'var(--text-dim)' }}>
                        <strong style={{ color: 'var(--text-secondary)' }}>{c.author?.full_name || 'System / Auto-Escalation'}</strong>
                        <span>{new Date(c.created_at).toLocaleTimeString()}</span>
                      </div>
                      <div style={{ fontSize: '0.85rem', color: 'var(--text-main)', lineHeight: 1.5 }}>
                        {c.comment}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            {/* New Comment Input */}
            <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'flex-end' }}>
              <div style={{ flex: 1 }}>
                <textarea
                  className="form-textarea"
                  style={{ minHeight: '60px' }}
                  placeholder="Add operator notes, resolution steps, or status update..."
                  value={newComment}
                  onChange={(e) => setNewComment(e.target.value)}
                />
              </div>
              <button className="btn btn-primary" onClick={handleAddComment} disabled={submitting || !newComment.trim()}>
                <Send size={15} />
                <span>Post</span>
              </button>
            </div>
          </div>
        )}
      </Modal>

      {/* ── Create New Incident Modal ──────────────────────────────── */}
      <Modal
        isOpen={createModal.isOpen}
        onClose={() => setCreateModal({ isOpen: false, title: '', description: '', priority: 'P1', engineer_id: '' })}
        title="Dispatch New Incident Ticket"
        footer={
          <>
            <button className="btn btn-secondary" onClick={() => setCreateModal({ isOpen: false, title: '', description: '', priority: 'P1', engineer_id: '' })}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={handleCreateTicket} disabled={submitting}>
              {submitting ? 'Dispatching...' : 'Dispatch Incident'}
            </button>
          </>
        }
      >
        <div className="form-group">
          <label className="form-label">Incident Title *</label>
          <input
            type="text"
            className="form-input"
            placeholder="e.g. Core Switch SW-01 BGP Flapping"
            value={createModal.title}
            onChange={(e) => setCreateModal((prev) => ({ ...prev, title: e.target.value }))}
          />
        </div>

        <div className="form-group">
          <label className="form-label">Priority Level</label>
          <select
            className="form-select"
            value={createModal.priority}
            onChange={(e) => setCreateModal((prev) => ({ ...prev, priority: e.target.value }))}
          >
            <option value="P1">P1 — Critical Outage (10m SLA)</option>
            <option value="P2">P2 — Major Degradation (20m SLA)</option>
            <option value="P3">P3 — Moderate / Normal (60m SLA)</option>
            <option value="P4">P4 — Low Severity / Maintenance</option>
          </select>
        </div>

        <div className="form-group">
          <label className="form-label">Assign Engineer (Optional)</label>
          <select
            className="form-select"
            value={createModal.engineer_id}
            onChange={(e) => setCreateModal((prev) => ({ ...prev, engineer_id: e.target.value }))}
          >
            <option value="">Auto-dispatch or unassigned</option>
            {engineers.map((eng) => (
              <option key={eng.id} value={eng.id}>
                {eng.name} (Tier {eng.tier}) {eng.is_on_call ? '— ON CALL' : ''}
              </option>
            ))}
          </select>
        </div>

        <div className="form-group">
          <label className="form-label">Description & Troubleshooting Context</label>
          <textarea
            className="form-textarea"
            placeholder="Enter incident context, affected switches, VLANs, or customer impact..."
            value={createModal.description}
            onChange={(e) => setCreateModal((prev) => ({ ...prev, description: e.target.value }))}
          />
        </div>
      </Modal>
    </div>
  );
};
