import React, { createContext, useContext, useState, useEffect } from 'react';
import { authApi } from '../api/client';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = localStorage.getItem('noc_access_token');
    if (token) {
      authApi
        .me()
        .then((res) => setUser(res.data))
        .catch(() => {
          localStorage.removeItem('noc_access_token');
          localStorage.removeItem('noc_refresh_token');
        })
        .finally(() => setLoading(false));
    } else {
      setLoading(false);
    }
  }, []);

  const login = async (username, password) => {
    const cleanEmail = (username || '').trim().toLowerCase();
    const cleanPass = (password || '').trim();

    const res = await authApi.login(cleanEmail, cleanPass);
    const { access_token, refresh_token } = res.data;
    localStorage.setItem('noc_access_token', access_token);
    localStorage.setItem('noc_refresh_token', refresh_token);
    const userRes = await authApi.me();
    setUser(userRes.data);
    return userRes.data;
  };

  const logout = async () => {
    try {
      await authApi.logout();
    } catch {
      // Ignore network errors on logout — still clear local state
    } finally {
      localStorage.removeItem('noc_access_token');
      localStorage.removeItem('noc_refresh_token');
      setUser(null);
      window.location.href = '/login';
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, isAuthenticated: !!user }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
