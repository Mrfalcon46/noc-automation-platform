import React, { useEffect, useState } from 'react';
import { ticketsApi, engineersApi } from '../api/client';
import { AlertBadge } from '../components/AlertBadge';
import { FileText, MessageSquare, UserCheck, RefreshCw, Send } from 'lucide-react';

export const TicketsPage = () => {
  const [tickets, setTickets] = useState([]);
  const [engineers, setEngineers] = useState([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [selectedTicket, setSelectedTicket] = useState(null);
  const [newComment, setNewComment] = useState('');
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState(null);

  const fetchData = async (showToast = false) => {
    setLoading(true);
    try {
      const params = {};
      if (statusFilter) params.status = statusFilter;
      const [tRes, eRes] = await Promise.all([
        ticketsApi.list(params),
        engineersApi.list(),
      ]);
      const list = Array.isArray(tRes.data) ? tRes.data : (tRes.data?.items || []);
      setTickets(list);
      setEngineers(Array.isArray(eRes.data) ? eRes.data : (eRes.data?.items || []));

      if (selectedTicket) {
        const refreshed = await ticketsApi.get(selectedTicket.id);
        setSelectedTicket(refreshed.data);
      }

      if (showToast) {
        setFeedback({ type: 'success', message: `Tickets refreshed (${list.length} ticket${list.length === 1 ? '' : 's'})` });
        setTimeout(() => setFeedback(null), 3000);
      }
    } catch (err) {
      console.error('Failed fetching tickets', err);
      setFeedback({ type: 'error', message: 'Failed fetching tickets: ' + (err.response?.data?.detail || err.message) });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData(false);
  }, [statusFilter]);

  const handleStatusChange = async (ticketId, newStatus) => {
    try {
      await ticketsApi.update(ticketId, { status: newStatus });
      setFeedback({ type: 'success', message: `Ticket status updated to ${newStatus}` });
      setTimeout(() => setFeedback(null), 3000);
      fetchData(false);
    } catch (err) {
      setFeedback({ type: 'error', message: 'Failed updating ticket status' });
    }
  };

  const handleAssignEngineer = async (ticketId, engineerId) => {
    try {
      await ticketsApi.assign(ticketId, engineerId || null);
      setFeedback({ type: 'success', message: 'Engineer assigned to ticket' });
      setTimeout(() => setFeedback(null), 3000);
      fetchData(false);
    } catch (err) {
      setFeedback({
        type: 'error',
        message: 'Failed updating engineer assignment: ' + (err.response?.data?.detail || err.message),
      });
    }
  };

  const handleAddComment = async () => {
    if (!newComment.trim() || !selectedTicket) return;
    try {
      await ticketsApi.addComment(selectedTicket.id, newComment, false);
      setNewComment('');
      const refreshed = await ticketsApi.get(selectedTicket.id);
      setSelectedTicket(refreshed.data);
      setFeedback({ type: 'success', message: 'Comment added' });
      setTimeout(() => setFeedback(null), 3000);
    } catch (err) {
      setFeedback({ type: 'error', message: 'Failed to add comment' });
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Incident Tickets</h1>
          <p className="page-subtitle">Automated incident tracking and engineer dispatch pipeline</p>
        </div>
        <button className="btn btn-secondary" onClick={() => fetchData(true)} disabled={loading}>
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} />
          <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
        </button>
      </div>

      {/* ── Feedback Banner ────────────────────────────────────────── */}
      {feedback && (
        <div
          style={{
            marginBottom: '1.25rem',
            padding: '0.75rem 1.25rem',
            borderRadius: '8px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            background: feedback.type === 'success' ? 'rgba(16, 185, 129, 0.15)' : 'rgba(239, 68, 68, 0.15)',
            border: `1px solid ${feedback.type === 'success' ? 'rgba(16, 185, 129, 0.35)' : 'rgba(239, 68, 68, 0.35)'}`,
            color: feedback.type === 'success' ? '#10b981' : '#ef4444',
            fontSize: '0.85rem',
          }}
        >
          <span>{feedback.message}</span>
          <button
            onClick={() => setFeedback(null)}
            style={{ background: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer' }}
          >
            ✕
          </button>
        </div>
      )}

      {/* ── Status Filter Bar ───────────────────────────────────────── */}
      <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '1.5rem' }}>
        {['', 'open', 'assigned', 'in_progress', 'resolved', 'closed'].map((st) => (
          <button
            key={st}
            className={`btn ${statusFilter === st ? 'btn-primary' : 'btn-secondary'}`}
            style={{ textTransform: 'capitalize', padding: '0.45rem 1rem', fontSize: '0.825rem' }}
            onClick={() => setStatusFilter(st)}
          >
            {st || 'All Tickets'}
          </button>
        ))}
      </div>

      {/* ── Tickets Layout (Master-Detail) ──────────────────────────── */}
      <div style={{ display: 'grid', gridTemplateColumns: selectedTicket ? '1fr 400px' : '1fr', gap: '1.5rem' }}>
        {/* Tickets Table */}
        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                <th>Ticket #</th>
                <th>Priority</th>
                <th>Title</th>
                <th>Status</th>
                <th>Assigned Engineer</th>
                <th>Created</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {tickets.length === 0 ? (
                <tr>
                  <td colSpan={7} style={{ textAlign: 'center', padding: '3rem', color: '#9ca3af' }}>
                    No incident tickets found.
                  </td>
                </tr>
              ) : (
                tickets.map((t) => (
                  <tr
                    key={t.id}
                    style={{
                      cursor: 'pointer',
                      background: selectedTicket?.id === t.id ? 'rgba(59, 130, 246, 0.08)' : 'transparent',
                    }}
                    onClick={() => setSelectedTicket(t)}
                  >
                    <td style={{ fontFamily: 'var(--font-mono)', fontWeight: '600', color: '#3b82f6' }}>
                      {t.ticket_number}
                    </td>
                    <td>
                      <AlertBadge severity={t.priority} />
                    </td>
                    <td style={{ fontWeight: '500' }}>{t.title}</td>
                    <td>
                      <select
                        className="select"
                        style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem', width: 'auto' }}
                        value={t.status}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => handleStatusChange(t.id, e.target.value)}
                      >
                        <option value="open">Open</option>
                        <option value="assigned">Assigned</option>
                        <option value="in_progress">In-Progress</option>
                        <option value="resolved">Resolved</option>
                        <option value="closed">Closed</option>
                      </select>
                    </td>
                    <td>
                      <select
                        className="select"
                        style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem', width: 'auto' }}
                        value={t.assignments?.[0]?.engineer_id || ''}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => handleAssignEngineer(t.id, e.target.value ? Number(e.target.value) : null)}
                      >
                        <option value="">Unassigned</option>
                        {engineers.map((eng) => (
                          <option key={eng.id} value={eng.id}>
                            {eng.name} (Tier {eng.tier})
                          </option>
                        ))}
                      </select>
                    </td>
                    <td style={{ fontSize: '0.75rem', color: '#9ca3af' }}>
                      {new Date(t.created_at).toLocaleString()}
                    </td>
                    <td>
                      <button
                        className="btn btn-secondary"
                        style={{ padding: '0.25rem 0.65rem', fontSize: '0.75rem' }}
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedTicket(t);
                        }}
                      >
                        Notes
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Detail / Comments Drawer */}
        {selectedTicket && (
          <div className="card" style={{ display: 'flex', flexDirection: 'column', height: '650px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <div>
                <h3 style={{ fontSize: '1.1rem', color: '#3b82f6' }}>{selectedTicket.ticket_number}</h3>
                <p style={{ fontSize: '0.8rem', color: '#9ca3af' }}>{selectedTicket.title}</p>
              </div>
              <button
                onClick={() => setSelectedTicket(null)}
                style={{ background: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer' }}
              >
                ✕
              </button>
            </div>

            <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '1rem' }}>
              {selectedTicket.comments?.length === 0 ? (
                <div style={{ textAlign: 'center', color: '#6b7280', marginTop: '2rem' }}>
                  No work notes logged yet.
                </div>
              ) : (
                selectedTicket.comments?.map((c) => (
                  <div
                    key={c.id}
                    style={{
                      background: 'var(--bg-input)',
                      padding: '0.75rem',
                      borderRadius: '8px',
                      border: '1px solid var(--border-color)',
                      fontSize: '0.825rem',
                    }}
                  >
                    <div style={{ fontSize: '0.7rem', color: '#9ca3af', marginBottom: '4px' }}>
                      {new Date(c.created_at).toLocaleString()}
                    </div>
                    <div style={{ color: '#e5e7eb' }}>{c.comment}</div>
                  </div>
                ))
              )}
            </div>

            {/* Add note input */}
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <input
                className="input"
                placeholder="Log work note / WhatsApp update..."
                value={newComment}
                onChange={(e) => setNewComment(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleAddComment()}
              />
              <button className="btn btn-primary" onClick={handleAddComment} style={{ padding: '0.65rem' }}>
                <Send size={16} />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
