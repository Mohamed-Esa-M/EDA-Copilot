import React, { createContext, useContext, useEffect, useState } from 'react';
import { authService } from '../services/authService';
import { getCookieValue, setCookie, deleteAllAuthCookies } from '../utils/storageUtils';
import { COOKIE_NAMES, COOKIE_EXPIRY_DAYS } from '../utils/constant';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    initializeAuth().catch((error) => console.error('Auth initialization failed:', error));
  }, []);

  const initializeAuth = async () => {
    try {
      const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
      if (!token) {
        console.log('No access token found, skipping user fetch');
        setUser(null);
        setLoading(false);
        return;
      }
      const currentUser = await authService.getCurrentUser();
      const sessionId = getCookieValue(COOKIE_NAMES.SESSION_ID) || currentUser?.session_id;
      console.log('Initialize auth - currentUser:', currentUser, 'sessionId:', sessionId);
      if (sessionId) {
        setUser({ ...currentUser, session_id: sessionId });
      } else {
        console.warn('No session_id found, setting user without it:', currentUser);
        setUser(currentUser);
      }
    } catch (error) {
      console.error('Auth initialization error:', error.message);
      deleteAllAuthCookies();
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  const login = async (email, password) => {
    try {
      const response = await authService.login(email, password);
      console.log('Login response in context:', response);
      setUser({ ...response.user, session_id: response.session_id });
      return response;
    } catch (error) {
      console.error('Login error:', error.message);
      throw error;
    }
  };

  const register = async (email, username, password) => {
    try {
      const response = await authService.register(email, username, password);
      return response;
    } catch (error) {
      console.error('Register error:', error.message);
      throw error;
    }
  };

  const logout = async () => {
    try {
      await authService.logout();
      setUser(null);
    } catch (error) {
      console.error('Logout error:', error.message);
      setUser(null);
    }
  };

  const logoutAll = async () => {
    try {
      await authService.logoutAll();
      setUser(null);
    } catch (error) {
      console.error('Logout all error:', error.message);
      setUser(null);
    }
  };

  const refreshUser = async () => {
    try {
      const currentUser = await authService.getCurrentUser();
      const sessionId = getCookieValue(COOKIE_NAMES.SESSION_ID) || currentUser?.session_id;
      console.log('Refresh user - currentUser:', currentUser, 'sessionId:', sessionId);
      setUser({ ...currentUser, session_id: sessionId });
    } catch (error) {
      console.error('Failed to refresh user:', error.message);
      setUser(null);
    }
  };

  const value = {
    user,
    loading,
    login,
    register,
    logout,
    logoutAll,
    refreshUser,
    isAuthenticated: !!user,
  };

  return (
    <AuthContext.Provider value={value}>
      {loading && !user ? (
        <div className="flex items-center justify-center h-screen">
          <div>Loading...</div>
        </div>
      ) : (
        children
      )}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};