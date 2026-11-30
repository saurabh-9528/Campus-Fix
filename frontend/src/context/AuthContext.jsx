import { createContext, useContext, useState, useEffect } from 'react';
import { apiClient } from '../api/client';
import {
  invalidatePushTokenSync,
  syncPushTokenForUser,
  unregisterPushTokenOnLogout,
} from '../lib/firebase';

const AuthContext = createContext();

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const initAuth = async () => {
      const token = localStorage.getItem('token');
      if (token) {
        try {
          const userData = await apiClient.get('/auth/me');
          if (userData && typeof userData === 'object') {
            setUser(userData);
            if (!userData.must_change_password) {
              void syncPushTokenForUser(userData).catch(() => {});
            }
          } else {
            localStorage.removeItem('token');
          }
        } catch (error) {
          console.error("Failed to fetch user", error);
          localStorage.removeItem('token');
        }
      }
      setLoading(false);
    };

    initAuth();

    const handleUnauthorized = () => {
      invalidatePushTokenSync();
      localStorage.removeItem('token');
      setUser(null);
    };
    window.addEventListener('auth:unauthorized', handleUnauthorized);
    return () => window.removeEventListener('auth:unauthorized', handleUnauthorized);
  }, []);

  const login = async (identifier, password) => {
    const trimmedIdentifier = typeof identifier === 'string' ? identifier.trim() : '';
    const data = await apiClient.post('/auth/login', {
      identifier: trimmedIdentifier,
      password,
    });
    if (!data?.access_token) {
      throw new Error('Invalid login response from server.');
    }
    localStorage.setItem('token', data.access_token);

    // Fetch user details and preserve must_change_password from login response
    const userData = await apiClient.get('/auth/me');
    if (!userData || typeof userData !== 'object') {
      localStorage.removeItem('token');
      throw new Error('Failed to load user profile.');
    }
    const mergedUser = {
      ...userData,
      must_change_password: Boolean(data.must_change_password ?? userData.must_change_password),
    };
    setUser(mergedUser);
    if (!mergedUser.must_change_password) {
      void syncPushTokenForUser(mergedUser).catch(() => {});
    }
    return mergedUser;
  };

  const updateProfile = async (profileData) => {
    const updatedUser = await apiClient.patch('/auth/me', profileData);
    setUser(updatedUser);
    return updatedUser;
  };

  const changePassword = async (passwordData) => {
    const res = await apiClient.post('/auth/change-password', passwordData);
    const refreshedUser = await apiClient.get('/auth/me');
    setUser(refreshedUser);
    if (refreshedUser && !refreshedUser.must_change_password) {
      void syncPushTokenForUser(refreshedUser).catch(() => {});
    }
    return res;
  };

  const logout = async () => {
    try {
      await unregisterPushTokenOnLogout();
    } finally {
      localStorage.removeItem('token');
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, updateProfile, changePassword }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
