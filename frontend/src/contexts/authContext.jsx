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
      if (token) {
        const currentUser = await authService.getCurrentUser();
        const sessionId = getCookieValue(COOKIE_NAMES.SESSION_ID) || currentUser?.session_id;
        console.log('Initialize auth - currentUser:', currentUser, 'sessionId:', sessionId);
        if (sessionId) {
          setUser({ ...currentUser, session_id: sessionId });
        } else {
          console.warn('No session_id found, setting user without it:', currentUser);
          setUser(currentUser);
        }
      } else {
        console.log('No access token found');
      }
    } catch (error) {
      console.error('Auth initialization error:', error);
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
      if (response.user && response.session_id) {
        setUser({ ...response.user, session_id: response.session_id });
        setCookie(COOKIE_NAMES.ACCESS_TOKEN, response.access_token, COOKIE_EXPIRY_DAYS);
        setCookie(COOKIE_NAMES.SESSION_ID, response.session_id, COOKIE_EXPIRY_DAYS);
      } else {
        const sessionId = getCookieValue(COOKIE_NAMES.SESSION_ID);
        setUser({ ...response.user, session_id: sessionId });
        setCookie(COOKIE_NAMES.ACCESS_TOKEN, response.access_token, COOKIE_EXPIRY_DAYS);
      }
      return response;
    } catch (error) {
      console.error('Login error:', error);
      throw error;
    }
  };

  const register = async (email, username, password) => {
    await authService.register(email, username, password);
  };

  const logout = async () => {
    try {
      await authService.logout();
    } catch (error) {
      console.error('Logout error:', error);
    } finally {
      setUser(null);
      deleteAllAuthCookies();
    }
  };

  const logoutAll = async () => {
    try {
      await authService.logoutAll();
    } catch (error) {
      console.error('Logout all error:', error);
    } finally {
      setUser(null);
      deleteAllAuthCookies();
    }
  };

  const refreshUser = async () => {
    try {
      const currentUser = await authService.getCurrentUser();
      const sessionId = getCookieValue(COOKIE_NAMES.SESSION_ID) || currentUser?.session_id;
      console.log('Refresh user - currentUser:', currentUser, 'sessionId:', sessionId);
      setUser({ ...currentUser, session_id: sessionId });
    } catch (error) {
      console.error('Failed to refresh user:', error);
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

  if (loading && !user) {
    return null;
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};