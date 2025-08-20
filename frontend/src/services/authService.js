import apiClient from './apiClient';
import { setCookie, getCookieValue, deleteAllAuthCookies } from '../utils/storageUtils';
import { COOKIE_NAMES, COOKIE_EXPIRY_DAYS } from '../utils/constant';

export const authService = {
  async login(email, password) {
    try {
      const response = await apiClient.post('/auth/login', { email, password }, { _isPublicEndpoint: true });
      setCookie(COOKIE_NAMES.ACCESS_TOKEN, response.access_token, COOKIE_EXPIRY_DAYS);
      setCookie(COOKIE_NAMES.SESSION_ID, response.session_id, COOKIE_EXPIRY_DAYS);
      setCookie(COOKIE_NAMES.REFRESH_TOKEN, response.refresh_token, COOKIE_EXPIRY_DAYS);
      return response;
    } catch (error) {
      console.error('Login error:', error.message);
      throw error;
    }
  },

  async register(email, username, password) {
    try {
      const response = await apiClient.post('/auth/register', { email, username, password }, { _isPublicEndpoint: true });
      return response;
    } catch (error) {
      console.error('Register error:', error.message);
      throw error;
    }
  },

  async getCurrentUser() {
    try {
      const response = await apiClient.get('/auth/me');
      return response;
    } catch (error) {
      console.error('Get current user error:', error.message);
      throw new Error(`Failed to fetch current user: ${error.message}`);
    }
  },

  async refreshToken() {
    const refreshToken = getCookieValue(COOKIE_NAMES.REFRESH_TOKEN);
    if (!refreshToken) {
      throw new Error('No refresh token available');
    }
    try {
      const response = await apiClient.post('/auth/refresh', { refresh_token: refreshToken }, { _isPublicEndpoint: true });
      setCookie(COOKIE_NAMES.ACCESS_TOKEN, response.access_token, COOKIE_EXPIRY_DAYS);
      return response;
    } catch (error) {
      console.error('Refresh token error:', error.message);
      throw error;
    }
  },

  async forgotPassword(email) {
    try {
      const response = await apiClient.post('/auth/forgot-password', { email }, { _isPublicEndpoint: true });
      return response;
    } catch (error) {
      console.error('Forgot password error:', error.message);
      throw error;
    }
  },

  async resetPassword(token, newPassword) {
    try {
      const response = await apiClient.post('/auth/reset-password', { 
        token, 
        new_password: newPassword 
      }, { _isPublicEndpoint: true });
      return response;
    } catch (error) {
      console.error('Reset password error:', error.message);
      throw error;
    }
  },

  async logout() {
    try {
      const response = await apiClient.post('/auth/logout');
      deleteAllAuthCookies();
      return response;
    } catch (error) {
      console.error('Logout error:', error.message);
      deleteAllAuthCookies();
      throw error;
    }
  },

  async logoutAll() {
    try {
      const response = await apiClient.post('/auth/logout-all');
      deleteAllAuthCookies();
      return response;
    } catch (error) {
      console.error('Logout all error:', error.message);
      deleteAllAuthCookies();
      throw error;
    }
  },

  async getSessions() {
    try {
      const response = await apiClient.get('/auth/sessions');
      return response;
    } catch (error) {
      console.error('Get sessions error:', error.message);
      throw error;
    }
  },

  isAuthenticated() {
    const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
    return !!token;
  },
};