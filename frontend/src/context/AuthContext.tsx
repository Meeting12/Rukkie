import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { getCSRFToken } from '@/lib/api';

interface AuthState {
  isAuthenticated: boolean;
  username?: string | null;
  lastError?: string | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<boolean>;
  logout: () => Promise<boolean>;
  refreshAuth: (options?: { silent?: boolean }) => Promise<void>;
}

const AuthContext = createContext<AuthState | undefined>(undefined);

export const useAuth = () => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
};

async function getAuthCSRFToken() {
  const existing = getCSRFToken();
  if (existing) return existing;
  await axios.get('/api/auth/status/', { withCredentials: true });
  const token = getCSRFToken();
  if (!token) throw new Error('Could not start a secure session. Check that cookies are enabled.');
  return token;
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const AUTH_RECHECK_ON_FOCUS_MS = 10 * 60 * 1000;
  const [isAuthenticated, setAuthenticated] = useState(false);
  const [username, setUsername] = useState<string | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const isCheckingRef = useRef(false);
  const lastCheckedAtRef = useRef<number>(0);

  const check = useCallback(async (options?: { silent?: boolean }) => {
    if (isCheckingRef.current) return;
    isCheckingRef.current = true;
    const silent = !!options?.silent;
    if (!silent) setLoading(true);
    try {
      const resp = await axios.get('/api/auth/status/', { withCredentials: true });
      setAuthenticated(!!resp.data.is_authenticated);
      setUsername(resp.data.username || null);
    } catch (e) {
      setAuthenticated(false);
      setUsername(null);
    } finally {
      lastCheckedAtRef.current = Date.now();
      isCheckingRef.current = false;
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void check();
  }, [check]);

  useEffect(() => {
    const maybeRefreshOnReturn = () => {
      if (document.visibilityState === 'hidden') return;
      const now = Date.now();
      if (now - lastCheckedAtRef.current < AUTH_RECHECK_ON_FOCUS_MS) return;
      void check({ silent: true });
    };

    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        maybeRefreshOnReturn();
      }
    };

    window.addEventListener('focus', maybeRefreshOnReturn);
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      window.removeEventListener('focus', maybeRefreshOnReturn);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [check]);

  const login = async (username: string, password: string) => {
    setLastError(null);
    try {
      const csrftoken = await getAuthCSRFToken();
      const resp = await axios.post(
        '/api/auth/login/',
        { username, password },
        { withCredentials: true, headers: { 'X-CSRFToken': csrftoken } }
      );
      if (resp.data.ok) {
        setAuthenticated(true);
        setUsername(resp.data.username);
        setLastError(null);
        lastCheckedAtRef.current = Date.now();
        return true;
      }
    } catch (e: any) {
      const apiError = e?.response?.data?.error;
      if (apiError === 'email_not_verified') {
        setLastError('Please verify your email before logging in.');
      } else if (apiError === 'invalid_credentials') {
        setLastError('Invalid credentials');
      } else {
        setLastError(e?.response?.data?.detail || e?.message || 'Login failed');
      }
    }
    return false;
  };

  const logout = async () => {
    try {
      const csrftoken = await getAuthCSRFToken();
      const response = await axios.post('/api/auth/logout/', {}, { withCredentials: true, headers: { 'X-CSRFToken': csrftoken } });
      if (response.data?.ok !== true) return false;
    } catch {
      return false;
    }
    setAuthenticated(false);
    setUsername(null);
    lastCheckedAtRef.current = Date.now();
    return true;
  };

  return (
    <AuthContext.Provider value={{ isAuthenticated, username, lastError, loading, login, logout, refreshAuth: check }}>
      {children}
    </AuthContext.Provider>
  );
};
