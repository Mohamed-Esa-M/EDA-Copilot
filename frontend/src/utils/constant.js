// src/utils/constants.js
export const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';
export const APP_NAME = import.meta.env.VITE_APP_NAME || 'Copilot App';
export const COOKIE_DOMAIN = import.meta.env.VITE_COOKIE_DOMAIN || 'localhost';
export const COOKIE_SECURE = import.meta.env.VITE_COOKIE_SECURE === 'true';

// Security tokens - stored in cookies
export const COOKIE_NAMES = {
  ACCESS_TOKEN: 'access_token',
  SESSION_ID: 'session_id',
  REFRESH_TOKEN: 'refresh_token',
};

// Configuration/Preferences - stored in localStorage
export const STORAGE_KEYS = {
  THEME: 'copilot-theme',
  LANGUAGE: 'copilot-language',
  SIDEBAR_COLLAPSED: 'copilot-sidebar-collapsed',
  TABLE_PREFERENCES: 'copilot-table-preferences',
  DASHBOARD_LAYOUT: 'copilot-dashboard-layout',
  USER_PREFERENCES: 'copilot-user-preferences',
};

export const ROUTES = {
  HOME: '/',
  LOGIN: '/auth/login',
  REGISTER: '/auth/register',
  FORGOT_PASSWORD: '/auth/forgotPassword',
  RESET_PASSWORD: '/auth/reset',
  DASHBOARD: '/dashboard',
  PROFILE: '/profile',
  SESSIONS: '/sessions',
};

export const DEFAULT_CONFIG = {
  theme: 'system',
  language: 'en',
  sidebarCollapsed: false,
  itemsPerPage: 10,
  dateFormat: 'MM/dd/yyyy',
  timeFormat: '12h',
};

export const COOKIE_EXPIRY_DAYS = 7;
