// src/services/authService.js
import apiClient from './apiClient';
import { setCookie, getCookieValue, deleteAllAuthCookies } from '../utils/storageUtils';
import { COOKIE_NAMES, COOKIE_EXPIRY_DAYS } from '../utils/constant';

export const authService = {
  async login(email, password) {
    const response = await apiClient.post('/auth/login', { email, password });
    
    // Store only security tokens in cookies
    setCookie(COOKIE_NAMES.ACCESS_TOKEN, response.access_token, COOKIE_EXPIRY_DAYS);
    setCookie(COOKIE_NAMES.SESSION_ID, response.session_id, COOKIE_EXPIRY_DAYS);
    
    return response;
  },

  async register(email, username, password) {
    const response = await apiClient.post('/auth/register', { email, username, password });
    return response;
  },

  async getCurrentUser() {
    const response = await apiClient.get('/auth/user');
    return response;
  },

  async refreshToken() {
    const refreshToken = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
    if (!refreshToken) {
      throw new Error('No refresh token available');
    }
    
    const response = await apiClient.post('/auth/refresh', { refresh_token: refreshToken });
    setCookie(COOKIE_NAMES.ACCESS_TOKEN, response.access_token, COOKIE_EXPIRY_DAYS);
    
    return response;
  },

  async forgotPassword(email) {
    const response = await apiClient.post('/auth/forgot-password', { email });
    return response;
  },

  async resetPassword(token, newPassword) {
    const response = await apiClient.post('/auth/reset-password', { 
      token, 
      new_password: newPassword 
    });
    return response;
  },

  async logout() {
    try {
      const response = await apiClient.post('/auth/logout');
      return response;
    } finally {
      // Clear only security cookies, keep localStorage config
      deleteAllAuthCookies();
    }
  },

  async logoutAll() {
    try {
      const response = await apiClient.post('/auth/logout-all');
      return response;
    } finally {
      // Clear only security cookies, keep localStorage config
      deleteAllAuthCookies();
    }
  },

  async getSessions() {
    const response = await apiClient.get('/auth/sessions');
    return response;
  },

  isAuthenticated() {
    const token = getCookieValue(COOKIE_NAMES.ACCESS_TOKEN);
    return !!token;
  },
};
