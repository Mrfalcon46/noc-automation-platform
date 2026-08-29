import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { Sidebar } from './components/Sidebar';
import { DashboardPage } from './pages/DashboardPage';
import { AlertsPage } from './pages/AlertsPage';
import { TicketsPage } from './pages/TicketsPage';
import { DevicesPage } from './pages/DevicesPage';
import { ConfigWizardPage } from './pages/ConfigWizardPage';
import { EngineersPage } from './pages/EngineersPage';
import { LibreNMSPage } from './pages/LibreNMSPage';
import { SettingsPage } from './pages/SettingsPage';
import { LoginPage } from './pages/LoginPage';

const ProtectedLayout = ({ children }) => {
  const { isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--bg-primary)', color: '#9ca3af' }}>
        Loading NOC Platform...
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return (
    <div className="app-container">
      <Sidebar />
      <main className="main-content">{children}</main>
    </div>
  );
};

export const App = () => {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedLayout>
                <DashboardPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/alerts"
            element={
              <ProtectedLayout>
                <AlertsPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/tickets"
            element={
              <ProtectedLayout>
                <TicketsPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/devices"
            element={
              <ProtectedLayout>
                <DevicesPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/config-wizard"
            element={
              <ProtectedLayout>
                <ConfigWizardPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/engineers"
            element={
              <ProtectedLayout>
                <EngineersPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/librenms"
            element={
              <ProtectedLayout>
                <LibreNMSPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/settings"
            element={
              <ProtectedLayout>
                <SettingsPage />
              </ProtectedLayout>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;
