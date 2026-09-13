import React, { useState, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import { Sidebar } from './components/Sidebar';
import { TopBar } from './components/TopBar';
import { CommandPalette } from './components/CommandPalette';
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
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try {
      return localStorage.getItem('noc_sidebar_collapsed') === 'true';
    } catch {
      return false;
    }
  });

  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('noc_sidebar_collapsed', String(next));
      } catch {}
      return next;
    });
  };

  useEffect(() => {
    const handleKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        setCommandPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  if (loading) {
    return (
      <div
        style={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: 'var(--bg-app)',
          color: 'var(--text-muted)',
          fontFamily: 'var(--font-sans)',
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '1rem' }}>
          <div className="pulse-dot" style={{ width: '16px', height: '16px', background: 'var(--primary)' }} />
          <span>Initializing NOC Automation Platform...</span>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return (
    <div className="app-container">
      <Sidebar isCollapsed={sidebarCollapsed} onToggleCollapse={toggleSidebar} />
      <div className={`content-wrapper ${sidebarCollapsed ? 'collapsed-sidebar' : ''}`}>
        <TopBar isSidebarCollapsed={sidebarCollapsed} onOpenCommandPalette={() => setCommandPaletteOpen(true)} />
        <main className="main-content">{children}</main>
      </div>
      <CommandPalette isOpen={commandPaletteOpen} onClose={() => setCommandPaletteOpen(false)} />
    </div>
  );
};

export const App = () => {
  return (
    <AuthProvider>
      <ToastProvider>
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
      </ToastProvider>
    </AuthProvider>
  );
};

export default App;
