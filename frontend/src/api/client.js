import axios from 'axios';

const api = axios.create({
  baseURL: '/api/v1',
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request Interceptor: Attach Access Token
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('noc_access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Response Interceptor: Auto Refresh Token on 401
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;
      const refreshToken = localStorage.getItem('noc_refresh_token');
      if (refreshToken) {
        try {
          const res = await axios.post('/api/v1/auth/refresh', {
            refresh_token: refreshToken,
          });
          const newAccessToken = res.data.access_token;
          localStorage.setItem('noc_access_token', newAccessToken);
          originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
          return api(originalRequest);
        } catch (refreshErr) {
          localStorage.removeItem('noc_access_token');
          localStorage.removeItem('noc_refresh_token');
          window.location.href = '/login';
        }
      }
    }

    // Standalone Frontend Testing Mock Data Fallback (when backend is not running)
    const isOffline = !error.response || error.code === 'ERR_NETWORK' || error.response?.status === 502;
    if (isOffline && localStorage.getItem('noc_access_token') === 'demo-admin-token') {
      const url = originalRequest.url || '';
      if (url.includes('/devices')) {
        return {
          data: [
            { id: 1, hostname: 'sw-core-01.noc.local', ip_address: '10.0.1.1', vendor: 'cisco_ios', status: 'online' },
            { id: 2, hostname: 'sw-dist-01.noc.local', ip_address: '10.0.1.2', vendor: 'cisco_nxos', status: 'online' },
            { id: 3, hostname: 'sw-spine-01.noc.local', ip_address: '10.0.1.3', vendor: 'arista_eos', status: 'online' },
            { id: 4, hostname: 'sw-edge-01.noc.local', ip_address: '10.0.1.4', vendor: 'juniper_junos', status: 'online' },
          ],
        };
      }
      if (url.includes('/engineers')) {
        return {
          data: [
            { id: 1, name: 'Alice Cisco', email: 'alice@noc.local', phone: '+15550192834', tier: 1, is_on_call: true, max_active_tickets: 5 },
            { id: 2, name: 'Bob Juniper', email: 'bob@noc.local', phone: '+15550195821', tier: 2, is_on_call: false, max_active_tickets: 5 },
            { id: 3, name: 'David Arista', email: 'david@noc.local', phone: '+15550198742', tier: 3, is_on_call: false, max_active_tickets: 8 },
          ],
        };
      }
      if (url.includes('/auth/users')) {
        return {
          data: [
            { id: 1, email: 'admin@noc.local', full_name: 'NOC Administrator', role: 'admin', is_active: true },
            { id: 2, email: 'alice@noc.local', full_name: 'Alice Cisco', role: 'engineer', is_active: true },
            { id: 3, email: 'bob@noc.local', full_name: 'Bob Juniper', role: 'engineer', is_active: true },
          ],
        };
      }
      if (url.includes('/tickets')) {
        return {
          data: [
            { id: 1, ticket_number: 'INC-2026-001', title: 'Core Fiber Uplink Gi0/1 Flapping', priority: 'P1', status: 'open' },
            { id: 2, ticket_number: 'INC-2026-002', title: 'BGP Peering Session Reset with AS65001', priority: 'P2', status: 'in_progress' },
          ],
        };
      }
      if (url.includes('/librenms/config')) {
        return {
          data: {
            url: 'http://192.168.1.50:8000',
            token_masked: '9f8a...3b2c',
            is_configured: true,
            poll_interval_seconds: 60,
            sync_interval_seconds: 300,
            managed_device_count: 4,
          },
        };
      }
      if (url.includes('/librenms/test')) {
        return { data: { connected: true, message: 'Successfully connected to LibreNMS API!' } };
      }
      if (url.includes('/librenms/sync')) {
        return { data: { status: 'success', result: { created: 1, updated: 3, total_librenms: 4 } } };
      }
      if (url.includes('/notifications/status')) {
        return { data: { state: 'open', instance: 'noc-alerts' } };
      }
      if (url.includes('/notifications/qr-code')) {
        return {
          data: {
            pairingCode: '8821-4920',
            code: '8821-4920',
          },
        };
      }
      if (url.includes('/notifications/dispatch-ticket')) {
        return {
          data: {
            status: 'sent',
            ticket_number: 'INC-2026-001',
            recipient: '+15550192834',
          },
        };
      }
      if (url.includes('/templates')) {
        return {
          data: [
            { id: 1, name: 'VLAN Provisioning', vendor: 'cisco_ios', description: 'Provision 802.1Q VLAN' },
          ],
        };
      }
    }

    return Promise.reject(error);
  }
);

export const authApi = {
  login: (email, password) => api.post('/auth/login', { email, password }),
  me: () => api.get('/auth/me'),
  listUsers: () => api.get('/auth/users'),
  updatePassword: (userId, password) => api.put(`/auth/users/${userId}/password`, { password }),
  setPassword: (email, password, role = 'engineer') => api.post('/auth/set-password', { email, password, role }),
};

export const alertsApi = {
  list: (params) => api.get('/alerts', { params }),
  summary: () => api.get('/alerts/stats/summary'),
  acknowledge: (id, note) => api.post(`/alerts/${id}/ack`, { note }),
};

export const devicesApi = {
  list: (params) => api.get('/devices', { params }),
  get: (id) => api.get(`/devices/${id}`),
  sync: () => api.post('/devices/sync'),
  getBackups: (id) => api.get(`/config-jobs/devices/${id}/backups`),
};

export const ticketsApi = {
  list: (params) => api.get('/tickets', { params }),
  get: (id) => api.get(`/tickets/${id}`),
  update: (id, data) => api.put(`/tickets/${id}`, data),
  assign: (id, engineerId) => api.post(`/tickets/${id}/assign`, { engineer_id: engineerId }),
  addComment: (id, comment, isInternal = false) =>
    api.post(`/tickets/${id}/comments`, { comment, is_internal: isInternal }),
};

export const templatesApi = {
  list: () => api.get('/templates'),
  preview: (data) => api.post('/templates/preview', data),
  seed: () => api.post('/templates/seed'),
};

export const configJobsApi = {
  list: (params) => api.get('/config-jobs', { params }),
  get: (jobId) => api.get(`/config-jobs/${jobId}`),
  submit: (data) => api.post('/config-jobs', data),
  getBackup: (backupId) => api.get(`/config-jobs/backups/${backupId}`),
};

export const engineersApi = {
  list: (params) => api.get('/engineers', { params }),
  create: (data) => api.post('/engineers', data),
  delete: (id) => api.delete(`/engineers/${id}`),
  toggleOnCall: (id, isOnCall) => api.put(`/engineers/${id}`, { is_on_call: isOnCall }),
  importCsv: (formData) =>
    api.post('/engineers/import-csv', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
};

export const librenmsApi = {
  getConfig: () => api.get('/librenms/config'),
  updateConfig: (data) => api.put('/librenms/config', data),
  testConnection: (data) => api.post('/librenms/test', data || {}),
  syncNow: () => api.post('/librenms/sync'),
};

export const notificationsApi = {
  getStatus: () => api.get('/notifications/status'),
  getQrCode: (phone) => api.get('/notifications/qr-code', { params: phone ? { phone } : {} }),
  resetSession: () => api.post('/notifications/reset-session'),
  sendTest: (phone, message) => api.post('/notifications/test', { phone, message }),
  dispatchTicketAlert: (data) => api.post('/notifications/dispatch-ticket', data),
};

export default api;
