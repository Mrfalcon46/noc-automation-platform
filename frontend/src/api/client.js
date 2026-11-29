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

    return Promise.reject(error);
  }
);

export const authApi = {
  login: (email, password) => api.post('/auth/login', { email, password }),
  logout: () => api.post('/auth/logout'),
  me: () => api.get('/auth/me'),
  listUsers: () => api.get('/auth/users'),
  updatePassword: (userId, password) => api.put(`/auth/users/${userId}/password`, { password }),
  setPassword: (email, password, role = 'engineer') => api.post('/auth/set-password', { email, password, role }),
};

export const alertsApi = {
  list: (params) => api.get('/alerts', { params }),
  summary: () => api.get('/alerts/stats/summary'),
  sync: () => api.post('/alerts/sync'),
  acknowledge: (id, note) => api.post(`/alerts/${id}/ack`, { comment: note }),
};

export const devicesApi = {
  list: (params) => api.get('/devices', { params }),
  get: (id) => api.get(`/devices/${id}`),
  update: (id, data) => api.put(`/devices/${id}`, data),
  sync: () => api.post('/devices/sync'),
  getPorts: (id) => api.get(`/devices/${id}/ports`),
  getBackups: (id) => api.get(`/config-jobs/devices/${id}/backups`),
  bulkAssignCredential: (deviceIds, credentialId, options = {}) =>
    api.post('/devices/bulk-assign-credential', {
      device_ids: deviceIds,
      credential_id: credentialId,
      dry_run: Boolean(options.dry_run),
      confirm: Boolean(options.confirm),
    }),
  scanHostKey: (id) => api.post(`/devices/${id}/scan-host-key`),
  approveHostKey: (id, data) => api.post(`/devices/${id}/approve-host-key`, data || {}),
  approveReview: (id) => api.post(`/devices/${id}/approve-review`),
  acceptNewIp: (id) => api.post(`/devices/${id}/accept-new-ip`),
  rejectNewIp: (id) => api.post(`/devices/${id}/reject-new-ip`),
  backupNow: (id) => api.post(`/devices/${id}/backup-now`),
  getSyncPolicy: () => api.get('/devices/sync-policy'),
  updateSyncPolicy: (data) => api.put('/devices/sync-policy', data),
};

export const credentialsApi = {
  list: () => api.get('/credentials'),
  create: (data) => api.post('/credentials', data),
  update: (id, data) => api.put(`/credentials/${id}`, data),
  delete: (id) => api.delete(`/credentials/${id}`),
  getDefault: () => api.get('/credentials/default'),
  setDefault: (credentialId) => api.put('/credentials/default', { credential_id: credentialId }),
};

export const ticketsApi = {
  list: (params) => api.get('/tickets', { params }),
  summary: () => api.get('/tickets/stats/summary'),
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
  previewDiff: (data) => api.post('/config-jobs/preview-diff', data),
  preflight: (data) => api.post('/config-jobs/preflight', data),
  rollback: (backupId, data) => api.post(`/config-jobs/backups/${backupId}/rollback`, data || {}),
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
  updateWhatsApp: (data) => api.put('/notifications/whatsapp', data),
  sendTest: (email, message) => api.post('/notifications/test', { email, message }),
  sendTestWhatsApp: (phone, message) => api.post('/notifications/test-whatsapp', { phone, message }),
  dispatchTicketAlert: (data) => api.post('/notifications/send-ticket', data),
};

export default api;
