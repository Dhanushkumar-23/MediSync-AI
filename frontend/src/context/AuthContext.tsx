import React, { createContext, useContext, useEffect, useState } from 'react';
import { api } from '@/services/api';
import { RoleName, User } from '@/types';

interface AuthContextValue {
  user: User | null;
  token: string | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  hasRole: (...roles: RoleName[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(() => {
    const raw = localStorage.getItem('medisync_user');
    try {
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('medisync_token'));
  const [loading, setLoading] = useState<boolean>(Boolean(token));

  const refreshUser = async () => {
    const storedToken = localStorage.getItem('medisync_token');
    if (!storedToken) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await api.get<User>('/auth/me');
      setUser(res.data);
      localStorage.setItem('medisync_user', JSON.stringify(res.data));
    } catch {
      localStorage.removeItem('medisync_token');
      localStorage.removeItem('medisync_user');
      setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (token) {
      refreshUser();
    } else {
      setLoading(false);
    }
  }, []);

  const login = async (username: string, password: string): Promise<User> => {
    const res = await api.post<{ access_token: string; user: User }>('/auth/login', { username, password });
    localStorage.setItem('medisync_token', res.data.access_token);
    localStorage.setItem('medisync_user', JSON.stringify(res.data.user));
    setToken(res.data.access_token);
    setUser(res.data.user);
    return res.data.user;
  };

  const logout = async () => {
    try {
      if (token) {
        await api.post('/auth/logout');
      }
    } catch {
      // ignore network error on logout
    } finally {
      localStorage.removeItem('medisync_token');
      localStorage.removeItem('medisync_user');
      setToken(null);
      setUser(null);
    }
  };

  const hasRole = (...roles: RoleName[]) => {
    if (!user?.role?.name) return false;
    return roles.includes(user.role.name);
  };

  return (
    <AuthContext.Provider value={{ user, token, loading, login, logout, refreshUser, hasRole }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
