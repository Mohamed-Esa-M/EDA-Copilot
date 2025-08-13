// src/utils/storageUtils.js
import { COOKIE_DOMAIN, COOKIE_SECURE, STORAGE_KEYS, DEFAULT_CONFIG } from './constant';

// ===== COOKIE UTILITIES (For Security Tokens) =====
export const setCookie = (name, value, days = 7) => {
  const expires = new Date(Date.now() + days * 864e5).toUTCString();
  const secure = COOKIE_SECURE ? 'Secure;' : '';
  const domain = COOKIE_DOMAIN ? `Domain=${COOKIE_DOMAIN};` : '';
  document.cookie = `${name}=${encodeURIComponent(value)}; expires=${expires}; path=/; SameSite=Lax; ${secure} ${domain}`;
};

export const getCookieValue = (name) => {
  const value = `; ${document.cookie}`;
  const parts = value.split(`; ${name}=`);
  if (parts.length === 2) {
    const cookieValue = parts.pop()?.split(';').shift();
    return cookieValue ? decodeURIComponent(cookieValue) : null;
  }
  return null;
};

export const deleteCookie = (name) => {
  const domain = COOKIE_DOMAIN ? `Domain=${COOKIE_DOMAIN};` : '';
  document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/; SameSite=Lax; ${domain}`;
};

export const deleteAllAuthCookies = () => {
  deleteCookie('access_token');
  deleteCookie('session_id');
  deleteCookie('refresh_token');
};

// ===== LOCALSTORAGE UTILITIES (For Configuration) =====
export const setLocalStorage = (key, value) => {
  try {
    const serializedValue = JSON.stringify(value);
    localStorage.setItem(key, serializedValue);
  } catch (error) {
    console.error('Error saving to localStorage:', error);
  }
};

export const getLocalStorage = (key, defaultValue = null) => {
  try {
    const item = localStorage.getItem(key);
    return item ? JSON.parse(item) : defaultValue;
  } catch (error) {
    console.error('Error reading from localStorage:', error);
    return defaultValue;
  }
};

export const removeLocalStorage = (key) => {
  try {
    localStorage.removeItem(key);
  } catch (error) {
    console.error('Error removing from localStorage:', error);
  }
};

export const clearAllLocalStorage = () => {
  try {
    Object.values(STORAGE_KEYS).forEach(key => {
      localStorage.removeItem(key);
    });
  } catch (error) {
    console.error('Error clearing localStorage:', error);
  }
};

// ===== CONFIGURATION HELPERS =====
export const saveUserPreferences = (preferences) => {
  const currentPrefs = getUserPreferences();
  const updatedPrefs = { ...currentPrefs, ...preferences };
  setLocalStorage(STORAGE_KEYS.USER_PREFERENCES, updatedPrefs);
};

export const getUserPreferences = () => {
  return getLocalStorage(STORAGE_KEYS.USER_PREFERENCES, DEFAULT_CONFIG);
};

export const saveTheme = (theme) => {
  setLocalStorage(STORAGE_KEYS.THEME, theme);
};

export const getTheme = () => {
  return getLocalStorage(STORAGE_KEYS.THEME, DEFAULT_CONFIG.theme);
};

export const saveSidebarState = (collapsed) => {
  setLocalStorage(STORAGE_KEYS.SIDEBAR_COLLAPSED, collapsed);
};

export const getSidebarState = () => {
  return getLocalStorage(STORAGE_KEYS.SIDEBAR_COLLAPSED, DEFAULT_CONFIG.sidebarCollapsed);
};

export const saveTablePreferences = (tableId, preferences) => {
  const allTablePrefs = getLocalStorage(STORAGE_KEYS.TABLE_PREFERENCES, {});
  allTablePrefs[tableId] = preferences;
  setLocalStorage(STORAGE_KEYS.TABLE_PREFERENCES, allTablePrefs);
};

export const getTablePreferences = (tableId) => {
  const allTablePrefs = getLocalStorage(STORAGE_KEYS.TABLE_PREFERENCES, {});
  return allTablePrefs[tableId] || {};
};
